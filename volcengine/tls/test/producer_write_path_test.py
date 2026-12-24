"""Offline coverage through TLSProducer, request signing and protobuf encode."""
import hashlib
import hmac
import json
import struct
import tempfile
import threading
import time
import unittest
from weakref import WeakSet
import uuid
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from requests import Response

from volcengine.tls.log_pb2 import LogGroup, LogGroupList
from volcengine.tls.producer import producer as producer_module
from volcengine.tls.producer.producer import TLSProducer
from volcengine.tls.producer.producer_model import ProducerConfig
from volcengine.tls.retry_policy import RetryPolicy
from volcengine.tls.tls_exception import TLSException
from volcengine.tls.tls_requests import PutLogsV2LogContent, PutLogsV2Logs, PutLogsV2Request, lz4


class Callback:
    def __init__(self, raises=False):
        self.raises = raises
        self.called = threading.Event()
        self.results = []

    def on_complete(self, result):
        self.results.append(result)
        self.called.set()
        if self.raises:
            raise RuntimeError("test callback failed")


class ProducerWritePathTest(unittest.TestCase):
    def setUp(self):
        self.requests = []
        self.outcomes = []
        self.transport_started = threading.Event()
        self.transport_gate = threading.Event()
        self.transport_gate.set()
        self.initial_credentials = tuple(uuid.uuid4().hex for _ in range(3))
        self.rotated_credentials = tuple(uuid.uuid4().hex for _ in range(3))

    def producer(self, batch_count=1, total=1024 * 1024, max_block_ms=1500, linger_ms=100,
                 enable_nanosecond=False, start=True, *, requires_lz4=True):
        if requires_lz4 and lz4 is None:
            self.skipTest("LZ4 codec is unavailable")
        config = ProducerConfig("unit-test.invalid", "cn-test", *self.initial_credentials)
        config.max_thread_count = 1
        config.max_batch_count = batch_count
        config.total_size_in_bytes = total
        config.set_max_block_ms(max_block_ms)
        config.linger_ms = linger_ms
        config.enable_nanosecond = enable_nanosecond
        producer = TLSProducer(config)
        producer.dispatcher.client.set_retry_policy(RetryPolicy(max_attempts=1))
        patcher = patch.object(producer.dispatcher.client.session, "request", self.request)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.finish, producer)
        if start:
            producer.start()
        return producer

    def finish(self, producer):
        self.transport_gate.set()
        producer.close(timeout_ms=4000)

    def request(self, method, url, *, headers, data, **_options):
        self.requests.append((method, url, {k.lower(): v for k, v in headers.items()},
                              data, threading.current_thread().name))
        index = len(self.requests)
        self.transport_started.set()
        if not self.transport_gate.wait(3):
            raise AssertionError("offline transport gate timed out")
        response = Response()
        response.status_code = self.outcomes[index - 1] if index <= len(self.outcomes) else 200
        response.headers["Content-Type"] = "application/json"
        response.headers["X-Tls-Requestid"] = "wire-{}".format(index)
        response._content = json.dumps({"ErrorCode": "E{}".format(response.status_code),
                                        "ErrorMessage": "test response"}).encode()
        return response

    def background(self, target, *args):
        errors = []

        def run():
            try:
                target(*args)
            except Exception as exc:
                errors.append(exc)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        return thread, errors

    def send(self, producer, callback=None, topic="topic", source=None,
             filename=None, hash_key=None, value="日志", log_time=1700000000000,
             time_ns=None):
        log = PutLogsV2LogContent(log_time, {"消息": value}, time_ns)
        producer.send_log_v2(hash_key, topic, source, filename, log, callback)

    def decode(self, captured):
        method, url, headers, data, thread = captured
        self.assertEqual(method, "POST")
        self.assertEqual(urlsplit(url).path, "/PutLogs")
        self.assertEqual(headers["content-type"], "application/x-protobuf")
        self.assertEqual(headers["x-tls-compresstype"], "lz4")
        self.assertEqual(headers["content-md5"], hashlib.md5(data).hexdigest())
        self.assertIn("authorization", headers)
        raw_size = int(headers["x-tls-bodyrawsize"])
        raw = lz4.decompress(struct.pack("<I", raw_size) + data)
        self.assertEqual(raw_size, len(raw))
        batch = LogGroupList.FromString(raw)
        topic = parse_qs(urlsplit(url).query)["TopicId"][0]
        return topic, headers, batch.log_groups, thread

    def assert_memory_released(self, producer):
        current = producer.producer_config.total_size_in_bytes - producer.memory_limiter.used()
        self.assertEqual(current, producer.producer_config.total_size_in_bytes)

    def assert_signed_with(self, captured, credentials):
        method, url, headers, data, _ = captured
        access_key, signing_secret, session_token = credentials
        self.assertEqual(headers["x-security-token"], session_token)
        algorithm, attributes = headers["authorization"].split(" ", 1)
        credential, signed, signature = attributes.split(", ")
        credential_name, value = credential.split("=", 1)
        observed_key, *observed_scope = value.split("/")
        date = headers["x-date"]
        scope = (date[:8], "cn-test", "TLS", "request")
        self.assertEqual((algorithm, credential_name), ("HMAC-SHA256", "Credential"))
        self.assertTrue(hmac.compare_digest(observed_key, access_key))
        self.assertEqual(tuple(observed_scope), scope)
        signed_names = signed.split("=", 1)[1]
        signed_headers = "".join("{}:{}\n".format(name, headers[name]) for name in signed_names.split(";"))
        uri = urlsplit(url)
        canonical = "\n".join((method, uri.path, uri.query, signed_headers,
                               signed_names, hashlib.sha256(data).hexdigest()))
        sign_input = "\n".join(("HMAC-SHA256", date, "/".join(scope), hashlib.sha256(canonical.encode()).hexdigest()))
        key = signing_secret.encode()
        for component in scope:
            key = hmac.new(key, component.encode(), hashlib.sha256).digest()
        expected = hmac.new(key, sign_input.encode(), hashlib.sha256).hexdigest()
        signature_name, digest = signature.split("=", 1)
        self.assertEqual(signature_name, "Signature")
        self.assertTrue(hmac.compare_digest(digest, expected))

    def test_full_batch_is_asynchronous(self):
        producer = self.producer()
        self.transport_gate.clear()
        callback = Callback()
        sender, errors = self.background(self.send, producer, callback)
        try:
            self.assertTrue(self.transport_started.wait(1))
            sender.join(0.4)
            self.assertFalse(sender.is_alive(), "producer send waited on the HTTP request")
            self.assertFalse(callback.called.is_set())
        finally:
            self.transport_gate.set()
            sender.join(2)
        self.assertFalse(errors)
        self.assertTrue(callback.called.wait(2))
        producer.close(2000)
        self.assertIn("-dispatcher-thread-", self.requests[0][-1])
        self.assert_memory_released(producer)

    def test_linger_flushes_and_keeps_topic_and_group_metadata(self):
        producer = self.producer(batch_count=8, start=False)
        first_scan = threading.Event()
        original_scan = producer.mover.handle_timeout_batch

        def scan():
            delay = original_scan()
            first_scan.set()
            return delay

        with patch.object(producer.mover, "handle_timeout_batch", scan):
            producer.start()
            self.assertTrue(first_scan.wait(1))
            start = time.monotonic()
            results = [Callback() for _ in range(6)]
            self.send(producer, results[0], "topic-a", "源一", "one.log", "hash-a", "第一条")
            self.send(producer, results[1], "topic-a", "源一", "one.log", "hash-a", "第二条",
                      1700000000001, 0)
            self.send(producer, results[2], "topic-a", "源一", "one.log", "hash-a", "第三条",
                      1700000000, 456789)
            self.send(producer, results[3], "topic-a", "源二", "two.log", "hash-a")
            self.send(producer, results[4], "topic-b", "源一", "one.log", "hash-a")
            self.send(producer, results[5], "topic-b", "源一", "one.log", "hash-b")
            self.assertTrue(all(cb.called.wait(max(0, start + 0.7 - time.monotonic()))
                                for cb in results), "linger did not flush a partial batch")
        producer.close(2000)
        self.assertEqual(len(self.requests), 4)
        requests = {}
        for item in self.requests:
            topic, headers, groups, thread = self.decode(item)
            self.assertIn("-dispatcher-thread-", thread)
            self.assertTrue(all((group.source, group.filename) ==
                                (groups[0].source, groups[0].filename) for group in groups))
            requests[(topic, groups[0].source, groups[0].filename, headers["x-tls-hashkey"])] = (headers, groups)
        self.assertEqual(set(requests), {("topic-a", "源一", "one.log", "hash-a"),
                                         ("topic-a", "源二", "two.log", "hash-a"),
                                         ("topic-b", "源一", "one.log", "hash-a"),
                                         ("topic-b", "源一", "one.log", "hash-b")})
        headers, groups = requests[("topic-a", "源一", "one.log", "hash-a")]
        self.assertEqual(headers["log-count"], "3")
        self.assertEqual(headers["earliest-log-time"], "1700000000000")
        self.assertEqual(headers["latest-log-time"], "1700000000001")
        logs = [log for group in groups for log in group.logs]
        self.assertEqual([log.contents[0].value for log in logs], ["第一条", "第二条", "第三条"])
        self.assertEqual([log.HasField("TimeNs") for log in logs], [False, True, True])
        self.assertEqual([log.TimeNs for log in logs], [0, 0, 456789])
        self.assertTrue(all(len(cb.results) == 1 and cb.results[0].success for cb in results))
        self.assert_memory_released(producer)

    def test_generated_nanoseconds_and_explicit_zero(self):
        producer = self.producer(batch_count=2, enable_nanosecond=True)
        now_ns = 1700000000000123456
        with patch("time.time_ns", return_value=now_ns):
            self.send(producer, log_time=0)
            self.send(producer, log_time=0, time_ns=0)
            producer.close(2000)
        _, headers, groups, _ = self.decode(self.requests[0])
        self.assertEqual(headers["earliest-log-time"], "1700000000000")
        self.assertEqual(headers["latest-log-time"], "1700000000000")
        logs = [log for group in groups for log in group.logs]
        self.assertEqual([log.time for log in logs], [1700000000000, 1700000000000])
        self.assertTrue(all(log.HasField("TimeNs") for log in logs))
        self.assertEqual([log.TimeNs for log in logs], [123456, 0])

    def test_count_and_size_splitting_preserve_accepted_data(self):
        producer = self.producer(batch_count=500, total=4096)
        cases = [(4, 500, "topic-c", "a"), (100, 72, "topic-s", "b" * 30)]
        count_callback, size_callback = Callback(), Callback()
        with patch.object(ProducerConfig, "MAX_LOG_GROUP_COUNT", 4), \
                patch.object(ProducerConfig, "MAX_BATCH_SIZE", 500):
            producer.send_logs_v2("hash", "topic-c", "source", "name",
                                  [PutLogsV2LogContent(1, {"k": "a"}, 0)] * 9, count_callback)
        with patch.object(ProducerConfig, "MAX_LOG_GROUP_COUNT", 100), \
                patch.object(ProducerConfig, "MAX_BATCH_SIZE", 72):
            producer.send_logs_v2("hash", "topic-s", "source", "name",
                                  [PutLogsV2LogContent(1, {"k": "b" * 30}, 6)] * 9, size_callback)
            with self.assertRaises(TLSException) as oversized:
                self.send(producer, topic="too-large", value="x" * 100)
            self.assertEqual(oversized.exception.error_code, "InvalidArgument")
            producer.close(2000)

        for max_count, max_size, topic, value in cases:
            sizes, logs = [], []
            for item in self.requests:
                written_topic, headers, groups, _ = self.decode(item)
                if topic == written_topic:
                    sizes.append(int(headers["x-tls-bodyrawsize"]))
                    for group in groups:
                        self.assertLessEqual(len(group.logs), max_count)
                        self.assertEqual((group.source, group.filename), ("source", "name"))
                        self.assertTrue(all(log.HasField("TimeNs") for log in group.logs))
                        logs.extend(log.contents[0].value for log in group.logs)
            self.assertEqual(logs, [value] * 9)
            self.assertTrue(all(size <= max_size for size in sizes))
        self.assertEqual(len(count_callback.results), 3)
        self.assertEqual(len(size_callback.results), 9)
        self.assertTrue(all(result.success for result in count_callback.results + size_callback.results))
        self.assert_memory_released(producer)

    def test_generated_time_counts_towards_wire_size_before_splitting(self):
        producer = self.producer(batch_count=500)
        callback = Callback()
        with patch.object(ProducerConfig, "MAX_BATCH_SIZE", 35), \
                patch("time.time_ns", return_value=1700000000000123456):
            producer.send_logs_v2(None, "topic", None, None,
                                  [PutLogsV2LogContent(0, {"k": "vvvvv"})] * 2, callback)
            producer.close(2000)
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(len(callback.results), 2)
        self.assertTrue(all(result.success for result in callback.results))
        for item in self.requests:
            _, headers, groups, _ = self.decode(item)
            self.assertLessEqual(int(headers["x-tls-bodyrawsize"]), 35)
            self.assertEqual(groups[0].logs[0].time, 1700000000000)

    def test_retry_success_and_permanent_failure_callback_once(self):
        producer = self.producer()
        self.outcomes = [429, 503, 200, 400]
        retrying = Callback()
        self.send(producer, retrying)
        self.assertTrue(retrying.called.wait(6))
        rejected = Callback()
        self.send(producer, rejected)
        self.assertTrue(rejected.called.wait(2))
        producer.close(2000)
        self.assertEqual(len(self.requests), 4)
        self.assertTrue(all("-dispatcher-thread-" in request[-1] for request in self.requests))
        self.assertEqual(len(retrying.results), 1)
        self.assertTrue(retrying.results[0].success)
        self.assertEqual(retrying.results[0].attempt_count, 3)
        self.assertEqual([attempt.http_code for attempt in retrying.results[0].attempts], [429, 503, 200])
        self.assertEqual(len(rejected.results), 1)
        self.assertFalse(rejected.results[0].success)
        self.assertEqual(rejected.results[0].attempt_count, 1)
        self.assertEqual(rejected.results[0].attempts[0].request_id, "wire-4")
        self.assertEqual(rejected.results[0].attempts[0].error_code, "E400")
        self.assert_memory_released(producer)

    def test_exhausted_retry_is_terminal_once(self):
        producer = self.producer()
        producer.producer_config.set_retry_count(1)
        self.outcomes = [429, 429]
        callback = Callback()
        self.send(producer, callback)
        self.assertTrue(callback.called.wait(4))
        producer.close(2000)
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(len(callback.results), 1)
        self.assertFalse(callback.results[0].success)
        self.assertEqual(callback.results[0].attempt_count, 2)
        self.assertEqual(len(producer.retry_queue), 0)
        self.assert_memory_released(producer)

    def test_callback_exception_cannot_skip_other_callbacks_or_release(self):
        producer = self.producer(batch_count=2, linger_ms=5000)
        broken = Callback(raises=True)
        next_callback = Callback()
        self.send(producer, broken)
        self.send(producer, next_callback)
        producer.close(2000)
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(len(broken.results), 1)
        self.assertEqual(len(next_callback.results), 1)
        self.assertTrue(next_callback.results[0].success)
        self.assert_memory_released(producer)

    def test_same_key_memory_wait_does_not_block_linger_flush(self):
        producer = self.producer(batch_count=4, total=64, max_block_ms=1400)
        first, second = Callback(), Callback()
        self.send(producer, first, value="x" * 30)
        start = time.monotonic()
        sender, errors = self.background(self.send, producer, second, "topic", None, None, None, "x" * 30)
        sender.join(0.8)
        self.assertFalse(sender.is_alive(), "memory wait prevented the existing batch from flushing")
        self.assertFalse(errors)
        self.assertLess(time.monotonic() - start, 0.8)
        producer.close(2000)
        self.assertEqual(len(first.results), 1)
        self.assertEqual(len(second.results), 1)
        self.assert_memory_released(producer)

    def test_zero_block_is_fail_fast(self):
        producer = self.producer(total=64, max_block_ms=0)
        self.transport_gate.clear()
        first, first_errors = self.background(self.send, producer, None, "topic", None, None, None, "x" * 30)
        try:
            self.assertTrue(self.transport_started.wait(2))
            rejected = Callback()
            second, errors = self.background(self.send, producer, rejected, "topic", None, None, None, "x" * 30)
            second.join(0.4)
            self.assertFalse(second.is_alive(), "zero wait kept a caller blocked on producer memory")
            self.assertEqual(len(errors), 1)
            self.assertEqual(errors[0].error_code, "MemoryLimitExceeded")
            self.assertFalse(rejected.called.is_set())
        finally:
            self.transport_gate.set()
            first.join(2)
        self.assertFalse(first_errors)
        producer.close(2000)
        self.assert_memory_released(producer)

    def test_close_timeout_waiter_and_repeated_close_have_independent_deadlines(self):
        producer = self.producer(total=64, max_block_ms=2000)
        self.transport_gate.clear()
        callback = Callback()
        sender, sender_errors = self.background(
            self.send, producer, callback, "topic", None, None, None, "x" * 30)
        try:
            self.assertTrue(self.transport_started.wait(2))
            waiter, wait_errors = self.background(
                self.send, producer, None, "topic", None, None, None, "x" * 30)
            closer, close_errors = self.background(producer.close, 50)
            closer.join(0.4)
            self.assertFalse(closer.is_alive(), "close(50) did not honor its deadline")
            self.assertEqual(len(close_errors), 1)
            self.assertIsInstance(close_errors[0], TLSException)
            waiter.join(0.4)
            self.assertFalse(waiter.is_alive(), "close left a memory waiter blocked")
            self.assertEqual(len(wait_errors), 1)
            self.assertIsInstance(wait_errors[0], TLSException)
            second, second_close_errors = self.background(producer.close, 50)
            second.join(0.4)
            self.assertFalse(second.is_alive(), "second close waited behind shutdown without a deadline")
            self.assertEqual(len(second_close_errors), 1)
            self.assertIsInstance(second_close_errors[0], TLSException)
            self.assertFalse(callback.called.is_set())
            with self.assertRaises(TLSException):
                self.send(producer)
        finally:
            self.transport_gate.set()
            sender.join(2)
        self.assertFalse(sender_errors)
        self.assertTrue(callback.called.wait(2))
        producer.close(2000)
        self.assertEqual(len(callback.results), 1)
        self.assert_memory_released(producer)

    def test_timed_out_close_still_sends_already_queued_batch(self):
        producer = self.producer()
        self.transport_gate.clear()
        first, second = Callback(), Callback()
        first_sender, first_errors = self.background(self.send, producer, first)
        try:
            self.assertTrue(self.transport_started.wait(1))
            second_sender, second_errors = self.background(self.send, producer, second)
            second_sender.join(0.4)
            self.assertFalse(second_sender.is_alive())
            self.assertFalse(second_errors)
            with self.assertRaises(TLSException):
                producer.close(1200)
            self.assertFalse(first.called.is_set())
            self.assertFalse(second.called.is_set())
        finally:
            self.transport_gate.set()
            first_sender.join(2)
        self.assertFalse(first_errors)
        producer.close(2000)
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(len(first.results), 1)
        self.assertEqual(len(second.results), 1)
        self.assertTrue(first.results[0].success and second.results[0].success)
        self.assert_memory_released(producer)

    def test_close_waits_for_reservation_that_has_not_joined_a_batch(self):
        producer = self.producer(batch_count=8, requires_lz4=False)
        acquired, resume = threading.Event(), threading.Event()
        acquire = producer.memory_lock.acquire_payload

        def pause_after_acquire(*args, **kwargs):
            result = acquire(*args, **kwargs)
            acquired.set()
            if not resume.wait(3):
                raise AssertionError("offline admission gate timed out")
            return result

        with patch.object(producer.memory_lock, "acquire_payload", pause_after_acquire):
            sender, errors = self.background(self.send, producer, Callback())
            try:
                self.assertTrue(acquired.wait(1))
                with self.assertRaises(TLSException):
                    producer.close(1200)
            finally:
                resume.set()
                sender.join(2)
            self.assertEqual(len(errors), 1)
            self.assertIsInstance(errors[0], TLSException)
            producer.close(2000)
        self.assertEqual(len(self.requests), 0)
        self.assert_memory_released(producer)

    def test_close_racing_with_retry_enqueue_settles_the_batch(self):
        producer = self.producer()
        self.outcomes = [429]
        callback = Callback()
        retry_entered, retry_resume = threading.Event(), threading.Event()
        enqueue = producer.retry_queue.add_to_retry_queue

        def pause_enqueue(batch):
            retry_entered.set()
            if not retry_resume.wait(3):
                raise AssertionError("offline retry enqueue gate timed out")
            return enqueue(batch)

        with patch.object(producer.retry_queue, "add_to_retry_queue", pause_enqueue):
            sender, sender_errors = self.background(self.send, producer, callback)
            try:
                self.assertTrue(retry_entered.wait(1))
                closer, close_errors = self.background(producer.close, 50)
                closer.join(0.4)
                self.assertFalse(closer.is_alive())
                self.assertEqual(len(close_errors), 1)
                self.assertIsInstance(close_errors[0], TLSException)
            finally:
                retry_resume.set()
                sender.join(2)
            self.assertFalse(sender_errors)
            self.assertTrue(callback.called.wait(2))
            producer.close(2000)
        self.assertEqual(len(callback.results), 1)
        self.assertFalse(callback.results[0].success)
        self.assertEqual(callback.results[0].attempt_count, 1)
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(len(producer.retry_queue), 0)
        self.assert_memory_released(producer)

    def test_close_from_callback_can_finish_in_the_background(self):
        producer = self.producer()
        callback = Callback()
        errors = []

        def close_on_complete(result):
            try:
                producer.close(30000)
            except TLSException as error:
                errors.append(error)
            Callback.on_complete(callback, result)

        with patch.object(callback, "on_complete", close_on_complete):
            sender, sender_errors = self.background(self.send, producer, callback)
            self.assertTrue(callback.called.wait(1))
            sender.join(2)
            self.assertFalse(sender_errors)
            producer.close(2000)
        self.assertEqual(len(errors), 1)
        self.assertEqual(len(callback.results), 1)
        self.assert_memory_released(producer)

    def test_close_before_start_drains_and_start_cannot_reopen(self):
        producer = self.producer(batch_count=8, start=False)
        callback = Callback()
        self.send(producer, callback)
        producer.close(2000)
        self.assertEqual(len(callback.results), 1)
        self.assertTrue(callback.results[0].success)
        with self.assertRaises((RuntimeError, TLSException)):
            producer.start()
        with self.assertRaises(TLSException):
            self.send(producer)
        self.assertEqual(len(self.requests), 1)
        self.assert_memory_released(producer)

    def test_reset_keys_rejects_missing_without_exposing_credentials(self):
        producer = self.producer()
        first, second = Callback(), Callback()
        self.send(producer, first)
        self.assertTrue(first.called.wait(2))
        with self.assertRaises(TLSException) as invalid:
            producer.reset_access_key_token("", *self.rotated_credentials[1:])
        self.assertEqual(invalid.exception.error_code, "InvalidArgument")
        for value in self.rotated_credentials[1:]:
            self.assertNotIn(value, str(invalid.exception))
        producer.reset_access_key_token(*self.rotated_credentials)
        self.send(producer, second)
        self.assertTrue(second.called.wait(2))
        producer.close(2000)
        self.assertEqual(len(self.requests), 2)
        self.assert_signed_with(self.requests[0], self.initial_credentials)
        self.assert_signed_with(self.requests[1], self.rotated_credentials)


    def test_key_reset_during_prepare_uses_one_credential_generation(self):
        producer = self.producer()
        callback = Callback()
        prepared, resume = threading.Event(), threading.Event()
        client = producer.dispatcher.client
        prepare = client.prepare_request

        def pause_after_prepare(*args, **kwargs):
            request = prepare(*args, **kwargs)
            prepared.set()
            if not resume.wait(3):
                raise AssertionError("offline signing gate timed out")
            return request

        with patch.object(client, "prepare_request", pause_after_prepare):
            self.send(producer, callback)
            try:
                self.assertTrue(prepared.wait(1))
                rotator, errors = self.background(
                    producer.reset_access_key_token, *self.rotated_credentials)
                rotator.join(0.3)
            finally:
                resume.set()
            rotator.join(2)
            self.assertFalse(rotator.is_alive())
            self.assertFalse(errors)
            self.assertTrue(callback.called.wait(2))
        self.send(producer)
        producer.close(2000)

        first = self.decode(self.requests[0])[1]
        access_key = first["authorization"].split("Credential=", 1)[1].split("/", 1)[0]
        credentials = {entry[0]: entry for entry in (self.initial_credentials, self.rotated_credentials)}
        self.assertIn(access_key, credentials)
        self.assert_signed_with(self.requests[0], credentials[access_key])
        self.assert_signed_with(self.requests[1], self.rotated_credentials)


    def test_group_tags_are_isolated_and_match_put_logs_v2(self):
        producer = self.producer(batch_count=8, start=False)
        topic = "36219f18-7c81-4e56-a8be-b90d1350f3ec"
        hash_key = "000000000000000000000000000000a1"
        first_tags = {"区域": "沪", "空": "", 1: 0}
        second_tags = {"区域": "粤", "版本": "🙂"}
        first = PutLogsV2LogContent(1700000000123, {"msg": "first"}, 0)
        second = PutLogsV2LogContent(1700000000124, {"msg": "second"}, 456789)
        low_logs = PutLogsV2Logs(source="源", filename="fixture.log", log_tags=first_tags)
        low_logs.add_log(first.log_dict, first.time, first.time_ns)
        producer.dispatcher.client.put_logs_v2(PutLogsV2Request(topic, low_logs, hash_key))
        producer.start()
        first_callback, second_callback = Callback(), Callback()
        producer.send_logs_v2(hash_key, topic, "源", "fixture.log", [first],
                              first_callback, log_tags=first_tags)
        producer.send_log_v2(hash_key, topic, "源", "fixture.log", second,
                             second_callback, log_tags=second_tags)
        producer.close(2000)

        self.assertEqual(len(self.requests), 2)
        low, high = [self.decode(request) for request in self.requests]
        self.assertEqual((low[0], high[0]), (topic, topic))
        self.assertEqual(high[1]["x-tls-hashkey"], hash_key)
        self.assertEqual(len(high[2]), 2)
        self.assertEqual(high[2][0].SerializeToString(), low[2][0].SerializeToString())
        self.assertEqual([[(tag.key, tag.value) for tag in group.log_tags] for group in high[2]],
                         [[("区域", "沪"), ("空", ""), ("1", "0")], [("区域", "粤"), ("版本", "🙂")]])
        self.assertEqual([group.logs[0].TimeNs for group in high[2]], [0, 456789])
        self.assertTrue(all(len(cb.results) == 1 and cb.results[0].success
                            for cb in (first_callback, second_callback)))
        self.assert_memory_released(producer)

    def test_legacy_positional_send_and_empty_tags_encode_identically(self):
        producer = self.producer(batch_count=8)
        log = PutLogsV2LogContent(1700000000123, {"msg": "same"})
        producer.send_log_v2(None, "topic", "source", "file", log, None)
        producer.send_logs_v2(None, "topic", "source", "file", [log], None, log_tags={})
        producer.send_log_v2(None, "topic", "source", "file", log, None, log_tags=None)
        producer.close(2000)

        self.assertEqual(len(self.requests), 1)
        groups = self.decode(self.requests[0])[2]
        self.assertEqual(len(groups), 3)
        self.assertTrue(all(len(group.log_tags) == 0 for group in groups))
        self.assertEqual(groups[0].SerializeToString(), groups[1].SerializeToString())
        self.assertEqual(groups[0].SerializeToString(), groups[2].SerializeToString())

    def test_10001_log_count_split_retains_tags_on_each_wire_group(self):
        producer = self.producer(batch_count=32768, start=False)
        topic = "36219f18-7c81-4e56-a8be-b90d1350f3ec"
        hash_key = "000000000000000000000000000000a1"
        log = PutLogsV2LogContent(1700000000123, {"msg": "row"}, 0)
        callback = Callback()
        producer.send_logs_v2(hash_key, topic, "source", "fixture.log", [log] * 10001,
                              callback, log_tags={"tag": "保留"})
        producer.close(2000)

        self.assertEqual(len(self.requests), 1)
        _, headers, groups, _ = self.decode(self.requests[0])
        self.assertEqual(headers["log-count"], "10001")
        self.assertEqual([len(group.logs) for group in groups], [10000, 1])
        self.assertTrue(all([(tag.key, tag.value) for tag in group.log_tags] == [("tag", "保留")]
                            for group in groups))
        self.assertTrue(all(log.HasField("TimeNs") and log.TimeNs == 0
                            for group in groups for log in group.logs))
        self.assertEqual(len(callback.results), 2)
        self.assertTrue(all(result.success for result in callback.results))
        self.assert_memory_released(producer)

    def test_send_logs_v2_bounds_prepared_groups_for_scalar_sequences(self):
        producer = self.producer(batch_count=100, enable_nanosecond=True, start=False)
        live = WeakSet()
        peak = 0

        class TrackedGroup:
            def __init__(self):
                nonlocal peak
                self.proto = LogGroup()
                live.add(self)
                peak = max(peak, len(live))

            def __getattr__(self, name):
                return getattr(self.proto, name)

            def CopyFrom(self, other):
                self.proto.CopyFrom(other.proto)

        dispatch = producer.dispatcher.add_batch

        def submit(hash_key, topic_id, source, filename, group, callback):
            dispatch(hash_key, topic_id, source, filename, group.proto, callback)

        records = [PutLogsV2LogContent(0, {"message": index}) for index in range(20)]
        sampled_times = [1700000000000123456 + index * 1000001 for index in range(40)]
        callback = Callback()
        with patch.object(ProducerConfig, "MAX_LOG_GROUP_COUNT", 1), \
                patch.object(producer_module, "LogGroup", TrackedGroup), \
                patch.object(producer.dispatcher, "add_batch", new=submit), \
                patch.object(tempfile, "TemporaryFile", side_effect=AssertionError("unexpected disk use")), \
                patch.object(time, "time_ns", side_effect=sampled_times) as clock:
            for source in (records, tuple(records)):
                producer.send_logs_v2(None, "topic", None, None, source, callback)
        producer.close(2000)

        self.assertLessEqual(peak, 4, "only adjacent prepared groups are retained")
        self.assertEqual(clock.call_count, len(sampled_times))
        logs = [log for request in self.requests for group in self.decode(request)[2] for log in group.logs]
        self.assertEqual([log.contents[0].value for log in logs], [str(index) for index in range(20)] * 2)
        self.assertEqual([log.time * 1_000_000 + log.TimeNs for log in logs], sampled_times)
        self.assertEqual(len(callback.results), 40)
        self.assertTrue(all(result.success for result in callback.results))
        self.assert_memory_released(producer)

    def test_send_logs_v2_encodes_generator_and_custom_fields_only_once(self):
        class SingleUseValue:
            def __init__(self, text):
                self.text = text
                self.used = False

            def __str__(self):
                if self.used:
                    raise AssertionError("value was encoded more than once")
                self.used = True
                return self.text

        producer = self.producer(batch_count=10, start=False)
        callback = Callback()
        inputs = [PutLogsV2LogContent(1700000000123, {"message": SingleUseValue(str(index))})
                  for index in range(5)]
        with patch.object(ProducerConfig, "MAX_LOG_GROUP_COUNT", 1):
            producer.send_logs_v2(None, "topic", None, None, inputs[:2], callback)
            producer.send_logs_v2(None, "topic", None, None, iter(inputs[2:4]), callback)
            with patch.object(tempfile, "TemporaryFile", side_effect=AssertionError("unexpected disk use")):
                producer.send_logs_v2(None, "topic", None, None, iter(inputs[4:]), callback)
        producer.close(2000)

        groups = [group for request in self.requests for group in self.decode(request)[2]]
        self.assertEqual([group.logs[0].contents[0].value for group in groups], list("01234"))
        self.assertEqual(len(callback.results), 5)
        self.assertTrue(all(result.success for result in callback.results))
        self.assert_memory_released(producer)

    def test_send_logs_v2_keeps_generator_prefix_unqueued_on_late_encoding_error(self):
        class UnencodableValue:
            def __str__(self):
                raise ValueError("fixture conversion failure")

        producer = self.producer(start=False, requires_lz4=False)
        callback = Callback()
        valid = PutLogsV2LogContent(1700000000123, {"message": "valid"})
        invalid = PutLogsV2LogContent(1700000000123, {"message": UnencodableValue()})
        opened_files = []
        open_file = tempfile.TemporaryFile

        def record_file():
            stream = open_file()
            opened_files.append(stream)
            return stream

        with patch.object(ProducerConfig, "MAX_LOG_GROUP_COUNT", 1), \
                patch.object(tempfile, "TemporaryFile", side_effect=record_file):
            with self.assertRaisesRegex(ValueError, "fixture conversion failure"):
                producer.send_logs_v2(None, "topic", None, None, iter([valid, valid, invalid]), callback)
        producer.close(2000)

        self.assertEqual(len(opened_files), 1)
        self.assertTrue(opened_files[0].closed)
        self.assertEqual(self.requests, [])
        self.assertEqual(callback.results, [])
        self.assert_memory_released(producer)

    def test_send_logs_v2_rejects_oversized_record_before_enqueueing_prefix(self):
        producer = self.producer(start=False, requires_lz4=False)
        callback = Callback()
        small = PutLogsV2LogContent(1700000000123, {"message": "small"})
        oversized = PutLogsV2LogContent(1700000000123, {"message": "x" * ProducerConfig.MAX_BATCH_SIZE})

        with self.assertRaises(TLSException) as error:
            producer.send_logs_v2(None, "topic", None, None, [small, oversized], callback)
        self.assertEqual(error.exception.error_code, "InvalidArgument")
        producer.close(2000)

        self.assertEqual(self.requests, [])
        self.assertEqual(callback.results, [])
        self.assert_memory_released(producer)

    def test_send_logs_v2_validates_all_groups_against_configured_quota_before_enqueue(self):
        producer = self.producer(total=100, start=False, requires_lz4=False)
        callback = Callback()
        small = PutLogsV2LogContent(1700000000123, {"message": "small"})
        oversized = PutLogsV2LogContent(1700000000123, {"message": "x" * 100})

        with patch.object(ProducerConfig, "MAX_LOG_GROUP_COUNT", 1):
            with self.assertRaises(TLSException) as error:
                producer.send_logs_v2(None, "topic", None, None, [small, oversized], callback)
        self.assertEqual(error.exception.error_code, "InvalidArgument")
        producer.close(2000)

        self.assertEqual(self.requests, [])
        self.assertEqual(callback.results, [])
        self.assert_memory_released(producer)

    def test_tags_count_toward_wire_split_and_payload_limit(self):
        producer = self.producer(batch_count=8, total=400, start=False)
        log = PutLogsV2LogContent(1700000000123, {"msg": "small"})
        sample = LogGroupList()
        group = sample.log_groups.add(source="source", filename="file")
        group.log_tags.add(key="tag", value="a" * 64)
        sample_log = group.logs.add(time=log.time)
        sample_log.contents.add(key="msg", value="small")
        single_size = sample.ByteSize()

        with patch.object(ProducerConfig, "MAX_BATCH_SIZE", single_size):
            producer.send_logs_v2(None, "split", "source", "file", [log, log], None,
                                  log_tags={"tag": "a" * 64})
            with self.assertRaises(TLSException) as too_large:
                producer.send_log_v2(None, "too-large", "source", "file", log, None,
                                     log_tags={"tag": "b" * 65})
            self.assertEqual(too_large.exception.error_code, "InvalidArgument")
            producer.close(2000)
        self.assertEqual(len(self.requests), 2)
        for request in self.requests:
            topic, headers, groups, _ = self.decode(request)
            self.assertEqual(topic, "split")
            self.assertEqual(int(headers["x-tls-bodyrawsize"]), single_size)
            self.assertEqual(groups[0].log_tags[0].value, "a" * 64)
        self.assert_memory_released(producer)

        quota = self.producer(batch_count=8, total=single_size - 1, start=False)
        with self.assertRaises(TLSException) as exceeds_quota:
            quota.send_logs_v2(None, "quota", "source", "file", [log], None,
                               log_tags={"tag": "a" * 64})
        self.assertEqual(exceeds_quota.exception.error_code, "InvalidArgument")
        quota.close(2000)
        self.assertEqual(len(self.requests), 2)
        self.assert_memory_released(quota)


if __name__ == "__main__":
    unittest.main()
