import json
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from google.protobuf.message import DecodeError
from requests import Response
from requests.structures import CaseInsensitiveDict

from volcengine.tls.TLSService import TLSService
from volcengine.tls.consumer.consumer import TLSConsumer
from volcengine.tls.consumer.consumer_model import CheckpointInfo, ConsumerConfig
from volcengine.tls.consumer.log_consumer import LogConsumer
from volcengine.tls.data import ConsumeShard
from volcengine.tls.log_pb2 import LogGroupList
from volcengine.tls.tls_exception import TLSException


def json_response(body, status=200):
    result = Response()
    result.status_code = status
    result.headers = CaseInsensitiveDict({"Content-Type": "application/json", "x-tls-requestid": "fixture"})
    result._content = json.dumps(body).encode("utf-8")
    return result


def log_response(cursor, message=None):
    groups = LogGroupList()
    if message is not None:
        log = groups.log_groups.add().logs.add()
        log.time = 1700000000123
        log.TimeNs = 0
        log.contents.add(key="message", value=message)
    result = Response()
    result.status_code = 200
    result.headers = CaseInsensitiveDict({
        "Content-Type": "application/x-protobuf", "x-tls-requestid": "fixture",
        "x-tls-cursor": cursor, "x-tls-count": str(len(groups.log_groups)),
    })
    result._content = groups.SerializeToString()
    return result


class ConsumerTransport:
    def __init__(self):
        self.assigned = True
        self.shards = [{"TopicID": "fixture-topic", "ShardID": 0}]
        self.checkpoint = None
        self.pages = {}
        self.requests = []
        self.lock = threading.Lock()

    def request(self, method, url, headers, data, **_kwargs):
        url = urlsplit(url)
        body = json.loads(data) if data else {}
        with self.lock:
            self.requests.append((method, url.path, parse_qs(url.query), body,
                                  headers.get("ConsumerGroupName"), headers.get("ConsumerName")))
            if url.path == "/DescribeConsumerGroups":
                return json_response({"ConsumerGroups": [{"ConsumerGroupName": "fixture-group"}]})
            if url.path == "/ConsumerHeartbeat":
                shards = self.shards if self.assigned else []
                return json_response({"Shards": shards})
            if url.path == "/DescribeCheckPoint":
                return json_response({"Checkpoint": self.checkpoint})
            if url.path == "/DescribeCursor":
                return json_response({"Cursor": "from-start"})
            if url.path == "/ConsumeLogs":
                cursor = body["Cursor"]
                response = self.pages.get(cursor)
                return log_response(cursor) if response is None else response
            if url.path == "/ModifyCheckPoint":
                self.checkpoint = body["Checkpoint"]
                return json_response({})
        raise AssertionError("unexpected request " + url.path)

    def bodies(self, path):
        with self.lock:
            return [item[3] for item in self.requests if item[1] == path]

    def set_page(self, cursor, response):
        with self.lock:
            self.pages[cursor] = response

    def set_assigned(self, assigned):
        with self.lock:
            self.assigned = assigned


class Processor:
    def __init__(self, process):
        self.callback = process

    def process(self, topic_id, shard_id, log_group_list):
        log = log_group_list.log_groups[0].logs[0]
        self.callback(log.contents[0].value)


class ManagedConsumerCursorTest(unittest.TestCase):
    def make_consumer(self, transport, callback, flush_interval=30, stop_timeout=2):
        service = TLSService("https://example.invalid", uuid4().hex, uuid4().hex, "cn-test")
        service.session.request = transport.request
        config = ConsumerConfig("fixture-project", "fixture-group", ["fixture-topic"], "fixture-consumer",
                                heartbeat_interval_in_second=1, data_fetch_interval_in_millisecond=10,
                                flush_checkpoint_interval_in_second=flush_interval, stop_timeout=stop_timeout,
                                compression="none",
                                processor_id="fixture-processor")
        return TLSConsumer(config, service, Processor(callback))

    def wait_until(self, predicate, message):
        deadline = time.monotonic() + 3
        while not predicate() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(predicate(), message)

    def assign_workers(self, consumer):
        consumer.heartbeat_runner.upload_heartbeat()
        consumer.handle_shards(consumer.heartbeat_runner.get_shards())
        workers = list(consumer.worker_map.values())
        for worker in workers:
            worker.thread.join(2)
            self.assertFalse(worker.thread.is_alive())
        return workers

    def test_checkpoint_flush_uses_current_progress_for_each_active_shard(self):
        transport = ConsumerTransport()
        transport.shards.append({"TopicID": "fixture-topic", "ShardID": 1})
        send = transport.request
        first_write, release_write = threading.Event(), threading.Event()

        def request(method, url, **options):
            if (urlsplit(url).path == "/ModifyCheckPoint" and
                    json.loads(options["data"])["ShardID"] == 0):
                first_write.set()
                if not release_write.wait(2):
                    raise AssertionError("test did not release the first checkpoint")
            return send(method, url, **options)

        transport.request = request
        callbacks = []
        consumer = self.make_consumer(transport, callbacks.append)
        workers = self.assign_workers(consumer)
        cursor = "from-start"
        expected_writes = []
        for batch in range(3):
            before, after = "before-{}".format(batch), "after-{}".format(batch)
            transport.set_page(cursor, log_response(before, before))
            for worker in workers:
                worker.fetch_data()
                worker.consume()

            first_write.clear()
            release_write.clear()
            with ThreadPoolExecutor(max_workers=1) as pool:
                flush = pool.submit(consumer.checkpoint_manager.upload_checkpoint)
                try:
                    self.assertTrue(first_write.wait(2))
                    consumer.heartbeat_runner.upload_heartbeat()
                    transport.set_page(before, log_response(after, after))
                    for worker in workers:
                        worker.fetch_data()
                        worker.consume()
                finally:
                    release_write.set()
                flush.result(timeout=2)

            expected_writes.extend([(0, before), (1, after)])
            self.assertEqual(consumer.checkpoint_manager.checkpoint_info_map["fixture-topic0"].checkpoint, after)
            cursor = after

        writes = transport.bodies("/ModifyCheckPoint")
        self.assertEqual([(r["ShardID"], r["Checkpoint"]) for r in writes], expected_writes)
        self.assertEqual(len(callbacks), 12)

    def test_checkpoint_rejects_old_worker_after_heartbeat_reassigns_same_shard(self):
        transport = ConsumerTransport()
        transport.set_page("from-start", log_response("obsolete", "old"))
        consumer = self.make_consumer(transport, lambda _message: None)
        old_worker, = self.assign_workers(consumer)
        old_worker.fetch_data()
        old_worker.consume()

        # Both changes reach the heartbeat runner before the main loop handles
        # another assignment, so its registry still contains the old worker.
        for assigned in (False, True):
            transport.set_assigned(assigned)
            consumer.heartbeat_runner.upload_heartbeat()
        consumer.checkpoint_manager.upload_checkpoint()
        self.assertEqual(transport.bodies("/ModifyCheckPoint"), [])

        transport.set_page("from-start", log_response("reassigned", "new"))
        new_worker, = self.assign_workers(consumer)
        self.assertIsNot(new_worker, old_worker)
        new_worker.fetch_data()
        new_worker.consume()
        consumer.checkpoint_manager.upload_checkpoint()
        self.assertEqual([r["Checkpoint"] for r in transport.bodies("/ModifyCheckPoint")], ["reassigned"])

    def test_late_revocation_preserves_new_assignment_checkpoint(self):
        transport = ConsumerTransport()
        consumer = self.make_consumer(transport, lambda _message: None)
        consumer.heartbeat_runner.upload_heartbeat()
        old_shard, = consumer.heartbeat_runner.get_shards()
        old_worker = LogConsumer(consumer, old_shard)

        transport.set_assigned(False)
        consumer.heartbeat_runner.upload_heartbeat()
        transport.set_assigned(True)
        transport.set_page("from-start", log_response("reassigned", "new"))
        new_worker, = self.assign_workers(consumer)
        self.assertIsNot(old_shard, new_worker.shard)
        new_worker.fetch_data()
        new_worker.consume()
        old_worker.release_held_on_revoke()

        consumer.checkpoint_manager.upload_checkpoint()
        self.assertEqual([request["Checkpoint"] for request in transport.bodies("/ModifyCheckPoint")], ["reassigned"])

    def test_callback_tls_error_retries_same_batch_before_checkpoint_and_restart(self):
        for status, error in ((429, "QuotaExceeded"), (400, "ConsumerHeartbeatExpired")):
            with self.subTest(status=status, error=error):
                transport = ConsumerTransport()
                transport.set_page("from-start", log_response("after-first", "first"))
                calls = []
                retry_entered = threading.Event()
                may_complete = threading.Event()
                replay_completed = threading.Event()

                def callback(message):
                    calls.append(message)
                    if len(calls) == 1:
                        raise TLSException(json_response({"ErrorCode": error}, status))
                    if message == "first":
                        retry_entered.set()
                        may_complete.wait(5)
                    if message == "last":
                        replay_completed.set()

                consumer = self.make_consumer(transport, callback)
                consumer.start()
                try:
                    self.assertTrue(retry_entered.wait(2), "user callback error did not retry the held batch")
                    self.assertEqual(calls, ["first", "first"])
                    self.assertEqual([b["Cursor"] for b in transport.bodies("/ConsumeLogs")], ["from-start"])
                    self.assertEqual(transport.bodies("/ModifyCheckPoint"), [])
                    may_complete.set()
                    self.wait_until(lambda: transport.bodies("/ConsumeLogs")[-1]["Cursor"] == "after-first",
                                    "successful callback did not unblock the next fetch")
                finally:
                    may_complete.set()
                    consumer.stop()
                self.assertEqual(transport.checkpoint, "after-first")

                transport.set_page("after-first", log_response("after-last", "last"))
                restart_index = len(transport.bodies("/ConsumeLogs"))
                consumer.start()
                try:
                    self.assertTrue(replay_completed.wait(2), "restart did not resume from the checkpoint")
                finally:
                    consumer.stop()
                self.assertEqual(transport.bodies("/ConsumeLogs")[restart_index]["Cursor"], "after-first")
                self.assertEqual(transport.checkpoint, "after-last")
                self.assertEqual(calls, ["first", "first", "last"])
                for method, path, query, body, group, name in transport.requests:
                    if path == "/ConsumeLogs":
                        self.assertEqual((method, query, group, name),
                                         ("GET", {"ShardId": ["0"], "TopicId": ["fixture-topic"]},
                                          "fixture-group", "fixture-consumer"))
                        self.assertEqual(body["ProcessorId"], "fixture-processor")

    def test_revoke_during_callback_drops_unflushed_progress_and_replays(self):
        transport = ConsumerTransport()
        transport.set_page("from-start", log_response("after-prefix", "prefix"))
        transport.set_page("after-prefix", log_response("after-next", "next"))
        calls = []
        in_callback = threading.Event()
        may_complete = threading.Event()

        def callback(message):
            calls.append(message)
            if calls == ["prefix", "next"]:
                in_callback.set()
                may_complete.wait(5)

        consumer = self.make_consumer(transport, callback)
        consumer.start()
        try:
            self.assertTrue(in_callback.wait(2), "worker never received the second page")
            worker = next(iter(consumer.worker_map.values()))
            transport.set_assigned(False)
            consumer.heartbeat_runner.upload_heartbeat()
            self.wait_until(lambda: not consumer.worker_map, "heartbeat did not revoke the shard")
            may_complete.set()
            self.wait_until(lambda: not worker.thread_running_status, "revoked callback kept running")
            consumer.checkpoint_manager.upload_checkpoint()
            self.assertEqual(transport.bodies("/ModifyCheckPoint"), [])

            restart_index = len(transport.bodies("/ConsumeLogs"))
            transport.set_assigned(True)
            consumer.heartbeat_runner.upload_heartbeat()
            self.wait_until(lambda: calls == ["prefix", "next", "prefix", "next"],
                            "reassigned worker did not replay the uncommitted prefix")
            self.assertEqual(transport.bodies("/ConsumeLogs")[restart_index]["Cursor"], "from-start")
        finally:
            may_complete.set()
            consumer.stop()
        self.assertEqual(transport.checkpoint, "after-next")

    def test_ordinary_strict_error_and_empty_skip_progress(self):
        transport = ConsumerTransport()
        transport.set_page("from-start", json_response({"ErrorCode": "InvalidContent"}, 400))
        calls = []
        consumer = self.make_consumer(transport, calls.append)
        consumer.start()
        try:
            self.wait_until(lambda: len(transport.bodies("/ConsumeLogs")) >= 2, "strict failure was not retried")
            self.assertTrue(all(b["Cursor"] == "from-start" for b in transport.bodies("/ConsumeLogs")))
            self.assertEqual(calls, [])
            self.assertEqual(transport.bodies("/ModifyCheckPoint"), [])

            transport.set_page("from-start", log_response("at-bad", "prefix"))
            transport.set_page("at-bad", log_response("after-bad"))
            self.wait_until(lambda: transport.bodies("/ConsumeLogs")[-1]["Cursor"] == "after-bad",
                            "ordinary empty page did not advance to the server cursor")
        finally:
            consumer.stop()
        self.assertEqual(calls, ["prefix"])
        self.assertEqual([b["Checkpoint"] for b in transport.bodies("/ModifyCheckPoint")], ["after-bad"])

    def test_empty_page_with_positive_count_cannot_commit(self):
        transport = ConsumerTransport()
        corrupt = log_response("unconfirmed")
        corrupt.headers["x-tls-count"] = "1"
        corrupt.headers["x-tls-bodyrawsize"] = "0"
        transport.set_page("from-start", corrupt)
        calls = []
        consumer = self.make_consumer(transport, calls.append)
        worker, = self.assign_workers(consumer)
        with self.assertRaises(DecodeError):
            worker.fetch_data()
        consumer.checkpoint_manager.upload_checkpoint()
        self.assertEqual(calls, [])
        self.assertEqual(transport.bodies("/ModifyCheckPoint"), [])

        transport.set_page("from-start", log_response("confirmed-empty"))
        worker.fetch_data()
        worker.consume()
        consumer.checkpoint_manager.upload_checkpoint()
        self.assertEqual(calls, [])
        self.assertEqual([b["Cursor"] for b in transport.bodies("/ConsumeLogs")], ["from-start"] * 2)
        self.assertEqual([b["Checkpoint"] for b in transport.bodies("/ModifyCheckPoint")], ["confirmed-empty"])

    def test_graceful_stop_refreshes_ownership_while_finishing_callback(self):
        transport = ConsumerTransport()
        transport.set_page("from-start", log_response("after-stop", "last"))
        in_callback, may_complete = threading.Event(), threading.Event()

        def callback(_message):
            in_callback.set()
            may_complete.wait(5)

        consumer = self.make_consumer(transport, callback, stop_timeout=3)
        consumer.start()
        stopper = threading.Thread(target=consumer.stop)
        try:
            self.assertTrue(in_callback.wait(2))
            stopper.start()
            self.wait_until(lambda: not consumer.working_flag, "stop never closed fetch admission")
            count = len(transport.bodies("/ConsumerHeartbeat"))
            self.wait_until(lambda: len(transport.bodies("/ConsumerHeartbeat")) > count,
                            "heartbeat stopped before in-flight callback settled")
            self.assertEqual(transport.bodies("/ModifyCheckPoint"), [])
        finally:
            may_complete.set()
            if stopper.ident is None:
                consumer.stop()
            else:
                stopper.join(5)
        self.assertFalse(stopper.is_alive())
        self.assertEqual(transport.checkpoint, "after-stop")

    def test_reassigned_cursor_is_written_after_old_inflight_checkpoint(self):
        transport = ConsumerTransport()
        transport.set_page("from-start", log_response("old-completion", "old"))
        writing_old, may_commit_old = threading.Event(), threading.Event()
        requested = []
        send = transport.request

        def request(method, url, **options):
            if urlsplit(url).path == "/ModifyCheckPoint":
                cursor = json.loads(options["data"])["Checkpoint"]
                requested.append(cursor)
                if cursor == "old-completion":
                    writing_old.set()
                    may_commit_old.wait(5)
            return send(method, url, **options)

        transport.request = request
        callbacks = []
        consumer = self.make_consumer(transport, callbacks.append, flush_interval=1)
        consumer.start()
        try:
            self.assertTrue(writing_old.wait(3))
            transport.set_assigned(False)
            consumer.heartbeat_runner.upload_heartbeat()
            self.wait_until(lambda: not consumer.worker_map, "shard did not revoke during checkpoint")
            transport.set_page("from-start", log_response("new-completion", "reassigned"))
            transport.set_assigned(True)
            consumer.heartbeat_runner.upload_heartbeat()
            self.wait_until(lambda: transport.bodies("/ConsumeLogs")[-1]["Cursor"] == "new-completion",
                            "reassigned shard did not process the replay from the stored cursor")
            self.assertEqual(callbacks, ["old", "reassigned"])
            self.assertEqual(requested, ["old-completion"])
            may_commit_old.set()
            self.wait_until(lambda: transport.checkpoint == "new-completion", "new checkpoint never persisted")
        finally:
            may_commit_old.set()
            consumer.stop()
        self.assertEqual(requested, ["old-completion", "new-completion"])

    def test_stop_deadline_prevents_a_second_snapshot_write(self):
        transport = ConsumerTransport()
        transport.shards.append({"TopicID": "fixture-topic", "ShardID": 1})
        first_write, may_commit_first = threading.Event(), threading.Event()
        sends = []
        send = transport.request

        def request(method, url, **options):
            if urlsplit(url).path == "/ModifyCheckPoint":
                cursor = json.loads(options["data"])["Checkpoint"]
                sends.append(cursor)
                if cursor == "first-checkpoint":
                    first_write.set()
                    may_commit_first.wait(5)
            return send(method, url, **options)

        transport.request = request
        consumer = self.make_consumer(transport, lambda _message: None, stop_timeout=1)
        manager = consumer.checkpoint_manager
        manager.add_checkpoint(CheckpointInfo("first-checkpoint", ConsumeShard("fixture-topic", 0)))
        manager.add_checkpoint(CheckpointInfo("unsent-checkpoint", ConsumeShard("fixture-topic", 1)))
        consumer.start()
        try:
            self.assertTrue(first_write.wait(2))
            consumer.stop()
            self.assertEqual(sends, ["first-checkpoint"])
        finally:
            may_commit_first.set()
            consumer.checkpoint_thread.join(5)
        self.assertFalse(consumer.checkpoint_thread.is_alive())
        self.assertEqual(sends, ["first-checkpoint"])

    def test_revocation_observed_during_stop_prevents_late_checkpoint(self):
        transport = ConsumerTransport()
        transport.set_page("from-start", log_response("obsolete", "last"))
        in_callback, may_complete = threading.Event(), threading.Event()

        def callback(_message):
            in_callback.set()
            may_complete.wait(5)

        consumer = self.make_consumer(transport, callback)
        consumer.start()
        stopper = threading.Thread(target=consumer.stop)
        try:
            self.assertTrue(in_callback.wait(2))
            stopper.start()
            self.wait_until(lambda: not consumer.working_flag, "stop never closed fetch admission")
            transport.set_assigned(False)
            consumer.heartbeat_runner.upload_heartbeat()
        finally:
            may_complete.set()
            if stopper.ident is None:
                consumer.stop()
            else:
                stopper.join(5)
        self.assertFalse(stopper.is_alive())
        self.assertEqual(transport.bodies("/ModifyCheckPoint"), [])

    def test_fetch_heartbeat_expiry_discards_pending_cursor_before_refresh(self):
        transport = ConsumerTransport()
        transport.set_page("from-start", log_response("after-first", "first"))
        transport.set_page("after-first", json_response({"ErrorCode": "ConsumerHeartbeatExpired"}, 400))
        refresh_entered, may_refresh = threading.Event(), threading.Event()
        send = transport.request

        def request(method, url, **options):
            if (urlsplit(url).path == "/ConsumerHeartbeat" and
                    threading.current_thread().name == "fixture-consumer"):
                refresh_entered.set()
                may_refresh.wait(5)
            return send(method, url, **options)

        transport.request = request
        consumer = self.make_consumer(transport, lambda _message: None)
        consumer.start()
        try:
            self.assertTrue(refresh_entered.wait(2), "expired shard did not request a fresh assignment")
            consumer.checkpoint_manager.upload_checkpoint()
            self.assertEqual(transport.bodies("/ModifyCheckPoint"), [])
        finally:
            transport.set_assigned(False)
            may_refresh.set()
            consumer.stop()
