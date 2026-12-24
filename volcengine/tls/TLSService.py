# coding=utf-8
from __future__ import absolute_import
from __future__ import division
from __future__ import print_function

import hashlib
import threading
import time

from volcengine.ApiInfo import ApiInfo
from volcengine.Credentials import Credentials
from volcengine.ServiceInfo import ServiceInfo
from volcengine.auth.SignerV4 import SignerV4
from volcengine.base.Service import Service
from volcengine.tls.tls_requests import *
from volcengine.tls.tls_requests import _set_log_group_metadata
from volcengine.tls.tls_responses import *
from volcengine.tls.tls_responses import _OriginalLogDecodeError
from volcengine.tls.tls_requests import DescribeETLTaskRequest, ModifyAlarmContentTemplateRequest
from volcengine.tls.tls_responses import DescribeETLTaskResponse, ModifyAlarmContentTemplateResponse
from volcengine.tls.tls_responses import ModifyTraceInstanceResponse
from volcengine.tls.tls_exception import TLSException
from volcengine.tls.retry_policy import RetryPolicy
from volcengine.tls.const import DELETE_TRACE_INSTANCE, DESCRIBE_TRACE_INSTANCE, DESCRIBE_TRACE, SEARCH_TRACES, \
    CREATE_ALARM_CONTENT_TEMPLATE, CREATE_ALARM_WEBHOOK_INTEGRATION, DELETE_ALARM_WEBHOOK_INTEGRATION, \
    X_TLS_ANONYMOUS_IDENTITY, X_TLS_IS_MULTI_TOPIC_SEARCH
from volcengine.tls.util import get_logger

API_INFO = {
    # APIs of log projects.
    CREATE_PROJECT: ApiInfo(HTTP_POST, CREATE_PROJECT, {}, {}, {}),
    DELETE_PROJECT: ApiInfo(HTTP_DELETE, DELETE_PROJECT, {}, {}, {}),
    MODIFY_PROJECT: ApiInfo(HTTP_PUT, MODIFY_PROJECT, {}, {}, {}),
    DESCRIBE_PROJECT: ApiInfo(HTTP_GET, DESCRIBE_PROJECT, {}, {}, {}),
    DESCRIBE_PROJECTS: ApiInfo(HTTP_GET, DESCRIBE_PROJECTS, {}, {}, {}),
    # APIs of log topics.
    CREATE_TOPIC: ApiInfo(HTTP_POST, CREATE_TOPIC, {}, {}, {}),
    DELETE_TOPIC: ApiInfo(HTTP_DELETE, DELETE_TOPIC, {}, {}, {}),
    MODIFY_TOPIC: ApiInfo(HTTP_PUT, MODIFY_TOPIC, {}, {}, {}),
    DESCRIBE_TOPIC: ApiInfo(HTTP_GET, DESCRIBE_TOPIC, {}, {}, {}),
    DESCRIBE_TOPICS: ApiInfo(HTTP_GET, DESCRIBE_TOPICS, {}, {}, {}),
    # APIs of log index.
    CREATE_INDEX: ApiInfo(HTTP_POST, CREATE_INDEX, {}, {}, {}),
    DELETE_INDEX: ApiInfo(HTTP_DELETE, DELETE_INDEX, {}, {}, {}),
    MODIFY_INDEX: ApiInfo(HTTP_PUT, MODIFY_INDEX, {}, {}, {}),
    DESCRIBE_INDEX: ApiInfo(HTTP_GET, DESCRIBE_INDEX, {}, {}, {}),
    # APIs of processors.
    CREATE_PROCESSOR: ApiInfo(HTTP_POST, CREATE_PROCESSOR, {}, {}, {}),
    DELETE_PROCESSOR: ApiInfo(HTTP_DELETE, DELETE_PROCESSOR, {}, {}, {}),
    MODIFY_PROCESSOR: ApiInfo(HTTP_PUT, MODIFY_PROCESSOR, {}, {}, {}),
    DESCRIBE_PROCESSOR: ApiInfo(HTTP_GET, DESCRIBE_PROCESSOR, {}, {}, {}),
    DESCRIBE_PROCESSORS: ApiInfo(HTTP_GET, DESCRIBE_PROCESSORS, {}, {}, {}),
    EXEC_PROCESSOR: ApiInfo(HTTP_POST, EXEC_PROCESSOR, {}, {}, {}),
    OPERATE_PROCESSOR: ApiInfo(HTTP_PUT, OPERATE_PROCESSOR, {}, {}, {}),
    DESCRIBE_TOPICS_BY_PROCESSOR: ApiInfo(HTTP_GET, DESCRIBE_TOPICS_BY_PROCESSOR, {}, {}, {}),
    BIND_TOPIC_PROCESSOR: ApiInfo(HTTP_PUT, BIND_TOPIC_PROCESSOR, {}, {}, {}),
    BATCH_BIND_TOPICS: ApiInfo(HTTP_PUT, BATCH_BIND_TOPICS, {}, {}, {}),
    UNBIND_TOPIC_PROCESSOR: ApiInfo(HTTP_DELETE, UNBIND_TOPIC_PROCESSOR, {}, {}, {}),
    DESCRIBE_PROCESSOR_BY_TOPIC: ApiInfo(HTTP_GET, DESCRIBE_PROCESSOR_BY_TOPIC, {}, {}, {}),
    DESCRIBE_PROCESSOR_BINDINGS: ApiInfo(HTTP_GET, DESCRIBE_PROCESSOR_BINDINGS, {}, {}, {}),
    DESCRIBE_PROCESSOR_FUNCTIONS: ApiInfo(HTTP_GET, DESCRIBE_PROCESSOR_FUNCTIONS, {}, {}, {}),
    # APIs of logs.
    PUT_LOGS: ApiInfo(HTTP_POST, PUT_LOGS, {}, {}, {}),
    DESCRIBE_CURSOR: ApiInfo(HTTP_POST, DESCRIBE_CURSOR, {}, {}, {}),
    DESCRIBE_CURSOR_TIME: ApiInfo(HTTP_POST, DESCRIBE_CURSOR_TIME, {}, {}, {}),
    CONSUME_LOGS: ApiInfo(HTTP_GET, CONSUME_LOGS, {}, {}, {}),
    CONSUME_ORIGIN_LOGS: ApiInfo(HTTP_GET, CONSUME_ORIGIN_LOGS, {}, {}, {}),
    SEARCH_LOGS: ApiInfo(HTTP_POST, SEARCH_LOGS, {}, {}, {}),
    DESCRIBE_LOG_CONTEXT: ApiInfo(HTTP_POST, DESCRIBE_LOG_CONTEXT, {}, {}, {}),
    WEB_TRACKS: ApiInfo(HTTP_POST, WEB_TRACKS, {}, {}, {}),
    DESCRIBE_HISTOGRAM: ApiInfo(HTTP_POST, DESCRIBE_HISTOGRAM, {}, {}, {}),
    DESCRIBE_HISTOGRAM_V1: ApiInfo(HTTP_POST, DESCRIBE_HISTOGRAM_V1, {}, {}, {}),
    CREATE_DOWNLOAD_TASK: ApiInfo(HTTP_POST, CREATE_DOWNLOAD_TASK, {}, {}, {}),
    DESCRIBE_DOWNLOAD_TASKS: ApiInfo(HTTP_GET, DESCRIBE_DOWNLOAD_TASKS, {}, {}, {}),
    DESCRIBE_DOWNLOAD_URL: ApiInfo(HTTP_GET, DESCRIBE_DOWNLOAD_URL, {}, {}, {}),
    CANCEL_DOWNLOAD_TASK: ApiInfo(HTTP_POST, CANCEL_DOWNLOAD_TASK, {}, {}, {}),
    CREATE_LOG_BACK_FLOW_TASK: ApiInfo(HTTP_POST, CREATE_LOG_BACK_FLOW_TASK, {}, {}, {}),
    DELETE_LOG_BACK_FLOW_TASK: ApiInfo(HTTP_DELETE, DELETE_LOG_BACK_FLOW_TASK, {}, {}, {}),
    DESCRIBE_LOG_BACK_FLOW_TASKS: ApiInfo(HTTP_GET, DESCRIBE_LOG_BACK_FLOW_TASKS, {}, {}, {}),
    MODIFY_LOG_BACK_FLOW_TASK: ApiInfo(HTTP_PUT, MODIFY_LOG_BACK_FLOW_TASK, {}, {}, {}),
    # APIs of shards.
    DESCRIBE_SHARDS: ApiInfo(HTTP_GET, DESCRIBE_SHARDS, {}, {}, {}),
    MANUAL_SHARD_SPLIT: ApiInfo(HTTP_POST, MANUAL_SHARD_SPLIT, {}, {}, {}),
    MANUAL_MERGE_SHARD: ApiInfo(HTTP_POST, MANUAL_MERGE_SHARD, {}, {}, {}),
    # APIs of host groups.
    CREATE_HOST_GROUP: ApiInfo(HTTP_POST, CREATE_HOST_GROUP, {}, {}, {}),
    DELETE_HOST_GROUP: ApiInfo(HTTP_DELETE, DELETE_HOST_GROUP, {}, {}, {}),
    MODIFY_HOST_GROUP: ApiInfo(HTTP_PUT, MODIFY_HOST_GROUP, {}, {}, {}),
    DESCRIBE_HOST_GROUP: ApiInfo(HTTP_GET, DESCRIBE_HOST_GROUP, {}, {}, {}),
    DESCRIBE_HOST_GROUPS: ApiInfo(HTTP_GET, DESCRIBE_HOST_GROUPS, {}, {}, {}),
    DESCRIBE_HOST_GROUP_V2: ApiInfo(HTTP_GET, DESCRIBE_HOST_GROUP_V2, {}, {}, {}),
    DESCRIBE_HOST_GROUPS_V2: ApiInfo(HTTP_GET, DESCRIBE_HOST_GROUPS_V2, {}, {}, {}),
    DESCRIBE_HOSTS: ApiInfo(HTTP_GET, DESCRIBE_HOSTS, {}, {}, {}),
    DELETE_HOST: ApiInfo(HTTP_DELETE, DELETE_HOST, {}, {}, {}),
    DESCRIBE_HOST_GROUP_RULES: ApiInfo(HTTP_GET, DESCRIBE_HOST_GROUP_RULES, {}, {}, {}),
    MODIFY_HOST_GROUPS_AUTO_UPDATE: ApiInfo(HTTP_PUT, MODIFY_HOST_GROUPS_AUTO_UPDATE, {}, {}, {}),
    DELETE_ABNORMAL_HOSTS: ApiInfo(HTTP_DELETE, DELETE_ABNORMAL_HOSTS, {}, {}, {}),
    # APIs of rules.
    CREATE_RULE: ApiInfo(HTTP_POST, CREATE_RULE, {}, {}, {}),
    DELETE_RULE: ApiInfo(HTTP_DELETE, DELETE_RULE, {}, {}, {}),
    MODIFY_RULE: ApiInfo(HTTP_PUT, MODIFY_RULE, {}, {}, {}),
    DESCRIBE_RULE: ApiInfo(HTTP_GET, DESCRIBE_RULE, {}, {}, {}),
    DESCRIBE_RULE_V2: ApiInfo(HTTP_GET, DESCRIBE_RULE_V2, {}, {}, {}),
    DESCRIBE_BOUND_HOST_GROUPS: ApiInfo(HTTP_GET, DESCRIBE_BOUND_HOST_GROUPS, {}, {}, {}),
    DESCRIBE_RULES: ApiInfo(HTTP_GET, DESCRIBE_RULES, {}, {}, {}),
    APPLY_RULE_TO_HOST_GROUPS: ApiInfo(HTTP_PUT, APPLY_RULE_TO_HOST_GROUPS, {}, {}, {}),
    DELETE_RULE_FROM_HOST_GROUPS: ApiInfo(HTTP_PUT, DELETE_RULE_FROM_HOST_GROUPS, {}, {}, {}),
    # APIs of alarms.
    CREATE_ALARM_NOTIFY_GROUP: ApiInfo(HTTP_POST, CREATE_ALARM_NOTIFY_GROUP, {}, {}, {}),
    DELETE_ALARM_NOTIFY_GROUP: ApiInfo(HTTP_DELETE, DELETE_ALARM_NOTIFY_GROUP, {}, {}, {}),
    MODIFY_ALARM_NOTIFY_GROUP: ApiInfo(HTTP_PUT, MODIFY_ALARM_NOTIFY_GROUP, {}, {}, {}),
    DESCRIBE_ALARM_NOTIFY_GROUPS: ApiInfo(HTTP_GET, DESCRIBE_ALARM_NOTIFY_GROUPS, {}, {}, {}),
    CREATE_ALARM: ApiInfo(HTTP_POST, CREATE_ALARM, {}, {}, {}),
    DELETE_ALARM: ApiInfo(HTTP_DELETE, DELETE_ALARM, {}, {}, {}),
    MODIFY_ALARM: ApiInfo(HTTP_PUT, MODIFY_ALARM, {}, {}, {}),
    DESCRIBE_ALARMS: ApiInfo(HTTP_GET, DESCRIBE_ALARMS, {}, {}, {}),
    MODIFY_ALARM_CONTENT_TEMPLATE: ApiInfo(HTTP_PUT, MODIFY_ALARM_CONTENT_TEMPLATE, {}, {}, {}),
    DELETE_ALARM_CONTENT_TEMPLATE: ApiInfo(HTTP_DELETE, DELETE_ALARM_CONTENT_TEMPLATE, {}, {}, {}),
    DESCRIBE_ALARM_CONTENT_TEMPLATES: ApiInfo(HTTP_GET, DESCRIBE_ALARM_CONTENT_TEMPLATES, {}, {}, {}),
    DESCRIBE_ALARM_WEBHOOK_INTEGRATIONS: ApiInfo(HTTP_GET, DESCRIBE_ALARM_WEBHOOK_INTEGRATIONS, {}, {}, {}),
    MODIFY_ALARM_WEBHOOK_INTEGRATION: ApiInfo(HTTP_PUT, MODIFY_ALARM_WEBHOOK_INTEGRATION, {}, {}, {}),
    # APIs of Kafka consumer.
    OPEN_KAFKA_CONSUMER: ApiInfo(HTTP_PUT, OPEN_KAFKA_CONSUMER, {}, {}, {}),
    CLOSE_KAFKA_CONSUMER: ApiInfo(HTTP_PUT, CLOSE_KAFKA_CONSUMER, {}, {}, {}),
    DESCRIBE_KAFKA_CONSUMER: ApiInfo(HTTP_GET, DESCRIBE_KAFKA_CONSUMER, {}, {}, {}),
    # APIs of consumer group.
    CREATE_CONSUMER_GROUP: ApiInfo(HTTP_POST, CREATE_CONSUMER_GROUP, {}, {}, {}),
    DELETE_CONSUMER_GROUP: ApiInfo(HTTP_DELETE, DELETE_CONSUMER_GROUP, {}, {}, {}),
    MODIFY_CONSUMER_GROUP: ApiInfo(HTTP_PUT, MODIFY_CONSUMER_GROUP, {}, {}, {}),
    DESCRIBE_CONSUMER_GROUPS: ApiInfo(HTTP_GET, DESCRIBE_CONSUMER_GROUPS, {}, {}, {}),
    CONSUMER_HEARTBEAT: ApiInfo(HTTP_POST, CONSUMER_HEARTBEAT, {}, {}, {}),
    MODIFY_CHECKPOINT: ApiInfo(HTTP_PUT, MODIFY_CHECKPOINT, {}, {}, {}),
    RESET_CHECKPOINT: ApiInfo(HTTP_PUT, RESET_CHECKPOINT, {}, {}, {}),
    DESCRIBE_CHECKPOINT: ApiInfo(HTTP_POST, DESCRIBE_CHECKPOINT, {}, {}, {}),
    # APIs of resource labels.
    ADD_TAGS_TO_RESOURCE: ApiInfo(HTTP_POST, ADD_TAGS_TO_RESOURCE, {}, {}, {}),
    REMOVE_TAGS_FROM_RESOURCE: ApiInfo(HTTP_POST, REMOVE_TAGS_FROM_RESOURCE, {}, {}, {}),
    TAG_RESOURCES: ApiInfo(HTTP_POST, TAG_RESOURCES, {}, {}, {}),
    UNTAG_RESOURCES: ApiInfo(HTTP_POST, UNTAG_RESOURCES, {}, {}, {}),
    LIST_TAGS_FOR_RESOURCES: ApiInfo(HTTP_POST, LIST_TAGS_FOR_RESOURCES, {}, {}, {}),
    # APIs of import task.
    CREATE_IMPORT_TASK: ApiInfo(HTTP_POST, CREATE_IMPORT_TASK, {}, {}, {}),
    DELETE_IMPORT_TASK: ApiInfo(HTTP_DELETE, DELETE_IMPORT_TASK, {}, {}, {}),
    MODIFY_IMPORT_TASK: ApiInfo(HTTP_PUT, MODIFY_IMPORT_TASK, {}, {}, {}),
    DESCRIBE_IMPORT_TASKS: ApiInfo(HTTP_GET, DESCRIBE_IMPORT_TASKS, {}, {}, {}),
    DESCRIBE_IMPORT_TASK: ApiInfo(HTTP_GET, DESCRIBE_IMPORT_TASK, {}, {}, {}),

    # APIs of schedule sql tasks.
    DESCRIBE_SCHEDULE_SQL_TASKS: ApiInfo(HTTP_GET, DESCRIBE_SCHEDULE_SQL_TASKS, {}, {}, {}),
    # APIs of shipper.
    CREATE_SHIPPER: ApiInfo(HTTP_POST, CREATE_SHIPPER, {}, {}, {}),
    DELETE_SHIPPER: ApiInfo(HTTP_DELETE, DELETE_SHIPPER, {}, {}, {}),
    MODIFY_SHIPPER: ApiInfo(HTTP_PUT, MODIFY_SHIPPER, {}, {}, {}),
    DESCRIBE_SHIPPERS: ApiInfo(HTTP_GET, DESCRIBE_SHIPPERS, {}, {}, {}),
    DESCRIBE_SHIPPER: ApiInfo(HTTP_GET, DESCRIBE_SHIPPER, {}, {}, {}),
    # APIs of ETL tasks.
    CREATE_ETL_TASK: ApiInfo(HTTP_POST, CREATE_ETL_TASK, {}, {}, {}),
    DELETE_ETL_TASK: ApiInfo(HTTP_DELETE, DELETE_ETL_TASK, {}, {}, {}),
    MODIFY_ETL_TASK: ApiInfo(HTTP_PUT, MODIFY_ETL_TASK, {}, {}, {}),
    DESCRIBE_ETL_TASK: ApiInfo(HTTP_GET, DESCRIBE_ETL_TASK, {}, {}, {}),
    DESCRIBE_ETL_TASKS: ApiInfo(HTTP_GET, DESCRIBE_ETL_TASKS, {}, {}, {}),
    MODIFY_ETL_TASK_STATUS: ApiInfo(HTTP_PUT, MODIFY_ETL_TASK_STATUS, {}, {}, {}),
    # APIs of schedule SQL task.
    CREATE_SCHEDULE_SQL_TASK: ApiInfo(HTTP_POST, CREATE_SCHEDULE_SQL_TASK, {}, {}, {}),
    DELETE_SCHEDULE_SQL_TASK: ApiInfo(HTTP_DELETE, DELETE_SCHEDULE_SQL_TASK, {}, {}, {}),
    DESCRIBE_SCHEDULE_SQL_TASK: ApiInfo(HTTP_GET, DESCRIBE_SCHEDULE_SQL_TASK, {}, {}, {}),
    MODIFY_SCHEDULE_SQL_TASK: ApiInfo(HTTP_PUT, MODIFY_SCHEDULE_SQL_TASK, {}, {}, {}),
    # APIs of account.
    ACTIVE_TLS_ACCOUNT: ApiInfo(HTTP_POST, ACTIVE_TLS_ACCOUNT, {}, {}, {}),
    # APIs of trace instance.
    CREATE_TRACE_INSTANCE: ApiInfo(HTTP_POST, CREATE_TRACE_INSTANCE, {}, {}, {}),
    DELETE_TRACE_INSTANCE: ApiInfo(HTTP_DELETE, DELETE_TRACE_INSTANCE, {}, {}, {}),
    MODIFY_TRACE_INSTANCE: ApiInfo(HTTP_PUT, MODIFY_TRACE_INSTANCE, {}, {}, {}),
    DESCRIBE_TRACE_INSTANCE: ApiInfo(HTTP_GET, DESCRIBE_TRACE_INSTANCE, {}, {}, {}),
    DESCRIBE_TRACE_INSTANCES: ApiInfo(HTTP_GET, DESCRIBE_TRACE_INSTANCES, {}, {}, {}),
    DESCRIBE_TRACE: ApiInfo(HTTP_POST, DESCRIBE_TRACE, {}, {}, {}),
    SEARCH_TRACES: ApiInfo(HTTP_POST, SEARCH_TRACES, {}, {}, {}),
    # APIs of account status.
    GET_ACCOUNT_STATUS: ApiInfo(HTTP_GET, GET_ACCOUNT_STATUS, {}, {}, {}),
    # APIs of alarm content template.
    CREATE_ALARM_CONTENT_TEMPLATE: ApiInfo(HTTP_POST, CREATE_ALARM_CONTENT_TEMPLATE, {}, {}, {}),
    # APIs of alarm webhook integration.
    CREATE_ALARM_WEBHOOK_INTEGRATION: ApiInfo(HTTP_POST, CREATE_ALARM_WEBHOOK_INTEGRATION, {}, {}, {}),
    DELETE_ALARM_WEBHOOK_INTEGRATION: ApiInfo(HTTP_DELETE, DELETE_ALARM_WEBHOOK_INTEGRATION, {}, {}, {}),
    # APIs of text analysis - app instance / scene meta / session answer.
    CREATE_APP_INSTANCE: ApiInfo(HTTP_POST, CREATE_APP_INSTANCE, {}, {}, {}),
    MODIFY_APP_INSTANCE: ApiInfo(HTTP_PUT, MODIFY_APP_INSTANCE, {}, {}, {}),
    DELETE_APP_INSTANCE: ApiInfo(HTTP_DELETE, DELETE_APP_INSTANCE, {}, {}, {}),
    DESCRIBE_APP_INSTANCES: ApiInfo(HTTP_GET, DESCRIBE_APP_INSTANCES, {}, {}, {}),
    CREATE_APP_SCENE_META: ApiInfo(HTTP_POST, CREATE_APP_SCENE_META, {}, {}, {}),
    MODIFY_APP_SCENE_META: ApiInfo(HTTP_PUT, MODIFY_APP_SCENE_META, {}, {}, {}),
    DELETE_APP_SCENE_META: ApiInfo(HTTP_DELETE, DELETE_APP_SCENE_META, {}, {}, {}),
    DESCRIBE_APP_SCENE_METAS: ApiInfo(HTTP_GET, DESCRIBE_APP_SCENE_METAS, {}, {}, {}),
    DESCRIBE_APP_SCENE_META: ApiInfo(HTTP_GET, DESCRIBE_APP_SCENE_META, {}, {}, {}),
    DESCRIBE_SESSION_ANSWER: ApiInfo(HTTP_POST, DESCRIBE_SESSION_ANSWER, {}, {}, {}),
}

# 支持 API Key 匿名鉴权的接口白名单。
_API_KEY_SUPPORTED_APIS = {PUT_LOGS, PUT_LOGS_V2}

HEADER_API_VERSION = "x-tls-apiversion"
API_VERSION_V_0_3_0 = "0.3.0"
API_VERSION_V_0_2_0 = "0.2.0"


class TLSService(Service):
    def __init__(self, endpoint: str, access_key_id: str, access_key_secret: str, region: str,
                 security_token: str = None, scheme: str = "https", timeout: int = 60,
                 api_version=API_VERSION_V_0_3_0, api_key: str = None):
        self.__endpoint = endpoint
        self.__access_key_id = access_key_id
        self.__access_key_secret = access_key_secret
        self.__region = region
        self.__security_token = security_token
        self.__scheme = scheme
        self.__timeout = timeout
        self.__api_version = api_version
        self.__api_key = api_key
        self.__auth_lock = threading.Lock()
        self.__retry_policy = None
        # 用户自定义 header 容器，与 Go SDK CommonRequest.Headers 对齐。
        # 合并语义：user-first → SDK overrides（SDK 内部 header 后写覆盖用户）。
        self.__custom_headers = {}

        self.check_scheme_and_endpoint()

        self.__logger = get_logger("tls-python-sdk-logger")
        self.__logger.info("Successfully initialize the TLS client.")

        super(TLSService, self).__init__(service_info=self.get_service_info(), api_info=API_INFO)

    def init(self):
        # When using an API key, only explicit AK/SK may authorize management calls.
        if not self.__api_key:
            super(TLSService, self).init()

    @classmethod
    def with_api_key(cls, endpoint: str, region: str, api_key: str, access_key_id: str = "",
                     access_key_secret: str = "", security_token: str = None, scheme: str = "https",
                     timeout: int = 60, api_version=API_VERSION_V_0_3_0):
        return cls(endpoint, access_key_id, access_key_secret, region, security_token=security_token,
                   scheme=scheme, timeout=timeout, api_version=api_version, api_key=api_key)

    def check_scheme_and_endpoint(self):
        schemes = {
            "http://": "http",
            "https://": "https",
        }

        for prefix, scheme in schemes.items():
            if self.__endpoint.startswith(prefix):
                self.__scheme = scheme
                self.__endpoint = self.__endpoint[len(prefix):]
                return

    def get_region(self):
        return self.__region

    def get_service_info(self):
        header = {}

        if self.__security_token is not None:
            header[X_SECURITY_TOKEN] = self.__security_token
        credentials = Credentials(ak=self.__access_key_id, sk=self.__access_key_secret,
                                  service="TLS", region=self.__region)
        service_info = ServiceInfo(host=self.__endpoint, header=header, credentials=credentials, scheme=self.__scheme,
                                   connection_timeout=self.__timeout, socket_timeout=self.__timeout)

        return service_info

    def __prepare_request(self, api: str, params: dict = None, body: dict = None, request_headers: dict = None,
                          doseq=False):
        if params is None:
            params = {}
        if body is None:
            body = {}

        # Keep the token header and signing credentials from the same configuration.
        with self.__auth_lock:
            request = self.prepare_request(self.api_info[api], params, doseq=doseq)
            credentials = self.service_info.credentials
            api_key = self.__api_key

        if request_headers is None:
            request_headers = {CONTENT_TYPE: APPLICATION_JSON}
        request.headers.update(request_headers)

        if "json" in request.headers[CONTENT_TYPE] and api != WEB_TRACKS:
            request.body = json.dumps(body)
        else:
            request.body = body[DATA]

        if len(request.body) != 0:
            if isinstance(request.body, str):
                request.headers[CONTENT_MD5] = hashlib.md5(request.body.encode("utf-8")).hexdigest()
            else:
                request.headers[CONTENT_MD5] = hashlib.md5(request.body).hexdigest()

        if api_key and api in _API_KEY_SUPPORTED_APIS:
            request.headers[X_TLS_ANONYMOUS_IDENTITY] = api_key
            request.headers.pop("Authorization", None)
            request.headers.pop(X_SECURITY_TOKEN, None)
        else:
            if api_key and not (credentials.ak and credentials.sk):
                raise TLSException(error_code="MissingCredentials",
                                   error_message="AK/SK credentials are required for TLS APIs except PutLogs "
                                                 "when initialized with api_key.")
            SignerV4.sign(request, credentials)

        return request

    def __request(self, api: str, params: dict = None, body: dict = None, request_headers: dict = None,
                  doseq=False, stream=False):
        if request_headers is None:
            request_headers = {HEADER_API_VERSION: self.__api_version}
        elif HEADER_API_VERSION not in request_headers:
            request_headers[HEADER_API_VERSION] = self.__api_version
        if CONTENT_TYPE not in request_headers:
            request_headers[CONTENT_TYPE] = APPLICATION_JSON
        # 与 Go SDK assembleHeader 对齐：user-first → SDK overrides。
        # 用户自定义 header 先写入，SDK 内部 header（API 版本、Content-Type、SourceType 等）后写覆盖。
        if self.__custom_headers:
            merged = dict(self.__custom_headers)
            if X_TLS_IS_MULTI_TOPIC_SEARCH in request_headers:
                for name in self.__custom_headers:
                    if name.lower() == X_TLS_IS_MULTI_TOPIC_SEARCH.lower():
                        merged.pop(name)
            merged.update(request_headers)
            request_headers = merged
        request = self.__prepare_request(api, params, body, request_headers, doseq=doseq)

        method = self.api_info[api].method
        url = request.build(doseq=doseq)

        policy = self.get_retry_policy()
        deadline = time.monotonic() + policy.total_timeout
        try_count = 0
        retry_index = 0
        while True:
            try_count += 1
            try:
                # if try_count == 1:
                #     self.__logger.info("TLS client is trying to request {}.".format(api))
                request_kwargs = {
                    "headers": request.headers,
                    "data": request.body,
                    "timeout": self.__timeout,
                }
                if stream:
                    request_kwargs["stream"] = True
                response = self.session.request(method, url, **request_kwargs)
            except Exception as e:
                if self.__can_retry(try_count, policy) is False or self.__should_retry_exception(e) is False:
                    raise TLSException(error_code=e.__class__.__name__, error_message=e.__str__())
                sleep_seconds = self.__calc_backoff_seconds(policy, retry_index + 1, deadline)
                if sleep_seconds <= 0:
                    raise TLSException(error_code="RequestTimeout",
                                       error_message="Request exceeded retry total timeout")
                time.sleep(sleep_seconds)
                retry_index += 1
            else:
                if response.status_code == 200:
                    # self.__logger.info("TLS client successfully got the response for requesting {}".format(api))
                    return response
                elif response.status_code in [429, 500, 502, 503, 504] and self.__can_retry(try_count, policy):
                    sleep_seconds = self.__calc_backoff_seconds(policy, retry_index + 1, deadline)
                    if sleep_seconds > 0:
                        time.sleep(sleep_seconds)
                        retry_index += 1
                        continue
                    raise TLSException(response)
                else:
                    raise TLSException(response)

    def reset_access_key_token(self, access_key_id: str, access_key_secret: str, security_token: str = None):
        with self.__auth_lock:
            self.__access_key_id = access_key_id
            self.__access_key_secret = access_key_secret
            self.__security_token = security_token
            self.service_info = self.get_service_info()

    def reset_api_key(self, api_key: str):
        with self.__auth_lock:
            self.__api_key = api_key

    def set_timeout(self, timeout: int):
        with self.__auth_lock:
            self.__timeout = timeout
            self.service_info = self.get_service_info()

    def set_retry_policy(self, policy):
        if policy is None:
            self.__retry_policy = None
            return
        self.__retry_policy = policy.normalize()

    def get_retry_policy(self):
        if self.__retry_policy is None:
            return RetryPolicy.default_policy()
        return self.__retry_policy.normalize()

    def set_custom_headers(self, headers):
        """设置/替换用户自定义 HTTP header，与 Go SDK CommonRequest.Headers 对齐。

        语义（与 Go SDK assembleHeader 一致）：
            - 客户端实例级生效，覆盖所有 API 调用。
            - 合并顺序为 user-first → SDK overrides：用户 header 先写入，
              SDK 内部 header（API 版本、Content-Type、SourceType、签名等）后写覆盖，
              用户无法借此绕过 SDK 必要协议字段。
            - 传入 None 或空 dict 视为清空。
        """
        if headers is None:
            self.__custom_headers = {}
            return
        if not isinstance(headers, dict):
            raise TLSException(error_code="InvalidArgument",
                               error_message="custom_headers must be a dict[str, str]")
        # 拷贝避免外部后续修改影响实例状态。
        self.__custom_headers = {str(k): str(v) for k, v in headers.items()}

    def add_custom_header(self, key: str, value: str):
        """单条追加自定义 header。"""
        if not key:
            raise TLSException(error_code="InvalidArgument", error_message="header key must be non-empty")
        self.__custom_headers[str(key)] = str(value)

    def get_custom_headers(self) -> dict:
        """返回当前自定义 header 的浅拷贝，便于业务侧只读检视。"""
        return dict(self.__custom_headers)

    def __can_retry(self, attempts, policy):
        if policy.max_attempts <= 0:
            return True
        return attempts < policy.max_attempts

    def __calc_backoff_seconds(self, policy, retry_index, deadline):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return 0
        sleep_seconds = policy.backoff_seconds(retry_index)
        if sleep_seconds > remaining:
            sleep_seconds = remaining
        return sleep_seconds

    def __should_retry_exception(self, e):
        try:
            from requests import exceptions as req_exc
        except Exception:
            return True

        return isinstance(e, (req_exc.Timeout, req_exc.ConnectionError, req_exc.ChunkedEncodingError,
                              req_exc.ContentDecodingError))

    def create_project(self, create_project_request: CreateProjectRequest) -> CreateProjectResponse:
        if create_project_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=CREATE_PROJECT, body=create_project_request.get_api_input())

        return CreateProjectResponse(response)

    def delete_project(self, delete_project_request: DeleteProjectRequest) -> DeleteProjectResponse:
        if delete_project_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_PROJECT, body=delete_project_request.get_api_input())

        return DeleteProjectResponse(response)

    def modify_project(self, modify_project_request: ModifyProjectRequest) -> ModifyProjectResponse:
        if modify_project_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_PROJECT, body=modify_project_request.get_api_input())

        return ModifyProjectResponse(response)

    def describe_project(self, describe_project_request: DescribeProjectRequest) -> DescribeProjectResponse:
        if describe_project_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_PROJECT, params=describe_project_request.get_api_input())

        return DescribeProjectResponse(response)

    def describe_projects(self, describe_projects_request: DescribeProjectsRequest) -> DescribeProjectsResponse:
        if describe_projects_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        params = describe_projects_request.get_api_input()
        response = self.__request(api=DESCRIBE_PROJECTS, params=params, doseq="TopicTypes" in params)

        return DescribeProjectsResponse(response)

    def create_topic(self, create_topic_request: CreateTopicRequest) -> CreateTopicResponse:
        if create_topic_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=CREATE_TOPIC, body=create_topic_request.get_api_input())

        return CreateTopicResponse(response)

    def delete_topic(self, delete_topic_request: DeleteTopicRequest) -> DeleteTopicResponse:
        if delete_topic_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_TOPIC, body=delete_topic_request.get_api_input())

        return DeleteTopicResponse(response)

    def modify_topic(self, modify_topic_request: ModifyTopicRequest) -> ModifyTopicResponse:
        if modify_topic_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_TOPIC, body=modify_topic_request.get_api_input())

        return ModifyTopicResponse(response)

    def describe_topic(self, describe_topic_request: DescribeTopicRequest) -> DescribeTopicResponse:
        if describe_topic_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_TOPIC, params=describe_topic_request.get_api_input())

        return DescribeTopicResponse(response)

    def describe_topics(self, describe_topics_request: DescribeTopicsRequest) -> DescribeTopicsResponse:
        if describe_topics_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        params = describe_topics_request.get_api_input()
        headers = {X_TLS_IS_MULTI_TOPIC_SEARCH: "true"} if params.get(REGION) or params.get(CURSOR) else None
        response = self.__request(api=DESCRIBE_TOPICS, params=params, request_headers=headers)

        return DescribeTopicsResponse(response)

    def create_index(self, create_index_request: CreateIndexRequest) -> CreateIndexResponse:
        if create_index_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=CREATE_INDEX, body=create_index_request.get_api_input())

        return CreateIndexResponse(response)

    def delete_index(self, delete_index_request: DeleteIndexRequest) -> DeleteIndexResponse:
        if delete_index_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_INDEX, body=delete_index_request.get_api_input())

        return DeleteIndexResponse(response)

    def modify_index(self, modify_index_request: ModifyIndexRequest) -> ModifyIndexResponse:
        if modify_index_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_INDEX, body=modify_index_request.get_api_input())

        return ModifyIndexResponse(response)

    def describe_index(self, describe_index_request: DescribeIndexRequest) -> DescribeIndexResponse:
        if describe_index_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_INDEX, params=describe_index_request.get_api_input())

        return DescribeIndexResponse(response)

    def create_processor(self, create_processor_request: CreateProcessorRequest) -> CreateProcessorResponse:
        if create_processor_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=CREATE_PROCESSOR, body=create_processor_request.get_api_input())

        return CreateProcessorResponse(response)

    def delete_processor(self, delete_processor_request: DeleteProcessorRequest) -> DeleteProcessorResponse:
        if delete_processor_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_PROCESSOR, body=delete_processor_request.get_api_input())

        return DeleteProcessorResponse(response)

    def modify_processor(self, modify_processor_request: ModifyProcessorRequest) -> ModifyProcessorResponse:
        if modify_processor_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_PROCESSOR, body=modify_processor_request.get_api_input())

        return ModifyProcessorResponse(response)

    def describe_processor(self, describe_processor_request: DescribeProcessorRequest) -> DescribeProcessorResponse:
        if describe_processor_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_PROCESSOR, params=describe_processor_request.get_api_input())

        return DescribeProcessorResponse(response)

    def describe_processors(self, describe_processors_request: DescribeProcessorsRequest) -> DescribeProcessorsResponse:
        if describe_processors_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_PROCESSORS, params=describe_processors_request.get_api_input())

        return DescribeProcessorsResponse(response)

    def exec_processor(self, exec_processor_request: ExecProcessorRequest) -> ExecProcessorResponse:
        if exec_processor_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=EXEC_PROCESSOR, body=exec_processor_request.get_api_input())

        return ExecProcessorResponse(response)

    def operate_processor(self, operate_processor_request: OperateProcessorRequest) -> OperateProcessorResponse:
        if operate_processor_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=OPERATE_PROCESSOR, body=operate_processor_request.get_api_input())

        return OperateProcessorResponse(response)

    def describe_topics_by_processor(self, request: DescribeTopicsByProcessorRequest) -> DescribeTopicsByProcessorResponse:
        if request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_TOPICS_BY_PROCESSOR, params=request.get_api_input())

        return DescribeTopicsByProcessorResponse(response)

    def bind_topic_processor(self, request: BindTopicProcessorRequest) -> BindTopicProcessorResponse:
        if request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=BIND_TOPIC_PROCESSOR, body=request.get_api_input())

        return BindTopicProcessorResponse(response)

    def batch_bind_topics(self, request: BatchBindTopicsRequest) -> BatchBindTopicsResponse:
        if request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=BATCH_BIND_TOPICS, body=request.get_api_input())

        return BatchBindTopicsResponse(response)

    def unbind_topic_processor(self, request: UnbindTopicProcessorRequest) -> UnbindTopicProcessorResponse:
        if request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=UNBIND_TOPIC_PROCESSOR, body=request.get_api_input())

        return UnbindTopicProcessorResponse(response)

    def describe_processor_by_topic(self, request: DescribeProcessorByTopicRequest) -> DescribeProcessorResponse:
        if request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_PROCESSOR_BY_TOPIC, params=request.get_api_input())

        return DescribeProcessorResponse(response)

    def describe_processor_bindings(self, request: DescribeProcessorBindingsRequest) -> DescribeProcessorBindingsResponse:
        if request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_PROCESSOR_BINDINGS, params=request.get_api_input())

        return DescribeProcessorBindingsResponse(response)

    def describe_processor_functions(self, request: DescribeProcessorFunctionsRequest) -> DescribeProcessorFunctionsResponse:
        if request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_PROCESSOR_FUNCTIONS, params=request.get_api_input())

        return DescribeProcessorFunctionsResponse(response)

    def put_logs(self, put_logs_request: PutLogsRequest) -> PutLogsResponse:
        if put_logs_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        api_input = put_logs_request.get_api_input()
        response = self.__request(api=PUT_LOGS, params=api_input[PARAMS], body=api_input[BODY],
                                  request_headers=api_input[REQUEST_HEADERS])

        return PutLogsResponse(response)

    def put_logs_v2(self, request: PutLogsV2Request) -> PutLogsResponse:
        log_group_list = LogGroupList()
        log_group = log_group_list.log_groups.add()  # pylint: disable=no-member
        _set_log_group_metadata(log_group, request.logs.source, request.logs.filename, request.logs.log_tags)
        for v in request.logs.logs:
            new_log = log_group.logs.add()
            new_log.time = v.time
            # 设置纳秒级时间戳（如果提供）
            if v.time_ns is not None and hasattr(new_log, "TimeNs"):
                new_log.TimeNs = v.time_ns
            for key in v.log_dict.keys():
                log_content = new_log.contents.add()
                log_content.key = str(key)
                log_content.value = str(v.log_dict[key])
        put_logs_request = PutLogsRequest(request.topic_id, log_group_list,
                                         request.hash_key, request.compression, request.content_md5,
                                         enable_nanosecond=request.enable_nanosecond)
        return self.put_logs(put_logs_request)

    def describe_cursor(self, describe_cursor_request: DescribeCursorRequest) -> DescribeCursorResponse:
        if describe_cursor_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        api_input = describe_cursor_request.get_api_input()
        response = self.__request(api=DESCRIBE_CURSOR, params=api_input[PARAMS], body=api_input[BODY])

        return DescribeCursorResponse(response)

    def describe_cursor_time(self, describe_cursor_time_request: DescribeCursorTimeRequest) -> DescribeCursorTimeResponse:
        if describe_cursor_time_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        api_input = describe_cursor_time_request.get_api_input()
        response = self.__request(api=DESCRIBE_CURSOR_TIME, params=api_input[PARAMS], body=api_input[BODY])

        return DescribeCursorTimeResponse(response)

    def consume_logs(self, consume_logs_request: ConsumeLogsRequest) -> ConsumeLogsResponse:
        if consume_logs_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        if consume_logs_request.original and consume_logs_request.processor_id:
            raise TLSException(error_code="InvalidArgument",
                               error_message="ProcessorId requires non-original consumption.")
        api_input = consume_logs_request.get_api_input()
        api = CONSUME_ORIGIN_LOGS if consume_logs_request.original else CONSUME_LOGS
        response = self.__request(api=api, params=api_input[PARAMS], body=api_input[BODY],
                                  request_headers=api_input[REQUEST_HEADERS])

        try:
            return ConsumeLogsResponse(response, compression=consume_logs_request.compression,
                                       original=consume_logs_request.original)
        except _OriginalLogDecodeError:
            # Let the server apply SkipInvalidIo at the original starting cursor.
            response = self.__request(api=CONSUME_LOGS, params=api_input[PARAMS], body=api_input[BODY],
                                      request_headers=api_input[REQUEST_HEADERS])
            return ConsumeLogsResponse(response, compression=consume_logs_request.compression)

    def search_logs(self, search_logs_request: SearchLogsRequest) -> SearchLogsResponse:
        if search_logs_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        headers = {HEADER_API_VERSION: API_VERSION_V_0_2_0}
        if search_logs_request.region_topics:
            headers[X_TLS_IS_MULTI_TOPIC_SEARCH] = "true"
        # 与 Go SDK 对齐，highlight=true 时注入 SourceType=front 头
        if search_logs_request.highlight is True:
            headers["SourceType"] = "front"

        response = self.__request(api=SEARCH_LOGS, body=search_logs_request.get_api_input(), request_headers=headers)

        return SearchLogsResponse(response)

    def search_logs_v2(self, search_logs_request: SearchLogsRequest) -> SearchLogsResponse:
        """
        :param search_logs_request:搜索日志，按照api-version 0.3.0进行
        :type search_logs_request:
        :return: SearchLogsResponse:搜索日志
        :rtype: SearchLogsResponse
        """
        if search_logs_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        headers = {HEADER_API_VERSION: API_VERSION_V_0_3_0}
        if search_logs_request.region_topics:
            headers[X_TLS_IS_MULTI_TOPIC_SEARCH] = "true"
        # 与 Go SDK 对齐，highlight=true 时注入 SourceType=front 头
        if search_logs_request.highlight is True:
            headers["SourceType"] = "front"
        response = self.__request(api=SEARCH_LOGS, body=search_logs_request.get_api_input(), request_headers=headers)

        return SearchLogsResponse(response)

    def describe_log_context(self, describe_log_context_request: DescribeLogContextRequest) \
            -> DescribeLogContextResponse:
        if describe_log_context_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_LOG_CONTEXT, body=describe_log_context_request.get_api_input())

        return DescribeLogContextResponse(response)

    def web_tracks(self, web_tracks_request: WebTracksRequest) -> WebTracksResponse:
        if web_tracks_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        api_input = web_tracks_request.get_api_input()
        response = self.__request(api=WEB_TRACKS, params=api_input[PARAMS], body=api_input[BODY],
                                  request_headers=api_input[REQUEST_HEADERS])

        return WebTracksResponse(response)

    def describe_histogram(self, describe_histogram_request: DescribeHistogramRequest) -> DescribeHistogramResponse:
        """
        Deprecated, use describe_histogram_v1 instead.
        """
        if describe_histogram_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_HISTOGRAM, body=describe_histogram_request.get_api_input())

        return DescribeHistogramResponse(response)

    def describe_histogram_v1(self, describe_histogram_v1_request: DescribeHistogramV1Request) -> DescribeHistogramV1Response:
        if describe_histogram_v1_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        request_headers = {X_TLS_IS_MULTI_TOPIC_SEARCH: "true"} if describe_histogram_v1_request.region_topics else None
        response = self.__request(
            api=DESCRIBE_HISTOGRAM_V1, body=describe_histogram_v1_request.get_api_input(),
            request_headers=request_headers)

        return DescribeHistogramV1Response(response)

    def create_download_task(self, create_download_task_request: CreateDownloadTaskRequest) \
            -> CreateDownloadTaskResponse:
        if create_download_task_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=CREATE_DOWNLOAD_TASK, body=create_download_task_request.get_api_input())

        return CreateDownloadTaskResponse(response)

    def describe_download_tasks(self, describe_download_tasks_request: DescribeDownloadTasksRequest) \
            -> DescribeDownloadTasksResponse:
        if describe_download_tasks_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_DOWNLOAD_TASKS, params=describe_download_tasks_request.get_api_input())

        return DescribeDownloadTasksResponse(response)

    def describe_download_url(self, describe_download_url_request: DescribeDownloadUrlRequest) \
            -> DescribeDownloadUrlResponse:
        if describe_download_url_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_DOWNLOAD_URL, params=describe_download_url_request.get_api_input())

        return DescribeDownloadUrlResponse(response)

    def create_log_back_flow_task(self, create_log_back_flow_task_request: CreateLogBackFlowTaskRequest) \
            -> CreateLogBackFlowTaskResponse:
        if create_log_back_flow_task_request.check_validation() is False:
            message = ("ScheduleSqlTaskInfo is not supported for creation. Use ETLTaskInfo."
                       if create_log_back_flow_task_request.schedule_sql_task_info is not None
                       else "Invalid request, please check it")
            raise TLSException(error_code="InvalidArgument", error_message=message)
        response = self.__request(api=CREATE_LOG_BACK_FLOW_TASK,
                                  body=create_log_back_flow_task_request.get_api_input())

        return CreateLogBackFlowTaskResponse(response)

    def delete_log_back_flow_task(self, delete_log_back_flow_task_request: DeleteLogBackFlowTaskRequest) \
            -> DeleteLogBackFlowTaskResponse:
        if delete_log_back_flow_task_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_LOG_BACK_FLOW_TASK,
                                  body=delete_log_back_flow_task_request.get_api_input())

        return DeleteLogBackFlowTaskResponse(response)

    def describe_log_back_flow_tasks(self, describe_log_back_flow_tasks_request: DescribeLogBackFlowTasksRequest) \
            -> DescribeLogBackFlowTasksResponse:
        if describe_log_back_flow_tasks_request.check_validation() is False:
            message = ("ScheduleSQLTaskId is not supported as a filter. Use ETLTaskId."
                       if describe_log_back_flow_tasks_request.schedule_sql_task_id is not None
                       else "Invalid request, please check it")
            raise TLSException(error_code="InvalidArgument", error_message=message)
        response = self.__request(api=DESCRIBE_LOG_BACK_FLOW_TASKS,
                                  params=describe_log_back_flow_tasks_request.get_api_input(), doseq=True)

        return DescribeLogBackFlowTasksResponse(response)

    def modify_log_back_flow_task(self, modify_log_back_flow_task_request: ModifyLogBackFlowTaskRequest) \
            -> ModifyLogBackFlowTaskResponse:
        if modify_log_back_flow_task_request.check_validation() is False:
            message = ("ScheduleSqlTaskInfo is not supported for modification. Use ETLTaskInfo."
                       if modify_log_back_flow_task_request.schedule_sql_task_info is not None
                       else "Invalid request, please check it")
            raise TLSException(error_code="InvalidArgument", error_message=message)
        response = self.__request(api=MODIFY_LOG_BACK_FLOW_TASK,
                                  body=modify_log_back_flow_task_request.get_api_input())

        return ModifyLogBackFlowTaskResponse(response)

    def describe_shards(self, describe_shards_request: DescribeShardsRequest) -> DescribeShardsResponse:
        if describe_shards_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_SHARDS, params=describe_shards_request.get_api_input())

        return DescribeShardsResponse(response)

    def manual_shard_split(self, manual_shard_split_request: ManualShardSplitRequest) -> ManualShardSplitResponse:
        if manual_shard_split_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MANUAL_SHARD_SPLIT, body=manual_shard_split_request.get_api_input())

        return ManualShardSplitResponse(response)

    def manual_merge_shard(self, request: ManualMergeShardRequest) -> ManualMergeShardResponse:
        if not request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MANUAL_MERGE_SHARD, body=request.get_api_input())
        return ManualMergeShardResponse(response)

    def create_host_group(self, create_host_group_request: CreateHostGroupRequest) -> CreateHostGroupResponse:
        if create_host_group_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=CREATE_HOST_GROUP, body=create_host_group_request.get_api_input())

        return CreateHostGroupResponse(response)

    def delete_host_group(self, delete_host_group_request: DeleteHostGroupRequest) -> DeleteHostGroupResponse:
        if delete_host_group_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_HOST_GROUP, body=delete_host_group_request.get_api_input())

        return DeleteHostGroupResponse(response)

    def modify_host_group(self, modify_host_group_request: ModifyHostGroupRequest) -> ModifyHostGroupResponse:
        if modify_host_group_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_HOST_GROUP, body=modify_host_group_request.get_api_input())

        return ModifyHostGroupResponse(response)

    def describe_host_group(self, describe_host_group_request: DescribeHostGroupRequest) -> DescribeHostGroupResponse:
        if describe_host_group_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_HOST_GROUP, params=describe_host_group_request.get_api_input())

        return DescribeHostGroupResponse(response)

    def describe_host_groups(self, describe_host_groups_request: DescribeHostGroupsRequest) \
            -> DescribeHostGroupsResponse:
        if describe_host_groups_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_HOST_GROUPS, params=describe_host_groups_request.get_api_input())

        return DescribeHostGroupsResponse(response)

    def describe_host_group_v2(self, describe_host_group_request: DescribeHostGroupRequestV2) \
            -> DescribeHostGroupResponseV2:
        if describe_host_group_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_HOST_GROUP_V2, params=describe_host_group_request.get_api_input())

        return DescribeHostGroupResponseV2(response)

    def describe_host_groups_v2(self, describe_host_groups_request: DescribeHostGroupsRequestV2) \
            -> DescribeHostGroupsResponseV2:
        if describe_host_groups_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_HOST_GROUPS_V2, params=describe_host_groups_request.get_api_input())

        return DescribeHostGroupsResponseV2(response)

    def describe_hosts(self, describe_hosts_request: DescribeHostsRequest) -> DescribeHostsResponse:
        if describe_hosts_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_HOSTS, params=describe_hosts_request.get_api_input())

        return DescribeHostsResponse(response)

    def delete_host(self, delete_host_request: DeleteHostRequest) -> DeleteHostResponse:
        if delete_host_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_HOST, body=delete_host_request.get_api_input())

        return DeleteHostResponse(response)

    def describe_host_group_rules(self, describe_host_group_rules_request: DescribeHostGroupRulesRequest) \
            -> DescribeHostGroupRulesResponse:
        if describe_host_group_rules_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_HOST_GROUP_RULES, params=describe_host_group_rules_request.get_api_input())

        return DescribeHostGroupRulesResponse(response)

    def modify_host_groups_auto_update(self, modify_host_groups_auto_update_request: ModifyHostGroupsAutoUpdateRequest) \
            -> ModifyHostGroupsAutoUpdateResponse:
        if modify_host_groups_auto_update_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_HOST_GROUPS_AUTO_UPDATE,
                                  body=modify_host_groups_auto_update_request.get_api_input())

        return ModifyHostGroupsAutoUpdateResponse(response)

    def delete_abnormal_hosts(self, delete_abnormal_hosts_request: DeleteAbnormalHostsRequest) \
            -> DeleteAbnormalHostsResponse:
        if not delete_abnormal_hosts_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_ABNORMAL_HOSTS, body=delete_abnormal_hosts_request.get_api_input())

        return DeleteAbnormalHostsResponse(response)

    def create_rule(self, create_rule_request: CreateRuleRequest) -> CreateRuleResponse:
        if create_rule_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=CREATE_RULE, body=create_rule_request.get_api_input())

        return CreateRuleResponse(response)

    def delete_rule(self, delete_rule_request: DeleteRuleRequest) -> DeleteRuleResponse:
        if delete_rule_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_RULE, body=delete_rule_request.get_api_input())

        return DeleteRuleResponse(response)

    def modify_rule(self, modify_rule_request: ModifyRuleRequest) -> ModifyRuleResponse:
        if modify_rule_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_RULE, body=modify_rule_request.get_api_input())

        return ModifyRuleResponse(response)

    def describe_rule(self, describe_rule_request: DescribeRuleRequest) -> DescribeRuleResponse:
        if describe_rule_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_RULE, params=describe_rule_request.get_api_input())

        return DescribeRuleResponse(response)

    def describe_rule_v2(self, describe_rule_request: DescribeRuleRequestV2) -> DescribeRuleResponseV2:
        if describe_rule_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_RULE_V2, params=describe_rule_request.get_api_input())

        return DescribeRuleResponseV2(response)

    def describe_bound_host_groups(self, describe_bound_host_groups_request: DescribeBoundHostGroupsRequest) \
            -> DescribeBoundHostGroupsResponse:
        if describe_bound_host_groups_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_BOUND_HOST_GROUPS,
                                  params=describe_bound_host_groups_request.get_api_input())

        return DescribeBoundHostGroupsResponse(response)

    def describe_rules(self, describe_rules_request: DescribeRulesRequest) -> DescribeRulesResponse:
        if describe_rules_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_RULES, params=describe_rules_request.get_api_input())

        return DescribeRulesResponse(response)

    def apply_rule_to_host_groups(self, apply_rule_to_host_groups_request: ApplyRuleToHostGroupsRequest) \
            -> ApplyRuleToHostGroupsResponse:
        if apply_rule_to_host_groups_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=APPLY_RULE_TO_HOST_GROUPS, body=apply_rule_to_host_groups_request.get_api_input())

        return ApplyRuleToHostGroupsResponse(response)

    def delete_rule_from_host_groups(self, delete_rule_from_host_groups_request: DeleteRuleFromHostGroupsRequest) \
            -> DeleteRuleFromHostGroupsResponse:
        if delete_rule_from_host_groups_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_RULE_FROM_HOST_GROUPS,
                                  body=delete_rule_from_host_groups_request.get_api_input())

        return DeleteRuleFromHostGroupsResponse(response)

    def create_alarm_notify_group(self, create_alarm_notify_group_request: CreateAlarmNotifyGroupRequest) \
            -> CreateAlarmNotifyGroupResponse:
        if create_alarm_notify_group_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=CREATE_ALARM_NOTIFY_GROUP, body=create_alarm_notify_group_request.get_api_input())

        return CreateAlarmNotifyGroupResponse(response)

    def delete_alarm_notify_group(self, delete_alarm_notify_group_request: DeleteAlarmNotifyGroupRequest) \
            -> DeleteAlarmNotifyGroupResponse:
        if delete_alarm_notify_group_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_ALARM_NOTIFY_GROUP, body=delete_alarm_notify_group_request.get_api_input())

        return DeleteAlarmNotifyGroupResponse(response)

    def modify_alarm_notify_group(self, modify_alarm_notify_group_request: ModifyAlarmNotifyGroupRequest) \
            -> ModifyAlarmNotifyGroupResponse:
        if modify_alarm_notify_group_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_ALARM_NOTIFY_GROUP, body=modify_alarm_notify_group_request.get_api_input())

        return ModifyAlarmNotifyGroupResponse(response)

    def describe_alarm_notify_groups(self, describe_alarm_notify_groups_request: DescribeAlarmNotifyGroupsRequest) \
            -> DescribeAlarmNotifyGroupsResponse:
        if describe_alarm_notify_groups_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_ALARM_NOTIFY_GROUPS, params=describe_alarm_notify_groups_request.get_api_input())

        return DescribeAlarmNotifyGroupsResponse(response)

    def create_alarm(self, create_alarm_request: CreateAlarmRequest) -> CreateAlarmResponse:
        if create_alarm_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=CREATE_ALARM, body=create_alarm_request.get_api_input())

        return CreateAlarmResponse(response)

    def delete_alarm(self, delete_alarm_request: DeleteAlarmRequest) -> DeleteAlarmResponse:
        if delete_alarm_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_ALARM, body=delete_alarm_request.get_api_input())

        return DeleteAlarmResponse(response)

    def delete_alarm_content_template(self, delete_alarm_content_template_request: DeleteAlarmContentTemplateRequest) \
            -> DeleteAlarmContentTemplateResponse:
        if delete_alarm_content_template_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_ALARM_CONTENT_TEMPLATE, body=delete_alarm_content_template_request.get_api_input())

        return DeleteAlarmContentTemplateResponse(response)

    def modify_alarm(self, modify_alarm_request: ModifyAlarmRequest) -> ModifyAlarmResponse:
        if modify_alarm_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_ALARM, body=modify_alarm_request.get_api_input())

        return ModifyAlarmResponse(response)

    def describe_alarms(self, describe_alarms_request: DescribeAlarmsRequest) -> DescribeAlarmsResponse:
        if describe_alarms_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_ALARMS, params=describe_alarms_request.get_api_input())

        return DescribeAlarmsResponse(response)

    def modify_alarm_content_template(self, modify_alarm_content_template_request: ModifyAlarmContentTemplateRequest) -> ModifyAlarmContentTemplateResponse:
        if modify_alarm_content_template_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_ALARM_CONTENT_TEMPLATE,
                                  body=modify_alarm_content_template_request.get_api_input())

        return ModifyAlarmContentTemplateResponse(response)

    def modify_alarm_webhook_integration(self, modify_alarm_webhook_integration_request: ModifyAlarmWebhookIntegrationRequest) -> ModifyAlarmWebhookIntegrationResponse:
        if modify_alarm_webhook_integration_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_ALARM_WEBHOOK_INTEGRATION,
                                  body=modify_alarm_webhook_integration_request.get_api_input())

        return ModifyAlarmWebhookIntegrationResponse(response)

    def open_kafka_consumer(self, open_kafka_consumer_request: OpenKafkaConsumerRequest) -> OpenKafkaConsumerResponse:
        if open_kafka_consumer_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=OPEN_KAFKA_CONSUMER, body=open_kafka_consumer_request.get_api_input())

        return OpenKafkaConsumerResponse(response)

    def close_kafka_consumer(self, close_kafka_consumer_request: CloseKafkaConsumerRequest) \
            -> CloseKafkaConsumerResponse:
        if close_kafka_consumer_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=CLOSE_KAFKA_CONSUMER, body=close_kafka_consumer_request.get_api_input())

        return CloseKafkaConsumerResponse(response)

    def describe_kafka_consumer(self, describe_kafka_consumer_request: DescribeKafkaConsumerRequest) \
            -> DescribeKafkaConsumerResponse:
        if describe_kafka_consumer_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_KAFKA_CONSUMER, params=describe_kafka_consumer_request.get_api_input())

        return DescribeKafkaConsumerResponse(response)

    def create_consumer_group(self, create_consumer_group_request: CreateConsumerGroupRequest) \
            -> CreateConsumerGroupResponse:
        if not create_consumer_group_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=CREATE_CONSUMER_GROUP, body=create_consumer_group_request.get_api_input())

        return CreateConsumerGroupResponse(response)

    def delete_consumer_group(self, delete_consumer_group_request: DeleteConsumerGroupRequest) \
            -> DeleteConsumerGroupResponse:
        if not delete_consumer_group_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_CONSUMER_GROUP, body=delete_consumer_group_request.get_api_input())

        return DeleteConsumerGroupResponse(response)

    def modify_consumer_group(self, modify_consumer_group_request: ModifyConsumerGroupRequest) \
            -> ModifyConsumerGroupResponse:
        if not modify_consumer_group_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_CONSUMER_GROUP, body=modify_consumer_group_request.get_api_input())

        return ModifyConsumerGroupResponse(response)

    def describe_consumer_groups(self, describe_consumer_groups_request: DescribeConsumerGroupsRequest) \
            -> DescribeConsumerGroupsResponse:
        if not describe_consumer_groups_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_CONSUMER_GROUPS, params=describe_consumer_groups_request.get_api_input())

        return DescribeConsumerGroupsResponse(response)

    def consumer_heartbeat(self, consumer_heartbeat_request: ConsumerHeartbeatRequest) -> ConsumerHeartbeatResponse:
        if not consumer_heartbeat_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=CONSUMER_HEARTBEAT, body=consumer_heartbeat_request.get_api_input())

        return ConsumerHeartbeatResponse(response)

    def modify_checkpoint(self, modify_checkpoint_request: ModifyCheckpointRequest) -> ModifyCheckpointResponse:
        if not modify_checkpoint_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_CHECKPOINT, body=modify_checkpoint_request.get_api_input())

        return ModifyCheckpointResponse(response)

    def reset_checkpoint(self, reset_checkpoint_request: ResetCheckpointRequest) -> ResetCheckpointResponse:
        if not reset_checkpoint_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=RESET_CHECKPOINT, body=reset_checkpoint_request.get_api_input())

        return ResetCheckpointResponse(response)

    def describe_checkpoint(self, describe_checkpoint_request: DescribeCheckpointRequest) -> DescribeCheckpointResponse:
        if not describe_checkpoint_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        api_input = describe_checkpoint_request.get_api_input()
        response = self.__request(api=DESCRIBE_CHECKPOINT, params=api_input[PARAMS], body=api_input[BODY])

        return DescribeCheckpointResponse(response)

    def add_tags_to_resource(self, add_tags_to_resource_request: AddTagsToResourceRequest) -> AddTagsToResourceResponse:
        if not add_tags_to_resource_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=ADD_TAGS_TO_RESOURCE, body=add_tags_to_resource_request.get_api_input())

        return AddTagsToResourceResponse(response)

    def remove_tags_from_resource(self, remove_tags_from_resource_request: RemoveTagsFromResourceRequest) \
            -> RemoveTagsFromResourceResponse:
        if not remove_tags_from_resource_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=REMOVE_TAGS_FROM_RESOURCE, body=remove_tags_from_resource_request.get_api_input())

        return RemoveTagsFromResourceResponse(response)

    def tag_resources(self, tag_resources_request: TagResourcesRequest) -> TagResourcesResponse:
        if not tag_resources_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=TAG_RESOURCES, body=tag_resources_request.get_api_input())

        return TagResourcesResponse(response)

    def untag_resources(self, untag_resources_request: UntagResourcesRequest) -> UntagResourcesResponse:
        if not untag_resources_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=UNTAG_RESOURCES, body=untag_resources_request.get_api_input())

        return UntagResourcesResponse(response)

    def create_import_task(self, create_import_task_request: CreateImportTaskRequest) -> CreateImportTaskResponse:
        response = self.__request(api=CREATE_IMPORT_TASK, body=create_import_task_request.get_api_input())
        return CreateImportTaskResponse(response)

    def delete_import_task(self, delete_import_task_request: DeleteImportTaskRequest) -> DeleteImportTaskResponse:
        if not delete_import_task_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_IMPORT_TASK, body=delete_import_task_request.get_api_input())
        return DeleteImportTaskResponse(response)

    def modify_import_task(self, modify_import_task_request: ModifyImportTaskRequest) -> ModifyImportTaskResponse:
        response = self.__request(api=MODIFY_IMPORT_TASK, body=modify_import_task_request.get_api_input())
        return ModifyImportTaskResponse(response)

    def modify_schedule_sql_task(self, modify_schedule_sql_task_request: ModifyScheduleSqlTaskRequest) -> ModifyScheduleSqlTaskResponse:
        if modify_schedule_sql_task_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_SCHEDULE_SQL_TASK, body=modify_schedule_sql_task_request.get_api_input())
        return ModifyScheduleSqlTaskResponse(response)

    def describe_import_task(self, describe_import_task_request: DescribeImportTaskRequest) -> DescribeImportTaskResponse:
        if describe_import_task_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_IMPORT_TASK, params=describe_import_task_request.get_api_input())
        return DescribeImportTaskResponse(response)

    def describe_import_tasks(self, describe_import_tasks_request: DescribeImportTasksRequest) -> DescribeImportTasksResponse:
        response = self.__request(api=DESCRIBE_IMPORT_TASKS, params=describe_import_tasks_request.get_api_input())
        return DescribeImportTasksResponse(response)

    def create_shipper(self, create_shipper_request: CreateShipperRequest) -> CreateShipperResponse:
        response = self.__request(api=CREATE_SHIPPER, body=create_shipper_request.get_api_input())
        return CreateShipperResponse(response)

    def delete_shipper(self, delete_shipper_request: DeleteShipperRequest) -> DeleteShipperResponse:
        if not delete_shipper_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_SHIPPER, body=delete_shipper_request.get_api_input())
        return DeleteShipperResponse(response)

    def delete_etl_task(self, delete_etl_task_request: DeleteETLTaskRequest) -> DeleteETLTaskResponse:
        if not delete_etl_task_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_ETL_TASK, body=delete_etl_task_request.get_api_input())
        return DeleteETLTaskResponse(response)

    def modify_shipper(self, modify_shipper_request: ModifyShipperRequest) -> ModifyShipperResponse:
        if not modify_shipper_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_SHIPPER, body=modify_shipper_request.get_api_input())
        return ModifyShipperResponse(response)

    def describe_shipper(self, describe_shipper_request: DescribeShipperRequest) -> DescribeShipperResponse:

        if not describe_shipper_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_SHIPPER, params=describe_shipper_request.get_api_input())
        return DescribeShipperResponse(response)

    def describe_etl_task(self, describe_etl_task_request: DescribeETLTaskRequest) -> DescribeETLTaskResponse:
        if describe_etl_task_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_ETL_TASK, params=describe_etl_task_request.get_api_input())
        return DescribeETLTaskResponse(response)

    def describe_etl_tasks(self, describe_etl_tasks_request: DescribeETLTasksRequest) -> DescribeETLTasksResponse:
        """查询 ETL 任务列表，对应服务端 DescribeETLTasks 接口。"""
        if not describe_etl_tasks_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_ETL_TASKS, params=describe_etl_tasks_request.get_api_input())
        return DescribeETLTasksResponse(response)

    def create_trace_instance(self, create_trace_instance_request: CreateTraceInstanceRequest) -> CreateTraceInstanceResponse:
        if create_trace_instance_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=CREATE_TRACE_INSTANCE, body=create_trace_instance_request.get_api_input())
        return CreateTraceInstanceResponse(response)

    def delete_trace_instance(self, delete_trace_instance_request: DeleteTraceInstanceRequest) -> DeleteTraceInstanceResponse:
        if delete_trace_instance_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_TRACE_INSTANCE, body=delete_trace_instance_request.get_api_input())
        return DeleteTraceInstanceResponse(response)

    def describe_trace_instance(self, describe_trace_instance_request: DescribeTraceInstanceRequest) -> DescribeTraceInstanceResponse:
        if describe_trace_instance_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_TRACE_INSTANCE,
                                  params=describe_trace_instance_request.get_api_input())
        return DescribeTraceInstanceResponse(response)

    def describe_trace_instances(self, describe_trace_instances_request: DescribeTraceInstancesRequest) -> DescribeTraceInstancesResponse:
        if describe_trace_instances_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_TRACE_INSTANCES,
                                  params=describe_trace_instances_request.get_api_input())
        return DescribeTraceInstancesResponse(response)

    def active_tls_account(self) -> ActiveTlsAccountResponse:
        """\
        激活TLS账户
        :return: ActiveTlsAccountResponse
        :rtype: ActiveTlsAccountResponse
        """
        response = self.__request(api=ACTIVE_TLS_ACCOUNT, body={})
        return ActiveTlsAccountResponse(response)

    def describe_shippers(self, describe_shippers_request: DescribeShippersRequest) -> DescribeShippersResponse:
        response = self.__request(api=DESCRIBE_SHIPPERS, params=describe_shippers_request.get_api_input())
        return DescribeShippersResponse(response)

    def cancel_download_task(self, cancel_download_task_request) -> 'CancelDownloadTaskResponse':
        if not cancel_download_task_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=CANCEL_DOWNLOAD_TASK, body=cancel_download_task_request.get_api_input())
        return CancelDownloadTaskResponse(response)

    def modify_trace_instance(self, modify_trace_instance_request: ModifyTraceInstanceRequest) -> ModifyTraceInstanceResponse:
        """修改 Trace 实例

        :param modify_trace_instance_request: 修改请求
        :type modify_trace_instance_request: ModifyTraceInstanceRequest
        :return: 修改结果
        :rtype: ModifyTraceInstanceResponse
        """
        if not modify_trace_instance_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_TRACE_INSTANCE, body=modify_trace_instance_request.get_api_input())
        return ModifyTraceInstanceResponse(response)

    def search_traces(self, search_traces_request: SearchTracesRequest) -> SearchTracesResponse:
        """查询 Trace 列表

        :param search_traces_request: 查询请求
        :type search_traces_request: SearchTracesRequest
        :return: 查询结果
        :rtype: SearchTracesResponse
        """
        if search_traces_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=SEARCH_TRACES, body=search_traces_request.get_api_input())
        return SearchTracesResponse(response)

    def get_account_status(self, get_account_status_request: GetAccountStatusRequest) -> GetAccountStatusResponse:
        if get_account_status_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=GET_ACCOUNT_STATUS, params=get_account_status_request.get_api_input())
        return GetAccountStatusResponse(response)

    def describe_trace(self, describe_trace_request: DescribeTraceRequest) -> DescribeTraceResponse:
        """查询Trace详情

        :param describe_trace_request: 查询Trace请求
        :type describe_trace_request: DescribeTraceRequest
        :return: Trace详情响应
        :rtype: DescribeTraceResponse
        """
        if describe_trace_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_TRACE, body=describe_trace_request.get_api_input())
        return DescribeTraceResponse(response)

    def create_etl_task(self, create_etl_task_request: CreateETLTaskRequest) -> CreateETLTaskResponse:
        if create_etl_task_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=CREATE_ETL_TASK, body=create_etl_task_request.get_api_input())
        return CreateETLTaskResponse(response)

    def modify_etl_task(self, modify_etl_task_request: ModifyETLTaskRequest) -> ModifyETLTaskResponse:
        if modify_etl_task_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_ETL_TASK, body=modify_etl_task_request.get_api_input())
        return ModifyETLTaskResponse(response)

    def modify_etl_task_status(self, modify_etl_task_status_request: ModifyETLTaskStatusRequest) -> ModifyETLTaskStatusResponse:
        if modify_etl_task_status_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_ETL_TASK_STATUS, body=modify_etl_task_status_request.get_api_input())
        return ModifyETLTaskStatusResponse(response)

    def create_schedule_sql_task(self, create_schedule_sql_task_request: CreateScheduleSqlTaskRequest) -> CreateScheduleSqlTaskResponse:
        if create_schedule_sql_task_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=CREATE_SCHEDULE_SQL_TASK, body=create_schedule_sql_task_request.get_api_input())
        return CreateScheduleSqlTaskResponse(response)

    def delete_schedule_sql_task(self, delete_schedule_sql_task_request: DeleteScheduleSqlTaskRequest) -> DeleteScheduleSqlTaskResponse:
        if not delete_schedule_sql_task_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_SCHEDULE_SQL_TASK, body=delete_schedule_sql_task_request.get_api_input())
        return DeleteScheduleSqlTaskResponse(response)

    def describe_schedule_sql_task(self, describe_schedule_sql_task_request: DescribeScheduleSqlTaskRequest) -> DescribeScheduleSqlTaskResponse:
        if describe_schedule_sql_task_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_SCHEDULE_SQL_TASK, params=describe_schedule_sql_task_request.get_api_input())
        return DescribeScheduleSqlTaskResponse(response)

    def describe_schedule_sql_tasks(self, describe_schedule_sql_tasks_request: DescribeScheduleSqlTasksRequest) -> DescribeScheduleSqlTasksResponse:
        response = self.__request(api=DESCRIBE_SCHEDULE_SQL_TASKS, params=describe_schedule_sql_tasks_request.get_api_input())
        return DescribeScheduleSqlTasksResponse(response)

    def create_alarm_content_template(self,
                                     create_alarm_content_template_request: CreateAlarmContentTemplateRequest) \
            -> CreateAlarmContentTemplateResponse:
        """创建告警通知内容模版

        :param create_alarm_content_template_request: 创建告警通知内容模版请求
        :type create_alarm_content_template_request: CreateAlarmContentTemplateRequest
        :return: 创建告警通知内容模版响应
        :rtype: CreateAlarmContentTemplateResponse
        """
        if create_alarm_content_template_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument",
                               error_message="Invalid request, please check it")
        response = self.__request(api=CREATE_ALARM_CONTENT_TEMPLATE,
                                  body=create_alarm_content_template_request.get_api_input())
        return CreateAlarmContentTemplateResponse(response)

    def create_alarm_webhook_integration(self, create_alarm_webhook_integration_request: CreateAlarmWebhookIntegrationRequest) -> CreateAlarmWebhookIntegrationResponse:
        """创建告警Webhook集成配置

        :param create_alarm_webhook_integration_request: 创建告警Webhook集成请求
        :type create_alarm_webhook_integration_request: CreateAlarmWebhookIntegrationRequest
        :return: 创建告警Webhook集成响应
        :rtype: CreateAlarmWebhookIntegrationResponse
        """
        if create_alarm_webhook_integration_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=CREATE_ALARM_WEBHOOK_INTEGRATION,
                                  body=create_alarm_webhook_integration_request.get_api_input())
        return CreateAlarmWebhookIntegrationResponse(response)

    def delete_alarm_webhook_integration(self, delete_alarm_webhook_integration_request: DeleteAlarmWebhookIntegrationRequest) -> DeleteAlarmWebhookIntegrationResponse:
        """删除告警 Webhook 集成配置

        :param delete_alarm_webhook_integration_request: 删除告警 Webhook 集成配置请求
        :type delete_alarm_webhook_integration_request: DeleteAlarmWebhookIntegrationRequest
        :return: 删除告警 Webhook 集成配置响应
        :rtype: DeleteAlarmWebhookIntegrationResponse
        """
        if delete_alarm_webhook_integration_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_ALARM_WEBHOOK_INTEGRATION,
                                  body=delete_alarm_webhook_integration_request.get_api_input())
        return DeleteAlarmWebhookIntegrationResponse(response)

    def describe_alarm_content_templates(self, describe_alarm_content_templates_request: DescribeAlarmContentTemplatesRequest) -> DescribeAlarmContentTemplatesResponse:
        """查询告警通知内容模版列表

        :param describe_alarm_content_templates_request: 查询请求
        :type describe_alarm_content_templates_request: DescribeAlarmContentTemplatesRequest
        :return: 查询结果
        :rtype: DescribeAlarmContentTemplatesResponse
        """
        if describe_alarm_content_templates_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_ALARM_CONTENT_TEMPLATES,
                                  params=describe_alarm_content_templates_request.get_api_input())
        return DescribeAlarmContentTemplatesResponse(response)

    def describe_alarm_webhook_integrations(self,
                                            describe_alarm_webhook_integrations_request: DescribeAlarmWebhookIntegrationsRequest) \
            -> DescribeAlarmWebhookIntegrationsResponse:
        """查询告警 Webhook 集成配置列表"""
        if describe_alarm_webhook_integrations_request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_ALARM_WEBHOOK_INTEGRATIONS,
                                  params=describe_alarm_webhook_integrations_request.get_api_input())
        return DescribeAlarmWebhookIntegrationsResponse(response)

    def list_tags_for_resources(self, list_tags_for_resources_request: ListTagsForResourcesRequest) -> ListTagsForResourcesResponse:
        """查询资源标签

        :param list_tags_for_resources_request: 查询请求
        :return: 查询结果
        """
        if not list_tags_for_resources_request.check_validation():
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=LIST_TAGS_FOR_RESOURCES,
                                  body=list_tags_for_resources_request.get_api_input())
        return ListTagsForResourcesResponse(response)

    # ===== Text Analysis - App Instance / Scene Meta / Session Answer =====

    def create_app_instance(self, request: CreateAppInstanceRequest) -> CreateAppInstanceResponse:
        if request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=CREATE_APP_INSTANCE, body=request.get_api_input())
        return CreateAppInstanceResponse(response)

    def modify_app_instance(self, request: ModifyAppInstanceRequest) -> ModifyAppInstanceResponse:
        if request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_APP_INSTANCE, body=request.get_api_input())
        return ModifyAppInstanceResponse(response)

    def delete_app_instance(self, request: DeleteAppInstanceRequest) -> DeleteAppInstanceResponse:
        if request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_APP_INSTANCE, body=request.get_api_input())
        return DeleteAppInstanceResponse(response)

    def describe_app_instances(self, request: DescribeAppInstancesRequest) -> DescribeAppInstancesResponse:
        if request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_APP_INSTANCES, params=request.get_api_input())
        return DescribeAppInstancesResponse(response)

    def create_app_scene_meta(self, request: CreateAppSceneMetaRequest) -> CreateAppSceneMetaResponse:
        if request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=CREATE_APP_SCENE_META, body=request.get_api_input())
        return CreateAppSceneMetaResponse(response)

    def modify_app_scene_meta(self, request: ModifyAppSceneMetaRequest) -> ModifyAppSceneMetaResponse:
        if request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=MODIFY_APP_SCENE_META, body=request.get_api_input())
        return ModifyAppSceneMetaResponse(response)

    def delete_app_scene_meta(self, request: DeleteAppSceneMetaRequest) -> DeleteAppSceneMetaResponse:
        if request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DELETE_APP_SCENE_META, body=request.get_api_input())
        return DeleteAppSceneMetaResponse(response)

    def describe_app_scene_metas(self, request: DescribeAppSceneMetasRequest) -> DescribeAppSceneMetasResponse:
        if request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_APP_SCENE_METAS, params=request.get_api_input())
        return DescribeAppSceneMetasResponse(response)

    def describe_app_scene_meta(self, request: DescribeAppSceneMetaRequest) -> DescribeAppSceneMetaResponse:
        if request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        response = self.__request(api=DESCRIBE_APP_SCENE_META, params=request.get_api_input())
        return DescribeAppSceneMetaResponse(response)

    def describe_session_answer(self, request: DescribeSessionAnswerRequest) -> DescribeSessionAnswerResponse:
        if request.check_validation() is False:
            raise TLSException(error_code="InvalidArgument", error_message="Invalid request, please check it")
        request_headers = {}
        if request.accept:
            request_headers["Accept"] = request.accept
        stream = bool(request.accept and request.accept.lower() == "text/event-stream")
        response = self.__request(api=DESCRIBE_SESSION_ANSWER, body=request.get_api_input(),
                                  request_headers=request_headers, stream=stream)
        return DescribeSessionAnswerResponse(response)
