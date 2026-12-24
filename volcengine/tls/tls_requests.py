# coding=utf-8
from __future__ import absolute_import
from __future__ import division
from __future__ import print_function

import json
import math
import sys
import time

try:
    import zlib
except ImportError:
    zlib = None

from volcengine.tls.log_pb2 import LogGroup as _LogGroup, LogGroupList
from volcengine.tls.data import *
from volcengine.tls.tls_exception import TLSException


def _load_lz4():
    try:
        import lz4.block as codec
    except ImportError:
        try:
            import lz4 as codec
        except ImportError:
            return None
        # lz4a 0.7.0 uses the legacy C argument parser without PY_SSIZE_T_CLEAN.
        if sys.version_info >= (3, 10) and getattr(codec, "__version__", None) == "0.7.0":
            return None
        if not callable(getattr(codec, "compress", None)) or not callable(getattr(codec, "decompress", None)):
            return None
    return codec


lz4 = _load_lz4()
_LZ4_UNAVAILABLE_MESSAGE = ("LZ4 compression package is unavailable. Install it with pip install lz4. "
                            "On Python 3.9 or earlier, lz4a==0.7.0 can also be used.")


class TLSRequest:
    def get_api_input(self):
        api_input = {}

        for key in self.__dict__.keys():
            if self.__dict__[key] is not None:
                api_input[snake_to_pascal(key)] = self.__dict__[key]

        return api_input


class CreateProjectRequest(TLSRequest):
    def __init__(self, project_name: str, region: str, description: str = None,
                 iam_project_name: str = None, tags: List[TagInfo] = None):
        """
        :param project_name: 日志项目的名称
        :type project_name: str
        :param region: 地域
        :type region: str
        :param description: 日志项目描述信息
        :type description: str
        :param iam_project_name: 当前创建的日志项目所属的IAM项目（未指定此参数时，日志服务会将日志项目添加到名为default的IAM项目中）
        :type iam_project_name: str
        :param tags: 日志项目标签信息
        :type tags: List[TagInfo]
        """
        self.project_name = project_name
        self.region = region
        self.description = description
        self.iam_project_name = iam_project_name
        self.tags = tags

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.project_name is not None and self.region is not None

    def get_api_input(self):
        body = super(CreateProjectRequest, self).get_api_input()

        if self.tags is not None:
            body[TAGS] = []
            for tag in self.tags:
                body[TAGS].append(tag.json())

        return body


class DeleteProjectRequest(TLSRequest):
    def __init__(self, project_id: str):
        """
        :param project_id: 日志项目 ID
        :type project_id: string
        """
        self.project_id = project_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.project_id is None:
            return False
        return True


class ModifyProjectRequest(TLSRequest):
    def __init__(self, project_id: str, project_name: str = None, description: str = None):
        """
        :param project_id: 日志项目 ID
        :type project_id: string
        :param project_name:日志项目的名称
        :type project_name:str
        :param description:日志项目描述信息
        :type description:str
        """
        self.project_id = project_id
        self.project_name = project_name
        self.description = description

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.project_id is None:
            return False
        return True


class DescribeProjectRequest(TLSRequest):
    def __init__(self, project_id: str):
        """
        :param project_id: 日志项目 ID
        :type project_id: string
        """
        self.project_id = project_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.project_id is None:
            return False
        return True


class DescribeProjectsRequest(TLSRequest):
    def __init__(self, page_number: int = 1, page_size: int = 20,
                 project_name: str = None, project_id: str = None, is_full_name: bool = False,
                 iam_project_name: str = None, tags: List[TagInfo] = None, topic_types: List[int] = None):
        """

        :param page_number: 分页查询时的页码（默认为1）
        :type page_number: int
        :param page_size: 分页大小（默认为20，最大为100）
        :type page_size: int
        :param project_name: 日志项目的名称
        :type project_name: str
        :param project_id: 日志项目ID
        :type project_id: str
        :param is_full_name: 根据ProjectName筛选时，是否精确匹配
        :type is_full_name: bool
        :param iam_project_name: 当前创建的日志项目所属的IAM项目（未指定此参数时，日志服务会将日志项目添加到名为default的IAM项目中）
        :type iam_project_name: str
        :param tags: 日志项目标签信息
        :type tags: List[TagInfo]
        :param topic_types: 日志主题类型，0 为日志，1 为 OLAP，2 为指标
        """
        self.page_number = page_number
        self.page_size = page_size
        self.project_name = project_name
        self.project_id = project_id
        self.is_full_name = is_full_name
        self.iam_project_name = iam_project_name
        self.tags = tags
        self.topic_types = topic_types

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return True

    def get_api_input(self):
        body = super(DescribeProjectsRequest, self).get_api_input()

        if self.topic_types is not None:
            body["TopicTypes"] = [str(topic_type) for topic_type in self.topic_types]

        if self.tags is not None:
            body[TAGS] = []
            for tag in self.tags:
                body[TAGS].append(tag.json())
            body[TAGS] = json.dumps(body[TAGS])

        return body


class CreateTopicRequest(TLSRequest):
    def __init__(self, topic_name: str, project_id: str, ttl: int, shard_count: int, description: str = None,
                 auto_split: bool = True, max_split_shard: int = 50, enable_tracking: bool = False,
                 time_key: str = None, time_format: str = None, tags: List[TagInfo] = None, log_public_ip: bool = True,
                 enable_hot_ttl: bool = False, hot_ttl: int = None, cold_ttl: int = None, archive_ttl: int = None,
                 encrypt_conf: EncryptConf = None, metering_mode: str = None):
        """
        :param topic_name: 日志主题名称
        :type topic_name: str
        :param project_id: 日志主题所属的日志项目ID
        :type project_id: str
        :param ttl: 日志在日志服务中的保存时间（单位天，默认30天）
        :type ttl: int
        :param shard_count: 日志分区的数量（默认创建1个分区，取值范围为1～10）
        :type shard_count: int
        :param description: 日志主题描述
        :type description: str
        :param auto_split: 是否开启分区的自动分裂功能
        :type auto_split: bool
        :param max_split_shard: 分区的最大分裂数，即分区分裂后，所有分区的最大数量
        :type max_split_shard: int
        :param enable_tracking: 是否开启WebTracking功能
        :type enable_tracking: bool
        :param time_key: 日志时间字段的字段名称
        :type time_key: str
        :param time_format: 时间字段的解析格式
        :type time_format: str
        :param tags: 日志主题标签信息
        :type tags: List[TagInfo]
        :param log_public_ip: 是否开启记录外网IP功能
        :type log_public_ip: bool
        :param enable_hot_ttl: 是否开启冷热归档
        :type enable_hot_ttl: bool
        :param hot_ttl: 热数据保留时间
        :type hot_ttl: int
        :param cold_ttl: 冷数据保留时间
        :type cold_ttl: int
        :param archive_ttl: 归档数据保留时间
        :type archive_ttl: int
        :param encrypt_conf: kms加密配置
        :type encrypt_conf: EncryptConf
        """
        self.topic_name = topic_name
        self.project_id = project_id
        self.ttl = ttl
        self.shard_count = shard_count
        self.description = description
        self.auto_split = auto_split
        self.max_split_shard = max_split_shard
        self.enable_tracking = enable_tracking
        self.time_key = time_key
        self.time_format = time_format
        self.tags = tags
        self.log_public_ip = log_public_ip
        self.enable_hot_ttl = enable_hot_ttl
        self.hot_ttl = hot_ttl
        self.cold_ttl = cold_ttl
        self.archive_ttl = archive_ttl
        self.encrypt_conf = encrypt_conf
        self.metering_mode = metering_mode

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_name is None or self.project_id is None or self.ttl is None or self.shard_count is None:
            return False
        return True

    def get_api_input(self):
        body = super(CreateTopicRequest, self).get_api_input()

        if self.tags is not None:
            body[TAGS] = []
            for tag in self.tags:
                body[TAGS].append(tag.json())

        if self.log_public_ip is not None:
            del body["LogPublicIp"]
            body[LOG_PUBLIC_IP] = self.log_public_ip
        if isinstance(self.encrypt_conf, EncryptConf):
            body[ENCRYPT_CONF] = self.encrypt_conf.json()

        return body


class DeleteTopicRequest(TLSRequest):
    def __init__(self, topic_id: str):
        """
        :param topic_id:日志主题 ID
        :type topic_id:str
        """
        self.topic_id = topic_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None:
            return False
        return True


class ModifyTopicRequest(TLSRequest):
    def __init__(self, topic_id: str, topic_name: str = None, ttl: int = None, description: str = None,
                 auto_split: bool = None, max_split_shard: int = None, enable_tracking: bool = None,
                 time_key: str = None, time_format: str = None, log_public_ip: bool = None,
                 enable_hot_ttl: bool = False, hot_ttl: int = None, cold_ttl: int = None, archive_ttl: int = None,
                 encrypt_conf: EncryptConf = None, metering_mode: str = None):
        """
        :param topic_id:日志主题ID
        :type topic_id: str
        :param topic_name: 日志主题名称
        :type topic_name: str
        :param ttl: 日志在日志服务中的保存时间（单位天，默认30天）
        :type ttl: int
        :param description: 日志主题描述
        :type description: str
        :param auto_split: 是否开启分区的自动分裂功能
        :type auto_split: bool
        :param max_split_shard: 分区的最大分裂数，即分区分裂后，所有分区的最大数量
        :type max_split_shard: int
        :param enable_tracking: 是否开启WebTracking功能
        :type enable_tracking: bool
        :param time_key: 日志时间字段的字段名称
        :type time_key: str
        :param time_format: 时间字段的解析格式
        :type time_format: str
        :param log_public_ip: 是否开启记录外网IP功能
        :type log_public_ip: bool
        :param enable_hot_ttl: 是否开启冷热归档
        :type enable_hot_ttl: bool
        :param hot_ttl: 热数据保留时间
        :type hot_ttl: int
        :param cold_ttl: 冷数据保留时间
        :type cold_ttl: int
        :param archive_ttl: 归档数据保留时间
        :type archive_ttl: int
        """
        self.topic_id = topic_id
        self.topic_name = topic_name
        self.ttl = ttl
        self.description = description
        self.auto_split = auto_split
        self.max_split_shard = max_split_shard
        self.enable_tracking = enable_tracking
        self.time_key = time_key
        self.time_format = time_format
        self.log_public_ip = log_public_ip
        self.enable_hot_ttl = enable_hot_ttl
        self.hot_ttl = hot_ttl
        self.cold_ttl = cold_ttl
        self.archive_ttl = archive_ttl
        self.encrypt_conf = encrypt_conf
        self.metering_mode = metering_mode

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None:
            return False
        return True

    def get_api_input(self):
        body = super(ModifyTopicRequest, self).get_api_input()

        if self.log_public_ip is not None:
            del body["LogPublicIp"]
            body[LOG_PUBLIC_IP] = self.log_public_ip
        if isinstance(self.encrypt_conf, EncryptConf):
            body[ENCRYPT_CONF] = self.encrypt_conf.json()

        return body


class DescribeTopicRequest(TLSRequest):
    def __init__(self, topic_id: str):
        """
        :param topic_id:日志主题 ID
        :type topic_id:str
        """
        self.topic_id = topic_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None:
            return False
        return True


class DescribeTopicsRequest(TLSRequest):
    def __init__(self, project_id: str = None, page_number: int = 1, page_size: int = 20,
                 topic_name: str = None, topic_id: str = None, is_full_name: bool = False, tags: List[TagInfo] = None,
                 project_name: str = None, cursor: str = None, region: str = None, fuzzy_search_key: str = None,
                 description: str = None, order_by_project: bool = None):
        """
        :param page_number: 分页查询时的页码（默认为1）
        :type page_number: int
        :param page_size: 分页大小（默认为20，最大为100）
        :type page_size: int
        :param topic_id: 日志主题ID
        :type topic_id: str
        :param topic_name: 日志主题名称
        :type topic_name: str
        :param project_id: 日志项目ID
        :type project_id: str
        :param is_full_name: 根据TopicName筛选时，是否精确匹配
        :type is_full_name: bool
        :param tags: 根据日志主题标签进行筛选
        :type tags: List[TagInfo]
        :param project_name: 日志项目名称
        :type project_name: str
        """
        self.project_id = project_id
        self.project_name = project_name
        self.page_number = page_number
        self.page_size = page_size
        self.topic_name = topic_name
        self.topic_id = topic_id
        self.is_full_name = is_full_name
        self.tags = tags
        self.cursor = cursor
        self.region = region
        self.fuzzy_search_key = fuzzy_search_key
        self.description = description
        self.order_by_project = order_by_project

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return True

    def get_api_input(self):
        body = super(DescribeTopicsRequest, self).get_api_input()

        if self.tags is not None:
            body[TAGS] = []
            for tag in self.tags:
                body[TAGS].append(tag.json())
            body[TAGS] = json.dumps(body[TAGS])

        return body


class SetIndexRequest(TLSRequest):
    def __init__(self, topic_id: str, full_text: FullTextInfo = None,
                 key_value: List[KeyValueInfo] = None,
                 user_inner_key_value: List[KeyValueInfo] = None,
                 max_text_len: int = None, enable_auto_index: bool = None,
                 enable_phrase_index: bool = None):
        """
        :param topic_id: 日志主题ID
        :type topic_id: str
        :param full_text: 全文索引配置
        :type full_text: FullTextInfo
        :param key_value: 键值索引配置
        :type key_value: List[KeyValueInfo]
        :param user_inner_key_value: 预留字段索引配置
        :type user_inner_key_value: List[KeyValueInfo]
        :param max_text_len: 统计字段值的最大长度，默认为2048，
                               取值范围为64~16384，单位为字节
        :type max_text_len: int
        :param enable_auto_index: 是否开启索引自动更新，开启后系统将根据
                                     新出现的字段自动添加到键值索引
        :type enable_auto_index: bool
        :param enable_phrase_index: 是否开启索引版短语查询
        :type enable_phrase_index: bool
        """
        self.topic_id = topic_id
        self.full_text = full_text
        self.key_value = key_value
        self.user_inner_key_value = user_inner_key_value
        self.max_text_len = max_text_len
        self.enable_auto_index = enable_auto_index
        self.enable_phrase_index = enable_phrase_index

    def get_api_input(self):
        body = {TOPIC_ID: self.topic_id}

        if self.full_text is not None:
            body[FULL_TEXT] = self.full_text.json()
        if self.key_value is not None:
            body[KEY_VALUE] = []
            for key_value_info in self.key_value:
                body[KEY_VALUE].append(key_value_info.json())
        if self.user_inner_key_value is not None:
            body[USER_INNER_KEY_VALUE] = []
            for key_value_info in self.user_inner_key_value:
                body[USER_INNER_KEY_VALUE].append(key_value_info.json())
        if self.max_text_len is not None:
            body[MAX_TEXT_LEN] = self.max_text_len
        if self.enable_auto_index is not None:
            body[ENABLE_AUTO_INDEX] = self.enable_auto_index
        if self.enable_phrase_index is not None:
            body[ENABLE_PHRASE_INDEX] = self.enable_phrase_index

        return body


class CreateIndexRequest(SetIndexRequest):
    def __init__(self, topic_id: str, full_text: FullTextInfo = None,
                 key_value: List[KeyValueInfo] = None,
                 user_inner_key_value: List[KeyValueInfo] = None,
                 max_text_len: int = None, enable_auto_index: bool = None,
                 enable_phrase_index: bool = None):
        """
        :param topic_id: 日志主题ID
        :type topic_id: str
        :param full_text: 全文索引配置
        :type full_text: FullTextInfo
        :param key_value: 键值索引配置
        :type key_value: List[KeyValueInfo]
        :param user_inner_key_value: 预留字段索引配置
        :type user_inner_key_value: List[KeyValueInfo]
        :param max_text_len: 统计字段值的最大长度，默认为2048，
                               取值范围为64~16384，单位为字节
        :type max_text_len: int
        :param enable_auto_index: 是否开启索引自动更新，开启后系统将根据
                                     新出现的字段自动添加到键值索引
        :type enable_auto_index: bool
        :param enable_phrase_index: 是否开启索引版短语查询
        :type enable_phrase_index: bool
        """
        super(CreateIndexRequest, self).__init__(topic_id, full_text, key_value,
                                                   user_inner_key_value, max_text_len,
                                                   enable_auto_index, enable_phrase_index)

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None:
            return False
        return True


class DeleteIndexRequest(TLSRequest):
    def __init__(self, topic_id: str):
        """
        :param topic_id: 日志主题ID
        :type topic_id: str
        """
        self.topic_id = topic_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None:
            return False
        return True


class ModifyIndexRequest(SetIndexRequest):
    def __init__(self, topic_id: str, full_text: FullTextInfo = None,
                 key_value: List[KeyValueInfo] = None,
                 user_inner_key_value: List[KeyValueInfo] = None,
                 max_text_len: int = None, enable_auto_index: bool = None,
                 enable_phrase_index: bool = None):
        """
        :param topic_id: 日志主题ID
        :type topic_id: str
        :param full_text: 全文索引配置
        :type full_text: FullTextInfo
        :param key_value: 键值索引配置
        :type key_value: List[KeyValueInfo]
        :param user_inner_key_value: 预留字段索引配置
        :type user_inner_key_value: List[KeyValueInfo]
        :param max_text_len: 统计字段值的最大长度，默认为 2048，取值范围为 64~16384，单位为字节
        :type max_text_len: int
        :param enable_auto_index: 是否开启索引自动更新
        :type enable_auto_index: bool
        :param enable_phrase_index: 是否开启索引版短语查询
        :type enable_phrase_index: bool
        """
        super(ModifyIndexRequest, self).__init__(
            topic_id, full_text, key_value, user_inner_key_value,
            max_text_len, enable_auto_index, enable_phrase_index)

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None:
            return False
        return True


class DescribeIndexRequest(TLSRequest):
    def __init__(self, topic_id: str):
        """
        :param topic_id: 日志主题ID
        :type topic_id: str
        """
        self.topic_id = topic_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None:
            return False
        return True


class CreateProcessorRequest(TLSRequest):
    def __init__(self, project_id: str, processor_name: str, dsl_content: str,
                 processor_type: str, description: str = None,
                 processor_dsl_type: str = None, processor_status: str = None,
                 fail_strategy: str = None, timeout_ms: int = None,
                 max_qps: int = None):
        self.project_id = project_id
        self.processor_name = processor_name
        self.description = description
        self.dsl_content = dsl_content
        self.processor_type = processor_type
        self.processor_dsl_type = processor_dsl_type
        self.processor_status = processor_status
        self.fail_strategy = fail_strategy
        self.timeout_ms = timeout_ms
        self.max_qps = max_qps

    def check_validation(self):
        return self.project_id is not None and self.processor_name is not None \
            and self.dsl_content is not None and self.processor_type is not None

    def get_api_input(self):
        body = {
            PROJECT_ID: self.project_id,
            PROCESSOR_NAME: self.processor_name,
            DSL_CONTENT: self.dsl_content,
            PROCESSOR_TYPE: self.processor_type,
        }
        if self.description is not None:
            body[DESCRIPTION] = self.description
        if self.processor_dsl_type is not None:
            body[PROCESSOR_DSL_TYPE] = self.processor_dsl_type
        if self.processor_status is not None:
            body[PROCESSOR_STATUS] = self.processor_status
        if self.fail_strategy is not None:
            body[FAIL_STRATEGY] = self.fail_strategy
        if self.timeout_ms is not None:
            body[TIMEOUT_MS] = self.timeout_ms
        if self.max_qps is not None:
            body[MAX_QPS] = self.max_qps
        return body


class DeleteProcessorRequest(TLSRequest):
    def __init__(self, processor_id: str):
        self.processor_id = processor_id

    def check_validation(self):
        return self.processor_id is not None

    def get_api_input(self):
        return {PROCESSOR_ID_HUMP: self.processor_id}


class ModifyProcessorRequest(TLSRequest):
    def __init__(self, processor_id: str, processor_name: str = None,
                 description: str = None, dsl_content: str = None,
                 fail_strategy: str = None, timeout_ms: int = None,
                 max_qps: int = None):
        self.processor_id = processor_id
        self.processor_name = processor_name
        self.description = description
        self.dsl_content = dsl_content
        self.fail_strategy = fail_strategy
        self.timeout_ms = timeout_ms
        self.max_qps = max_qps

    def check_validation(self):
        return self.processor_id is not None

    def get_api_input(self):
        body = {PROCESSOR_ID_HUMP: self.processor_id}
        if self.processor_name is not None:
            body[PROCESSOR_NAME] = self.processor_name
        if self.description is not None:
            body[DESCRIPTION] = self.description
        if self.dsl_content is not None:
            body[DSL_CONTENT] = self.dsl_content
        if self.fail_strategy is not None:
            body[FAIL_STRATEGY] = self.fail_strategy
        if self.timeout_ms is not None:
            body[TIMEOUT_MS] = self.timeout_ms
        if self.max_qps is not None:
            body[MAX_QPS] = self.max_qps
        return body


class DescribeProcessorRequest(DeleteProcessorRequest):
    pass


class DescribeProcessorsRequest(TLSRequest):
    def __init__(self, iam_project_name: str = None, project_id: str = None,
                 project_name: str = None, processor_id: str = None,
                 processor_name: str = None, processor_type: str = None,
                 processor_status: str = None, processor_dsl_type: str = None,
                 order_by_project: bool = None, page_number: int = None,
                 page_size: int = None):
        self.iam_project_name = iam_project_name
        self.project_id = project_id
        self.project_name = project_name
        self.processor_id = processor_id
        self.processor_name = processor_name
        self.processor_type = processor_type
        self.processor_status = processor_status
        self.processor_dsl_type = processor_dsl_type
        self.order_by_project = order_by_project
        self.page_number = page_number
        self.page_size = page_size

    def check_validation(self):
        return True

    def get_api_input(self):
        body = super(DescribeProcessorsRequest, self).get_api_input()
        body.pop("ProcessorDslType", None)
        if self.processor_id is not None:
            body[PROCESSOR_ID_HUMP] = self.processor_id
        if self.processor_dsl_type is not None:
            body[PROCESSOR_DSL_TYPE] = self.processor_dsl_type
        return body


class ExecProcessorRequest(TLSRequest):
    def __init__(self, exec_action: str, processor_type: str,
                 dsl_content: str, log_sample: dict,
                 processor_dsl_type: str = None):
        self.exec_action = exec_action
        self.processor_type = processor_type
        self.dsl_content = dsl_content
        self.log_sample = log_sample
        self.processor_dsl_type = processor_dsl_type

    def check_validation(self):
        return self.exec_action is not None and self.processor_type is not None \
            and self.dsl_content is not None and self.log_sample is not None

    def get_api_input(self):
        body = {
            EXEC_ACTION: self.exec_action,
            PROCESSOR_TYPE: self.processor_type,
            DSL_CONTENT: self.dsl_content,
            LOG_SAMPLE: self.log_sample,
        }
        if self.processor_dsl_type is not None:
            body[PROCESSOR_DSL_TYPE] = self.processor_dsl_type
        return body


class OperateProcessorRequest(TLSRequest):
    def __init__(self, processor_id: str, operate_action: str):
        self.processor_id = processor_id
        self.operate_action = operate_action

    def check_validation(self):
        return self.processor_id is not None and self.operate_action is not None

    def get_api_input(self):
        return {
            PROCESSOR_ID_HUMP: self.processor_id,
            OPERATE_ACTION: self.operate_action,
        }


class BindTopicProcessorRequest(TLSRequest):
    def __init__(self, processor_id: str, topic_id: str):
        self.processor_id = processor_id
        self.topic_id = topic_id

    def check_validation(self):
        return self.processor_id is not None and self.topic_id is not None

    def get_api_input(self):
        return {
            PROCESSOR_ID_HUMP: self.processor_id,
            TOPIC_ID: self.topic_id,
        }


class BatchBindTopicsRequest(TLSRequest):
    def __init__(self, processor_id: str, topic_ids: List[str]):
        self.processor_id = processor_id
        self.topic_ids = topic_ids

    def check_validation(self):
        return self.processor_id is not None and self.topic_ids is not None

    def get_api_input(self):
        return {
            PROCESSOR_ID_HUMP: self.processor_id,
            TOPIC_IDS: self.topic_ids,
        }


class UnbindTopicProcessorRequest(TLSRequest):
    def __init__(self, topic_id: str):
        self.topic_id = topic_id

    def check_validation(self):
        return self.topic_id is not None


class DescribeTopicsByProcessorRequest(TLSRequest):
    def __init__(self, processor_id: str, page_number: int = None,
                 page_size: int = None):
        self.processor_id = processor_id
        self.page_number = page_number
        self.page_size = page_size

    def check_validation(self):
        return self.processor_id is not None

    def get_api_input(self):
        body = super(DescribeTopicsByProcessorRequest, self).get_api_input()
        body[PROCESSOR_ID_HUMP] = self.processor_id
        return body


class DescribeProcessorByTopicRequest(TLSRequest):
    def __init__(self, topic_id: str):
        self.topic_id = topic_id

    def check_validation(self):
        return self.topic_id is not None


class DescribeProcessorBindingsRequest(TLSRequest):
    def __init__(self, project_id: str, page_number: int = None,
                 page_size: int = None):
        self.project_id = project_id
        self.page_number = page_number
        self.page_size = page_size

    def check_validation(self):
        return self.project_id is not None


class DescribeProcessorFunctionsRequest(TLSRequest):
    def __init__(self, processor_type: str, processor_dsl_type: str = None):
        self.processor_type = processor_type
        self.processor_dsl_type = processor_dsl_type

    def check_validation(self):
        return self.processor_type is not None

    def get_api_input(self):
        body = {PROCESSOR_TYPE: self.processor_type}
        if self.processor_dsl_type is not None:
            body[PROCESSOR_DSL_TYPE] = self.processor_dsl_type
        return body


class PutLogsRequest(TLSRequest):
    def __init__(self, topic_id: str, log_group_list: LogGroupList, hash_key: str = None,
                 compression: str = LZ4, content_md5: str = None, log_count: int = None,
                 earliest_log_time: int = None, latest_log_time: int = None, enable_nanosecond: bool = False,
                 compress_type: str = None):
        """
        :param topic_id:日志主题 ID
        :type topic_id:str
        :param log_group_list: 待写入日志列表
        :type log_group_list: LogGroupList
        :param hash_key: 路由 Shard 的key
        :type hash_key:str
        :param compression:压缩格式，支持lz4、zlib
        :type compression:str
        :param content_md5:HTTP请求中Body内容的MD5哈希值，用于验证完整性
        :type content_md5:str
        """
        self.topic_id = topic_id
        self.log_group_list = log_group_list
        self.hash_key = hash_key
        self.compression = compression
        self.compress_type = compress_type
        self.content_md5 = content_md5
        self.log_count = log_count
        self.earliest_log_time = earliest_log_time
        self.latest_log_time = latest_log_time
        self.enable_nanosecond = enable_nanosecond

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None or self.log_group_list is None:
            return False

        if not self.log_group_list.log_groups:
            return False

        for log_group in self.log_group_list.log_groups:
            if len(log_group.logs) > 10000:
                return False

        if not any(log_group.logs for log_group in self.log_group_list.log_groups):
            return False

        return True

    def get_api_input(self):

        log_cnt = 0
        max_log_time = -math.inf
        min_log_time = math.inf
        use_provided_stats = (
            self.log_count is not None and
            self.earliest_log_time is not None and
            self.latest_log_time is not None
        )

        for log_group in self.log_group_list.log_groups:
            if len(log_group.logs) == 0:
                continue

            for log in log_group.logs:
                if log.time <= 0:
                    now_ns = time.time_ns()
                    log.time = int(now_ns // 1_000_000)
                    if self.enable_nanosecond and hasattr(log, "TimeNs"):
                        try:
                            if not log.HasField("TimeNs"):
                                log.TimeNs = int(now_ns % 1_000_000)
                        except ValueError:
                            log.TimeNs = int(now_ns % 1_000_000)

                if not use_provided_stats:
                    normalized_time = log.time
                    if log.time < 1e10:
                        normalized_time = log.time * 1000
                    elif log.time < 1e15:
                        normalized_time = log.time
                    else:
                        normalized_time = log.time // int(1e6)

                    log_cnt += 1
                    if normalized_time >= max_log_time:
                        max_log_time = normalized_time
                    if normalized_time <= min_log_time:
                        min_log_time = normalized_time

        pb_log_group_list = self.log_group_list.SerializeToString()

        params = {
            TOPIC_ID: self.topic_id,
        }
        body = {DATA: pb_log_group_list}
        request_headers = {
            CONTENT_TYPE: APPLICATION_X_PROTOBUF,
            X_TLS_BODYRAWSIZE: str(len(pb_log_group_list)),
        }
        if use_provided_stats:
            request_headers[LOG_COUNT] = str(self.log_count)
            request_headers[EARLIEST_LOG_TIME] = str(self.earliest_log_time)
            request_headers[LATEST_LOG_TIME] = str(self.latest_log_time)
        else:
            request_headers[LOG_COUNT] = str(log_cnt)
            request_headers[EARLIEST_LOG_TIME] = str(min_log_time)
            request_headers[LATEST_LOG_TIME] = str(max_log_time)

        if self.hash_key is not None:
            request_headers[X_TLS_HASHKEY] = self.hash_key
        if self.content_md5 is not None:
            request_headers[CONTENT_MD5] = self.content_md5
        compression = self.compress_type if self.compress_type is not None else self.compression
        if compression is not None:
            request_headers[X_TLS_COMPRESSTYPE] = compression
            if compression == LZ4:
                if lz4 is None:
                    raise TLSException(error_code="UnsupportedLZ4", error_message=_LZ4_UNAVAILABLE_MESSAGE)
                body[DATA] = lz4.compress(body[DATA])[4:]
            elif compression == ZLIB:
                if zlib is None:
                    raise TLSException(error_code="UnsupportedZLIB",
                                       error_message="Your platform does not support the ZLIB compression package.")
                body[DATA] = zlib.compress(body[DATA])

        return {PARAMS: params, BODY: body, REQUEST_HEADERS: request_headers}


class PutLogsV2LogContent:
    def __init__(self, time: int, log_dict: dict, time_ns: int = None):
        """
        :param time: 时间戳，秒
        :type time: int
        :param log_dict: 待写入日志
        :type log_dict: dict
        :param time_ns: 纳秒级时间戳
        :type time_ns: int
        """
        self.time = time
        self.log_dict = log_dict
        self.time_ns = time_ns


def _set_log_group_metadata(log_group: _LogGroup, source: str = None, filename: str = None,
                            log_tags: dict = None) -> None:
    if source is not None:
        log_group.source = source
    if filename is not None:
        log_group.filename = filename
    if log_tags:
        for key, value in log_tags.items():
            tag = log_group.log_tags.add()
            tag.key = str(key)
            tag.value = str(value)


class PutLogsV2Logs:
    def __init__(self, source: str = None, filename: str = None, log_tags: dict = None, enable_nanosecond: bool = False):
        """
        :param source: 日志来源，一般使用机器 IP 作为标识
        :type source:str
        :param filename: 日志路径
        :type filename:str
        :param log_tags: 日志组标签，字典格式
        :type log_tags:dict
        """
        self.source = source
        self.filename = filename
        self.log_tags = log_tags or {}
        self.logs = []
        self.enable_nanosecond = enable_nanosecond

    def add_log(self, contents: dict, log_time: int = 0, time_ns: int = None):
        if log_time == 0:
            now_ns = time.time_ns()
            log_time = int(now_ns // 1_000_000)
            if time_ns is None and self.enable_nanosecond:
                time_ns = int(now_ns % 1_000_000)
        log = PutLogsV2LogContent(log_time, contents, time_ns)
        self.logs.append(log)


class PutLogsV2Request(TLSRequest):
    def __init__(self, topic_id: str, logs: PutLogsV2Logs, hash_key: str = None,
                 compression: str = LZ4, content_md5: str = None, enable_nanosecond: bool = False):
        """
        :param topic_id:日志主题 ID
        :type topic_id:str
        :param logs: 待写入日志
        :type logs: PutLogsV2Logs
        :param hash_key: 路由 Shard 的key
        :type hash_key:str
        :param compression:压缩格式，支持lz4、zlib
        :type compression:str
        :param content_md5:HTTP请求中Body内容的MD5哈希值，用于验证完整性
        :type content_md5:str
        """
        self.topic_id = topic_id
        self.logs = logs
        self.hash_key = hash_key
        self.compression = compression
        self.content_md5 = content_md5
        self.enable_nanosecond = enable_nanosecond


class DescribeCursorRequest(TLSRequest):
    def __init__(self, topic_id: str, shard_id: int, from_time: str):
        """
        :param topic_id:日志主题 ID
        :type topic_id:str
        :param shard_id:日志分区的 ID
        :type shard_id:int
        :param from_time:时间点（Unix 时间戳，以秒为单位）或者字符串 begin、end
        :type from_time: int/string
        """
        self.topic_id = topic_id
        self.shard_id = shard_id
        self.from_time = from_time

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None or self.shard_id is None or self.from_time is None:
            return False
        return True

    def get_api_input(self):
        params = {TOPIC_ID: self.topic_id, SHARD_ID: self.shard_id}
        from_time = self.from_time
        if isinstance(from_time, int) and not isinstance(from_time, bool):
            from_time = str(int(from_time))
        body = {FROM: from_time}

        return {PARAMS: params, BODY: body}


class DescribeCursorTimeRequest(TLSRequest):
    def __init__(self, topic_id: str = None, shard_id: int = None, cursor: str = None):
        self.topic_id = topic_id
        self.shard_id = shard_id
        self.cursor = cursor

    def check_validation(self):
        if self.topic_id is None or self.shard_id is None or self.cursor is None:
            return False
        return True

    def get_api_input(self):
        params = {TOPIC_ID: self.topic_id, SHARD_ID: self.shard_id}
        return {PARAMS: params, BODY: {CURSOR: self.cursor}}


class ConsumeLogsRequest(TLSRequest):
    def __init__(self, topic_id: str, shard_id: int, cursor: str, end_cursor: str = None,
                 log_group_count: int = None, compression: str = None,
                 consumer_group_name: str = None, consumer_name: str = None,
                 offset: int = None, original: bool = False, processor_id: str = None,
                 log_count: int = None, size: int = None):
        """
        :param topic_id: 日志主题id
        :type topic_id:str
        :param shard_id:要消费日志的分区id
        :type shard_id:int
        :param cursor:开始游标
        :type cursor:str
        :param end_cursor:结束游标
        :type end_cursor:str
        :param log_group_count:想要返回的最大 logGroup 数量
        :type log_group_count:int
        :param compression:返回数据的压缩格式支持lz4、zlib
        :type compression:str
        :param consumer_group_name: 消费组名称
        :type consumer_group_name: str
        :param consumer_name: 消费者名称
        :type consumer_name: str
        :param offset: 兼容参数，仅支持 None 或 0
        :type offset: int
        :param processor_id: 可选的消费处理器 ID，用于普通消费
        :param log_count: 单次返回的最大日志条数
        :param size: 单次返回的最大日志数据大小（字节）
        """
        self.topic_id = topic_id
        self.shard_id = shard_id
        self.cursor = cursor
        self.end_cursor = end_cursor
        self.log_group_count = log_group_count
        self.compression = compression
        self.consumer_group_name = consumer_group_name
        self.consumer_name = consumer_name
        self.offset = offset
        self.original = original
        self.processor_id = processor_id
        self.log_count = log_count
        self.size = size

    def set_original(self, original: bool):
        self.original = original

    def get_original(self):
        return self.original

    def set_offset(self, offset: int):
        self.offset = offset

    def get_offset(self):
        return self.offset

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None or self.shard_id is None or self.cursor is None:
            return False
        return True

    def get_api_input(self):
        if self.offset not in (None, 0):
            raise TLSException(error_code="InvalidArgument",
                               error_message="Offset is not supported for cursor consumption")
        params = {TOPIC_ID: self.topic_id, SHARD_ID: self.shard_id}
        body = {CURSOR: self.cursor}
        request_headers = {}

        if self.end_cursor is not None:
            body[END_CURSOR] = self.end_cursor
        if self.log_group_count is not None:
            body[LOG_GROUP_COUNT] = self.log_group_count
        if self.log_count is not None:
            body["LogCount"] = self.log_count
        if self.size is not None:
            body["Size"] = self.size
        if self.compression is not None:
            compression = self.compression.lower()
            if compression == LZ4 and lz4 is None:
                raise TLSException(error_code="UnsupportedLZ4", error_message=_LZ4_UNAVAILABLE_MESSAGE)
            if compression == ZLIB and zlib is None:
                raise TLSException(error_code="UnsupportedZLIB",
                                   error_message="Your platform does not support the ZLIB compression package.")
            body[COMPRESSION] = self.compression
        if self.consumer_group_name is not None:
            request_headers[CONSUMER_GROUP_NAME] = self.consumer_group_name
        if self.consumer_name is not None:
            request_headers[CONSUMER_NAME] = self.consumer_name
        if self.processor_id:
            body[PROCESSOR_ID_HUMP] = self.processor_id

        return {PARAMS: params, BODY: body, REQUEST_HEADERS: request_headers}


class SearchLogsRequest(TLSRequest):
    def __init__(self, topic_id: str = None, query: str = None, start_time: int = None, end_time: int = None, limit: int = None,
                 context: str = None, sort: str = DESC, highlight: bool = None, accurate_query: bool = None,
                 must_complete: bool = None, offset: int = None, region_topics: List[RegionTopic] = None):
        """
        :param topic_id: 日志主题 ID，指定 region_topics 时可省略
        :type topic_id:str
        :param query:查询分析语句
        :type query:str
        :param start_time:查询开始时间点，精确到毫秒
        :type start_time:int
        :param end_time:endTime 查询结束时间点，精确到毫秒
        :type end_time:int
        :param limit:返回的日志条数，最大值为 100
        :type limit:int
        :param context:检索上下文
        :type context:str
        :param sort:仅检索不分析时，日志的排序方式，生序asc降序desc
        :type sort:str
        :param highlight:搜索的关键字在查询结果中是否高亮显示
        :type highlight:bool
        :param accurate_query:是否使用纳秒精度查询日志
        :type accurate_query:bool
        :param must_complete: 是否要求服务端等待结果完整
        :type must_complete: bool
        :param offset: 偏移量，仅检索时生效
        :type offset: int
        :param region_topics: 显式指定多主题检索的地域和主题。
        """
        self.topic_id = topic_id
        self.query = query
        self.start_time = start_time
        self.end_time = end_time
        self.limit = limit
        self.context = context
        self.sort = sort
        self.highlight = highlight
        self.accurate_query = accurate_query
        self.must_complete = must_complete
        self.offset = offset
        self.region_topics = region_topics

    def set_must_complete(self, must_complete: bool):
        self.must_complete = must_complete

    def get_must_complete(self):
        return self.must_complete

    def set_offset(self, offset: int):
        self.offset = offset

    def get_offset(self):
        return self.offset

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return (bool(self.topic_id or self.region_topics) and self.query is not None and
                self.start_time is not None and self.end_time is not None)

    def get_api_input(self):
        body = {
            QUERY: self.query,
            START_TIME: self.start_time,
            END_TIME: self.end_time,
        }

        if self.topic_id is not None:
            body[TOPIC_ID] = self.topic_id
        if self.limit is not None:
            body[LIMIT] = self.limit
        if self.context is not None:
            body[CONTEXT] = self.context
        if self.sort is not None:
            body[SORT] = self.sort
        if self.highlight is not None:
            # 后端 JSON 字段名为 HighLight（大小写不规则），不能用 snake_to_pascal 直接转换
            body[HIGH_LIGHT] = self.highlight
        if self.accurate_query is not None:
            body["AccurateQuery"] = self.accurate_query
        if self.must_complete is not None:
            body[MUST_COMPLETE] = self.must_complete
        if self.offset is not None:
            body[OFFSET] = self.offset
        if self.region_topics:
            body[REGION_TOPICS] = [topic.json() for topic in self.region_topics]

        return body


class DescribeLogContextRequest(TLSRequest):
    def __init__(self, topic_id: str, context_flow: str, package_offset: int, source: str = None,
                 prev_logs: int = 10, next_logs: int = 10):
        """
        :param topic_id: 日志主题id
        :type topic_id:str
        :param context_flow:日志所在的 LogGroup 的 ID
        :type context_flow:str
        :param package_offset:日志在 LogGroup 的序号
        :type package_offset:int
        :param source:日志来源主机 IP，省略时由服务端处理
        :type source:str
        :param prev_logs:日志的上文日志条数
        :type prev_logs:int
        :param next_logs:日志的下文日志条数
        :type next_logs:int
        """
        self.topic_id = topic_id
        self.context_flow = context_flow
        self.package_offset = package_offset
        self.source = source
        self.prev_logs = prev_logs
        self.next_logs = next_logs

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None or self.context_flow is None or self.package_offset is None:
            return False
        return True


class WebTracksRequest(TLSRequest):
    def __init__(self, project_id: str, topic_id: str, logs: List[Dict], source: str = None, compression: str = LZ4):
        """
        :param project_id: 日志项目 ID
        :type project_id: string
        :param topic_id: 日志主题 ID
        :type topic_id: str
        :param logs: 日志内容
        :type logs: List[Dict]
        :param source: 日志来源
        :type source: str
        :param compression: 请求体的压缩格式支持lz4，默认lz4压缩
        :type compression: str
        """
        self.project_id = project_id
        self.topic_id = topic_id
        self.logs = logs
        self.source = source
        self.compression = compression

    def get_api_input(self):
        if len(self.logs) > 10000:
            raise TLSException(error_code="LogGroupSizeTooLarge",
                               error_message="The size of LogGroup exceeds 10000.")

        params = {PROJECT_ID: self.project_id, TOPIC_ID: self.topic_id}
        body = {LOGS: self.logs}

        if self.source is not None:
            body[SOURCE] = self.source

        body[DATA] = json.dumps(body)
        raw = body[DATA].encode('utf-8')
        request_headers = {CONTENT_TYPE: APPLICATION_JSON, X_TLS_BODYRAWSIZE: str(len(raw))}

        if self.compression is not None:
            request_headers[X_TLS_COMPRESSTYPE] = self.compression
            if self.compression == LZ4:
                if lz4 is None:
                    raise TLSException(error_code="UnsupportedLZ4", error_message=_LZ4_UNAVAILABLE_MESSAGE)
                body[DATA] = lz4.compress(raw)[4:]

        return {PARAMS: params, BODY: body, REQUEST_HEADERS: request_headers}

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None or self.project_id is None or self.logs is None:
            return False
        return True


class DescribeHistogramRequest(TLSRequest):
    def __init__(self, topic_id: str, query: str, start_time: int, end_time: int, interval: int = None):
        """
        :param topic_id: 日志主题id
        :type topic_id:str
        :param query:查询分析语句
        :type query:str
        :param start_time:查询开始时间点，精确到毫秒
        :type start_time:int
        :param end_time:endTime 查询结束时间点，精确到毫秒
        :type end_time:int
        :param interval:直方图的子区间长度。单位为毫秒
        :type interval:int
        """
        self.topic_id = topic_id
        self.query = query
        self.start_time = start_time
        self.end_time = end_time
        self.interval = interval

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None or self.query is None:
            return False
        return True

class DescribeHistogramV1Request(TLSRequest):
    def __init__(self, topic_id: str = None, query: str = None, start_time: int = None, end_time: int = None, interval: int = None,
                 region_topics: List[RegionTopic] = None):
        """
        :param topic_id: 日志主题 ID，指定 region_topics 时可省略
        :type topic_id:str
        :param query:查询分析语句
        :type query:str
        :param start_time:查询开始时间点，精确到毫秒
        :type start_time:int
        :param end_time:endTime 查询结束时间点，精确到毫秒
        :type end_time:int
        :param interval:直方图的子区间长度。单位为毫秒
        :type interval:int
        :param region_topics: 显式指定聚合的地域和主题。
        """
        self.topic_id = topic_id
        self.query = query
        self.start_time = start_time
        self.end_time = end_time
        self.interval = interval
        self.region_topics = region_topics

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return (bool(self.topic_id or self.region_topics) and self.query is not None and
                self.start_time is not None and self.end_time is not None)

    def get_api_input(self):
        body = super().get_api_input()
        if self.region_topics:
            body[REGION_TOPICS] = [topic.json() for topic in self.region_topics]
        else:
            body.pop(REGION_TOPICS, None)
        return body


class CreateDownloadTaskRequest(TLSRequest):
    def __init__(self, task_name: str, topic_id: str, query: str, start_time: int, end_time: int,
                 data_format: str, sort: str, limit: int, compression: str,
                 allow_incomplete: bool = None, task_type: int = None,
                 log_context_infos: 'LogContextInfos' = None, must_complete: bool = None):
        """
        :param task_name:下载任务名称
        :type task_name:str
        :param topic_id: 日志主题id
        :type topic_id:str
        :param query:查询分析语句
        :type query:str
        :param start_time:查询开始时间点，精确到毫秒
        :type start_time:int
        :param end_time:endTime 查询结束时间点，精确到毫秒
        :type end_time:int
        :param data_format:导出的文件格式，支持设置为：csv、json
        :type data_format:str
        :param sort:仅检索不分析时，日志的排序方式，生序asc降序desc
        :type sort:str
        :param limit:下载的原始日志条数，或分析结果的行数
        :type limit:int
        :param compression:导出文件的压缩类型，目前仅支持设置为 gzip
        :type compression:str
        :param allow_incomplete: 是否允许结果不完整
        :type allow_incomplete: bool
        :param task_type: 下载任务类型
        :type task_type: int
        :param log_context_infos: 上下文下载所需日志信息
        :type log_context_infos: LogContextInfos
        """
        self.task_name = task_name
        self.topic_id = topic_id
        self.query = query
        self.start_time = start_time
        self.end_time = end_time
        self.data_format = data_format
        self.sort = sort
        self.limit = limit
        self.compression = compression
        self.allow_incomplete = allow_incomplete
        self.task_type = task_type
        self.log_context_infos = log_context_infos
        self.must_complete = must_complete

    def set_allow_incomplete(self, allow_incomplete: bool):
        self.allow_incomplete = allow_incomplete

    def get_allow_incomplete(self):
        return self.allow_incomplete

    def set_task_type(self, task_type: int):
        self.task_type = task_type

    def get_task_type(self):
        return self.task_type

    def set_log_context_infos(self, log_context_infos: 'LogContextInfos'):
        self.log_context_infos = log_context_infos

    def get_log_context_infos(self):
        return self.log_context_infos

    def set_must_complete(self, must_complete: bool):
        self.must_complete = must_complete

    def get_must_complete(self):
        return self.must_complete

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.task_name is None or self.topic_id is None or self.query is None or self.start_time is None or \
                self.end_time is None or self.data_format is None or self.sort is None or self.limit is None or \
                self.compression is None:
            return False
        return True

    def get_api_input(self):
        body = super(CreateDownloadTaskRequest, self).get_api_input()

        if self.log_context_infos is not None:
            body[LOG_CONTEXT_INFOS] = self.log_context_infos.json()

        return body


class DescribeDownloadTasksRequest(TLSRequest):
    def __init__(self, topic_id: str, page_number: int = 1, page_size: int = 20, task_name: str = None):
        """
        :param topic_id: 日志主题ID
        :type topic_id: str
        :param page_number: 分页查询时的页码（默认为1）
        :type page_number: int
        :param page_size: 分页大小（默认为20，最大为100）
        :type page_size: int
        :param task_name: 根据任务名称进行筛选，支持模糊搜索
        :type task_name: str
        """
        self.topic_id = topic_id
        self.page_number = page_number
        self.page_size = page_size
        self.task_name = task_name

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None:
            return False
        return True


class DescribeDownloadUrlRequest(TLSRequest):
    def __init__(self, task_id: str):
        """
        :param task_id:下载任务的任务 ID
        :type task_id:str
        """
        self.task_id = task_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.task_id is None:
            return False
        return True


class CreateLogBackFlowTaskRequest(TLSRequest):
    def __init__(self, task_name: str = None, log_back_flow_task_source: LogBackFlowTaskSource = None,
                 query_params: LogBackFlowQueryParams = None, back_flow_start_time: int = None,
                 back_flow_end_time: int = None, description: str = None, iam_project_name: str = None,
                 schedule_sql_task_info: LogBackFlowScheduleSqlTaskInfo = None,
                 shipper_to_tos_info: LogBackFlowShipperToTosInfo = None,
                 etl_task_info: LogBackFlowETLTaskInfo = None,
                 shipper_to_agent_loop_info: LogBackFlowShipperToAgentLoopInfo = None):
        self.back_flow_end_time = back_flow_end_time
        self.back_flow_start_time = back_flow_start_time
        self.description = description
        self.iam_project_name = iam_project_name
        self.log_back_flow_task_source = log_back_flow_task_source
        self.query_params = query_params
        self.schedule_sql_task_info = schedule_sql_task_info
        self.shipper_to_tos_info = shipper_to_tos_info
        self.task_name = task_name
        self.etl_task_info = etl_task_info
        self.shipper_to_agent_loop_info = shipper_to_agent_loop_info

    def check_validation(self):
        if not self.task_name or self.log_back_flow_task_source is None:
            return False
        topic_source = self.log_back_flow_task_source.log_back_flow_task_topic_source
        if self.log_back_flow_task_source.source_type != "Topic" or topic_source is None:
            return False
        if not topic_source.project_id or not topic_source.topic_id:
            return False
        if not _valid_log_back_flow_etl_task_info(self.etl_task_info):
            return False
        if self.query_params is not None and not self.query_params.fields:
            return False
        if self.back_flow_start_time is None or self.back_flow_start_time <= 0:
            return False
        if self.shipper_to_tos_info is not None and self.shipper_to_agent_loop_info is not None:
            return False
        return self.schedule_sql_task_info is None and self.etl_task_info.target_resources[0].role_trn is None

    def get_api_input(self):
        if self.schedule_sql_task_info is not None:
            raise TLSException(error_code="InvalidArgument",
                               error_message="ScheduleSqlTaskInfo is not supported for creation. Use ETLTaskInfo.")
        body = super(CreateLogBackFlowTaskRequest, self).get_api_input()
        body.pop(snake_to_pascal("etl_task_info"), None)
        if self.log_back_flow_task_source is not None:
            body[LOG_BACK_FLOW_TASK_SOURCE] = self.log_back_flow_task_source.json()
        if self.etl_task_info is not None:
            body[ETL_TASK_INFO] = self.etl_task_info.json()
        if self.query_params is not None:
            body[QUERY_PARAMS] = self.query_params.json()
        if self.shipper_to_tos_info is not None:
            body[SHIPPER_TO_TOS_INFO] = self.shipper_to_tos_info.json()
        if self.shipper_to_agent_loop_info is not None:
            body[SHIPPER_TO_AGENT_LOOP_INFO] = self.shipper_to_agent_loop_info.json()
        return body


class DeleteLogBackFlowTaskRequest(TLSRequest):
    def __init__(self, task_id: str = None):
        self.task_id = task_id

    def check_validation(self):
        return bool(self.task_id)


class DescribeLogBackFlowTasksRequest(TLSRequest):
    def __init__(self, page_number: int = None, page_size: int = None, topic_id_list: List[str] = None,
                 task_id: str = None, task_name: str = None, status: str = None,
                 schedule_sql_task_id: str = None, shipper_id: str = None,
                 etl_task_id: str = None, iam_project_name: str = None):
        self.page_number = page_number
        self.page_size = page_size
        self.topic_id_list = topic_id_list
        self.task_id = task_id
        self.task_name = task_name
        self.status = status
        self.schedule_sql_task_id = schedule_sql_task_id
        self.shipper_id = shipper_id
        self.etl_task_id = etl_task_id
        self.iam_project_name = iam_project_name

    def check_validation(self):
        if self.schedule_sql_task_id is not None:
            return False
        if self.status is None:
            return True
        return self.status in (
            LOG_BACK_FLOW_TASK_STATUS_DONE,
            LOG_BACK_FLOW_TASK_STATUS_CREATING,
            LOG_BACK_FLOW_TASK_STATUS_FINISHED,
            LOG_BACK_FLOW_TASK_STATUS_DELETING,
            LOG_BACK_FLOW_TASK_STATUS_CREATE_FAILED,
            LOG_BACK_FLOW_TASK_STATUS_RUN_FAILED,
        )

    def get_api_input(self):
        if self.schedule_sql_task_id is not None:
            raise TLSException(error_code="InvalidArgument",
                               error_message="ScheduleSQLTaskId is not supported as a filter. Use ETLTaskId.")
        params = {}
        if self.page_number is not None:
            params[PAGE_NUMBER] = self.page_number
        if self.page_size is not None:
            params[PAGE_SIZE] = self.page_size
        if self.topic_id_list is not None:
            params[TOPIC_ID_LIST] = self.topic_id_list
        if self.task_id is not None:
            params[TASK_ID] = self.task_id
        if self.task_name is not None:
            params[TASK_NAME] = self.task_name
        if self.status is not None:
            params[STATUS] = self.status
        if self.etl_task_id is not None:
            params[LOG_BACK_FLOW_ETL_TASK_ID] = self.etl_task_id
        if self.shipper_id is not None:
            params[SHIPPER_ID] = self.shipper_id
        if self.iam_project_name is not None:
            params[IAM_PROJECT_NAME] = self.iam_project_name
        return params


class ModifyLogBackFlowTaskRequest(TLSRequest):
    def __init__(self, task_id: str = None, query_params: LogBackFlowQueryParams = None,
                 schedule_sql_task_info: LogBackFlowScheduleSqlTaskInfo = None,
                 shipper_to_tos_info: LogBackFlowShipperToTosInfo = None,
                 etl_task_info: LogBackFlowETLTaskInfo = None,
                 shipper_to_agent_loop_info: LogBackFlowShipperToAgentLoopInfo = None):
        self.query_params = query_params
        self.schedule_sql_task_info = schedule_sql_task_info
        self.shipper_to_tos_info = shipper_to_tos_info
        self.task_id = task_id
        self.etl_task_info = etl_task_info
        self.shipper_to_agent_loop_info = shipper_to_agent_loop_info

    def check_validation(self):
        if not self.task_id:
            return False
        if self.query_params is not None and self.etl_task_info is None:
            return False
        if self.etl_task_info is not None and not _valid_log_back_flow_etl_task_info(self.etl_task_info):
            return False
        if self.etl_task_info is not None and self.etl_task_info.target_resources[0].role_trn is not None:
            return False
        if self.query_params is not None and not self.query_params.fields:
            return False
        if self.shipper_to_tos_info is not None and self.shipper_to_agent_loop_info is not None:
            return False
        return self.schedule_sql_task_info is None

    def get_api_input(self):
        if self.schedule_sql_task_info is not None:
            raise TLSException(error_code="InvalidArgument",
                               error_message="ScheduleSqlTaskInfo is not supported for modification. Use ETLTaskInfo.")
        body = super(ModifyLogBackFlowTaskRequest, self).get_api_input()
        body.pop(snake_to_pascal("etl_task_info"), None)
        if self.etl_task_info is not None:
            body[ETL_TASK_INFO] = self.etl_task_info.json()
        if self.query_params is not None:
            body[QUERY_PARAMS] = self.query_params.json()
        if self.shipper_to_tos_info is not None:
            body[SHIPPER_TO_TOS_INFO] = self.shipper_to_tos_info.json()
        if self.shipper_to_agent_loop_info is not None:
            body[SHIPPER_TO_AGENT_LOOP_INFO] = self.shipper_to_agent_loop_info.json()
        return body


def _valid_log_back_flow_etl_task_info(etl_task_info):
    if etl_task_info is None or not etl_task_info.script:
        return False
    if not etl_task_info.target_resources or len(etl_task_info.target_resources) != 1:
        return False
    target = etl_task_info.target_resources[0]
    return bool(target.topic_id and target.alias)


class DescribeShardsRequest(TLSRequest):
    def __init__(self, topic_id: str, page_number: int = 1, page_size: int = 20):
        """
        :param page_number: 分页查询时的页码。默认为 1
        :type page_number: int
        :param page_size: 分页大小。默认为 20，最大为 100
        :type page_size: int
        :param topic_id:日志主题 ID
        :type topic_id:str
        """
        self.topic_id = topic_id
        self.page_number = page_number
        self.page_size = page_size

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None:
            return False
        return True


class ManualMergeShardRequest(TLSRequest):
    def __init__(self, topic_id: str, shard_id: int):
        self.topic_id = topic_id
        self.shard_id = shard_id

    def check_validation(self):
        return self.topic_id is not None and self.shard_id is not None


class ManualShardSplitRequest(TLSRequest):
    def __init__(self, topic_id: str, shard_id: int, number: int):
        """
        :param topic_id: 日志主题 ID
        :type topic_id: str
        :param shard_id: 待手动分裂的日志分区 ID
        :type shard_id: int
        :param number: 分区的分裂数量。应为非零偶数，例如 2、4、8 或 16。
                     分裂后读写状态分区总数不能超过 256 个。
        :type number: int
        """
        self.topic_id = topic_id
        self.shard_id = shard_id
        self.number = number

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None or self.shard_id is None or self.number is None:
            return False
        return True


class CreateHostGroupRequest(TLSRequest):
    def __init__(self, host_group_name: str, host_group_type: str,
                 host_ip_list: List[str] = None, host_identifier: str = None, auto_update: bool = False,
                 update_start_time: str = None, update_end_time: str = None,
                 service_logging: bool = False, iam_project_name: str = None):
        """
        :param host_group_name: 机器组的名称
        :type host_group_name: str
        :param host_group_type: 机器组的类型（IP或Label）
        :type host_group_type: str
        :param host_ip_list: 机器IP列表（HostGroupType为IP时必选）
        :type host_ip_list: List[str]
        :param host_identifier: 机器标识（HostGroupType为Label时必选）
        :type host_identifier: str
        :param auto_update: 是否开启自动升级功能
        :type auto_update: bool
        :param update_start_time: 自动升级的开始时间
        :type update_start_time: str
        :param update_end_time: 自动升级的结束时间
        :type update_end_time: str
        :param service_logging: 是否开启Logcollector服务日志功能
        :type service_logging: bool
        :param iam_project_name: 机器组所属的IAM项目名称
        :type iam_project_name: str
        """
        self.host_group_name = host_group_name
        self.host_group_type = host_group_type
        self.host_ip_list = host_ip_list
        self.host_identifier = host_identifier
        self.auto_update = auto_update
        self.update_start_time = update_start_time
        self.update_end_time = update_end_time
        self.service_logging = service_logging
        self.iam_project_name = iam_project_name

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.host_group_name is None or self.host_group_type is None:
            return False
        return True


class DeleteHostGroupRequest(TLSRequest):
    def __init__(self, host_group_id: str):
        """
        :param host_group_id: 机器组ID
        :type host_group_id: str
        """
        self.host_group_id = host_group_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.host_group_id is None:
            return False
        return True


class ModifyHostGroupRequest(TLSRequest):
    def __init__(self, host_group_id: str, host_group_name: str = None, host_group_type: str = None,
                 host_ip_list: List[str] = None, host_identifier: str = None, auto_update: bool = None,
                 update_start_time: str = None, update_end_time: str = None, service_logging: bool = None):
        """
        :param host_group_id: 机器组ID
        :type host_group_id: str
        :param host_group_name: 机器组的名称
        :type host_group_name: str
        :param host_group_type: 机器组的类型（IP或Label）
        :type host_group_type: str
        :param host_ip_list: 机器IP列表（HostGroupType为IP时必选）
        :type host_ip_list: List[str]
        :param host_identifier: 机器标识（HostGroupType为Label时必选）
        :type host_identifier: str
        :param auto_update: 是否开启自动升级功能
        :type auto_update: bool
        :param update_start_time: 自动升级的开始时间
        :type update_start_time: str
        :param update_end_time: 自动升级的结束时间
        :type update_end_time: str
        :param service_logging: 是否开启Logcollector服务日志功能
        :type service_logging: bool
        """
        self.host_group_id = host_group_id
        self.host_group_name = host_group_name
        self.host_group_type = host_group_type
        self.host_ip_list = host_ip_list
        self.host_identifier = host_identifier
        self.auto_update = auto_update
        self.update_start_time = update_start_time
        self.update_end_time = update_end_time
        self.service_logging = service_logging

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.host_group_id is None:
            return False
        return True


class DescribeHostGroupRequest(TLSRequest):
    def __init__(self, host_group_id: str):
        """
        :param host_group_id: 机器组ID
        :type host_group_id: str
        """
        self.host_group_id = host_group_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.host_group_id is None:
            return False
        return True


class DescribeHostGroupRequestV2(DescribeHostGroupRequest):
    pass


class DescribeHostGroupsRequest(TLSRequest):
    def __init__(self, host_group_id: str = None, host_group_name: str = None,
                 page_number: int = 1, page_size: int = 20,
                 auto_update: bool = None, host_identifier: str = None,
                 service_logging: bool = None, iam_project_name: str = None):
        """

        :param host_group_id: 机器组ID
        :type host_group_id: str
        :param host_group_name: 机器组名称
        :type host_group_name: str
        :param page_number: 分页查询时的页码（默认为1）
        :type page_number: int
        :param page_size: 分页大小（默认为20，最大为100）
        :type page_size: int
        :param auto_update: 是否开启了自动升级功能
        :type auto_update: bool
        :param host_identifier: 机器组标识，不支持模糊查询
        :type host_identifier: str
        :param service_logging: 是否已开启服务日志功能
        :type service_logging: bool
        :param iam_project_name: 根据机器组所属的IAM项目名称进行筛选（精确匹配）
        :type iam_project_name: str
        """
        self.host_group_id = host_group_id
        self.host_group_name = host_group_name
        self.page_number = page_number
        self.page_size = page_size
        self.auto_update = auto_update
        self.host_identifier = host_identifier
        self.service_logging = service_logging
        self.iam_project_name = iam_project_name

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return True


class DescribeHostGroupsRequestV2(DescribeHostGroupsRequest):
    def __init__(self, host_group_id: str = None, host_group_name: str = None,
                 page_number: int = 1, page_size: int = 20,
                 auto_update: bool = None, host_identifier: str = None,
                 service_logging: bool = None, iam_project_name: str = None,
                 hidden: bool = None):
        super(DescribeHostGroupsRequestV2, self).__init__(
            host_group_id=host_group_id,
            host_group_name=host_group_name,
            page_number=page_number,
            page_size=page_size,
            auto_update=auto_update,
            host_identifier=host_identifier,
            service_logging=service_logging,
            iam_project_name=iam_project_name,
        )
        self.hidden = hidden


class DescribeHostsRequest(TLSRequest):
    def __init__(self, host_group_id: str, ip: str = None, heartbeat_status: int = None,
                 page_number: int = 1, page_size: int = 20):
        """
        :param host_group_id: 机器组ID
        :type host_group_id: str
        :param ip: 机器IP
        :type ip: str
        :param heartbeat_status: 机器心跳状态
        :type heartbeat_status: int
        :param page_number: 分页查询时的页码（默认为1）
        :type page_number: int
        :param page_size: 分页大小（默认为20，最大为100）
        :type page_size: int
        """
        self.host_group_id = host_group_id
        self.ip = ip
        self.heartbeat_status = heartbeat_status
        self.page_number = page_number
        self.page_size = page_size

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.host_group_id is None:
            return False
        return True


class DeleteHostRequest(TLSRequest):
    def __init__(self, host_group_id: str, ip: str):
        """
        :param host_group_id: 机器组ID
        :type host_group_id: str
        :param ip: 机器IP
        :type ip: str
        """
        self.host_group_id = host_group_id
        self.ip = ip

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.host_group_id is None or self.ip is None:
            return False
        return True


class DescribeHostGroupRulesRequest(TLSRequest):
    def __init__(self, host_group_id: str, page_number: int = 1, page_size: int = 20):
        """
        :param host_group_id: 机器组ID
        :type host_group_id: str
        :param page_number: 分页查询时的页码（默认为1）
        :type page_number: int
        :param page_size: 分页大小（默认为20，最大为100）
        :type page_size: int
        """
        self.host_group_id = host_group_id
        self.page_number = page_number
        self.page_size = page_size

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.host_group_id is None:
            return False
        return True


class ModifyHostGroupsAutoUpdateRequest(TLSRequest):
    def __init__(self, host_group_ids: List[str], auto_update: bool = None,
                 update_start_time: str = None, update_end_time: str = None):
        """
        :param host_group_ids: 机器组ID列表
        :type host_group_ids: List[str]
        :param auto_update: 机器组服务器中安装的LogCollector是否开启自动升级功能
        :type auto_update: bool
        :param update_start_time: 自动升级的开始时间
        :type update_start_time: str
        :param update_end_time: 自动升级的结束时间
        :type update_end_time: str
        """
        self.host_group_ids = host_group_ids
        self.auto_update = auto_update
        self.update_start_time = update_start_time
        self.update_end_time = update_end_time

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.host_group_ids is None:
            return False
        return True


class DeleteAbnormalHostsRequest(TLSRequest):
    def __init__(self, host_group_id: str):
        """
        :param host_group_id: 机器组ID
        :type host_group_id: str
        """
        self.host_group_id = host_group_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.host_group_id is not None


class SetRuleRequest(TLSRequest):
    def __init__(self, rule_name: str = None, paths: List[str] = None, log_type: str = None,
                 extract_rule: ExtractRule = None, exclude_paths: List[ExcludePath] = None,
                 user_define_rule: UserDefineRule = None, log_sample: str = None, input_type: int = None,
                 container_rule: ContainerRule = None):
        """
        :param rule_name: 采集配置的名称
        :type rule_name: str
        :param paths: 采集路径列表
        :type paths: List[str]
        :param log_type: 采集模式
        :type log_type: str
        :param extract_rule: 日志提取规则
        :type extract_rule: ExtractRule
        :param exclude_paths: 采集黑名单列表
        :type exclude_paths: List[ExcludePath]
        :param user_define_rule: 用户自定义的采集规则
        :type user_define_rule: UserDefineRule
        :param log_sample: 日志样例
        :type log_sample: str
        :param input_type: 采集类型，0（默认）为宿主机日志文件，1为K8s容器标准输出，2为K8s容器内日志文件
        :type input_type: int
        :param container_rule: 容器采集规则
        :type container_rule: ContainerRule
        """
        self.rule_name = rule_name
        self.paths = paths
        self.log_type = log_type
        self.extract_rule = extract_rule
        self.exclude_paths = exclude_paths
        self.user_define_rule = user_define_rule
        self.log_sample = log_sample
        self.input_type = input_type
        self.container_rule = container_rule

    def get_api_input(self):
        body = {}

        if self.rule_name is not None:
            body[RULE_NAME] = self.rule_name
        if self.paths is not None:
            body[PATHS] = self.paths
        if self.log_type is not None:
            body[LOG_TYPE] = self.log_type
        if self.input_type is not None:
            body[INPUT_TYPE] = self.input_type
        if self.extract_rule is not None:
            body[EXTRACT_RULE] = self.extract_rule.json()
        if self.exclude_paths is not None:
            body[EXCLUDE_PATHS] = []
            for exclude_path in self.exclude_paths:
                body[EXCLUDE_PATHS].append(exclude_path.json())
        if self.user_define_rule is not None:
            body[USER_DEFINE_RULE] = self.user_define_rule.json()
        if self.log_sample is not None:
            body[LOG_SAMPLE] = self.log_sample
        if self.container_rule is not None:
            body[CONTAINER_RULE] = self.container_rule.json()

        return body


class CreateRuleRequest(SetRuleRequest):
    def __init__(self, topic_id: str, rule_name: str, paths: List[str] = None, log_type: str = "minimalist_log",
                 extract_rule: ExtractRule = None, exclude_paths: List[ExcludePath] = None,
                 user_define_rule: UserDefineRule = None, log_sample: str = None, input_type: int = 0,
                 container_rule: ContainerRule = None):
        """
        :param topic_id: 日志主题ID
        :type topic_id: str
        :param rule_name: 采集配置的名称
        :type rule_name: str
        :param paths: 采集路径列表
        :type paths: List[str]
        :param log_type: 采集模式
        :type log_type: str
        :param extract_rule: 日志提取规则
        :type extract_rule: ExtractRule
        :param exclude_paths: 采集黑名单列表
        :type exclude_paths: List[ExcludePath]
        :param user_define_rule: 用户自定义的采集规则
        :type user_define_rule: UserDefineRule
        :param log_sample: 日志样例
        :type log_sample: str
        :param input_type: 采集类型，0（默认）为宿主机日志文件，1为K8s容器标准输出，2为K8s容器内日志文件
        :type input_type: int
        :param container_rule: 容器采集规则
        :type container_rule: ContainerRule
        """
        super(CreateRuleRequest, self).__init__(rule_name, paths, log_type, extract_rule, exclude_paths,
                                                user_define_rule, log_sample, input_type, container_rule)

        self.topic_id = topic_id

    def get_api_input(self):
        body = super(CreateRuleRequest, self).get_api_input()
        body[TOPIC_ID] = self.topic_id

        return body

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None or self.rule_name is None:
            return False
        return True


class DeleteRuleRequest(TLSRequest):
    def __init__(self, rule_id: str):
        """
        :param rule_id:采集配置的 ID
        :type rule_id:str
        """
        self.rule_id = rule_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.rule_id is None:
            return False
        return True


class ModifyRuleRequest(SetRuleRequest):
    def __init__(self, rule_id: str, rule_name: str = None, paths: List[str] = None, log_type: str = None,
                 extract_rule: ExtractRule = None, exclude_paths: List[ExcludePath] = None,
                 user_define_rule: UserDefineRule = None, log_sample: str = None, input_type: int = None,
                 container_rule: ContainerRule = None, pause: int = None):
        """
        :param rule_id: 采集配置ID
        :type rule_id: str
        :param rule_name: 采集配置的名称
        :type rule_name: str
        :param paths: 采集路径列表
        :type paths: List[str]
        :param log_type: 采集模式
        :type log_type: str
        :param extract_rule: 日志提取规则
        :type extract_rule: ExtractRule
        :param exclude_paths: 采集黑名单列表
        :type exclude_paths: List[ExcludePath]
        :param user_define_rule: 用户自定义的采集规则
        :type user_define_rule: UserDefineRule
        :param log_sample: 日志样例
        :type log_sample: str
        :param input_type: 采集类型，0（默认）为宿主机日志文件，1为K8s容器标准输出，2为K8s容器内日志文件
        :type input_type: int
        :param container_rule: 容器采集规则
        :type container_rule: ContainerRule
        :param pause: 是否暂停采集，0代表开启，1代表暂停
        :type pause: int
        """
        super(ModifyRuleRequest, self).__init__(rule_name, paths, log_type, extract_rule, exclude_paths,
                                                user_define_rule, log_sample, input_type, container_rule)

        self.rule_id = rule_id
        self.pause = pause

    def get_api_input(self):
        body = super(ModifyRuleRequest, self).get_api_input()
        body[RULE_ID] = self.rule_id
        if self.pause is not None:
            body[PAUSE] = self.pause

        return body

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.rule_id is None:
            return False
        return True


class DescribeRuleRequest(TLSRequest):
    def __init__(self, rule_id: str):
        """
        :param rule_id:采集配置的 ID
        :type rule_id:str
        """
        self.rule_id = rule_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.rule_id is None:
            return False
        return True


class DescribeRuleRequestV2(DescribeRuleRequest):
    pass


class DescribeBoundHostGroupsRequest(TLSRequest):
    def __init__(self, rule_id: str = None, page_number: int = None, page_size: int = None):
        self.rule_id = rule_id
        self.page_number = page_number
        self.page_size = page_size

    def check_validation(self):
        if self.rule_id is None:
            return False
        return True


class DescribeRulesRequest(TLSRequest):
    def __init__(self, project_id: str = None, project_name: str = None, iam_project_name: str = None,
                 rule_id: str = None, rule_name: str = None, topic_id: str = None, topic_name: str = None,
                 page_number: int = 1, page_size: int = 20, log_type: str = None, pause: int = None,):
        """
        :param rule_id:采集配置的 ID
        :type rule_id:str
        :param project_name: 日志项目名称
        :type project_name: str
        :param iam_project_name: IAM 项目名称
        :type iam_project_name: str
        :param rule_name:采集配置的名称
        :type rule_name:
        :param page_number: 分页查询时的页码。默认为 1
        :type page_number: int
        :param page_size: 分页大小。默认为 20，最大为 100
        :type page_size: int
        :param topic_id:日志主题 ID
        :type topic_id:str
        :param topic_name: 日志主题名称
        :type topic_name: string
        :param project_id: 日志项目 ID
        :type project_id: string
        :param log_type: 日志类型
        :type log_type: str
        :param pause: 是否暂停采集配置，0代表开启，1代表暂停
        :type pause: int
        """
        self.project_id = project_id
        self.project_name = project_name
        self.iam_project_name = iam_project_name
        self.rule_id = rule_id
        self.rule_name = rule_name
        self.topic_id = topic_id
        self.topic_name = topic_name
        self.page_number = page_number
        self.page_size = page_size
        self.log_type = log_type
        self.pause = pause


    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return True


class ApplyRuleToHostGroupsRequest(TLSRequest):
    def __init__(self, rule_id: str, host_group_ids: List[str]):
        """
        :param rule_id:采集配置的 ID
        :type rule_id:str
        :param host_group_ids:机器组id列表
        :type host_group_ids: List[str]
        """
        self.rule_id = rule_id
        self.host_group_ids = host_group_ids

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.rule_id is None:
            return False
        return True


class DeleteRuleFromHostGroupsRequest(TLSRequest):
    def __init__(self, rule_id: str, host_group_ids: List[str]):
        """
        :param rule_id:采集配置的 ID
        :type rule_id:str
        :param host_group_ids:机器组id列表
        :type host_group_ids: List[str]
        """
        self.rule_id = rule_id
        self.host_group_ids = host_group_ids

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.rule_id is None or self.host_group_ids is None:
            return False
        return True


def _serialize_alarm_receiver_headers(body):
    receiver_groups = [body.get("Receivers", [])]
    receiver_groups.extend(rule.get("ReceiverInfos", []) for rule in body.get("NoticeRules", []))
    for receivers in receiver_groups:
        for receiver in receivers:
            for header in receiver.get("GeneralWebhookHeaders", []):
                if "Key" in header:
                    header["key"] = header.pop("Key")
                if "Value" in header:
                    header["value"] = header.pop("Value")
    return body


class CreateAlarmNotifyGroupRequest(TLSRequest):
    def __init__(self, alarm_notify_group_name: str, notify_type: List[str] = None, receivers: List[Receiver] = None,
                 iam_project_name: str = None, notice_rules: List[NoticeRule] = None):
        """
        :param alarm_notify_group_name: 告警通知组名称
        :type alarm_notify_group_name: str
        :param notify_type: 告警通知的类型Trigger告警触发、Recovery告警恢复
        :type notify_type: List[str]
        :param receivers: 接收告警的IAM用户列表
        :type receivers: List[Receiver]
        :param iam_project_name: 告警组所属的 IAM 项目名称
        :type iam_project_name: str
        :param notice_rules: 告警通知组的相关配置
        :type notice_rules: List[NoticeRule]
        """
        self.alarm_notify_group_name = alarm_notify_group_name
        self.notify_type = notify_type
        self.receivers = receivers
        self.iam_project_name = iam_project_name
        self.notice_rules = notice_rules

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.alarm_notify_group_name is None:
            return False
        
        # Either (NotifyType and Receivers) or NoticeRules must be provided, but not both
        has_notify_receivers = self.notify_type is not None and self.receivers is not None
        has_notice_rules = self.notice_rules is not None
        
        if not (has_notify_receivers or has_notice_rules):
            return False
        
        if has_notify_receivers and has_notice_rules:
            return False
        
        return True

    def get_api_input(self):
        body = {ALARM_NOTIFY_GROUP_NAME: self.alarm_notify_group_name}

        if self.notify_type is not None:
            body[NOTIFY_TYPE] = self.notify_type

        if self.receivers is not None:
            body[RECEIVERS] = []
            for receiver in self.receivers:
                body[RECEIVERS].append(receiver.json())

        if self.iam_project_name is not None:
            body[IAM_PROJECT_NAME] = self.iam_project_name

        if self.notice_rules is not None:
            body['NoticeRules'] = []
            for notice_rule in self.notice_rules:
                body['NoticeRules'].append(notice_rule.json())

        return _serialize_alarm_receiver_headers(body)


class DeleteAlarmNotifyGroupRequest(TLSRequest):
    def __init__(self, alarm_notify_group_id: str):
        """
        :param alarm_notify_group_id:告警通知组 ID
        :type alarm_notify_group_id:str
        """
        self.alarm_notify_group_id = alarm_notify_group_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.alarm_notify_group_id is None:
            return False
        return True


class ModifyAlarmNotifyGroupRequest(TLSRequest):
    def __init__(self, alarm_notify_group_id: str, alarm_notify_group_name: str = None,
                 notify_type: List[str] = None, receivers: List[Receiver] = None,
                 notice_rules: List[NoticeRule] = None):
        """
        :param alarm_notify_group_id: 告警通知组 ID
        :type alarm_notify_group_id:str
        :param alarm_notify_group_name:告警通知组名称
        :type alarm_notify_group_name:str
        :param notify_type: 告警通知的类型 Trigger告警触发、Recovery告警恢复
        :type notify_type: List[str]
        :param receivers:接收告警的 IAM 用户列表
        :type receivers:List[Receiver]
        :param notice_rules: 告警通知组的相关配置
        :type notice_rules: List[NoticeRule]
        """
        self.alarm_notify_group_id = alarm_notify_group_id
        self.alarm_notify_group_name = alarm_notify_group_name
        self.notify_type = notify_type
        self.receivers = receivers
        self.notice_rules = notice_rules

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.alarm_notify_group_id is None:
            return False
        
        # Either (NotifyType and Receivers) or NoticeRules must be provided, but not both
        has_notify_receivers = self.notify_type is not None and self.receivers is not None
        has_notice_rules = self.notice_rules is not None
        
        if has_notify_receivers and has_notice_rules:
            return False
        
        return True

    def get_api_input(self):
        body = {ALARM_NOTIFY_GROUP_ID: self.alarm_notify_group_id}

        if self.alarm_notify_group_name is not None:
            body[ALARM_NOTIFY_GROUP_NAME] = self.alarm_notify_group_name
        if self.notify_type is not None:
            body[NOTIFY_TYPE] = self.notify_type
        if self.receivers is not None:
            body[RECEIVERS] = []
            for receiver in self.receivers:
                body[RECEIVERS].append(receiver.json())
        if self.notice_rules is not None:
            body['NoticeRules'] = []
            for notice_rule in self.notice_rules:
                body['NoticeRules'].append(notice_rule.json())

        return _serialize_alarm_receiver_headers(body)


class DescribeAlarmNotifyGroupsRequest(TLSRequest):
    def __init__(self, alarm_notify_group_name: str = None, alarm_notify_group_id: str = None,
                 receiver_name: str = None, page_number: int = 1, page_size: int = 20, iam_project_name: str = None,
                 group_name: str = None, notify_group_id: str = None, user_name: str = None):
        """
        :param alarm_notify_group_id: 告警通知组 ID
        :type alarm_notify_group_id: str
        :param alarm_notify_group_name: 告警通知组名称
        :type alarm_notify_group_name: str
        :param receiver_name: 接收告警的IAM用户
        :type receiver_name: str
        :param page_number: 分页查询时的页码，默认为1
        :type page_number: int
        :param page_size: 分页大小，默认为20，最大为100
        :type page_size: int
        :param iam_project_name 根据告警组所属的IAM项目名称进行筛选
        :type iam_project_name str
        """
        self.group_name = group_name
        self.notify_group_id = notify_group_id
        self.user_name = user_name
        self.alarm_notify_group_name = alarm_notify_group_name if alarm_notify_group_name is not None else group_name
        self.alarm_notify_group_id = alarm_notify_group_id if alarm_notify_group_id is not None else notify_group_id
        self.receiver_name = receiver_name if receiver_name is not None else user_name
        self.page_number = page_number
        self.page_size = page_size
        self.iam_project_name = iam_project_name

    def check_validation(self):
        return True

    def get_api_input(self):
        body = {}
        if self.alarm_notify_group_name is not None:
            body[ALARM_NOTIFY_GROUP_NAME] = self.alarm_notify_group_name
        if self.alarm_notify_group_id is not None:
            body[ALARM_NOTIFY_GROUP_ID] = self.alarm_notify_group_id
        if self.receiver_name is not None:
            body[RECEIVER_NAME] = self.receiver_name
        if self.page_number is not None:
            body[PAGE_NUMBER] = self.page_number
        if self.page_size is not None:
            body[PAGE_SIZE] = self.page_size
        if self.iam_project_name is not None:
            body[IAM_PROJECT_NAME] = self.iam_project_name
        return body


class SetAlarmRequest(TLSRequest):
    def __init__(self, alarm_name: str = None, query_request: List[QueryRequest] = None,
                 request_cycle: RequestCycle = None, condition: str = None, alarm_period: int = None,
                 alarm_notify_group: List[str] = None, status: bool = None, trigger_period: int = None,
                 user_define_msg: str = None, severity: str = None, alarm_period_detail: AlarmPeriodSetting = None,
                 join_configurations: List[JoinConfig] = None, trigger_conditions: List[TriggerCondition] = None,
                 send_resolved: bool = None):
        """
        :param project_id: 日志项目ID
        :type project_id: str
        :param alarm_name: 告警策略名称
        :type alarm_name: str
        :param query_request: 检索分析语句，可配置1~3条
        :type query_request: List[QueryRequest]
        :param request_cycle: 告警任务的执行周期
        :type request_cycle: RequestCycle
        :param condition: 告警触发条件
        :type condition: str
        :param alarm_period: 告警重复的周期
        :type alarm_period: int
        :param alarm_notify_group: 告警对应的通知列表
        :type alarm_notify_group: List[str]
        :param status: 是否开启告警策略，默认值为true
        :type status: bool
        :param trigger_period: triggerPeriod触发告警持续周期，最小值为1，最大值为10
        :type trigger_period: int
        :param user_define_msg: 告警通知的内容
        :type user_define_msg: str
        :param severity: 告警通知的级别，即告警的严重程度，支持设置为notice、warning或critical，严重程度递增，默认为notice
        :type severity: str
        :param alarm_period_detail: 告警通知发送的周期
        :type alarm_period_detail: AlarmPeriodSetting
        :param join_configurations: 告警检索分析结果集合操作的相关配置
        :type join_configurations: List[JoinConfig]
        :param trigger_conditions: 告警触发条件列表
        :type trigger_conditions: List[TriggerCondition]
        :param send_resolved: 是否发送恢复通知
        :type send_resolved: bool
        """
        self.alarm_name = alarm_name
        self.query_request = query_request
        self.request_cycle = request_cycle
        self.condition = condition
        self.alarm_period = alarm_period
        self.alarm_notify_group = alarm_notify_group
        self.status = status
        self.trigger_period = trigger_period
        self.user_define_msg = user_define_msg
        self.severity = severity
        self.alarm_period_detail = alarm_period_detail
        self.join_configurations = join_configurations
        self.trigger_conditions = trigger_conditions
        self.send_resolved = send_resolved

    def get_api_input(self):
        body = super(SetAlarmRequest, self).get_api_input()

        if self.request_cycle is not None:
            body[REQUEST_CYCLE] = self.request_cycle.json()
        if self.query_request is not None:
            body[QUERY_REQUEST] = []
            for one_query_request in self.query_request:
                body[QUERY_REQUEST].append(one_query_request.json())
        if self.alarm_period_detail is not None:
            body[ALARM_PERIOD_DETAIL] = self.alarm_period_detail.json()
        if self.join_configurations is not None:
            body[JOIN_CONFIGURATIONS] = []
            for one_join_configuration in self.join_configurations:
                body[JOIN_CONFIGURATIONS].append(one_join_configuration.json())
        if self.trigger_conditions is not None:
            body[TRIGGER_CONDITIONS] = []
            for one_trigger_condition in self.trigger_conditions:
                body[TRIGGER_CONDITIONS].append(one_trigger_condition.json())
        if self.send_resolved is not None:
            body[SEND_RESOLVED] = self.send_resolved
        return body


class CreateAlarmRequest(SetAlarmRequest):
    def __init__(self, project_id: str, alarm_name: str, query_request: List[QueryRequest], request_cycle: RequestCycle,
                 condition: str, alarm_period: int, alarm_notify_group: List[str], status: bool = True,
                 trigger_period: int = 1, user_define_msg: str = None, severity: str = "notice",
                 alarm_period_detail: AlarmPeriodSetting = None, join_configurations: List[JoinConfig] = None,
                 trigger_conditions: List[TriggerCondition] = None, send_resolved: bool = None):
        """
        :param project_id: 日志项目ID
        :type project_id: str
        :param alarm_name: 告警策略名称
        :type alarm_name: str
        :param query_request: 检索分析语句，可配置1~3条
        :type query_request: List[QueryRequest]
        :param request_cycle: 告警任务的执行周期
        :type request_cycle: RequestCycle
        :param condition: 告警触发条件
        :type condition: str
        :param alarm_period: 告警重复的周期
        :type alarm_period: int
        :param alarm_notify_group: 告警对应的通知列表
        :type alarm_notify_group: List[str]
        :param status: 是否开启告警策略，默认值为true
        :type status: bool
        :param trigger_period: triggerPeriod触发告警持续周期，最小值为1，最大值为10
        :type trigger_period: int
        :param user_define_msg: 告警通知的内容
        :type user_define_msg: str
        :param severity: 告警通知的级别，即告警的严重程度，支持设置为notice、warning或critical，严重程度递增，默认为notice
        :type severity: str
        :param alarm_period_detail: 告警通知发送的周期
        :type alarm_period_detail: AlarmPeriodSetting
        :param join_configurations: 告警检索分析结果集合操作的相关配置
        :type join_configurations: List[JoinConfig]
        :param trigger_conditions: 告警触发条件列表
        :type trigger_conditions: List[TriggerCondition]
        :param send_resolved: 是否发送恢复通知，不填该参数默认为true
        :type send_resolved: bool
        """
        super(CreateAlarmRequest, self).__init__(alarm_name, query_request, request_cycle, condition, alarm_period,
                                                 alarm_notify_group, status, trigger_period, user_define_msg, severity,
                                                 alarm_period_detail, join_configurations, trigger_conditions,
                                                 send_resolved)
        self.project_id = project_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.alarm_name is None or self.project_id is None or self.request_cycle is None or self.condition is None \
                or self.alarm_period is None or self.alarm_notify_group is None:
            return False
        return True


class DeleteAlarmRequest(TLSRequest):
    def __init__(self, alarm_id: str):
        """
        :param alarm_id:告警策略 ID
        :type alarm_id:str
        """
        self.alarm_id = alarm_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.alarm_id is None:
            return False
        return True


class ModifyAlarmRequest(SetAlarmRequest):
    def __init__(self, alarm_id: str, alarm_name: str = None, query_request: List[QueryRequest] = None,
                 request_cycle: RequestCycle = None, condition: str = None, alarm_period: int = None,
                 alarm_notify_group: List[str] = None, status: bool = None, trigger_period: int = None,
                 user_define_msg: str = None, severity: str = None, alarm_period_detail: AlarmPeriodSetting = None,
                 join_configurations: List[JoinConfig] = None, trigger_conditions: List[TriggerCondition] = None,
                 send_resolved: bool = None):
        """
        :param alarm_id: 告警策略ID
        :type alarm_id: str
        :param alarm_name: 告警策略名称
        :type alarm_name: str
        :param query_request: 检索分析语句，可配置1~3条
        :type query_request: List[QueryRequest]
        :param request_cycle: 告警任务的执行周期
        :type request_cycle: RequestCycle
        :param condition: 告警触发条件
        :type condition: str
        :param alarm_period: 告警重复的周期
        :type alarm_period: int
        :param alarm_notify_group: 告警对应的通知列表
        :type alarm_notify_group: List[str]
        :param status: 是否开启告警策略，默认值为true
        :type status: bool
        :param trigger_period: triggerPeriod触发告警持续周期，最小值为1，最大值为10
        :type trigger_period: int
        :param user_define_msg: 告警通知的内容
        :type user_define_msg: str
        :param severity: 告警通知的级别，即告警的严重程度，支持设置为notice、warning或critical，严重程度递增，默认为notice
        :type severity: str
        :param alarm_period_detail: 告警通知发送的周期
        :type alarm_period_detail: AlarmPeriodSetting
        :param join_configurations: 告警检索分析结果集合操作的相关配置
        :type join_configurations: List[JoinConfig]
        :param trigger_conditions: 告警触发条件列表
        :type trigger_conditions: List[TriggerCondition]
        :param send_resolved: 是否发送恢复通知
        :type send_resolved: bool
        """
        super(ModifyAlarmRequest, self).__init__(alarm_name, query_request, request_cycle, condition, alarm_period,
                                                 alarm_notify_group, status, trigger_period, user_define_msg, severity,
                                                 alarm_period_detail, join_configurations, trigger_conditions, send_resolved)
        self.alarm_id = alarm_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.alarm_id is None:
            return False
        return True


class DescribeAlarmsRequest(TLSRequest):
    def __init__(self, project_id: str = None, alarm_name: str = None, alarm_id: str = None, topic_name: str = None,
                 topic_id: str = None, status: bool = None, page_number: int = 1, page_size: int = 20,
                 project_name: str = None, alarm_policy_id: str = None, alarm_disabled: bool = None,
                 severity: str = None, iam_project_name: str = None):
        """
        :param project_id: 日志项目 ID，可选
        :type project_id: string
        :param iam_project_name: IAM 项目名称，可选
        :param alarm_name:告警策略名称
        :type alarm_name:str
        :param alarm_id:告警策略 ID
        :type alarm_id:str
        :param status:是否开启告警策略。默认值为 true
        :type status:bool
        :param page_number: 分页查询时的页码。默认为 1
        :type page_number: int
        :param page_size: 分页大小。默认为 20，最大为 100
        :type page_size: int
        :param topic_id:日志主题 ID
        :type topic_id:str
        :param topic_name: 日志主题名称
        :type topic_name: string
        """

        self.project_id = project_id
        self.alarm_name = alarm_name
        self.alarm_id = alarm_id
        self.topic_name = topic_name
        self.topic_id = topic_id
        self.status = status
        self.page_number = page_number
        self.page_size = page_size
        self.project_name = project_name
        self.alarm_policy_id = alarm_policy_id
        self.alarm_disabled = alarm_disabled
        self.severity = severity
        self.iam_project_name = iam_project_name

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return True

    def get_api_input(self):
        body = {}
        if self.project_id is not None:
            body[PROJECT_ID] = self.project_id
        if self.alarm_name is not None:
            body[ALARM_NAME] = self.alarm_name
        if self.alarm_id is not None:
            body[ALARM_ID] = self.alarm_id
        if self.topic_name is not None:
            body[TOPIC_NAME] = self.topic_name
        if self.topic_id is not None:
            body[TOPIC_ID] = self.topic_id
        if self.status is not None:
            body[STATUS] = self.status
        if self.page_number is not None:
            body[PAGE_NUMBER] = self.page_number
        if self.page_size is not None:
            body[PAGE_SIZE] = self.page_size
        if self.project_name is not None:
            body[PROJECT_NAME] = self.project_name
        if self.alarm_policy_id is not None:
            body[ALARM_POLICY_ID] = self.alarm_policy_id
        if self.alarm_disabled is not None:
            body[ALARM_DISABLED] = self.alarm_disabled
        if self.severity is not None:
            body[SEVERITY] = self.severity
        if self.iam_project_name is not None:
            body[IAM_PROJECT_NAME] = self.iam_project_name
        return body


class OpenKafkaConsumerRequest(TLSRequest):
    def __init__(self, topic_id: str):
        """
        :param topic_id:日志主题 ID
        :type topic_id:str
        """
        self.topic_id = topic_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None:
            return False
        return True


class CloseKafkaConsumerRequest(TLSRequest):
    def __init__(self, topic_id: str):
        """
        :param topic_id:日志主题 ID
        :type topic_id:str
        """
        self.topic_id = topic_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None:
            return False
        return True


class DescribeKafkaConsumerRequest(TLSRequest):
    def __init__(self, topic_id: str):
        """
        :param topic_id:日志主题 ID
        :type topic_id:str
        """
        self.topic_id = topic_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.topic_id is None:
            return False
        return True


class CreateConsumerGroupRequest(TLSRequest):
    def __init__(self, project_id: str, consumer_group_name: str, topic_id_list: List[str], heartbeat_ttl: int, ordered_consume: bool):
        """
        :param project_id: 日志项目ID
        :type project_id: str
        :param consumer_group_name: 消费组名称
        :type consumer_group_name: str
        :param topic_id_list: 消费者要消费的TopicID列表
        :type topic_id_list: List[str]
        :param heartbeat_ttl: 心跳TTL
        :type heartbeat_ttl: int
        :param ordered_consume: 是否按顺序消费
        :type ordered_consume: bool
        """
        self.project_id = project_id
        self.consumer_group_name = consumer_group_name
        self.topic_id_list = topic_id_list
        self.heartbeat_ttl = heartbeat_ttl
        self.ordered_consume = ordered_consume

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return (self.project_id is not None and self.consumer_group_name is not None
                and self.topic_id_list is not None and self.heartbeat_ttl is not None and self.ordered_consume is not None)

    def get_api_input(self):
        body = {PROJECT_ID_UPPERCASE: self.project_id, CONSUMER_GROUP_NAME: self.consumer_group_name,
                TOPIC_ID_LIST: self.topic_id_list, HEARTBEAT_TTL: self.heartbeat_ttl, ORDERED_CONSUME: self.ordered_consume}

        return body


class DeleteConsumerGroupRequest(TLSRequest):
    def __init__(self, project_id: str, consumer_group_name: str):
        """
        :param project_id: 日志项目ID
        :type project_id: str
        :param consumer_group_name: 消费组名称
        :type consumer_group_name: str
        """
        self.project_id = project_id
        self.consumer_group_name = consumer_group_name

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.project_id is not None and self.consumer_group_name is not None

    def get_api_input(self):
        return {PROJECT_ID_UPPERCASE: self.project_id, CONSUMER_GROUP_NAME: self.consumer_group_name}


class ModifyConsumerGroupRequest(TLSRequest):
    def __init__(self, project_id: str, consumer_group_name: str,
                 topic_id_list: List[str] = None, heartbeat_ttl: int = None, ordered_consume: bool = None):
        """
        :param project_id: 日志项目ID
        :type project_id: str
        :param consumer_group_name: 消费组名称
        :type consumer_group_name: str
        :param topic_id_list: 消费者要消费的TopicID列表
        :type topic_id_list: List[str]
        :param heartbeat_ttl: 心跳TTL
        :type heartbeat_ttl: int
        :param ordered_consume: 是否按顺序消费
        :type ordered_consume: bool
        """
        self.project_id = project_id
        self.consumer_group_name = consumer_group_name
        self.topic_id_list = topic_id_list
        self.heartbeat_ttl = heartbeat_ttl
        self.ordered_consume = ordered_consume

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.project_id is not None and self.consumer_group_name is not None

    def get_api_input(self):
        body = {PROJECT_ID_UPPERCASE: self.project_id, CONSUMER_GROUP_NAME: self.consumer_group_name}

        if self.topic_id_list is not None:
            body[TOPIC_ID_LIST] = self.topic_id_list
        if self.heartbeat_ttl is not None:
            body[HEARTBEAT_TTL] = self.heartbeat_ttl
        if self.ordered_consume is not None:
            body[ORDERED_CONSUME] = self.ordered_consume

        return body


class DescribeConsumerGroupsRequest(TLSRequest):
    def __init__(self, project_id: str = None, page_number: int = 1, page_size: int = 20, consumer_group_name: str = None,
                 project_name: str = None, topic_id: str = None, topic_name: str = None, iam_project_name: str = None):
        """
        :param project_id: 可选的日志项目 ID
        :type project_id: str
        :param page_number: 分页查询时的页码
        :type page_number: int
        :param page_size: 分页大小
        :type page_size: int
        :param consumer_group_name: 消费组名称
        :type consumer_group_name: str
        :param project_name: 日志项目名称
        :type project_name: str
        :param topic_id: 日志主题ID
        :type topic_id: str
        :param topic_name: 日志主题名称
        :type topic_name: str
        :param iam_project_name: IAM日志项目名称
        :type iam_project_name: str
        """
        self.project_id = project_id
        self.page_number = page_number
        self.page_size = page_size
        self.consumer_group_name = consumer_group_name
        self.project_name = project_name
        self.topic_id = topic_id
        self.topic_name = topic_name
        self.iam_project_name = iam_project_name

    def check_validation(self):
        """所有筛选条件均为可选，分页参数由服务端校验。"""
        return True


class ConsumerHeartbeatRequest(TLSRequest):
    def __init__(self, project_id: str, consumer_group_name: str, consumer_name: str):
        """
        :param project_id: 日志项目ID
        :type project_id: str
        :param consumer_group_name: 消费组名称
        :type consumer_group_name: str
        :param consumer_name: 消费者名称
        :type consumer_name: str
        """
        self.project_id = project_id
        self.consumer_group_name = consumer_group_name
        self.consumer_name = consumer_name

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.project_id is not None and self.consumer_group_name is not None and self.consumer_name is not None

    def get_api_input(self):
        return {PROJECT_ID_UPPERCASE: self.project_id, CONSUMER_GROUP_NAME: self.consumer_group_name,
                CONSUMER_NAME: self.consumer_name}


class ModifyCheckpointRequest(TLSRequest):
    def __init__(self, project_id: str, topic_id: str, shard_id: int, consumer_group_name: str, checkpoint: str):
        """
        :param project_id: 日志项目ID
        :type project_id: str
        :param topic_id: 日志主题ID
        :type topic_id: str
        :param shard_id: ShardID
        :type shard_id: int
        :param consumer_group_name: 消费者名称
        :type consumer_group_name: str
        :param checkpoint: 检查点
        :type checkpoint: str
        """
        self.project_id = project_id
        self.topic_id = topic_id
        self.shard_id = shard_id
        self.consumer_group_name = consumer_group_name
        self.checkpoint = checkpoint

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return (self.project_id is not None and self.topic_id is not None and self.shard_id is not None
                and self.consumer_group_name is not None and self.checkpoint is not None)

    def get_api_input(self):
        return {PROJECT_ID_UPPERCASE: self.project_id, TOPIC_ID_UPPERCASE: self.topic_id,
                SHARD_ID_UPPERCASE: self.shard_id, CONSUMER_GROUP_NAME: self.consumer_group_name,
                CHECKPOINT: self.checkpoint}


class ResetCheckpointRequest(TLSRequest):
    def __init__(self, project_id: str, consumer_group_name: str, position: str):
        """
        :param project_id: 日志项目ID
        :type project_id: str
        :param consumer_group_name: 消费者名称
        :type consumer_group_name: str
        :param position: 消费位点
        :type position: str
        """
        self.project_id = project_id
        self.consumer_group_name = consumer_group_name
        self.position = position

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.project_id is not None and self.consumer_group_name is not None and self.position is not None

    def get_api_input(self):
        return {PROJECT_ID_UPPERCASE: self.project_id, CONSUMER_GROUP_NAME: self.consumer_group_name, POSITION: self.position}


class DescribeCheckpointRequest(TLSRequest):
    def __init__(self, project_id: str, topic_id: str, shard_id: int, consumer_group_name: str):
        """
        :param project_id: 日志项目ID
        :param topic_id: 日志主题ID
        :param shard_id: ShardID
        :param consumer_group_name: 消费组名称
        """
        self.project_id = project_id
        self.topic_id = topic_id
        self.shard_id = shard_id
        self.consumer_group_name = consumer_group_name

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return (self.project_id is not None and self.topic_id is not None and self.shard_id is not None
                and self.consumer_group_name is not None)

    def get_api_input(self):
        params = {PROJECT_ID: self.project_id, TOPIC_ID: self.topic_id,
                  SHARD_ID: self.shard_id}
        body = {CONSUMER_GROUP_NAME: self.consumer_group_name}

        return {PARAMS: params, BODY: body}


class AddTagsToResourceRequest(TLSRequest):
    def __init__(self, resource_type: str, resources_list: List[str], tags: List[TagInfo]):
        """
        :param resource_type: 资源类型，支持设置为project或topic
        :type resource_type: str
        :param resources_list: 资源列表，即日志项目或日志主题的ID列表
        :type resources_list: List[str]
        :param tags: 需要绑定的标签键和标签值数组对象
        :type tags: List[TagInfo]
        """
        self.resource_type = resource_type
        self.resources_list = resources_list
        self.tags = tags

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.resource_type is not None and self.resources_list is not None and self.tags is not None

    def get_api_input(self):
        body = {RESOURCE_TYPE: self.resource_type, RESOURCES_LIST: self.resources_list, TAGS: []}

        for tag in self.tags:
            body[TAGS].append(tag.json())

        return body


class RemoveTagsFromResourceRequest(TLSRequest):
    def __init__(self, resource_type: str, resources_list: List[str], tag_key_list: List[str]):
        """
        :param resource_type: 资源类型，支持设置为project或topic
        :type resource_type: str
        :param resources_list: 资源列表，即日志项目或日志主题的ID列表
        :type resources_list: List[str]
        :param tag_key_list: 待解绑的资源标签键列表
        :type tag_key_list: List[str]
        """
        self.resource_type = resource_type
        self.resources_list = resources_list
        self.tag_key_list = tag_key_list

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.resource_type is not None and self.resources_list is not None and self.tag_key_list is not None


class TagResourcesRequest(TLSRequest):
    def __init__(self, resource_type: str, resources_ids: List[str], tags: List[TagInfo]):
        """
        :param resource_type: 资源类型，支持设置为：project：日志项目；topic：日志主题
        :type resource_type: str
        :param resources_ids: 资源列表，即日志项目或日志主题的 ID 列表。支持一次传入多个资源 ID，最多同时传入 50 个资源 ID。
        :type resources_ids: List[str]
        :param tags: 需要绑定的标签键和标签值数组对象
        :type tags: List[TagInfo]
        """
        self.resource_type = resource_type
        self.resources_ids = resources_ids
        self.tags = tags

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return (self.resource_type is not None and
                self.resources_ids is not None and
                self.tags is not None)

    def get_api_input(self):
        body = {RESOURCE_TYPE: self.resource_type, RESOURCES_IDS: self.resources_ids, TAGS: []}

        for tag in self.tags:
            body[TAGS].append(tag.json())

        return body


class UntagResourcesRequest(TLSRequest):
    def __init__(self, resource_type: str, resources_ids: List[str], tag_keys: List[str]):
        """
        :param resource_type: 资源类型，支持设置为：project：日志项目；topic：日志主题
        :type resource_type: str
        :param resources_ids: 资源列表，即日志项目或日志主题的 ID 列表。支持一次传入多个资源 ID，最多同时传入 50 个资源 ID。
        :type resources_ids: List[str]
        :param tag_keys: 待解绑的资源标签键列表。支持一次传入多个标签键，多个标签键间用英文逗号（,）分隔。最多同时传入 20 个标签键。
        :type tag_keys: List[str]
        """
        self.resource_type = resource_type
        self.resources_ids = resources_ids
        self.tag_keys = tag_keys

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return (self.resource_type is not None and
                self.resources_ids is not None and
                self.tag_keys is not None)

class CreateImportTaskRequest(TLSRequest):
    def __init__(self, topic_id: str, task_name: str, source_type: str, import_source_info: ImportSourceInfo,
                 target_info: TargetInfo, project_id: str = None, description: str = None):
        """
        :param topic_id: 日志主题ID
        :type topic_id: str
        :param task_name: 导入任务名称
        :type task_name: str
        :param source_type: 导入任务源类型:tos、kafka
        :type source_type: str
        :param import_source_info: 导入任务源信息
        :type import_source_info: ImportSourceInfo
        :param target_info: 导入任务目标信息
        :type target_info: TargetInfo
        :param project_id: 日志项目ID
        :type project_id: str
        :param description: 导入任务描述
        :type description: str
        """
        self.project_id = project_id
        self.topic_id = topic_id
        self.task_name = task_name
        self.source_type = source_type
        self.import_source_info = import_source_info
        self.target_info = target_info
        self.description = description

    def get_api_input(self):
        body = super(CreateImportTaskRequest, self).get_api_input()
        body.pop(PROJECT_ID, None)
        if self.project_id is not None:
            body[PROJECT_ID_UPPERCASE] = self.project_id
        del body[TOPIC_ID]
        body[TOPIC_ID_UPPERCASE] = self.topic_id
        if self.import_source_info is not None:
            body[IMPORT_SOURCE_INFO] = self.import_source_info.json()

        if self.target_info is not None:
            body[TARGET_INFO] = self.target_info.json()

        return body

class DeleteImportTaskRequest(TLSRequest):
    def __init__(self, task_id: str):
        """
        :param task_id: 导入任务ID
        :type task_id: str
        """
        self.task_id = task_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.task_id is None:
            return False
        if isinstance(self.task_id, str):
            return bool(self.task_id.strip())
        return True

class ModifyImportTaskRequest(CreateImportTaskRequest):
    def __init__(self, task_id: str, status: int, topic_id: str, task_name: str, source_type: str, import_source_info: ImportSourceInfo,
                 target_info: TargetInfo, project_id: str = None, description: str = None):
        """
        :param task_id: 导入任务ID
        :type task_id: str
        :param status: 导入任务状态:0：导入中。1：导入完成。2：导入异常。3：停止中。4：已停止。5：重启中。
        :type status: int
        :param topic_id: 日志主题ID
        :type topic_id: str
        :param task_name: 导入任务名称
        :type task_name: str
        :param source_type: 导入任务源类型:tos、kafka
        :type source_type: str
        :param import_source_info: 导入任务源信息
        :type import_source_info: ImportSourceInfo
        :param target_info: 导入任务目标信息
        :type target_info: TargetInfo
        :param project_id: 日志项目ID
        :type project_id: str
        :param description: 导入任务描述
        :type description: str
        """
        super(ModifyImportTaskRequest, self).__init__(topic_id, task_name, source_type, import_source_info, target_info, project_id, description)
        self.task_id = task_id
        self.status = status

    def get_api_input(self):
        body = super(ModifyImportTaskRequest, self).get_api_input()
        body[TASK_ID] = self.task_id
        body[STATUS] = self.status
        return body

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return (self.task_id is not None and
                self.status is not None and
                self.topic_id is not None and
                self.task_name is not None and
                self.source_type is not None and
                self.import_source_info is not None and
                self.target_info is not None)

class DescribeImportTaskRequest(TLSRequest):
    def __init__(self, task_id: str):
        """
        :param task_id: 导入任务ID
        :type task_id: str
        """
        self.task_id = task_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.task_id is not None

class DescribeImportTasksRequest(TLSRequest):
    def __init__(self, task_id: str = None, task_name: str = None, project_id: str = None, project_name: str = None,
                 iam_project_name: str = None, topic_id: str = None, topic_name: str = None,page_number: int = 1,
                 page_size: int = 20, source_type: str = None, status: int = None):
        """
        :param task_id: 导入任务ID
        :type task_id: str
        :param task_name: 导入任务名称
        :type task_name: str
        :param project_id: 日志项目ID
        :type project_id: str
        :param project_name: 日志项目名称
        :type project_name: str
        :param iam_project_name: 日志项目名称（IAM）
        :type iam_project_name: str
        :param topic_id: 日志主题ID
        :type topic_id: str
        :param topic_name: 日志主题名称
        :type topic_name: str
        :param page_number: 分页查询时的页码。默认为 1，即从第一页数据开始返回。
        :type page_number: int
        :param page_size: 分页大小。默认为 20，最大为 100。
        :type page_size: int
        :param source_type: 导入任务源类型:tos、kafka
        :type source_type: str
        :param status: 导入任务状态:0：导入中。1：导入完成。2：导入异常。3：停止中。4：已停止。5：重启中。
        :type status: int
        """
        self.task_id = task_id
        self.task_name = task_name
        self.project_id = project_id
        self.project_name = project_name
        self.iam_project_name = iam_project_name
        self.topic_id = topic_id
        self.topic_name = topic_name
        self.page_number = page_number
        self.page_size = page_size
        self.source_type = source_type
        self.status = status


class CreateShipperRequest(TLSRequest):
    def __init__(self, topic_id: str, shipper_name: str, shipper_type: str, content_info: ContentInfo,
                 tos_shipper_info: TosShipperInfo = None, kafka_shipper_info: KafkaShipperInfo = None,
                 shipper_start_time: int = None, shipper_end_time: int = None, role_trn: str = None, service_trn: str = None):
        """
        :param topic_id: 日志主题ID
        :type topic_id: str
        :param shipper_name: 投递配置名称
        :type shipper_name: str
        :param shipper_type: 投递类型: tos、kafka
        :type shipper_type: str
        :param content_info: 日志内容的投递格式配置
        :type content_info: ContentInfo
        :param tos_shipper_info: 投递到TOS的相关配置
        :type tos_shipper_info: TosShipperInfo, optional
        :param kafka_shipper_info: 投递到Kafka的相关配置
        :type kafka_shipper_info: KafkaShipperInfo, optional
        :param shipper_start_time: 投递开始时间，毫秒时间戳
        :type shipper_start_time: int, optional
        :param shipper_end_time: 投递结束时间，毫秒时间戳
        :type shipper_end_time: int, optional
        :param role_trn: 自定义角色的Trn
        :type role_trn: str, optional
        :param service_trn: 服务信任角色的Trn
        :type service_trn: str, optional
        """
        self.topic_id = topic_id
        self.shipper_name = shipper_name
        self.shipper_type = shipper_type
        self.content_info = content_info
        self.tos_shipper_info = tos_shipper_info
        self.kafka_shipper_info = kafka_shipper_info
        self.shipper_start_time = shipper_start_time
        self.shipper_end_time = shipper_end_time
        self.role_trn = role_trn
        self.service_trn = service_trn

    def get_api_input(self):
        api_input = super(CreateShipperRequest, self).get_api_input()
        api_input[CONTENT_INFO] = self.content_info.json()
        if self.tos_shipper_info:
            api_input[TOS_SHIPPER_INFO] = self.tos_shipper_info.json()
        if self.kafka_shipper_info:
            api_input[KAFKA_SHIPPER_INFO] = self.kafka_shipper_info.json()
        return api_input


class DeleteShipperRequest(TLSRequest):
    def __init__(self, shipper_id: str):
        """
        :param shipper_id: 投递配置ID
        :type shipper_id: str
        """
        self.shipper_id = shipper_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.shipper_id is not None


class ModifyShipperRequest(TLSRequest):
    def __init__(self, shipper_id: str, shipper_name: str = None, shipper_type: str = None,
                 content_info: ContentInfo = None, tos_shipper_info: TosShipperInfo = None,
                 kafka_shipper_info: KafkaShipperInfo = None, status: bool = None,
                 shipper_start_time: int = None, shipper_end_time: int = None,
                 role_trn: str = None, service_trn: str = None):
        """
        :param shipper_id: 投递配置ID
        :type shipper_id: str
        :param shipper_name: 投递配置名称
        :type shipper_name: str, optional
        :param shipper_type: 投递类型: tos、kafka
        :type shipper_type: str, optional
        :param content_info: 日志内容的投递格式配置
        :type content_info: ContentInfo, optional
        :param tos_shipper_info: 投递到TOS的相关配置
        :type tos_shipper_info: TosShipperInfo, optional
        :param kafka_shipper_info: 投递到Kafka的相关配置
        :type kafka_shipper_info: KafkaShipperInfo, optional
        :param status: 是否开启投递配置
        :type status: bool, optional
        :param shipper_start_time: 投递开始时间，毫秒时间戳
        :type shipper_start_time: int, optional
        :param shipper_end_time: 投递结束时间，毫秒时间戳
        :type shipper_end_time: int, optional
        :param role_trn: 自定义角色的Trn
        :type role_trn: str, optional
        :param service_trn: 服务信任角色的Trn
        :type service_trn: str, optional
        """
        self.shipper_id = shipper_id
        self.shipper_name = shipper_name
        self.shipper_type = shipper_type
        self.content_info = content_info
        self.tos_shipper_info = tos_shipper_info
        self.kafka_shipper_info = kafka_shipper_info
        self.status = status
        self.shipper_start_time = shipper_start_time
        self.shipper_end_time = shipper_end_time
        self.role_trn = role_trn
        self.service_trn = service_trn

    def get_api_input(self):
        api_input = super(ModifyShipperRequest, self).get_api_input()
        if self.content_info:
            api_input[CONTENT_INFO] = self.content_info.json()
        if self.tos_shipper_info:
            api_input[TOS_SHIPPER_INFO] = self.tos_shipper_info.json()
        if self.kafka_shipper_info:
            api_input[KAFKA_SHIPPER_INFO] = self.kafka_shipper_info.json()
        return api_input

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.shipper_id is not None


class DescribeShipperRequest(TLSRequest):
    def __init__(self, shipper_id: str):
        """
        :param shipper_id: 投递配置ID
        :type shipper_id: str
        """
        self.shipper_id = shipper_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.shipper_id is not None


class DescribeShippersRequest(TLSRequest):
    def __init__(self, project_id: str = None, project_name: str = None, iam_project_name: str = None,
                 shipper_id: str = None, shipper_name: str = None, topic_id: str = None,
                 topic_name: str = None, shipper_type: str = None, page_number: int = 1, page_size: int = 20):
        """
        :param project_id: 日志项目ID
        :type project_id: str, optional
        :param project_name: 日志项目名称
        :type project_name: str, optional
        :param iam_project_name: IAM项目名称
        :type iam_project_name: str, optional
        :param shipper_id: 投递配置ID
        :type shipper_id: str, optional
        :param shipper_name: 投递配置名称
        :type shipper_name: str, optional
        :param topic_id: 日志主题ID
        :type topic_id: str, optional
        :param topic_name: 日志主题名称
        :type topic_name: str, optional
        :param shipper_type: 投递类型: tos、kafka
        :type shipper_type: str, optional
        :param page_number: 分页查询时的页码
        :type page_number: int, optional
        :param page_size: 分页大小
        :type page_size: int, optional
        """
        self.project_id = project_id
        self.project_name = project_name
        self.iam_project_name = iam_project_name
        self.shipper_id = shipper_id
        self.shipper_name = shipper_name
        self.topic_id = topic_id
        self.topic_name = topic_name
        self.shipper_type = shipper_type
        self.page_number = page_number
        self.page_size = page_size


_ETL_TARGET_REQUIRED_FIELDS = (
    (TARGET_ALIAS, "alias"), (TARGET_TOPIC_ID, "topic_id"), (TARGET_REGION, "region"),
)
_ETL_TARGET_REQUEST_FIELDS = _ETL_TARGET_REQUIRED_FIELDS + (
    (TARGET_ROLE_TRN, "role_trn"), ("ServiceTrn", "service_trn"), ("ProxyPoint", "proxy_point"),
    ("Endpoint", "endpoint"), ("EnableMedia", "enable_media"),
)


def _etl_target_request_body(resource):
    source = resource if isinstance(resource, dict) else resource.json()
    body = {}
    for wire_key, attribute in _ETL_TARGET_REQUEST_FIELDS:
        value = source.get(wire_key, source.get(attribute))
        if value is not None:
            body[wire_key] = value
    return body


class ModifyETLTaskRequest(TLSRequest):
    def __init__(self, task_id: str, name: str = None, description: str = None,
                 script: str = None, target_resources: List = None):
        """\
        :param task_id: 加工任务 ID
        :type task_id: str
        :param name: 加工任务名称
        :type name: str, optional
        :param description: 数据加工任务的描述信息
        :type description: str, optional
        :param script: 加工规则
        :type script: str, optional
        :param target_resources: 输出目标，可使用 TargetResource、查询返回的 TargetResourceInfo 或字典
        :type target_resources: list, optional
        """
        self.task_id = task_id
        self.name = name
        self.description = description
        self.script = script
        self.target_resources = target_resources

    def check_validation(self):
        """\
        :return: 参数是否合法
        :rtype: bool
        """
        return self.task_id is not None

    def get_api_input(self):
        body = super(ModifyETLTaskRequest, self).get_api_input()

        if self.target_resources is not None:
            body[ETL_TARGET_RESOURCES] = [_etl_target_request_body(resource) for resource in self.target_resources]

        return body


class DescribeETLTaskRequest(TLSRequest):
    def __init__(self, task_id: str):
        """\
        :param task_id: 待查询的加工任务 ID
        :type task_id: str
        """
        self.task_id = task_id

    def check_validation(self):
        """\
        :return: 参数是否合法
        :rtype: bool
        """
        if self.task_id is None:
            return False
        return True


class DescribeETLTasksRequest(TLSRequest):
    def __init__(
            self,
            project_id: str = None,
            project_name: str = None,
            source_topic_id: str = None,
            source_topic_name: str = None,
            task_id: str = None,
            task_name: str = None,
            status: str = None,
            iam_project_name: str = None,
            page_number: int = 1,
            page_size: int = 20):
        """\
        :param project_id: 日志项目 ID
        :type project_id: str, optional
        :param project_name: 日志项目名称
        :type project_name: str, optional
        :param source_topic_id: 源日志主题 ID
        :type source_topic_id: str, optional
        :param source_topic_name: 源日志主题名称
        :type source_topic_name: str, optional
        :param task_id: 加工任务 ID
        :type task_id: str, optional
        :param task_name: 加工任务名称
        :type task_name: str, optional
        :param status: 加工任务状态
        :type status: str, optional
        :param iam_project_name: IAM 项目名称
        :type iam_project_name: str, optional
        :param page_number: 分页页码，从 1 开始
        :type page_number: int, optional
        :param page_size: 分页大小，默认为 20，最大 100
        :type page_size: int, optional
        """
        self.project_id = project_id
        self.project_name = project_name
        self.source_topic_id = source_topic_id
        self.source_topic_name = source_topic_name
        self.task_id = task_id
        self.task_name = task_name
        self.status = status
        self.iam_project_name = iam_project_name
        self.page_number = page_number
        self.page_size = page_size

    def check_validation(self):
        """\
        :return: 参数是否合法
        :rtype: bool
        """
        return True


class CancelDownloadTaskRequest(TLSRequest):
    def __init__(self, task_id: str):
        """
        :param task_id: 下载任务 ID
        :type task_id: str
        """
        self.task_id = task_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.task_id is not None


class DescribeScheduleSqlTaskRequest(TLSRequest):
    def __init__(self, task_id: str):
        """
        :param task_id: 定时 SQL 分析任务 ID
        :type task_id: str
        """
        self.task_id = task_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.task_id is not None


class DeleteScheduleSqlTaskRequest(TLSRequest):
    def __init__(self, task_id: str):
        """
        :param task_id: 定时SQL分析任务的ID
        :type task_id: str
        """
        self.task_id = task_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.task_id is not None


class DeleteETLTaskRequest(TLSRequest):
    def __init__(self, task_id: str):
        """
        :param task_id: 待删除的加工任务的 ID
        :type task_id: str
        """
        self.task_id = task_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.task_id is not None

class CreateTraceInstanceRequest(TLSRequest):
    def __init__(self, project_id: str, trace_instance_name: str, description: str = None,
                 backend_config: 'BackendConfig' = None):
        """
        :param project_id: 日志主题所属的日志项目uuid
        :type project_id: str
        :param trace_instance_name: Trace实例名称:同一个日志项目下，日志主题名称不可重复;
                                   只能包括小写字母、数字、中文和短划线（-）;
                                   必须以小写字母、中文或者数字开头和结尾;长度为3~30字符
        :type trace_instance_name: str
        :param description: Trace实例描述信息：不支持<>、'、、；长度为0-64个字符
        :type description: str
        :param backend_config: Trace 实例的后端存储配置
        :type backend_config: BackendConfig
        """
        self.project_id = project_id
        self.trace_instance_name = trace_instance_name
        self.description = description
        self.backend_config = backend_config

    def set_backend_config(self, backend_config: 'BackendConfig'):
        self.backend_config = backend_config

    def get_backend_config(self):
        return self.backend_config

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.project_id is not None and self.trace_instance_name is not None

    def get_api_input(self):
        body = super(CreateTraceInstanceRequest, self).get_api_input()
        if self.backend_config is not None:
            body[BACKEND_CONFIG] = self.backend_config.json()
        return body


class DeleteTraceInstanceRequest(TLSRequest):
    def __init__(self, trace_instance_id: str):
        """
        :param trace_instance_id: Trace实例 ID
        :type trace_instance_id: str
        """
        self.trace_instance_id = trace_instance_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.trace_instance_id is not None


class ModifyTraceInstanceRequest(TLSRequest):
    def __init__(self, trace_instance_id: str, description: str = None,
                 backend_config: 'BackendConfig' = None):
        """
        :param trace_instance_id: Trace实例 ID
        :type trace_instance_id: str
        :param description: Trace实例描述信息：不支持<>、'、、；长度为0-64个字符
        :type description: str
        :param backend_config: Trace 实例的后端存储配置
        :type backend_config: BackendConfig
        """
        self.trace_instance_id = trace_instance_id
        self.description = description
        self.backend_config = backend_config

    def set_backend_config(self, backend_config: 'BackendConfig'):
        self.backend_config = backend_config

    def get_backend_config(self):
        return self.backend_config

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.trace_instance_id is not None

    def get_api_input(self):
        body = super(ModifyTraceInstanceRequest, self).get_api_input()
        if self.backend_config is not None:
            body[BACKEND_CONFIG] = self.backend_config.json()
        return body


class DescribeTraceInstanceRequest(TLSRequest):
    def __init__(self, trace_instance_id: str):
        """
        :param trace_instance_id: Trace实例 ID
        :type trace_instance_id: str
        """
        self.trace_instance_id = trace_instance_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.trace_instance_id is not None


class DescribeTraceInstancesRequest(TLSRequest):
    def __init__(self, page_number: int = 1, page_size: int = 20, trace_instance_name: str = None,
                 trace_instance_id: str = None, project_id: str = None, project_name: str = None,
                 status: str = None, iam_project_name: str = None, cs_account_channel: str = None):
        """
        :param page_number: 分页，默认从1开始
        :type page_number: int
        :param page_size: 分页大小限制，默认为20，最大为100
        :type page_size: int
        :param trace_instance_name: Trace实例名称，作为模糊查询使用。TraceInstanceName和TraceInstanceId只能提供一个
        :type trace_instance_name: str
        :param trace_instance_id: Trace实例ID，作为模糊查询使用
        :type trace_instance_id: str
        :param project_id: 日志项目ID
        :type project_id: str
        :param project_name: 日志项目名称
        :type project_name: str
        :param status: Trace实例的状态
        :type status: str
        :param iam_project_name: IAM日志项目名称
        :type iam_project_name: str
        :param cs_account_channel: 客服账号渠道
        :type cs_account_channel: str
        """
        self.page_number = page_number
        self.page_size = page_size
        self.trace_instance_name = trace_instance_name
        self.trace_instance_id = trace_instance_id
        self.project_id = project_id
        self.project_name = project_name
        self.status = status
        self.iam_project_name = iam_project_name
        self.cs_account_channel = cs_account_channel

    def set_cs_account_channel(self, cs_account_channel: str):
        self.cs_account_channel = cs_account_channel

    def get_cs_account_channel(self):
        return self.cs_account_channel

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return True


class GetAccountStatusRequest(TLSRequest):
    def __init__(self):
        """
        GetAccountStatus 请求参数定义
        """
        pass

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return True


class DescribeTraceRequest(TLSRequest):
    def __init__(self, trace_id: str, trace_instance_id: str):
        """
        :param trace_id: Trace ID
        :type trace_id: str
        :param trace_instance_id: Trace 实例 ID
        :type trace_instance_id: str
        """
        self.trace_id = trace_id
        self.trace_instance_id = trace_instance_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.trace_id is not None and self.trace_instance_id is not None


class SearchTracesRequest(TLSRequest):
    def __init__(self, trace_instance_id: str, query: dict = None):
        """
        :param trace_instance_id: Trace 实例 ID
        :type trace_instance_id: str
        :param query: 查询条件，包含分页、过滤等信息
        :type query: dict
        """
        self.trace_instance_id = trace_instance_id
        # 始终使用字典表示查询条件，便于在请求体中直接序列化
        self.query = query or {}

    def get_api_input(self):
        body = super(SearchTracesRequest, self).get_api_input()
        body[QUERY] = {LIMIT: 10, **self.query}
        return body

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.trace_instance_id is not None


class ModifyAlarmWebhookIntegrationRequest(TLSRequest):
    def __init__(self, webhook_id: str, webhook_name: str, webhook_type: str,
                 webhook_url: str, webhook_method: str = None,
                 webhook_headers: List['GeneralWebhookHeaderKV'] = None,
                 webhook_secret: str = None):
        """
        :param webhook_id: 告警 Webhook 集成配置 ID
        :type webhook_id: str
        :param webhook_name: Webhook 集成配置名称
        :type webhook_name: str
        :param webhook_type: Webhook 类型。GeneralWebhook：自定义 Webhook；Lark：飞书；DingTalk：钉钉；WeChat：企业微信
        :type webhook_type: str
        :param webhook_url: Webhook 请求地址
        :type webhook_url: str
        :param webhook_method: 自定义 Webhook 请求方法，仅支持 POST、PUT
        :type webhook_method: str
        :param webhook_headers: 自定义 Webhook 的请求头，WebhookType 为 GeneralWebhook 时必填
        :type webhook_headers: List[GeneralWebhookHeaderKV]
        :param webhook_secret: Webhook 加密密钥
        :type webhook_secret: str
        """
        self.webhook_id = webhook_id
        self.webhook_name = webhook_name
        self.webhook_type = webhook_type
        self.webhook_url = webhook_url
        self.webhook_method = webhook_method
        self.webhook_headers = webhook_headers
        self.webhook_secret = webhook_secret

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if not self.webhook_id or not self.webhook_name or not self.webhook_type or not self.webhook_url:
            return False

        # 当 WebhookType 为 GeneralWebhook 时，WebhookMethod 和 WebhookHeaders 必填
        if self.webhook_type == "GeneralWebhook":
            if not self.webhook_method or not self.webhook_headers:
                return False

        return True

    def get_api_input(self):
        body = super(ModifyAlarmWebhookIntegrationRequest, self).get_api_input()

        # 适配字段命名：WebhookId -> WebhookID
        if "WebhookId" in body:
            body[WEBHOOK_ID] = body.pop("WebhookId")

        if self.webhook_headers is not None:
            body[WEBHOOK_HEADERS] = []
            for header in self.webhook_headers:
                header_dict = {}
                if header.key is not None:
                    header_dict["key"] = header.key
                if header.value is not None:
                    header_dict["value"] = header.value
                body[WEBHOOK_HEADERS].append(header_dict)

        return body


class CreateAlarmWebhookIntegrationRequest(TLSRequest):
    def __init__(self, webhook_name: str, webhook_type: str, webhook_url: str,
                 webhook_method: str = None, webhook_headers: List['GeneralWebhookHeaderKV'] = None,
                 webhook_secret: str = None):
        """
        :param webhook_name: Webhook 集成配置名称。命名规则请参考资源命名规则
        :type webhook_name: str
        :param webhook_type: Webhook 类型。GeneralWebhook：自定义 Webhook 地址。
                             Lark：飞书。DingTalk：钉钉。WeChat：企业微信
        :type webhook_type: str
        :param webhook_url: Webhook 请求地址
        :type webhook_url: str
        :param webhook_method: 自定义 Webhook 请求方法，仅支持 POST、PUT
        :type webhook_method: str
        :param webhook_headers: 自定义 Webhook 的请求头。
                                设置 WebhookType 为 GeneralWebhook 时，必填
        :type webhook_headers: List[GeneralWebhookHeaderKV]
        :param webhook_secret: Webhook 加密密钥。
                               设置 WebhookType 为 Lark，且在飞书机器人中设置安全设置为签名校验时，
                               需在此处输入飞书机器人的签名密钥。
                               设置 WebhookType 为 DingTalk，且在钉钉机器人中设置了签名值时，
                               需在此处输入钉钉机器人的签名值
        :type webhook_secret: str
        """
        self.webhook_name = webhook_name
        self.webhook_type = webhook_type
        self.webhook_url = webhook_url
        self.webhook_method = webhook_method
        self.webhook_headers = webhook_headers
        self.webhook_secret = webhook_secret

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if not self.webhook_name or not self.webhook_type or not self.webhook_url:
            return False

        # 当 WebhookType 为 GeneralWebhook 时，WebhookMethod 和 WebhookHeaders 必填
        if self.webhook_type == "GeneralWebhook":
            if not self.webhook_method or not self.webhook_headers:
                return False

        return True

    def get_api_input(self):
        body = super(CreateAlarmWebhookIntegrationRequest, self).get_api_input()

        if self.webhook_headers is not None:
            body[WEBHOOK_HEADERS] = []
            for header in self.webhook_headers:
                header_dict = {}
                if header.key is not None:
                    header_dict["key"] = header.key
                if header.value is not None:
                    header_dict["value"] = header.value
                body[WEBHOOK_HEADERS].append(header_dict)

        return body


class DeleteAlarmWebhookIntegrationRequest(TLSRequest):
    def __init__(self, webhook_id: str):
        """
        :param webhook_id: 告警 Webhook 集成配置的 ID
        :type webhook_id: str
        """
        self.webhook_id = webhook_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.webhook_id is not None

    def get_api_input(self):
        body = super(DeleteAlarmWebhookIntegrationRequest, self).get_api_input()
        # 适配字段命名：WebhookId -> WebhookID
        if "WebhookId" in body:
            body[WEBHOOK_ID] = body.pop("WebhookId")
        return body



class DeleteAlarmContentTemplateRequest(TLSRequest):
    def __init__(self, alarm_content_template_id: str):
        """
        :param alarm_content_template_id: 告警通知内容模板的 ID
        :type alarm_content_template_id: str
        """
        self.alarm_content_template_id = alarm_content_template_id

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.alarm_content_template_id is not None


class ModifyAlarmContentTemplateRequest(TLSRequest):
    def __init__(
            self,
            alarm_content_template_id: str,
            alarm_content_template_name: str,
            ding_talk_content_template: "DingTalkContentTemplateInfo" = None,
            email_content_template: "EmailContentTemplateInfo" = None,
            lark_content_template: "LarkContentTemplateInfo" = None,
            sms_content_template: "SmsContentTemplateInfo" = None,
            vms_content_template: "VmsContentTemplateInfo" = None,
            we_chat_content_template: "WeChatContentTemplateInfo" = None,
            webhook_content_template: "WebhookContentTemplateInfo" = None,
            need_valid_content: bool = None,
            ding_talk: "DingTalkContentTemplateInfo" = None,
            email: "EmailContentTemplateInfo" = None,
            lark: "LarkContentTemplateInfo" = None,
            sms: "SmsContentTemplateInfo" = None,
            vms: "VmsContentTemplateInfo" = None,
            we_chat: "WeChatContentTemplateInfo" = None,
            webhook: "WebhookContentTemplateInfo" = None,
    ):
        """修改告警通知内容模板

        :param alarm_content_template_id: 告警通知内容模板 ID
        :param alarm_content_template_name: 告警通知内容模板名称
        :param ding_talk_content_template: 钉钉通知内容模板（兼容旧命名）
        :param email_content_template: 邮件通知内容模板（兼容旧命名）
        :param lark_content_template: 飞书通知内容模板（兼容旧命名）
        :param sms_content_template: 短信通知内容模板（兼容旧命名）
        :param vms_content_template: 语音通知内容模板（兼容旧命名）
        :param we_chat_content_template: 企业微信通知内容模板（兼容旧命名）
        :param webhook_content_template: 自定义 Webhook 通知内容模板（兼容旧命名）
        :param need_valid_content: 是否需要校验内容模板
        :param ding_talk: 钉钉通知内容模板，对应服务端 DingTalk 字段
        :param email: 邮件通知内容模板，对应服务端 Email 字段
        :param lark: 飞书通知内容模板，对应服务端 Lark 字段
        :param sms: 短信通知内容模板，对应服务端 Sms 字段
        :param vms: 语音通知内容模板，对应服务端 Vms 字段
        :param we_chat: 企业微信通知内容模板，对应服务端 WeChat 字段
        :param webhook: 自定义 Webhook 通知内容模板，对应服务端 Webhook 字段
        """
        self.alarm_content_template_id = alarm_content_template_id
        self.alarm_content_template_name = alarm_content_template_name
        # 短别名优先；若未提供则回落到旧命名，保证两种入参均可工作
        self.ding_talk_content_template = ding_talk if ding_talk is not None else ding_talk_content_template
        self.email_content_template = email if email is not None else email_content_template
        self.lark_content_template = lark if lark is not None else lark_content_template
        self.sms_content_template = sms if sms is not None else sms_content_template
        self.vms_content_template = vms if vms is not None else vms_content_template
        self.we_chat_content_template = we_chat if we_chat is not None else we_chat_content_template
        self.webhook_content_template = webhook if webhook is not None else webhook_content_template
        self.need_valid_content = need_valid_content

    def set_ding_talk(self, ding_talk: "DingTalkContentTemplateInfo"):
        self.ding_talk_content_template = ding_talk

    def get_ding_talk(self):
        return self.ding_talk_content_template

    def set_email(self, email: "EmailContentTemplateInfo"):
        self.email_content_template = email

    def get_email(self):
        return self.email_content_template

    def set_lark(self, lark: "LarkContentTemplateInfo"):
        self.lark_content_template = lark

    def get_lark(self):
        return self.lark_content_template

    def set_sms(self, sms: "SmsContentTemplateInfo"):
        self.sms_content_template = sms

    def get_sms(self):
        return self.sms_content_template

    def set_vms(self, vms: "VmsContentTemplateInfo"):
        self.vms_content_template = vms

    def get_vms(self):
        return self.vms_content_template

    def set_we_chat(self, we_chat: "WeChatContentTemplateInfo"):
        self.we_chat_content_template = we_chat

    def get_we_chat(self):
        return self.we_chat_content_template

    def set_webhook(self, webhook: "WebhookContentTemplateInfo"):
        self.webhook_content_template = webhook

    def get_webhook(self):
        return self.webhook_content_template

    def check_validation(self):
        """校验必填参数合法性"""
        return bool(self.alarm_content_template_id) and bool(self.alarm_content_template_name)

    def get_api_input(self):
        """构造 API 入参

        对齐服务端 alarm_content_template.ModifyReq 结构：
        - AlarmContentTemplateId / AlarmContentTemplateName 直接使用 snake_to_pascal 转换结果；
        - DingTalk/Email/Lark/Sms/Vms/WeChat/Webhook 需展开为对应内容模板的 JSON；
        - NeedValidContent 直接透传。
        """
        body = super(ModifyAlarmContentTemplateRequest, self).get_api_input()

        # 移除自动生成的 *ContentTemplate 字段，统一映射为服务端定义字段
        for key in (
                DING_TALK_CONTENT_TEMPLATE,
                EMAIL_CONTENT_TEMPLATE,
                LARK_CONTENT_TEMPLATE,
                SMS_CONTENT_TEMPLATE,
                VMS_CONTENT_TEMPLATE,
                WE_CHAT_CONTENT_TEMPLATE,
                WEBHOOK_CONTENT_TEMPLATE,
        ):
            if key in body:
                del body[key]

        if self.ding_talk_content_template is not None:
            body[DING_TALK] = self.ding_talk_content_template.json()

        if self.email_content_template is not None:
            body[EMAIL] = self.email_content_template.json()

        if self.lark_content_template is not None:
            body[LARK] = self.lark_content_template.json()

        if self.sms_content_template is not None:
            body["Sms"] = self.sms_content_template.json()

        if self.vms_content_template is not None:
            body[VMS] = self.vms_content_template.json()

        if self.we_chat_content_template is not None:
            body[WE_CHAT] = self.we_chat_content_template.json()

        if self.webhook_content_template is not None:
            body[WEBHOOK] = self.webhook_content_template.json()

        return body


class CreateETLTaskRequest(TLSRequest):
    def __init__(self, dsl_type: str, name: str, source_topic_id: str, script: str, target_resources: list,
                 task_type: str = "Resident", enable: bool = True, description: str = None,
                 from_time: int = None, to_time: int = None):
        """
        :param dsl_type: DSL类型，固定为NORMAL
        :type dsl_type: str
        :param name: 数据加工任务的名称
        :type name: str
        :param source_topic_id: 待加工数据的源日志主题ID
        :type source_topic_id: str
        :param script: 数据加工规则
        :type script: str
        :param target_resources: 输出目标，可使用 TargetResource、查询返回的 TargetResourceInfo 或字典
        :type target_resources: list
        :param task_type: 任务类型，固定为Resident（常驻任务）
        :type task_type: str
        :param enable: 是否启用该数据加工任务，true表示启用，false表示关闭
        :type enable: bool
        :param description: 数据加工任务的描述信息
        :type description: str
        :param from_time: 待加工数据的起始时间戳（Unix时间戳）
        :type from_time: int
        :param to_time: 待加工数据的结束时间戳（Unix时间戳）
        :type to_time: int
        """
        self.dsl_type = dsl_type
        self.name = name
        self.source_topic_id = source_topic_id
        self.script = script
        self.target_resources = target_resources
        self.task_type = task_type
        self.enable = enable
        self.description = description
        self.from_time = from_time
        self.to_time = to_time

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if (self.dsl_type is None or self.name is None or self.source_topic_id is None or
                self.script is None or self.target_resources is None or self.task_type is None or
                self.enable is None):
            return False

        if not isinstance(self.target_resources, list):
            return False

        for resource in self.target_resources:
            if isinstance(resource, (TargetResource, TargetResourceInfo)):
                continue
            if not isinstance(resource, dict):
                return False
            if any(wire_key not in resource and attribute not in resource
                   for wire_key, attribute in _ETL_TARGET_REQUIRED_FIELDS):
                return False

        return True

    def get_api_input(self):
        body = super(CreateETLTaskRequest, self).get_api_input()

        if "DslType" in body:
            body[DSL_TYPE] = body.pop("DslType")

        if self.target_resources is not None:
            body[ETL_TARGET_RESOURCES] = [_etl_target_request_body(resource) for resource in self.target_resources]

        return body

class CreateAlarmContentTemplateRequest(TLSRequest):
    def __init__(self, alarm_content_template_name: str, 
                 ding_talk: 'DingTalkContentTemplateInfo' = None,
                 email: 'EmailContentTemplateInfo' = None, 
                 lark: 'LarkContentTemplateInfo' = None,
                 need_valid_content: bool = None, 
                 sms: 'SmsContentTemplateInfo' = None,
                 vms: 'VmsContentTemplateInfo' = None, 
                 we_chat: 'WeChatContentTemplateInfo' = None,
                 webhook: 'WebhookContentTemplateInfo' = None):
        """
        :param alarm_content_template_name: 告警通知内容模版的名称
        :param ding_talk: 钉钉通知内容模版
        :param email: 邮件通知内容模版
        :param lark: 飞书通知内容模版
        :param need_valid_content: 是否需要校验内容模版
        :param sms: 短信通知内容模版
        :param vms: 语音通知内容模版
        :param we_chat: 企业微信通知内容模版
        :param webhook: 自定义的 Webhook 告警通知内容模版
        """
        self.alarm_content_template_name = alarm_content_template_name
        self.ding_talk = ding_talk
        self.email = email
        self.lark = lark
        self.need_valid_content = need_valid_content
        self.sms = sms
        self.vms = vms
        self.we_chat = we_chat
        self.webhook = webhook

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.alarm_content_template_name is not None and self.alarm_content_template_name != ""

    def get_api_input(self):
        body = super(CreateAlarmContentTemplateRequest, self).get_api_input()

        if self.ding_talk is not None:
            body[DING_TALK] = self.ding_talk.json()

        if self.email is not None:
            body[EMAIL] = self.email.json()

        if self.lark is not None:
            body[LARK] = self.lark.json()

        if self.sms is not None:
            body["Sms"] = self.sms.json()

        if self.vms is not None:
            body[VMS] = self.vms.json()

        if self.we_chat is not None:
            body[WE_CHAT] = self.we_chat.json()

        if self.webhook is not None:
            body[WEBHOOK] = self.webhook.json()

        return body

class ModifyETLTaskStatusRequest(TLSRequest):
    def __init__(self, task_id: str, enable: bool):
        """
        :param task_id: 加工任务 ID
        :type task_id: str
        :param enable: 是否开启数据加工任务。true：开启。false：不开启
        :type enable: bool
        """
        self.task_id = task_id
        self.enable = enable

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return self.task_id is not None and self.enable is not None
class CreateScheduleSqlTaskRequest(TLSRequest):
    def __init__(self, task_name: str, topic_id: str, dest_topic_id: str, process_start_time: int,
                 process_time_window: str, query: str, request_cycle: RequestCycle, status: int,
                 dest_region: str = None, process_end_time: int = None, process_sql_delay: int = None,
                 description: str = None, task_type: int = 0):
        """
        :param task_name: 定时SQL分析任务名称
        :type task_name: str
        :param topic_id: 待进行定时SQL分析的原始日志所在的日志主题ID
        :type topic_id: str
        :param dest_topic_id: 用于存储定时SQL分析结果数据的目标日志主题ID
        :type dest_topic_id: str
        :param process_start_time: 调度定时SQL分析任务的开始时间，即创建第一个实例的时间。格式为秒级时间戳
        :type process_start_time: int
        :param process_time_window: SQL时间窗口，即定时SQL分析任务运行时，日志检索与分析的时间范围，左闭右开格式。最大24小时，最小1分钟
        :type process_time_window: str
        :param query: 定时SQL分析任务定期执行的检索与分析语句，应符合日志服务的检索与分析语法
        :type query: str
        :param request_cycle: 定时SQL分析任务的调度周期。调度周期决定每个实例的调度时间
        :type request_cycle: RequestCycle
        :param status: 完成任务配置后是否立即启动定时SQL分析任务。0：关闭任务，后续需手动启动任务；1：立即启动
        :type status: int
        :param dest_region: 目标日志主题所属地域。默认为当前地域
        :type dest_region: str, optional
        :param process_end_time: 调度定时SQL分析任务的结束时间，格式为秒级时间戳。如果不配置，表示持续运行定时SQL分析任务
        :type process_end_time: int, optional
        :param process_sql_delay: 每次调度的延迟时间。取值范围为0～120，单位为秒。如果不配置，则表示0，即无延时
        :type process_sql_delay: int, optional
        :param description: 定时SQL分析任务的简单描述。不支持<>、'、\\、\\\\；长度范围为0～64个字符
        :type description: str, optional
        """
        self.task_name = task_name
        self.topic_id = topic_id
        self.dest_topic_id = dest_topic_id
        self.process_start_time = process_start_time
        self.process_time_window = process_time_window
        self.query = query
        self.request_cycle = request_cycle
        self.status = status
        self.dest_region = dest_region
        self.process_end_time = process_end_time
        self.process_sql_delay = process_sql_delay
        self.description = description
        self.task_type = task_type

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        return (self.task_name is not None and self.topic_id is not None and
                self.dest_topic_id is not None and self.process_start_time is not None and
                self.process_time_window is not None and self.query is not None and
                self.request_cycle is not None and self.status is not None)

    def get_api_input(self):
        body = super(CreateScheduleSqlTaskRequest, self).get_api_input()
        # TopicId/DestTopicId 映射到服务端实际定义的 TopicID/DestTopicID
        if TOPIC_ID in body:
            body[TOPIC_ID_UPPERCASE] = body.pop(TOPIC_ID)
        if "DestTopicId" in body:
            body[DEST_TOPIC_ID] = body.pop("DestTopicId")
        if self.request_cycle is not None:
            body[REQUEST_CYCLE] = self.request_cycle.json()
        return body


class ModifyScheduleSqlTaskRequest(TLSRequest):
    def __init__(self, task_id: str, task_name: str = None, description: str = None, dest_region: str = None,
                 dest_topic_id: str = None, status: int = None, process_sql_delay: int = None,
                 process_time_window: str = None, query: str = None, request_cycle: RequestCycle = None):
        """
        :param task_id: 定时SQL分析任务ID
        :type task_id: str
        :param task_name: 定时SQL分析任务名称
        :type task_name: str
        :param description: 定时SQL分析任务的简单描述
        :type description: str
        :param dest_region: 目标日志主题所属地域
        :type dest_region: str
        :param dest_topic_id: 用于存储SQL分析结果数据的目标日志主题ID
        :type dest_topic_id: str
        :param status: 完成任务配置后是否立即启动定时SQL分析任务。可选值：0：关闭任务，后续需手动启动任务；1：立即启动
        :type status: int
        :param process_sql_delay: 每次调度的延迟时间。取值范围为0～120，单位为秒
        :type process_sql_delay: int
        :param process_time_window: SQL时间窗口。定时SQL分析任务运行时，检索与分析日志的时间范围，左闭右开格式
        :type process_time_window: str
        :param query: 定时SQL分析任务定期执行的检索与分析语句，应符合日志服务的检索与分析语法
        :type query: str
        :param request_cycle: 定时SQL分析任务的调度周期
        :type request_cycle: RequestCycle
        """
        self.task_id = task_id
        self.task_name = task_name
        self.description = description
        self.dest_region = dest_region
        self.dest_topic_id = dest_topic_id
        self.status = status
        self.process_sql_delay = process_sql_delay
        self.process_time_window = process_time_window
        self.query = query
        self.request_cycle = request_cycle

    def check_validation(self):
        """
        :return: 参数是否合法
        :rtype: bool
        """
        if self.task_id is None:
            return False
        return True

    def get_api_input(self):
        body = super(ModifyScheduleSqlTaskRequest, self).get_api_input()

        # DestTopicId 映射到服务端实际定义的 DestTopicID
        if "DestTopicId" in body:
            body[DEST_TOPIC_ID] = body.pop("DestTopicId")

        if self.request_cycle is not None:
            body[REQUEST_CYCLE] = self.request_cycle.json()

        return body


class DescribeScheduleSqlTasksRequest(TLSRequest):
    def __init__(self, project_id: str = None, project_name: str = None,
                 iam_project_name: str = None, topic_id: str = None,
                 source_topic_name: str = None, task_id: str = None,
                 task_name: str = None, status: str = None,
                 page_number: int = 1, page_size: int = 20):
        """
        :param project_id: 源日志主题所属的日志项目 ID
        :type project_id: str, optional
        :param project_name: 源日志主题所属的日志项目名称
        :type project_name: str, optional
        :param iam_project_name: IAM 日志项目名称
        :type iam_project_name: str, optional
        :param topic_id: 源日志主题 ID
        :type topic_id: str, optional
        :param source_topic_name: 源日志主题名称
        :type source_topic_name: str, optional
        :param task_id: 定时 SQL 分析任务 ID
        :type task_id: str, optional
        :param task_name: 定时 SQL 分析任务名称
        :type task_name: str, optional
        :param status: 定时SQL任务的状态
        :type status: str, optional
        :param page_number: 分页查询时的页码。默认为 1，即从第一页数据开始返回
        :type page_number: int, optional
        :param page_size: 分页大小。默认为 20，最大为 100
        :type page_size: int, optional
        """
        self.project_id = project_id
        self.project_name = project_name
        self.iam_project_name = iam_project_name
        self.topic_id = topic_id
        self.source_topic_name = source_topic_name
        self.task_id = task_id
        self.task_name = task_name
        self.status = status
        self.page_number = page_number
        self.page_size = page_size


class DescribeAlarmContentTemplatesRequest(TLSRequest):
    def __init__(self, alarm_content_template_name: str = None, alarm_content_template_id: str = None,
                 order_field: str = None, asc: bool = None, page_number: int = None, page_size: int = None):
        """查询告警通知内容模版列表请求

        :param alarm_content_template_name: 告警通知内容模版的名称
        :type alarm_content_template_name: str
        :param alarm_content_template_id: 告警通知内容模版 ID
        :type alarm_content_template_id: str
        :param order_field: 用于排序的字段
        :type order_field: str
        :param asc: 是否升序排列
        :type asc: bool
        :param page_number: 分页页码
        :type page_number: int
        :param page_size: 页面大小
        :type page_size: int
        """
        self.alarm_content_template_name = alarm_content_template_name
        self.alarm_content_template_id = alarm_content_template_id
        self.order_field = order_field
        self.asc = asc
        self.page_number = page_number
        self.page_size = page_size

    def check_validation(self):
        """参数校验，目前全部可选，恒为 True"""
        return True

    def get_api_input(self):
        body = super(DescribeAlarmContentTemplatesRequest, self).get_api_input()
        # 适配排序方向参数：Asc -> "ASC"，与服务端 consts.AlarmContentTemplateOrderASC 对齐
        if "Asc" in body:
            body["ASC"] = body.pop("Asc")
        return body


class DescribeAlarmWebhookIntegrationsRequest(TLSRequest):
    def __init__(self, webhook_id: str = None, webhook_name: str = None, webhook_type: str = None,
                 page_number: int = 1, page_size: int = 20):
        """查询告警 Webhook 集成配置列表请求

        :param webhook_id: Webhook 集成配置的 ID
        :type webhook_id: str
        :param webhook_name: Webhook 集成配置名称
        :type webhook_name: str
        :param webhook_type: Webhook 集成配置的类型
        :type webhook_type: str
        :param page_number: 分页查询时的页码
        :type page_number: int
        :param page_size: 分页大小
        :type page_size: int
        """
        self.webhook_id = webhook_id
        self.webhook_name = webhook_name
        self.webhook_type = webhook_type
        self.page_number = page_number
        self.page_size = page_size

    def check_validation(self):
        """参数全部可选，始终视为合法"""
        return True

    def get_api_input(self):
        body = super(DescribeAlarmWebhookIntegrationsRequest, self).get_api_input()
        # 适配字段命名：WebhookId -> WebhookID
        if "WebhookId" in body:
            body[WEBHOOK_ID] = body.pop("WebhookId")
        return body


class ListTagsForResourcesRequest(TLSRequest):
    def __init__(self, resource_type: str, resources_ids: List[str] = None, tag_filters: List[dict] = None,
                 max_results: int = None, next_token: str = None):
        """查询资源标签列表请求

        :param resource_type: 资源类型，可选值：project（日志项目）、topic（日志主题）
        :param resources_ids: 资源 ID 列表，最多 50 个
        :param tag_filters: 资源标签过滤器
        :param max_results: 分页大小，默认 20，最大 100
        :param next_token: 分页查询凭证
        """
        self.resource_type = resource_type
        self.resources_ids = resources_ids
        self.tag_filters = tag_filters
        self.max_results = max_results
        self.next_token = next_token

    def check_validation(self):
        """参数校验"""
        return self.resource_type is not None

    def get_api_input(self):
        """构造 ListTagsForResources 请求体

        - 顶层键名保持为 ResourceType/ResourcesIds/TagFilters/MaxResults/NextToken；
        - 规范化 TagFilters 内部结构为 [{"Key": ..., "Values": [...]}]。
        """
        body = super(ListTagsForResourcesRequest, self).get_api_input()
        body.setdefault("MaxResults", 20)

        if self.tag_filters is not None:
            normalized_filters = []
            for tag_filter in self.tag_filters:
                if isinstance(tag_filter, dict):
                    key = tag_filter.get("Key") or tag_filter.get("key")
                    values = tag_filter.get("Values") or tag_filter.get("values")

                    filter_body = {}
                    if key is not None:
                        filter_body["Key"] = key
                    if values is not None:
                        filter_body["Values"] = values

                    normalized_filters.append(filter_body)
                else:
                    # 保持兼容：非 dict 类型直接透传
                    normalized_filters.append(tag_filter)

            body["TagFilters"] = normalized_filters

        return body


# ===== Text Analysis - App Instance / Scene Meta / Session Answer =====

class CreateAppInstanceRequest(TLSRequest):
    def __init__(self, instance_type: str = None, instance_name: str = None, description: str = None):
        """创建 App 实例请求

        :param instance_type: 实例类型，如 anomaly_analysis、ai_assistant
        :param instance_name: 实例名称
        :param description: 实例描述
        """
        self.instance_type = instance_type
        self.instance_name = instance_name
        self.description = description

    def check_validation(self):
        return self.instance_type is not None and self.instance_name is not None


class ModifyAppInstanceRequest(TLSRequest):
    def __init__(self, instance_id: str = None, instance_type: str = None,
                 instance_name: str = None, description: str = None):
        """修改 App 实例请求

        :param instance_id: 实例ID
        :param instance_type: 实例类型
        :param instance_name: 实例名称
        :param description: 实例描述
        """
        self.instance_id = instance_id
        self.instance_type = instance_type
        self.instance_name = instance_name
        self.description = description

    def check_validation(self):
        return self.instance_id is not None


class DeleteAppInstanceRequest(TLSRequest):
    def __init__(self, instance_id: str = None):
        self.instance_id = instance_id

    def check_validation(self):
        return self.instance_id is not None


class DescribeAppInstancesRequest(TLSRequest):
    def __init__(self, page_number: int = 1, page_size: int = 20,
                 instance_id: str = None, instance_type: str = None,
                 instance_name: str = None, description: str = None):
        self.page_number = page_number
        self.page_size = page_size
        self.instance_id = instance_id
        self.instance_type = instance_type
        self.instance_name = instance_name
        self.description = description

    def check_validation(self):
        return True


class CreateAppSceneMetaRequest(TLSRequest):
    def __init__(self, instance_id: str = None, create_app_meta_type: str = None,
                 id: str = None, record: dict = None):
        """创建 App 场景元信息请求

        :param instance_id: 实例ID
        :param create_app_meta_type: 创建的 APP Meta 类型（wire key: CreateAPPMetaType）
        :param id: 场景资源关联的外层资源ID
        :param record: MetaRecord 信息（dict 透传，结构详见服务端契约）
        """
        self.instance_id = instance_id
        self.create_app_meta_type = create_app_meta_type
        self.id = id
        self.record = record

    def check_validation(self):
        return self.instance_id is not None and self.create_app_meta_type is not None

    def get_api_input(self):
        body = super(CreateAppSceneMetaRequest, self).get_api_input()
        # snake_to_pascal 会把 create_app_meta_type → CreateAppMetaType，需修正为 CreateAPPMetaType
        if "CreateAppMetaType" in body:
            body[CREATE_APP_META_TYPE] = body.pop("CreateAppMetaType")
        return body


class ModifyAppSceneMetaRequest(TLSRequest):
    def __init__(self, instance_id: str = None, modify_app_meta_type: str = None,
                 id: str = None, record: dict = None):
        """修改 App 场景元信息请求

        :param instance_id: 实例ID
        :param modify_app_meta_type: 修改的 APP Meta 类型（wire key: ModifyAPPMetaType）
        :param id: 场景资源 ID（可选）
        :param record: MetaRecord 信息（dict 透传）
        """
        self.instance_id = instance_id
        self.modify_app_meta_type = modify_app_meta_type
        self.id = id
        self.record = record

    def check_validation(self):
        return self.instance_id is not None and self.modify_app_meta_type is not None \
            and self.record is not None

    def get_api_input(self):
        body = super(ModifyAppSceneMetaRequest, self).get_api_input()
        if "ModifyAppMetaType" in body:
            body[MODIFY_APP_META_TYPE] = body.pop("ModifyAppMetaType")
        return body


class DeleteAppSceneMetaRequest(TLSRequest):
    def __init__(self, instance_id: str = None, meta_id: str = None,
                 delete_app_meta_type: str = None, ids: List[str] = None):
        """删除 App 场景元信息请求

        :param instance_id: 实例ID
        :param meta_id: 场景关联资源ID
        :param delete_app_meta_type: APP Meta 类型（wire key: DeleteAPPMetaType）
        :param ids: 资源ID列表
        """
        self.instance_id = instance_id
        self.meta_id = meta_id
        self.delete_app_meta_type = delete_app_meta_type
        self.ids = ids

    def check_validation(self):
        return self.instance_id is not None and self.delete_app_meta_type is not None

    def get_api_input(self):
        body = super(DeleteAppSceneMetaRequest, self).get_api_input()
        if "DeleteAppMetaType" in body:
            body[DELETE_APP_META_TYPE] = body.pop("DeleteAppMetaType")
        return body


class DescribeAppSceneMetasRequest(TLSRequest):
    def __init__(self, instance_id: str = None, id: str = None, meta_name: str = None,
                 describe_app_meta_type: str = None,
                 page_number: int = 1, page_size: int = 20, page_context: str = None):
        """查询 App 场景元信息列表请求

        :param instance_id: 实例ID
        :param id: 场景关联资源ID（如模板库Id）
        :param meta_name: 名称过滤（wire key: Name）
        :param describe_app_meta_type: APP Meta 类型（wire key: DescribeAPPMetaType）
        :param page_number: 分页页码
        :param page_size: 分页大小
        :param page_context: 分页 token
        """
        self.instance_id = instance_id
        self.id = id
        self.meta_name = meta_name
        self.describe_app_meta_type = describe_app_meta_type
        self.page_number = page_number
        self.page_size = page_size
        self.page_context = page_context

    def check_validation(self):
        return self.instance_id is not None and self.describe_app_meta_type is not None

    def get_api_input(self):
        body = super(DescribeAppSceneMetasRequest, self).get_api_input()
        if "DescribeAppMetaType" in body:
            body[DESCRIBE_APP_META_TYPE] = body.pop("DescribeAppMetaType")
        if "MetaName" in body:
            body[META_NAME] = body.pop("MetaName")
        return body


class DescribeAppSceneMetaRequest(TLSRequest):
    def __init__(self, instance_id: str = None, id: str = None, meta_name: str = None,
                 app_meta_type: str = None):
        """查询单条 App 场景元信息请求

        :param instance_id: 实例ID
        :param id: 场景关联资源ID
        :param meta_name: 名称过滤（wire key: Name）
        :param app_meta_type: APP Meta 类型（wire key: APPMetaType）
        """
        self.instance_id = instance_id
        self.id = id
        self.meta_name = meta_name
        self.app_meta_type = app_meta_type

    def check_validation(self):
        return self.instance_id is not None and self.id is not None \
            and self.app_meta_type is not None

    def get_api_input(self):
        body = super(DescribeAppSceneMetaRequest, self).get_api_input()
        if "AppMetaType" in body:
            body[APP_META_TYPE] = body.pop("AppMetaType")
        if "MetaName" in body:
            body[META_NAME] = body.pop("MetaName")
        return body


class DescribeSessionAnswerRequest(TLSRequest):
    def __init__(self, instance_id: str = None, session_id: str = None, question: str = None,
                 topic_id: str = None, question_id: str = None, intent: int = None,
                 enable_deep_reasoning: bool = None,
                 attachments: List[dict] = None,
                 alarm_content_process: dict = None, accept: str = "text/event-stream"):
        """查询会话回答请求

        :param instance_id: AI assistant 实例ID
        :param session_id: 会话ID
        :param question: 用户问题
        :param topic_id: 可选，文本转 TLS 场景下参考的 topic
        :param question_id: 重新回答时使用
        :param intent: 用户意图枚举值
        :param enable_deep_reasoning: 是否启用深度思考
        :param attachments: 附件列表（dict 透传，结构详见服务端 Attachment）
            TODO: 后续可补 Attachment DTO
        :param alarm_content_process: 告警内容处理上下文（dict 透传）
            TODO: 后续可补 AlarmContentProcess DTO
        """
        self.instance_id = instance_id
        self.session_id = session_id
        self.question = question
        self.topic_id = topic_id
        self.question_id = question_id
        self.intent = intent
        self.enable_deep_reasoning = enable_deep_reasoning
        self.attachments = attachments
        self.alarm_content_process = alarm_content_process
        self.accept = accept

    def check_validation(self):
        return self.instance_id is not None and self.session_id is not None \
            and self.question is not None

    def get_api_input(self):
        body = {
            INSTANCE_ID: self.instance_id,
            SESSION_ID: self.session_id,
            QUESTION: self.question,
        }
        if self.topic_id is not None:
            body[TOPIC_ID] = self.topic_id
        if self.question_id is not None:
            body[QUESTION_ID] = self.question_id
        if self.intent is not None:
            body[INTENT] = self.intent
        if self.enable_deep_reasoning is not None:
            body[ENABLE_DEEP_REASONING] = self.enable_deep_reasoning
        if self.attachments is not None:
            body[ATTACHMENTS] = self.attachments
        if self.alarm_content_process is not None:
            body[ALARM_CONTENT_PROCESS] = self.alarm_content_process
        return body
