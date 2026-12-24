import struct

from google.protobuf import message as _message
from google.protobuf.internal import decoder as _decoder
from google.protobuf.internal import wire_format as _wire_format
from volcengine.tls import log_pb2


def _read_varint(buffer, pos, signed=False):
    decode = _decoder._DecodeSignedVarint if signed else _decoder._DecodeVarint
    try:
        return decode(buffer, pos)
    except IndexError as error:
        raise _message.DecodeError("Truncated protobuf varint") from error


def _read_tag(buffer, pos):
    tag, pos = _read_varint(buffer, pos)
    field_num, wire_type = _wire_format.UnpackTag(tag)
    if field_num == 0:
        raise _message.DecodeError("Invalid protobuf field number 0")
    return field_num, wire_type, pos


def _skip_field(buffer, pos, end, field_num, wire_type):
    # Skip unknown values without depending on protobuf's private SkipField.
    groups = []
    while True:
        if wire_type == _wire_format.WIRETYPE_VARINT:
            _, pos = _read_varint(buffer, pos)
        elif wire_type == _wire_format.WIRETYPE_LENGTH_DELIMITED:
            size, pos = _read_varint(buffer, pos)
            pos += size
        elif wire_type == _wire_format.WIRETYPE_FIXED32:
            pos += 4
        elif wire_type == _wire_format.WIRETYPE_FIXED64:
            pos += 8
        elif wire_type == _wire_format.WIRETYPE_START_GROUP:
            groups.append(field_num)
        elif wire_type == _wire_format.WIRETYPE_END_GROUP:
            if not groups or groups.pop() != field_num:
                raise _message.DecodeError("Invalid protobuf end group")
        else:
            raise _message.DecodeError("Invalid protobuf wire type")

        if pos > end:
            raise _message.DecodeError("Truncated unknown protobuf field")
        if not groups:
            return pos
        field_num, wire_type, pos = _read_tag(buffer, pos)


def ParseLogGroupListFromString(log_group_list, serialized_data):
    buffer = memoryview(serialized_data)
    pos = 0
    end = len(buffer)
    log_group_list.Clear()
    while pos < end:
        field_num, wire_type, pos = _read_tag(buffer, pos)

        if field_num == 1 and wire_type == _wire_format.WIRETYPE_LENGTH_DELIMITED:
            pos = _parse_log_groups(log_group_list, buffer, pos, end)
        else:
            pos = _skip_field(buffer, pos, end, field_num, wire_type)
    return pos


def _parse_log_groups(log_group_list, buffer, pos, end):
    size, pos = _read_varint(buffer, pos)
    group_end = pos + size
    if group_end > end:
        raise _message.DecodeError("Truncated LogGroupList.log_groups")

    group = log_pb2.LogGroup()
    ParseLogGroupFromString(group, buffer[pos:group_end].tobytes())
    log_group_list.log_groups.append(group)
    return group_end


def ParseRawLogGroupListListFromString(log_group_list, serialized_data, decompress_func, expected_blocks=None):
    buffer = memoryview(serialized_data)
    pos = 0
    end = len(buffer)
    blocks = 0
    log_group_list.Clear()
    while pos < end:
        field_num, wire_type, pos = _read_tag(buffer, pos)

        if field_num == 1 and wire_type == _wire_format.WIRETYPE_LENGTH_DELIMITED:
            size, pos = _read_varint(buffer, pos)
            raw_end = pos + size
            if raw_end > end:
                raise _message.DecodeError("Truncated RawLogGroupListList.raw_log_group_lists")
            raw = _parse_raw_log_group_list(buffer[pos:raw_end].tobytes())
            nested = log_pb2.LogGroupList()
            decoded = decompress_func(raw["compress_type"].lower(), raw["origin_len"], raw["data"])
            if raw["origin_len"] and len(decoded) != raw["origin_len"]:
                raise _message.DecodeError("RawLogGroupList decompressed size does not match OriginLen")
            try:
                nested.ParseFromString(decoded)
            except (_message.DecodeError, UnicodeDecodeError):
                ParseLogGroupListFromString(nested, decoded)
            if raw["log_count"] and not any(group.logs for group in nested.log_groups):
                raise _message.DecodeError("RawLogGroupList declares logs but contains none")
            if raw["extend_fields"]:
                for group in nested.log_groups:
                    existing = {tag.key for tag in group.log_tags}
                    for key, value in raw["extend_fields"].items():
                        if key not in existing:
                            group.log_tags.add(key=key, value=value)
            log_group_list.log_groups.extend(nested.log_groups)
            blocks += 1
            pos = raw_end
        else:
            pos = _skip_field(buffer, pos, end, field_num, wire_type)
    if expected_blocks is not None and blocks != expected_blocks:
        raise _message.DecodeError("RawLogGroupListList block count does not match x-tls-count")
    return pos


def _parse_raw_log_group_list(serialized_data):
    buffer = memoryview(serialized_data)
    pos = 0
    end = len(buffer)
    raw = {"origin_len": 0, "compress_type": "", "data": b"", "log_count": 0, "extend_fields": {}}
    while pos < end:
        field_num, wire_type, pos = _read_tag(buffer, pos)

        if field_num == 1 and wire_type == _wire_format.WIRETYPE_VARINT:
            raw["origin_len"], pos = _read_varint(buffer, pos)
        elif field_num == 3 and wire_type == _wire_format.WIRETYPE_LENGTH_DELIMITED:
            raw["compress_type"], pos = _read_string(buffer, pos, end, "RawLogGroupList.compress_type")
        elif field_num == 5 and wire_type == _wire_format.WIRETYPE_LENGTH_DELIMITED:
            raw["data"], pos = _read_bytes(buffer, pos, end, "RawLogGroupList.data")
        elif field_num == 6 and wire_type == _wire_format.WIRETYPE_VARINT:
            raw["log_count"], pos = _read_varint(buffer, pos)
        elif field_num == 7 and wire_type == _wire_format.WIRETYPE_LENGTH_DELIMITED:
            data, pos = _read_bytes(buffer, pos, end, "RawLogGroupList.extend_fields")
            # Protobuf string map entries share the key/value layout of LogTag.
            # Duplicate map keys overwrite earlier entries, matching protobuf map semantics.
            entry = log_pb2.LogTag.FromString(data)
            raw["extend_fields"][entry.key] = entry.value
        else:
            pos = _skip_field(buffer, pos, end, field_num, wire_type)
    return raw


def _read_string(buffer, pos, end, field_name):
    value, pos = _read_bytes(buffer, pos, end, field_name)
    return value.decode("utf-8"), pos


def _read_bytes(buffer, pos, end, field_name):
    size, pos = _read_varint(buffer, pos)
    new_pos = pos + size
    if new_pos > end:
        raise _message.DecodeError("Truncated %s" % field_name)
    return buffer[pos:new_pos].tobytes(), new_pos


def ParseLogGroupFromString(log_group, serialized_data):
    buffer = memoryview(serialized_data)
    pos = 0
    end = len(buffer)
    log_group.Clear()
    while pos < end:
        field_num, wire_type, pos = _read_tag(buffer, pos)

        if field_num == 1 and wire_type == _wire_format.WIRETYPE_LENGTH_DELIMITED:
            pos = _parse_logs(log_group, buffer, pos, end)
        elif field_num == 2 and wire_type == _wire_format.WIRETYPE_LENGTH_DELIMITED:
            pos = _parse_source(log_group, buffer, pos, end)
        elif field_num == 3 and wire_type == _wire_format.WIRETYPE_LENGTH_DELIMITED:
            pos = _parse_log_tags(log_group, buffer, pos, end)  # 补充：解析log_tags
        elif field_num == 4 and wire_type == _wire_format.WIRETYPE_LENGTH_DELIMITED:
            pos = _parse_filename(log_group, buffer, pos, end)  # 补充：解析filename
        elif field_num == 5 and wire_type == _wire_format.WIRETYPE_LENGTH_DELIMITED:
            pos = _parse_context_flow(log_group, buffer, pos, end)  # 补充：解析context_flow
        else:
            pos = _skip_field(buffer, pos, end, field_num, wire_type)
    return pos

def _parse_logs(log_group, buffer, pos, end):
    """原代码逻辑不变"""
    size, pos = _read_varint(buffer, pos)
    log_end = pos + size
    if log_end > end:
        raise _message.DecodeError("Truncated LogGroup.logs")

    log = log_pb2.Log()
    ParseLogFromString(log, buffer[pos:log_end].tobytes())
    log_group.logs.append(log)
    return log_end

def _parse_source(log_group, buffer, pos, end):
    """原代码逻辑不变"""
    size, pos = _read_varint(buffer, pos)
    new_pos = pos + size
    if new_pos > end:
        raise _message.DecodeError("Truncated LogGroup.source")
    log_group.source = buffer[pos:new_pos].tobytes().decode('utf-8')
    return new_pos

def _parse_log_tags(log_group, buffer, pos, end):
    """补充：解析log_tags字段（参考_parse_logs逻辑）"""
    size, pos = _read_varint(buffer, pos)
    tag_end = pos + size
    if tag_end > end:
        raise _message.DecodeError("Truncated LogGroup.log_tags")

    tag = log_pb2.LogTag()
    ParseLogTagFromString(tag, buffer[pos:tag_end].tobytes())
    log_group.log_tags.append(tag)
    return tag_end

def _parse_filename(log_group, buffer, pos, end):
    """补充：解析filename字段（参考_parse_source逻辑）"""
    size, pos = _read_varint(buffer, pos)
    new_pos = pos + size
    if new_pos > end:
        raise _message.DecodeError("Truncated LogGroup.filename")
    log_group.filename = buffer[pos:new_pos].tobytes().decode('utf-8')
    return new_pos

def _parse_context_flow(log_group, buffer, pos, end):
    """补充：解析context_flow字段（参考_parse_source逻辑）"""
    size, pos = _read_varint(buffer, pos)
    new_pos = pos + size
    if new_pos > end:
        raise _message.DecodeError("Truncated LogGroup.context_flow")
    log_group.context_flow = buffer[pos:new_pos].tobytes().decode('utf-8')
    return new_pos

def ParseLogTagFromString(log_tag, serialized_data):
    """反序列化：解析字段1（key）和字段2（value）"""
    buffer = memoryview(serialized_data)
    pos = 0
    end = len(buffer)
    log_tag.Clear()
    while pos < end:
        field_num, wire_type, pos = _read_tag(buffer, pos)

        if field_num == 1 and wire_type == _wire_format.WIRETYPE_LENGTH_DELIMITED:
            pos = _parse_key(log_tag, buffer, pos, end)
        elif field_num == 2 and wire_type == _wire_format.WIRETYPE_LENGTH_DELIMITED:
            pos = _parse_value(log_tag, buffer, pos, end)
        else:
            pos = _skip_field(buffer, pos, end, field_num, wire_type)
    return pos

def _parse_key(item, buffer, pos, end):
    size, pos = _read_varint(buffer, pos)
    new_pos = pos + size
    if new_pos > end:
        raise _message.DecodeError("Truncated LogTag.key")
    item.key = buffer[pos:new_pos].tobytes().decode('utf-8', errors='replace')
    return new_pos

def _parse_value(item, buffer, pos, end):
    size, pos = _read_varint(buffer, pos)
    new_pos = pos + size
    if new_pos > end:
        raise _message.DecodeError("Truncated LogTag.value")
    raw_bytes = buffer[pos:new_pos].tobytes()
    item.value = raw_bytes.decode('utf-8', errors='replace')
    return new_pos

def ParseLogFromString(log, serialized_data):
    buffer = memoryview(serialized_data)
    pos = 0
    end = len(buffer)
    log.Clear()
    while pos < end:
        field_num, wire_type, pos = _read_tag(buffer, pos)

        if field_num == 1 and wire_type == _wire_format.WIRETYPE_VARINT:
            pos = _parse_time(log, buffer, pos, end)
        elif field_num == 2 and wire_type == _wire_format.WIRETYPE_LENGTH_DELIMITED:
            pos = _parse_contents(log, buffer, pos, end)
        elif field_num == 3 and wire_type == _wire_format.WIRETYPE_FIXED32:
            if end - pos < 4:
                raise _message.DecodeError("Truncated Log.TimeNs")
            log.TimeNs = struct.unpack_from("<I", buffer, pos)[0]
            pos += 4
        else:
            pos = _skip_field(buffer, pos, end, field_num, wire_type)
    return pos

def _parse_time(log, buffer, pos, end):
    value, pos = _read_varint(buffer, pos, signed=True)
    log.time = value
    return pos

def _parse_contents(log, buffer, pos, end):
    size, pos = _read_varint(buffer, pos)
    content_end = pos + size
    if content_end > end:
        raise _message.DecodeError("Truncated Log.contents")

    content = log_pb2.LogContent()
    ParseLogContentFromString(content, buffer[pos:content_end].tobytes())
    log.contents.append(content)
    return content_end

def ParseLogContentFromString(content, serialized_data):
    buffer = memoryview(serialized_data)
    pos = 0
    end = len(buffer)
    content.Clear()
    while pos < end:
        field_num, wire_type, pos = _read_tag(buffer, pos)

        if field_num == 1 and wire_type == _wire_format.WIRETYPE_LENGTH_DELIMITED:
            pos = _parse_key(content, buffer, pos, end)
        elif field_num == 2 and wire_type == _wire_format.WIRETYPE_LENGTH_DELIMITED:
            pos = _parse_value(content, buffer, pos, end)
        else:
            pos = _skip_field(buffer, pos, end, field_num, wire_type)
    return pos
