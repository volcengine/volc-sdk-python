from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class LogContent(_message.Message):
    __slots__ = ()
    KEY_FIELD_NUMBER: _ClassVar[int]
    VALUE_FIELD_NUMBER: _ClassVar[int]
    key: str
    value: str
    def __init__(self, key: _Optional[str] = ..., value: _Optional[str] = ...) -> None: ...

class Log(_message.Message):
    __slots__ = ()
    TIME_FIELD_NUMBER: _ClassVar[int]
    CONTENTS_FIELD_NUMBER: _ClassVar[int]
    TIMENS_FIELD_NUMBER: _ClassVar[int]
    time: int
    contents: _containers.RepeatedCompositeFieldContainer[LogContent]
    TimeNs: int
    def __init__(self, time: _Optional[int] = ..., contents: _Optional[_Iterable[_Union[LogContent, _Mapping]]] = ..., TimeNs: _Optional[int] = ...) -> None: ...

class LogTag(_message.Message):
    __slots__ = ()
    KEY_FIELD_NUMBER: _ClassVar[int]
    VALUE_FIELD_NUMBER: _ClassVar[int]
    key: str
    value: str
    def __init__(self, key: _Optional[str] = ..., value: _Optional[str] = ...) -> None: ...

class LogGroup(_message.Message):
    __slots__ = ()
    LOGS_FIELD_NUMBER: _ClassVar[int]
    SOURCE_FIELD_NUMBER: _ClassVar[int]
    LOG_TAGS_FIELD_NUMBER: _ClassVar[int]
    FILENAME_FIELD_NUMBER: _ClassVar[int]
    CONTEXT_FLOW_FIELD_NUMBER: _ClassVar[int]
    logs: _containers.RepeatedCompositeFieldContainer[Log]
    source: str
    log_tags: _containers.RepeatedCompositeFieldContainer[LogTag]
    filename: str
    context_flow: str
    def __init__(self, logs: _Optional[_Iterable[_Union[Log, _Mapping]]] = ..., source: _Optional[str] = ..., log_tags: _Optional[_Iterable[_Union[LogTag, _Mapping]]] = ..., filename: _Optional[str] = ..., context_flow: _Optional[str] = ...) -> None: ...

class LogGroupList(_message.Message):
    __slots__ = ()
    LOG_GROUPS_FIELD_NUMBER: _ClassVar[int]
    log_groups: _containers.RepeatedCompositeFieldContainer[LogGroup]
    def __init__(self, log_groups: _Optional[_Iterable[_Union[LogGroup, _Mapping]]] = ...) -> None: ...
