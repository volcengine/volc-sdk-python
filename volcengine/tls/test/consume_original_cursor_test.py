import json
import struct
import unittest
import zlib
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch
from uuid import uuid4

from google.protobuf.internal.encoder import _VarintBytes
from google.protobuf.message import DecodeError
from requests import Response
from requests.structures import CaseInsensitiveDict

from volcengine.tls import tls_responses
from volcengine.tls.TLSService import TLSService
from volcengine.tls.log_pb2 import LogGroupList
from volcengine.tls.retry_policy import RetryPolicy
from volcengine.tls.tls_exception import TLSException
from volcengine.tls.tls_requests import ConsumeLogsRequest


CLIENT_IP = "__tag____client_ip__"
RECEIVE_TIME = "__tag____receive_time__"


def field(number, data):
    return _VarintBytes((number << 3) | 2) + _VarintBytes(len(data)) + data


def encoded_frame(data, compression="none", raw_size=None, metadata=(), log_count=None):
    size = len(data) if raw_size is None else raw_size
    log_count = int(bool(data)) if log_count is None else log_count
    frame = b"\x08" + _VarintBytes(size) + b"\x10" + _VarintBytes(1700000000987)
    frame += field(3, compression.encode("utf-8")) + field(4, b"server-frame-cursor") + field(5, data)
    if log_count:
        frame += b"\x30" + _VarintBytes(log_count)
    for key, value in metadata:
        map_entry = field(1, key.encode("utf-8"))
        if value is not None:
            map_entry += field(2, value.encode("utf-8"))
        frame += field(7, map_entry)
    return field(1, frame)


def log_data(timestamp, time_ns=None, **tags):
    groups = LogGroupList()
    group = groups.log_groups.add(source="source", filename="file", context_flow="flow")
    for key, value in tags.items():
        group.log_tags.add(key=key, value=value)
    log = group.logs.add(time=timestamp)
    log.contents.add(key="message", value="value")
    if time_ns is not None:
        log.TimeNs = time_ns
    return groups.SerializeToString()


def tag_pairs(group):
    # Keeps repeated keys so duplicate tags are never masked by a map/dict view.
    return [(tag.key, tag.value) for tag in group.log_tags]


def raw_response(data, cursor="outer-tail", count=1, original="true", data_type="PB"):
    response = Response()
    response.status_code = 200
    response.headers = CaseInsensitiveDict({
        "Content-Type": "application/x-protobuf", "x-tls-requestid": "fixture",
        "x-tls-count": str(count), "x-tls-cursor": cursor,
        "x-tls-original": original, "x-tls-log-data-type": data_type,
    })
    response._content = data
    return response


def server_error(status, code):
    response = Response()
    response.status_code = status
    response.headers = CaseInsensitiveDict({"Content-Type": "application/json", "x-tls-requestid": "fixture-err"})
    response._content = json.dumps({"ErrorCode": code, "ErrorMessage": "fixture"}).encode("utf-8")
    return response


class OriginalConsumerCursorTest(unittest.TestCase):
    def service(self, responses):
        service = TLSService("https://example.invalid", uuid4().hex, uuid4().hex, "cn-test")
        service.set_retry_policy(RetryPolicy(max_attempts=1))
        requests = []
        replies = iter(responses)

        def request(method, url, headers, data, **_kwargs):
            uri = urlsplit(url)
            requests.append((method, uri.path, parse_qs(uri.query), json.loads(data), headers))
            return next(replies)

        service.session.request = request
        return service, requests

    def consume(self, service, cursor="from+start=", original=True):
        return service.consume_logs(ConsumeLogsRequest(
            "fixture-topic", 3, cursor, end_cursor="end+position=", log_group_count=7, log_count=19, size=4096,
            compression="none", consumer_group_name="fixture-group", consumer_name="fixture-consumer",
            original=original))

    def assert_paths(self, captured, paths, cursors):
        self.assertEqual([r[1] for r in captured], paths)
        for cursor, (method, path, query, body, headers) in zip(cursors, captured):
            self.assertEqual((method, query), ("GET", {"TopicId": ["fixture-topic"], "ShardId": ["3"]}))
            self.assertEqual(body, {"Cursor": cursor, "EndCursor": "end+position=", "LogGroupCount": 7,
                                    "LogCount": 19, "Size": 4096, "Compression": "none"})
            self.assertEqual(headers["ConsumerGroupName"], "fixture-group")
            self.assertEqual(headers["ConsumerName"], "fixture-consumer")
            self.assertIn("Authorization", headers)

    def test_original_applies_all_extend_fields_and_log_fields(self):
        valid = log_data(1700000000123, 0, **{CLIENT_IP: "preserve"})
        # Invalid UTF-8 in a log value exercises the typed protobuf fallback.
        bad_utf8 = field(1, b"k") + field(2, b"\xff")
        log = b"\x08" + _VarintBytes(1700000000456) + field(2, bad_utf8) + b"\x1d" + struct.pack("<I", 789012)
        utf8_fallback = field(1, field(1, log) + field(4, b"utf8-file"))
        frames = encoded_frame(
            zlib.compress(valid), compression="ZLIB", raw_size=len(valid),
            metadata=((CLIENT_IP, "ignore"), (RECEIVE_TIME, "1700000000999"), ("zone", "zone-a")))
        frames += encoded_frame(utf8_fallback, metadata=((CLIENT_IP, "old"), (CLIENT_IP, ""),
                                                         (RECEIVE_TIME, None)))
        frames += encoded_frame(log_data(1700000000789))
        service, captured = self.service([raw_response(frames, count=3)])
        result = self.consume(service)
        self.assertEqual(result.get_cursor(), "outer-tail")
        first, second, third = result.get_logs().log_groups
        self.assertEqual(tag_pairs(first)[:1], [(CLIENT_IP, "preserve")])
        self.assertCountEqual(tag_pairs(first), [(CLIENT_IP, "preserve"),
                                                (RECEIVE_TIME, "1700000000999"), ("zone", "zone-a")])
        self.assertEqual((first.source, first.filename, first.context_flow), ("source", "file", "flow"))
        self.assertEqual((first.logs[0].time, first.logs[0].TimeNs), (1700000000123, 0))
        self.assertTrue(first.logs[0].HasField("TimeNs"))
        # Repeated map keys resolve to the last value; a missing value decodes as "".
        self.assertCountEqual(tag_pairs(second), [(CLIENT_IP, ""), (RECEIVE_TIME, "")])
        self.assertEqual((second.filename, second.logs[0].time, second.logs[0].TimeNs),
                         ("utf8-file", 1700000000456, 789012))
        self.assertEqual(second.logs[0].contents[0].value, "\ufffd")
        self.assertEqual(tag_pairs(third), [])
        self.assertFalse(third.logs[0].HasField("TimeNs"))
        self.assert_paths(captured, ["/ConsumeOriginalLogs"], ["from+start="])

    def test_original_extend_fields_apply_per_group_without_overwriting_tags(self):
        groups = LogGroupList()
        first_group = groups.log_groups.add()
        existing = [("shared", "first"), ("shared", "second"), ("blank", "")]
        for key, value in existing:
            first_group.log_tags.add(key=key, value=value)
        first_group.logs.add(time=1700000000123)
        second_group = groups.log_groups.add()
        second_group.logs.add(time=1700000000456)

        metadata = [("shared", "outer-shared"), ("blank", "outer-blank"),
                    ("custom_key", "custom-value"), ("empty_key", "")]
        frame = encoded_frame(groups.SerializeToString(), metadata=metadata)
        service, captured = self.service([raw_response(frame, count=1)])
        first, second = self.consume(service).get_logs().log_groups

        self.assertEqual(tag_pairs(first)[:len(existing)], existing)
        self.assertCountEqual(tag_pairs(first)[len(existing):],
                              [("custom_key", "custom-value"), ("empty_key", "")])
        self.assertCountEqual(tag_pairs(second), metadata)
        self.assert_paths(captured, ["/ConsumeOriginalLogs"], ["from+start="])

    def test_bad_middle_original_uses_strict_error_or_server_skip_cursor(self):
        for corrupt in (encoded_frame(b"\x0a\x01\x0c"), encoded_frame(b"not zlib", "ZLIB", 16),
                        encoded_frame(log_data(1700000000345) + b"\x00\x00")):
            with self.subTest(corrupt=corrupt):
                self.assert_bad_middle_original_fallback(corrupt)

    @unittest.skipUnless(tls_responses.lz4 is not None, "LZ4 codec is unavailable")
    def test_lz4_original_decodes_valid_block_and_falls_back_on_corruption(self):
        valid = log_data(1700000000123)
        compressed = tls_responses.lz4.compress(valid)[4:]
        service, captured = self.service([raw_response(encoded_frame(compressed, "LZ4", len(valid)))])
        result = self.consume(service)
        self.assertEqual(result.get_logs().SerializeToString(), valid)
        self.assert_paths(captured, ["/ConsumeOriginalLogs"], ["from+start="])
        self.assert_bad_middle_original_fallback(encoded_frame(b"\xff", "LZ4", 16))

    def test_legacy_lz4_corruption_uses_the_same_fallback(self):
        with patch.object(tls_responses, "lz4") as codec:
            codec.decompress.side_effect = ValueError("corrupt legacy LZ4 block")
            self.assert_bad_middle_original_fallback(encoded_frame(b"bad", "LZ4", 16))
        codec.decompress.assert_called_with(struct.pack("<I", 16) + b"bad")

    def test_missing_lz4_is_an_error_without_fallback(self):
        original = raw_response(encoded_frame(b"block", "LZ4", 16))
        ordinary = raw_response(b"block", original="false")
        ordinary.headers["X-Tls-Bodyrawsize"] = "16"
        service, captured = self.service([original])
        with patch.object(tls_responses, "lz4", None):
            with self.assertRaises(TLSException) as error:
                self.consume(service)
            self.assertEqual(error.exception.error_code, "UnsupportedLZ4")
            with self.assertRaises(TLSException) as error:
                tls_responses.ConsumeLogsResponse(ordinary, compression="lz4")
            self.assertEqual(error.exception.error_code, "UnsupportedLZ4")
        self.assert_paths(captured, ["/ConsumeOriginalLogs"], ["from+start="])

    def test_original_unknown_compression_does_not_fall_back(self):
        service, captured = self.service([raw_response(encoded_frame(b"block", "future", 16))])
        with self.assertRaisesRegex(ValueError, "Unsupported original ConsumeLogs compression: future"):
            self.consume(service)
        self.assert_paths(captured, ["/ConsumeOriginalLogs"], ["from+start="])

    def test_unexpected_codec_error_does_not_fall_back(self):
        service, captured = self.service([raw_response(encoded_frame(b"block", "LZ4", 16))])
        with patch.object(tls_responses, "lz4") as codec:
            codec.decompress.side_effect = SystemError("unexpected codec failure")
            with self.assertRaisesRegex(SystemError, "unexpected codec failure"):
                self.consume(service)
        self.assert_paths(captured, ["/ConsumeOriginalLogs"], ["from+start="])

    def assert_bad_middle_original_fallback(self, corrupt):
        prefix = log_data(1700000000123)
        suffix = log_data(1700000000456)
        original = raw_response(encoded_frame(prefix) + corrupt + encoded_frame(suffix), count=3)
        service, captured = self.service([original, server_error(400, "InvalidContent")])
        with self.assertRaises(TLSException) as error:
            self.consume(service)
        self.assertEqual(error.exception.error_code, "InvalidContent")
        self.assert_paths(captured, ["/ConsumeOriginalLogs", "/ConsumeLogs"], ["from+start="] * 2)

        service, captured = self.service([original, raw_response(prefix, cursor="bad-block", original="false"),
                                          raw_response(encoded_frame(suffix), cursor="terminal")])
        first = self.consume(service)
        self.assertEqual(([g.logs[0].time for g in first.get_logs().log_groups], first.get_cursor()),
                         ([1700000000123], "bad-block"))
        last = self.consume(service, first.get_cursor())
        self.assertEqual(([g.logs[0].time for g in last.get_logs().log_groups], last.get_cursor()),
                         ([1700000000456], "terminal"))
        self.assert_paths(captured, ["/ConsumeOriginalLogs", "/ConsumeLogs", "/ConsumeOriginalLogs"],
                          ["from+start=", "from+start=", "bad-block"])

    def test_truncated_envelope_fallback_succeeds_once_then_propagates_decode_error(self):
        service, captured = self.service([raw_response(b"\x0a\x80"),
                                          raw_response(b"", cursor="after-empty", count=0, original="false")])
        empty = self.consume(service)
        self.assertEqual((empty.get_cursor(), empty.get_count(), len(empty.get_logs().log_groups)),
                         ("after-empty", 0, 0))
        self.assert_paths(captured, ["/ConsumeOriginalLogs", "/ConsumeLogs"], ["from+start="] * 2)

        service, captured = self.service([raw_response(b"\x0a\x80"), raw_response(b"\x0a\x80", original="false")])
        with self.assertRaises(DecodeError):
            self.consume(service)
        self.assert_paths(captured, ["/ConsumeOriginalLogs", "/ConsumeLogs"], ["from+start="] * 2)

    def test_ordinary_truncated_varints_raise_decode_error(self):
        for payload in (b"\x80", b"\x0a\x80", field(1, field(1, b"\x08\x80"))):
            with self.subTest(payload=payload):
                service, captured = self.service([raw_response(payload, original="false")])
                with self.assertRaises(DecodeError):
                    self.consume(service, original=False)
                self.assert_paths(captured, ["/ConsumeLogs"], ["from+start="])

    def test_ordinary_uses_group_count_and_rejects_invalid_tags(self):
        valid = log_data(1700000000123)
        for payload, count in ((b"", 1), (valid, 0), (valid, 2), (valid + b"\x00\x00", 1)):
            with self.subTest(payload=payload, count=count):
                service, captured = self.service([raw_response(payload, count=count, original="false")])
                with self.assertRaises(DecodeError):
                    self.consume(service, original=False)
                self.assert_paths(captured, ["/ConsumeLogs"], ["from+start="])

    def test_ordinary_zlib_compression_is_case_insensitive(self):
        self.assert_ordinary_compression_cases("zlib", zlib.compress)

    @unittest.skipUnless(tls_responses.lz4 is not None, "LZ4 codec is unavailable")
    def test_ordinary_lz4_compression_is_case_insensitive(self):
        self.assert_ordinary_compression_cases("lz4", lambda data: tls_responses.lz4.compress(data)[4:] if data else b"")

    def assert_ordinary_compression_cases(self, codec, compress):
        valid = log_data(1700000000123)
        for compression in (codec, codec.upper(), codec.capitalize()):
            for body, count in ((valid, 1), (b"", 0)):
                with self.subTest(compression=compression, count=count):
                    reply = raw_response(compress(body), count=count, original="false")
                    reply.headers["X-Tls-Bodyrawsize"] = str(len(body))
                    service, captured = self.service([reply])
                    result = service.consume_logs(ConsumeLogsRequest("fixture-topic", 3, "start", compression=compression))
                    self.assertEqual(result.get_count(), count)
                    self.assertEqual(result.get_logs().SerializeToString(), body)
                    self.assertEqual(captured[0][3]["Compression"], compression)

    def test_original_empty_frame_with_conflicting_fields_retries_from_starting_cursor(self):
        corrupt_frames = (
            encoded_frame(b"", raw_size=32, log_count=5),
            encoded_frame(b"", raw_size=32),
            encoded_frame(b"", log_count=5),
            encoded_frame(zlib.compress(b""), compression="ZLIB", raw_size=0, log_count=5),
            encoded_frame(field(1, b""), log_count=5),
        )
        for frame in corrupt_frames:
            with self.subTest(frame=frame):
                original = raw_response(frame, cursor="unconfirmed")
                ordinary = raw_response(b"", cursor="confirmed", count=0, original="false")
                service, captured = self.service([original, ordinary])
                result = self.consume(service)
                self.assertEqual((result.get_cursor(), result.get_count(), len(result.logs.log_groups)),
                                 ("confirmed", 0, 0))
                self.assert_paths(captured, ["/ConsumeOriginalLogs", "/ConsumeLogs"], ["from+start="] * 2)

        ordinary = raw_response(b"", cursor="unconfirmed-ordinary", count=1, original="false")
        service, captured = self.service([raw_response(corrupt_frames[0]), ordinary])
        with self.assertRaises(DecodeError):
            self.consume(service)
        self.assert_paths(captured, ["/ConsumeOriginalLogs", "/ConsumeLogs"], ["from+start="] * 2)

    def test_complete_empty_frame_and_at_frame_boundary_truncation(self):
        logs = log_data(1700000000123)
        prefix = encoded_frame(logs)
        # Older NONE frames may omit OriginLen, LogCount and CompressType.
        legacy = field(1, field(5, logs))
        service, captured = self.service([raw_response(legacy + encoded_frame(b""), count=2)])
        original = self.consume(service)
        self.assertEqual((original.get_cursor(), original.get_count(), len(original.get_logs().log_groups)),
                         ("outer-tail", 2, 1))
        self.assertEqual(original.get_logs().SerializeToString(), logs)
        self.assert_paths(captured, ["/ConsumeOriginalLogs"], ["from+start="])

        service, captured = self.service([raw_response(prefix, count=2),
                                          raw_response(logs, cursor="confirmed-next", original="false")])
        ordinary = self.consume(service)
        self.assertEqual((ordinary.get_cursor(), ordinary.get_count(), len(ordinary.get_logs().log_groups)),
                         ("confirmed-next", 1, 1))
        self.assert_paths(captured, ["/ConsumeOriginalLogs", "/ConsumeLogs"], ["from+start="] * 2)

    def test_failed_http_non_original_and_codec_do_not_use_the_fallback(self):
        for response, original in ((server_error(400, "ConsumerHeartbeatExpired"), True),
                                   (server_error(403, "AccessDenied"), True),
                                   (raw_response(b"\x0a\x80", original="false"), True),
                                   (raw_response(b"\x0a\x80", original="false"), False),
                                   (raw_response(encoded_frame(log_data(1700000000123)), data_type="CODEC"), True),
                                   (raw_response(encoded_frame(log_data(1700000000123)), data_type="FUTURE"), True),
                                   (raw_response(b"", count=0, data_type="FUTURE"), True)):
            with self.subTest(original=original, status=response.status_code, headers=response.headers):
                service, captured = self.service([response])
                with self.assertRaises(Exception):
                    self.consume(service, original=original)
                self.assert_paths(captured, ["/ConsumeOriginalLogs" if original else "/ConsumeLogs"], ["from+start="])
