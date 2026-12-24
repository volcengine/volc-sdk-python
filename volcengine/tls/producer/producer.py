import tempfile
import threading
import time
import uuid
from array import array
from itertools import chain
from typing import Optional

from volcengine.tls.log_pb2 import LogGroup
from volcengine.tls.producer.batch_semaphore import MemoryLimiter
from volcengine.tls.producer.log_dispatcher import LogDispatcher
from volcengine.tls.producer.mover import Mover
from volcengine.tls.producer.producer_model import (
    CallBack, ProducerConfig, fill_log_time, length_delimited_size,
)
from volcengine.tls.producer.retry_queue import RetryQueue
from volcengine.tls.tls_exception import TLSException
from volcengine.tls.tls_requests import PutLogsV2LogContent, _set_log_group_metadata
from volcengine.tls.util import get_logger
from volcengine.tls._stats.producer_state import ProducerStatsState
from volcengine.tls.stats.snapshot import project_snapshot


class TLSProducer:
    """TLS Producer的实现类"""
    _instance_id = 0
    _instance_id_lock = threading.Lock()

    def __init__(self, producer_config: ProducerConfig):
        producer_config.valid_config()
        self.producer_config = producer_config

        # 生成实例名称
        with TLSProducer._instance_id_lock:
            TLSProducer._instance_id += 1
            self.name = f"tls-{TLSProducer._instance_id}"

        self.memory_limiter = MemoryLimiter(
            producer_config.max_producer_memory_bytes,
            producer_config.total_size_in_bytes,
        )
        producer_config.memory_limiter = self.memory_limiter
        self.memory_lock = self.memory_limiter

        # 健康观测状态（默认关闭，按实例配置固定）
        from volcengine import VERSION as _sdk_version
        self.stats_state = ProducerStatsState(
            metrics_level=producer_config.metrics_level,
            instance_id="producer-{}".format(uuid.uuid4().hex),
            sdk_version=_sdk_version,
            memory_limiter=self.memory_limiter,
            max_sender_count=producer_config.max_thread_count,
        )
        producer_config.stats_state = self.stats_state
        producer_config._producer_owner = self

        # 初始化组件
        self.retry_queue = RetryQueue()
        self.dispatcher = LogDispatcher(producer_config, self.name, self.memory_limiter, self.retry_queue)
        self.mover = Mover(f"{self.name}-mover", producer_config, self.dispatcher, self.retry_queue)
        self.LOG = get_logger(__name__)
        self._close_lock = threading.Lock()
        self._close_in_progress = False
        self._close_finalizer_lock = threading.Lock()
        self._close_finalizer = None
        self._worker_threads_lock = threading.Lock()
        self._worker_threads = set()
        # bind queue depth providers for snapshots (read-only, O(1))
        self.stats_state.bind_queue_providers(
            retry=self.retry_queue.stats_snapshot,
        )

    @staticmethod
    def default_producer(endpoint: str, region: str, access_key: str,
                         access_secret: str, token: Optional[str] = None,
                         api_key: Optional[str] = None) -> 'TLSProducer':
        """创建默认的Producer实例"""
        config = ProducerConfig(endpoint, region, access_key, access_secret, token, api_key)
        return TLSProducer(config)

    def send_log_v2(self, hash_key: Optional[str], topic_id: str, source: Optional[str],
                    filename: Optional[str], log: PutLogsV2LogContent, callback: Optional[CallBack],
                    *, log_tags: Optional[dict] = None) -> None:
        """发送单条日志，可按 PutLogsV2Logs 的格式指定组标签。"""
        self.send_logs_v2(hash_key, topic_id, source, filename, [log], callback, log_tags=log_tags)

    def send_logs_v2(self, hash_key: Optional[str], topic_id: str, source: Optional[str],
                     filename: Optional[str], logs: [PutLogsV2LogContent], callback: Optional[CallBack],
                     *, log_tags: Optional[dict] = None) -> None:
        """发送多条日志，拆分后的每个组保留同一份组标签。

        所有日志组完成校验后才开始入队。入队过程中若遇到关闭或等待内存超时，
        此前已接受的日志组仍会通过原回调报告结果。
        """
        stats = self.stats_state
        stats_on = stats is not None and stats.enabled
        # 检查参数
        if not topic_id or not logs:
            if stats_on:
                stats.on_rejected("invalid")
            raise TLSException(error_code="InvalidArgument", error_message=f"topic id: {topic_id}, log group: {logs}")
        if (hasattr(self.dispatcher, "reject_by_open_circuit") and
                self.dispatcher.reject_by_open_circuit(callback)):
            if stats_on:
                stats.on_rejected("circuit")
            return

        metadata = LogGroup()
        _set_log_group_metadata(metadata, source, filename, log_tags)
        enable_nanosecond = self.producer_config.enable_nanosecond
        repeatable = type(logs) in (list, tuple)
        sampled_times = array("q") if repeatable else None

        def sample_time_ns():
            now_ns = time.time_ns()
            if sampled_times is not None:
                sampled_times.append(now_ns)
            return now_ns

        def validated_groups():
            try:
                for group, batch_size in self._build_log_groups(logs, metadata, enable_nanosecond, sample_time_ns):
                    self.producer_config.check_batch_size(batch_size)
                    yield group
            except TLSException:
                if stats_on:
                    stats.on_rejected("invalid")
                raise

        def submit(group):
            self.dispatcher.add_batch(hash_key, topic_id, source, filename, group, callback)

        groups = validated_groups()
        first = next(groups, None)
        if first is None:
            if stats_on:
                stats.on_rejected("invalid")
            raise TLSException(error_code="InvalidArgument", error_message="logs must contain at least one record")
        second = next(groups, None)
        if second is None:
            submit(first)
            return

        # A second encoding pass is safe for a list or tuple with scalar fields.
        scalar_types = (str, int, float, complex, bool, bytes, type(None))
        if repeatable and all(
                type(entry) is PutLogsV2LogContent
                and type(entry.time) is int
                and (entry.time_ns is None or type(entry.time_ns) is int)
                and type(entry.log_dict) is dict
                and all(type(key) in scalar_types and type(value) in scalar_types
                        for key, value in entry.log_dict.items())
                for entry in logs):
            del first, second
            for group in groups:
                del group

            # Replay the exact generated timestamps used for size validation.
            next_time_ns = iter(sampled_times).__next__
            for group, _ in self._build_log_groups(logs, metadata, enable_nanosecond, next_time_ns):
                submit(group)
            return

        # Preserve one-shot iterators and values with user-defined conversions.
        sampled_times = None
        pending = chain((first, second), groups)
        del first, second
        with tempfile.TemporaryFile() as stream:
            for group in pending:
                data = group.SerializeToString()
                stream.write(len(data).to_bytes(4, "big"))
                stream.write(data)
            del group, data
            stream.seek(0)
            for size in iter(lambda: stream.read(4), b""):
                submit(LogGroup.FromString(stream.read(int.from_bytes(size, "big"))))

    def _build_log_groups(self, logs, metadata, enable_nanosecond, sample_time_ns):

        def new_group():
            group = LogGroup()
            group.CopyFrom(metadata)
            return group

        base_size = metadata.ByteSize()
        group_size = base_size
        group = new_group()
        for entry in logs:
            log = group.logs.add()
            log.time = entry.time
            if entry.time_ns is not None:
                log.TimeNs = entry.time_ns
            if log.time <= 0:
                fill_log_time(log, enable_nanosecond, sample_time_ns())
            for key, value in entry.log_dict.items():
                content = log.contents.add()
                content.key = str(key)
                content.value = str(value)

            log_size = length_delimited_size(log.ByteSize())
            if length_delimited_size(group_size + log_size) > ProducerConfig.MAX_BATCH_SIZE:
                log = group.logs.pop()
                if group.logs:
                    yield group, length_delimited_size(group_size)
                    group = new_group()
                    group_size = base_size
                single_log_size = length_delimited_size(group_size + log_size)
                if single_log_size > ProducerConfig.MAX_BATCH_SIZE:
                    raise TLSException(
                        error_code="InvalidArgument",
                        error_message=f"log size {single_log_size} is larger than "
                                      f"MAX_LOG_SIZE {ProducerConfig.MAX_BATCH_SIZE}",
                    )
                group.logs.append(log)

            group_size += log_size
            if len(group.logs) >= ProducerConfig.MAX_LOG_GROUP_COUNT:
                yield group, length_delimited_size(group_size)
                group = new_group()
                group_size = base_size

        if group.logs:
            yield group, length_delimited_size(group_size)

    def reset_access_key_token(self, access_key: str, secret_key: str, security_token: Optional[str]) -> None:
        """重置访问密钥和令牌"""
        if not access_key or not secret_key:
            raise TLSException(
                error_code="InvalidArgument",
                error_message="reset access key failed: access key and secret key must be non-empty"
            )
        self.dispatcher.reset_access_key_token(access_key, secret_key, security_token)

    def reset_api_key(self, api_key: str) -> None:
        self.dispatcher.reset_api_key(api_key)

    def start(self) -> None:
        """启动Producer"""
        if not self._close_lock.acquire(blocking=False):
            raise TLSException(error_code="ProducerError", error_message="producer lifecycle is changing")
        try:
            if self.dispatcher.closed or self._close_finalizer is not None:
                raise TLSException(error_code="ProducerError", error_message="producer is closed")
            if self.mover.ident is not None:
                raise TLSException(error_code="ProducerError", error_message="producer is already started")
            try:
                self.mover.start()
                self.dispatcher.start()
            except Exception:
                self.stats_state.set_dispatcher_running(0)
                self.stats_state.set_mover_running(0)
                self.stats_state.mark_failed("lifecycle")
                raise
            self.stats_state.set_dispatcher_running(1)
            self.stats_state.set_mover_running(1)
            self.stats_state.mark_started()
        finally:
            self._close_lock.release()
        self.LOG.info(f"producer {self.name} started")

    def get_stats(self, options):
        """Return a bounded immutable view of the local health snapshot."""
        return project_snapshot(self.stats_state.get_stats(), options)

    def set_metrics_level(self, level) -> None:
        """Change metrics collection while the producer is running."""
        self.stats_state.set_metrics_level(level)

    def _work_started(self) -> None:
        with self._worker_threads_lock:
            self._worker_threads.add(threading.get_ident())

    def _work_finished(self) -> None:
        with self._worker_threads_lock:
            self._worker_threads.discard(threading.get_ident())

    def _is_current_worker(self) -> bool:
        with self._worker_threads_lock:
            return threading.get_ident() in self._worker_threads

    def _all_work_settled(self) -> bool:
        if self.mover.is_alive() or self.stats_state.sender_tasks_pending() != 0:
            return False
        try:
            return self.memory_limiter.used() == 0
        except Exception:
            return False

    def close(self, timeout_ms: int = 30000) -> None:
        """关闭Producer"""
        deadline = time.monotonic() + max(0, timeout_ms) / 1000
        # A callback may call close while another close/finalizer is waiting
        # for that sender task. Never contend on _close_lock from a sender:
        # mark Closing, make the one-shot finalizer responsible for resources,
        # then return so the callback can unwind.
        if self._is_current_worker():
            self.stats_state.mark_closing()
            self._start_close_finalizer()
            raise TLSException(
                error_code="ProducerError",
                error_message="producer close called from an active sender task")
        if not self._close_lock.acquire(timeout=max(0, deadline - time.monotonic())):
            raise TLSException(error_code="ProducerError", error_message="producer did not drain before timeout")
        try:
            if getattr(self.stats_state, "_frozen", False):
                return
            self._close_in_progress = True
            try:
                self._close_with_deadline(max(0, (deadline - time.monotonic()) * 1000))
            except Exception:
                # A deadline only affects the caller. Close ownership remains
                # with this instance and the one-shot finalizer joins real
                # workers before freezing; callers must not issue close again.
                self._start_close_finalizer()
                raise
            finally:
                self._close_in_progress = False
        finally:
            self._close_lock.release()

    def _close_with_deadline(self, timeout_ms: int) -> None:
        self.stats_state.mark_closing()
        self.stats_state.set_dispatcher_running(0)
        feedback_exception = None

        try:
            timeout_ms = self._close_mover(timeout_ms)
        except TLSException as e:
            feedback_exception = e
        finally:
            self.stats_state.set_mover_running(1 if self.mover.is_alive() else 0)

        try:
            if feedback_exception is None:
                timeout_ms = self._close_executor_service(timeout_ms)
                if not self._all_work_settled():
                    feedback_exception = TLSException(
                        error_code="ProducerError",
                        error_message="producer work did not settle before close")
        except TLSException as e:
            if feedback_exception is None:
                feedback_exception = e

        self.stats_state.set_mover_running(1 if self.mover.is_alive() else 0)
        if feedback_exception is not None:
            # The state remains Closing/weak until the one-shot finalizer has
            # joined every worker and released the real resources.
            raise feedback_exception
        self._settle_owned_on_close()
        self.stats_state.freeze()
        self.LOG.info(f"producer {self.name} closed")

    def _start_close_finalizer(self) -> None:
        with self._close_finalizer_lock:
            if getattr(self.stats_state, "_frozen", False):
                return
            if self._close_finalizer is not None and self._close_finalizer.is_alive():
                return
            finalizer = threading.Thread(
                target=self._run_close_finalizer,
                name="{}-close-finalizer".format(self.name),
                daemon=True)
            self._close_finalizer = finalizer
            finalizer.start()

    def _run_close_finalizer(self) -> None:
        """Complete a timed-out close after the actual workers settle.

        This is created only by close(), performs no observation work and exits
        after one join/freeze pass. It never holds an observation lock around
        a join, transport operation or user callback.
        """
        with self._close_lock:
            if getattr(self.stats_state, "_frozen", False):
                return
            self._close_in_progress = True
            try:
                self.stats_state.mark_closing()
                self.stats_state.set_dispatcher_running(0)
                self._close_mover_unbounded()
                self.stats_state.set_mover_running(0)
                self._close_executor_service_unbounded()
                if not self._all_work_settled():
                    raise RuntimeError("producer work did not settle during close finalization")
                self._settle_owned_on_close()
                self.stats_state.freeze()
                self.LOG.info(f"producer {self.name} closed")
            except Exception:
                # The initiating close already surfaced its timeout/failure to
                # the caller. Keep the lifecycle non-final instead of freezing
                # an incomplete snapshot if an unexpected close error occurs.
                self.LOG.error("producer close finalizer failed", exc_info=True)
            finally:
                self._close_in_progress = False

    def _settle_owned_on_close(self) -> None:
        """Attribute any residual owned logs/groups to force_close before freeze.

        Only current-collection owned work may be settled here. Older accepted
        counters are intentionally retained without a compensating terminal,
        so a close after Off -> On cannot fabricate a new-generation drop.
        """
        try:
            token = self.stats_state.token()
            if token == 0:
                return
            owned_logs, owned_groups = self.stats_state.current_owned_counts()
            if owned_logs > 0 or owned_groups > 0:
                if self.stats_state.on_terminal(
                        "dropped", owned_logs, owned_groups, token=token):
                    self.stats_state.on_dropped_reason(
                        "force_close", owned_logs, owned_groups, token=token)
        except Exception:
            # Stats accounting must never break close.
            pass

    def _close_mover(self, timeout_ms: int) -> int:
        start_ms = time.monotonic() * 1000

        self.dispatcher.close()
        self.retry_queue.close()
        mover_was_alive = self.mover.is_alive()
        self.mover.close()
        if mover_was_alive:
            self.mover.join(timeout_ms / 1000)  # 转换为秒
        else:
            try:
                self.mover.drain_remaining()
            except Exception as e:
                raise TLSException(
                    error_code="ProducerError",
                    error_message="producer could not drain accepted batches: {}"
                    .format(e))

        if self.mover.is_alive():
            self.LOG.warning("producer mover thread is still alive")
            raise TLSException(error_code="ProducerError", error_message="producer mover thread is still alive")

        self.LOG.info("producer mover is closed")

        now_ms = time.monotonic() * 1000
        return max(0, int(timeout_ms - (now_ms - start_ms)))

    def _close_executor_service(self, timeout_ms: int) -> int:
        start_ms = time.monotonic() * 1000

        executor_service = self.dispatcher.executor_service
        if executor_service:
            # Do not wait without a bound inside ThreadPoolExecutor.shutdown().
            # The SDK-maintained logical queue and in-flight gauges provide an
            # O(1), implementation-independent completion condition.
            executor_service.shutdown(wait=False)
            deadline = time.monotonic() + (max(0, timeout_ms) / 1000.0)
            while True:
                if self.stats_state.sender_tasks_pending() == 0 and self.memory_limiter.used() == 0:
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TLSException(
                        error_code="ProducerError",
                        error_message="producer executor did not drain before timeout")
                time.sleep(min(remaining, 0.01))
        self.memory_limiter.close()

        self.LOG.info("producer executor service is closed")

        now_ms = time.monotonic() * 1000
        return max(0, int(timeout_ms - (now_ms - start_ms)))

    def _close_mover_unbounded(self) -> None:
        self.dispatcher.close()
        self.retry_queue.close()
        mover_was_alive = self.mover.is_alive()
        self.mover.close()
        if mover_was_alive:
            self.mover.join()
        else:
            self.mover.drain_remaining()
        if self.mover.is_alive():
            raise RuntimeError("producer mover did not settle during close finalization")

    def _close_executor_service_unbounded(self) -> None:
        executor_service = self.dispatcher.executor_service
        if executor_service:
            executor_service.shutdown(wait=True)
        self.memory_limiter.close()
        self.memory_limiter.wait_for_release()
