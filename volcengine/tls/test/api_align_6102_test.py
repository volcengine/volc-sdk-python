import json
import struct
import subprocess
import sys
import unittest
import zlib
from types import ModuleType
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from requests import Response
from requests.structures import CaseInsensitiveDict
from google.protobuf.internal.encoder import _VarintBytes
from google.protobuf.message import DecodeError

from volcengine.tls.TLSService import TLSService
from volcengine.base.Service import Service
from volcengine.tls import tls_requests as requests_model
from volcengine.tls import tls_responses as responses_model
from volcengine.tls import log_content_patch
from volcengine.tls.data import (
    ContentInfo, EncryptConf, EncryptUserCmkConf, GeneralWebhookHeaderKV, JsonInfo, LogBackFlowETLTaskInfo, LogBackFlowQueryField,
    LogBackFlowQueryFilter, LogBackFlowQueryParams, LogBackFlowScheduleSqlTaskInfo, LogBackFlowShipperToTosInfo,
    KeyValueInfo, LogBackFlowTaskSource, LogBackFlowTaskTopicSource, ParquetField, ParquetInfo, PartitionFromValue,
    FilterKeyRegex, ImportExtractRule, ImportSourceInfo, LogTemplate, NoticeRule, Receiver, TargetInfo,
    RegionTopic, TargetResource, TosShipperInfo, TosSourceInfo, ValueInfo,
)
from volcengine.tls.log_pb2 import LogGroupList
from volcengine.tls.producer.producer import TLSProducer
from volcengine.tls.producer.producer_model import ProducerConfig
from volcengine.tls.tls_exception import TLSException


class ApiAlignmentTest(unittest.TestCase):
    def service(self):
        with patch.object(Service, 'init', return_value=None):
            return TLSService('https://example.invalid', 'dummy-ak', 'dummy-sk', 'cn-test')

    def response(self, body, binary=False):
        result = Response()
        result.status_code = 200
        result.headers = CaseInsensitiveDict({'Content-Type': 'application/x-protobuf' if binary else 'application/json',
                                              'X-Tls-Requestid': 'dummy-rid',
                                              'X-Tls-Cursor': 'next', 'X-Tls-Count': '0'})
        result._content = b'' if binary else json.dumps(body).encode('utf-8')
        return result

    def raw_response(self):
        logs = LogGroupList()
        log = logs.log_groups.add().logs.add()
        log.time, log.TimeNs = 1700000000000, 123456
        item = log.contents.add()
        item.key, item.value = 'k', 'v'
        data = logs.SerializeToString()
        field = lambda n, b: bytes([(n << 3) | 2]) + _VarintBytes(len(b)) + b
        raw = b'\x08' + _VarintBytes(len(data)) + field(5, data)
        result = self.response({}, binary=True)
        result.headers.update({'X-Tls-Count': '1', 'x-tls-original': 'true'})
        result._content = field(1, raw)
        return result


    def test_search_versions_keep_paging_and_json_values(self):
        service = self.service()
        context = '0,1700000000124,9007199254740993,1'
        log = {'__time__': 1700000000124, '__package_offset__': '9007199254740993'}
        analysis = {'Schema': ['count', 'note'], 'Type': {'count': 'long', 'note': 'text'},
                    'Data': [{'count': 9007199254740993, 'note': None}]}
        highlights = [{'message': ['<em>error</em>']}]
        reply = {'ResultStatus': 'complete', 'Analysis': True, 'ListOver': False, 'Count': 1,
                 'Limit': 2, 'Context': context, 'ElapsedMillisecond': 19, 'Logs': [log],
                 'AnalysisResult': analysis, 'HighLight': highlights}
        service.session.request = Mock(return_value=self.response(reply))
        request = requests_model.SearchLogsRequest(
            '22222222-2222-4222-8222-222222222222', 'error',
            1700000000000, 1700003600000, limit=2, sort=None)
        first = service.search_logs(request).get_search_result()
        body = self.search_wire(service, '/SearchLogs', '0.2.0')
        for key in ('Context', 'Offset', 'HighLight', 'AccurateQuery', 'MustComplete', 'Sort'):
            self.assertNotIn(key, body)
        self.assertEqual(first.get_context(), context)
        self.assertIs(first.get_list_over(), False)
        self.assertEqual(first.get_logs(), [log])
        self.assertEqual(first.get_analysis_result().get_analysis_data(), analysis['Data'])
        request.context = first.get_context()
        service.search_logs(request)
        self.assertEqual(self.search_wire(service, '/SearchLogs', '0.2.0')['Context'], context)

        request.context = None
        request.highlight = True
        request.accurate_query = True
        request.must_complete = True
        request.offset = 8589934601
        request.sort = 'asc'
        second = service.search_logs_v2(request).get_search_result()
        body = self.search_wire(service, '/SearchLogs', '0.3.0', source_type='front')
        self.assertEqual(body['Offset'], 8589934601)
        self.assertEqual(body['Sort'], 'asc')
        self.assertIs(body['HighLight'], True)
        self.assertEqual(second.get_highlight(), highlights)
        self.assertEqual(second.get_elapsed_millisecond(), 19)
        self.assertEqual(second.get_analysis_result().get_analysis_schema(), analysis['Schema'])
        self.assertEqual(second.get_analysis_result().get_analysis_type(), analysis['Type'])
        self.assertEqual(second.get_analysis_result().get_analysis_data(), analysis['Data'])

        request.highlight = request.accurate_query = request.must_complete = False
        request.limit = request.offset = 0
        service.search_logs_v2(request)
        body = self.search_wire(service, '/SearchLogs', '0.3.0')
        for key in ('HighLight', 'AccurateQuery', 'MustComplete'):
            self.assertIs(body[key], False)
        self.assertEqual((body['Limit'], body['Offset']), (0, 0))

    def test_describe_log_context_omits_source_and_preserves_wide_offset(self):
        service = self.service()
        context_flow = '1700000000124#e61050c909dcccc3-f7b3a4bfaf6af941-2'
        log = {'__context_flow__': context_flow, '__package_offset__': '9007199254740993',
               '__time__': 1700000000124}
        service.session.request = Mock(return_value=self.response({
            'PrevOver': True, 'NextOver': False, 'LogContextInfos': [log],
        }))
        topic = '22222222-2222-4222-8222-222222222222'
        request = requests_model.DescribeLogContextRequest(
            topic, context_flow, 9007199254740993, prev_logs=None, next_logs=None)
        response = service.describe_log_context(request)
        body = self.search_wire(service, '/DescribeLogContext', '0.3.0')
        self.assertEqual(body, {'TopicId': topic, 'ContextFlow': context_flow, 'PackageOffset': 9007199254740993})
        self.assertIs(response.get_prev_over(), True)
        self.assertIs(response.get_next_over(), False)
        self.assertEqual(response.get_log_context_infos(), [log])

        for source in ('192.0.2.30', ''):
            with self.subTest(source=source):
                request = requests_model.DescribeLogContextRequest(topic, context_flow, 0, source, 0, 2)
                service.describe_log_context(request)
                body = self.search_wire(service, '/DescribeLogContext', '0.3.0')
                self.assertEqual(body['Source'], source)
                self.assertEqual((body['PackageOffset'], body['PrevLogs'], body['NextLogs']), (0, 0, 2))

    def search_wire(self, service, path, version, source_type=None):
        args, kwargs = service.session.request.call_args
        url = urlsplit(args[1])
        self.assertEqual((args[0], url.path, url.query), ('POST', path, ''))
        headers = CaseInsensitiveDict(kwargs['headers'])
        self.assertTrue(headers['Authorization'])
        self.assertEqual(headers['x-tls-apiversion'], version)
        self.assertEqual(headers.get('SourceType'), source_type)
        self.assertEqual(headers['Content-Type'], 'application/json')
        return json.loads(kwargs['data'])

    def test_missing_public_service_entries_are_reachable(self):
        methods = ('create_processor', 'delete_processor', 'modify_processor', 'describe_processor',
                   'describe_processors', 'exec_processor', 'operate_processor', 'describe_topics_by_processor',
                   'bind_topic_processor', 'batch_bind_topics', 'unbind_topic_processor',
                   'describe_processor_by_topic', 'describe_processor_bindings', 'describe_processor_functions',
                   'create_log_back_flow_task', 'delete_log_back_flow_task', 'describe_log_back_flow_tasks',
                   'modify_log_back_flow_task', 'describe_host_group_v2', 'describe_host_groups_v2',
                   'describe_rule_v2', 'describe_bound_host_groups', 'manual_merge_shard', 'describe_cursor_time')
        for name in methods:
            with self.subTest(method=name):
                self.assertTrue(callable(getattr(TLSService, name, None)), name)

    def test_manual_merge_request_and_response(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'Shards': [{'TopicId': 'topic-test',
                                                                               'ShardId': 3,
                                                                               'Status': 'readwrite'}]}))
        result = service.manual_merge_shard(requests_model.ManualMergeShardRequest('topic-test', 0))
        args, kwargs = service.session.request.call_args
        self.assertEqual(args[0], 'POST')
        self.assertEqual(urlsplit(args[1]).path, '/ManualMergeShard')
        self.assertEqual(json.loads(kwargs['data']), {'TopicId': 'topic-test', 'ShardId': 0})
        self.assertEqual(result.shards[0].shard_id, 3)

    def test_cursor_time_cursor_is_body_not_query(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'CursorTime': 123}))
        result = service.describe_cursor_time(requests_model.DescribeCursorTimeRequest('topic-test', 0, 'cursor-test'))
        args, kwargs = service.session.request.call_args
        u = urlsplit(args[1])
        self.assertEqual(args[0], 'POST')
        self.assertEqual(u.path, '/DescribeCursorTime')
        self.assertEqual(parse_qs(u.query), {'TopicId': ['topic-test'], 'ShardId': ['0']})
        self.assertEqual(json.loads(kwargs['data']), {'Cursor': 'cursor-test'})
        self.assertTrue(kwargs['headers']['Authorization'])
        self.assertEqual(result.cursor_time, 123)


    def test_topic_mutations_serialize_accepted_encryption_models(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'TopicId': 'topic'}))
        kms = EncryptUserCmkConf('key-id', 'trn:iam::123456789:role/service_role_for_tls', 'cn-beijing')
        expected = {'enable': True, 'encrypt_type': 'default',
                    'user_cmk_info': {'user_cmk_id': 'key-id', 'trn': 'trn:iam::123456789:role/service_role_for_tls',
                                      'region_id': 'cn-beijing'}}
        for value in (EncryptConf(True, 'default', kms), expected, None):
            create = requests_model.CreateTopicRequest('sdk-test-topic', 'project', 90, 1, encrypt_conf=value)
            modify = requests_model.ModifyTopicRequest('topic', encrypt_conf=value)
            for method, request in ((service.create_topic, create), (service.modify_topic, modify)):
                with self.subTest(method=method.__name__, value=type(value).__name__):
                    method(request)
                    args, kwargs = service.session.request.call_args
                    self.assertTrue(kwargs['headers']['Authorization'])
                    body = json.loads(kwargs['data'])
                    if value is None:
                        self.assertNotIn('EncryptConf', body)
                    else:
                        self.assertEqual(body['EncryptConf'], expected)


    def test_index_values_preserve_public_json_options(self):
        service = self.service()
        children = [{'Key': 'child', 'Value': {'ValueType': 'text'}}]
        value = ValueInfo('json', json_keys=children, index_sql_all=False, description='audit index')
        keys = [KeyValueInfo('record', value)]
        expected = {'ValueType': 'json', 'JsonKeys': children, 'IndexSQLAll': False, 'Description': 'audit index'}
        service.session.request = Mock(return_value=self.response({'TopicId': 'topic'}))
        for call, request in (
                (service.create_index, requests_model.CreateIndexRequest('topic', key_value=keys)),
                (service.modify_index, requests_model.ModifyIndexRequest('topic', key_value=keys))):
            with self.subTest(method=call.__name__):
                call(request)
                _, kwargs = service.session.request.call_args
                encoded = json.loads(kwargs['data'])['KeyValue'][0]['Value']
                self.assertTrue(kwargs['headers']['Authorization'])
                self.assertNotIn('IndexSqlAll', encoded)
                for k, v in expected.items():
                    self.assertEqual(encoded[k], v)
        service.session.request = Mock(return_value=self.response(
            {'TopicId': 'topic', 'FullText': None, 'KeyValue': [{'Key': 'record', 'Value': expected}],
             'UserInnerKeyValue': [], 'CreateTime': 'created', 'ModifyTime': 'modified'}))
        parsed = service.describe_index(requests_model.DescribeIndexRequest('topic')).key_value[0].value
        self.assertEqual(parsed.description, 'audit index')
        self.assertIs(parsed.index_sql_all, False)
        self.assertEqual(parsed.json_keys, children)

    def test_download_task_fields_use_current_json_and_read_legacy_keys(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'Total': 2, 'Tasks': [
            {'TaskId': 'current', 'LogCount': 0, 'LogSize': 9007199254740993, 'MustComplete': False,
             'log-count': 7, 'log-size': 8},
            {'TaskId': 'legacy', 'log-count': 4, 'log-size': 5},
        ]}))
        response = service.describe_download_tasks(requests_model.DescribeDownloadTasksRequest('topic'))
        current, legacy = response.get_tasks()
        self.assertEqual((current.get_log_count(), current.get_log_size(), current.get_must_complete()),
                         (0, 9007199254740993, False))
        self.assertEqual((legacy.get_log_count(), legacy.get_log_size(), legacy.get_must_complete()), (4, 5, None))


    def test_processor_public_result_fields(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'Message': 'success'}))
        for method, request in (
                (service.delete_processor, requests_model.DeleteProcessorRequest('processor')),
                (service.operate_processor, requests_model.OperateProcessorRequest('processor', 'enable')),
                (service.bind_topic_processor, requests_model.BindTopicProcessorRequest('processor', 'topic')),
                (service.batch_bind_topics, requests_model.BatchBindTopicsRequest('processor', ['topic'])),
                (service.unbind_topic_processor, requests_model.UnbindTopicProcessorRequest('topic'))):
            with self.subTest(method=method.__name__):
                self.assertEqual(method(request).get_message(), 'success')
                self.assertTrue(service.session.request.call_args.kwargs['headers']['Authorization'])

        logs = [{'value': 0, 'note': None}, {'value': False}]
        service.session.request = Mock(return_value=self.response({'ExecStatus': 'success', 'ProcessedLog': logs}))
        request = requests_model.ExecProcessorRequest('debug', 'ingester', 'f_set("key","value")', {'key': 'value'})
        self.assertEqual(service.exec_processor(request).get_processed_log(), logs)

    def test_search_traces_sends_effective_limit_within_query(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'TraceInfos': [], 'Total': 0}))
        for options, limit in (({}, 10), ({'Limit': 42}, 42), ({'Limit': 0}, 0)):
            query = {'Asc': False, 'Offset': 0, **options}
            req = requests_model.SearchTracesRequest('22222222-2222-4222-8222-222222222222', query)
            service.search_traces(req)
            body = self.search_wire(service, '/SearchTraces', '0.3.0')
            self.assertEqual(body['Query'], {'Asc': False, 'Offset': 0, 'Limit': limit})
            self.assertEqual(query, {'Asc': False, 'Offset': 0, **options})


    def test_shipper_parquet_and_partition_fields(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'ShipperId': 'shipper'}))
        parquet = ContentInfo('parquet', parquet_info=ParquetInfo([ParquetField('status', 'string')]))
        partition = PartitionFromValue('before_time', 'status', '^[0-9a-zA-Z]+$')
        tos = TosShipperInfo('sdk-bucket', 'logs', 5, 'snappy', 300, '%Y/%m/%d',
                             enable_partition_kv=True, partition_from_value=partition)
        create = requests_model.CreateShipperRequest('topic', 'sdk-test', 'tos', parquet, tos)
        service.create_shipper(create)
        body = self.search_wire(service, '/CreateShipper', '0.3.0')
        self.assertEqual(body['ContentInfo']['ParquetInfo']['Fields'], [{'Key': 'status', 'TransType': 'string'}])
        self.assertIs(body['TosShipperInfo']['EnablePartitionKV'], True)
        self.assertEqual(body['TosShipperInfo']['PartitionFromValue'],
                         {'Position': 'before_time', 'Key': 'status', 'Regex': '^[0-9a-zA-Z]+$'})

        tos.enable_partition_kv = False
        modify = requests_model.ModifyShipperRequest('shipper', content_info=parquet, tos_shipper_info=tos)
        service.modify_shipper(modify)
        _, kwargs = service.session.request.call_args
        outgoing = json.loads(kwargs['data'])
        self.assertIs(outgoing['TosShipperInfo']['EnablePartitionKV'], False)

        outgoing['ShipperId'] = 'shipper'
        service.session.request = Mock(return_value=self.response({'Total': 1, 'Shippers': [outgoing]}))
        result = service.describe_shippers(requests_model.DescribeShippersRequest()).get_shippers()[0]
        self.assertIs(result.tos_shipper_info.enable_partition_kv, False)
        self.assertEqual(result.tos_shipper_info.partition_from_value.position, 'before_time')
        self.assertEqual(result.content_info.parquet_info.fields[0].trans_type, 'string')


    def test_alarm_group_mutations_encode_lowercase_receiver_headers(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'AlarmNotifyGroupId': 'group'}))
        receiver = Receiver('User', ['owner'], ['GeneralWebhook'], '00:00:00', '23:59:59',
                            general_webhook_url='https://example.invalid', general_webhook_method='POST',
                            general_webhook_headers=[GeneralWebhookHeaderKV('X-Test', 'value')])
        service.create_alarm_notify_group(requests_model.CreateAlarmNotifyGroupRequest('group-name', ['Trigger'], [receiver]))
        body = self.search_wire(service, '/CreateAlarmNotifyGroup', '0.3.0')
        self.assertEqual(body['Receivers'][0]['GeneralWebhookHeaders'], [{'key': 'X-Test', 'value': 'value'}])

        req = requests_model.ModifyAlarmNotifyGroupRequest('group', notice_rules=[NoticeRule(receiver_infos=[receiver])])
        service.modify_alarm_notify_group(req)
        _, kwargs = service.session.request.call_args
        headers = json.loads(kwargs['data'])['NoticeRules'][0]['ReceiverInfos'][0]['GeneralWebhookHeaders']
        self.assertEqual(headers, [{'key': 'X-Test', 'value': 'value'}])
        legacy = {'Key': 'X-Test', 'Value': 'value'}
        self.assertEqual(receiver.json()['GeneralWebhookHeaders'], [legacy])
        for header in headers + [legacy]:
            model = GeneralWebhookHeaderKV.set_attributes(header)
            self.assertEqual((model.key, model.value), ('X-Test', 'value'))

    def test_import_task_omits_optional_project_and_preserves_source_options(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'TaskId': 'task'}))
        source = TosSourceInfo('sdk-bucket', 'cn-beijing', 'none', 'logs/', incremental=False, import_archived=True)
        target = TargetInfo('cn-beijing', 'json_log')
        request = requests_model.CreateImportTaskRequest('topic', 'sdk-import', 'tos', ImportSourceInfo(tos_source_info=source),
                                                         target)
        service.create_import_task(request)
        body = self.search_wire(service, '/CreateImportTask', '0.3.0')
        self.assertNotIn('ProjectID', body)
        wire = body['ImportSourceInfo']['TosSourceInfo']
        self.assertEqual(wire['region'], 'cn-beijing')
        self.assertIs(wire['incremental'], False)
        self.assertIs(wire['import_archived'], True)

        service.session.request = Mock(return_value=self.response({'TaskInfo': {
            'TaskId': 'task', 'status': 0, 'TargetInfo': {'Region': 'cn-beijing', 'LogType': 'json_log'},
            'ImportSourceInfo': {'TosSourceInfo': wire}, 'TaskStatistics': {'BytesTotal': 9007199254740993},
        }}))
        task = service.describe_import_task(requests_model.DescribeImportTaskRequest('task')).get_task_info()
        self.assertEqual(task.status, 0)
        self.assertEqual(task.task_statistics.bytes_total, 9007199254740993)
        self.assertIs(task.import_source_info.tos_source_info.incremental, False)

    def test_region_topics_opt_in_is_request_local(self):
        service = self.service()
        first = '22222222-2222-4222-8222-222222222222'
        second = '33333333-3333-4333-8333-333333333333'
        topics = [RegionTopic('cn-beijing', first), RegionTopic('cn-shanghai', second)]
        service.session.request = Mock(return_value=self.response({'ResultStatus': 'complete', 'TotalCount': 0, 'Histogram': []}))
        for send, request_type, path, version in (
            (service.search_logs, requests_model.SearchLogsRequest, '/SearchLogs', '0.2.0'),
            (service.search_logs_v2, requests_model.SearchLogsRequest, '/SearchLogs', '0.3.0'),
            (service.describe_histogram_v1, requests_model.DescribeHistogramV1Request, '/DescribeHistogramV1', '0.3.0'),
        ):
            for selected in (topics, [], None):
                with self.subTest(send=send.__name__, selected=selected):
                    request = request_type(first, '*', 1700000000000, 1700003600000, region_topics=selected)
                    send(request)
                    args, kwargs = service.session.request.call_args
                    headers = CaseInsensitiveDict(kwargs['headers'])
                    body = json.loads(kwargs['data'])
                    self.assertEqual((args[0], urlsplit(args[1]).path), ('POST', path))
                    self.assertTrue(headers['Authorization'])
                    self.assertEqual(headers['x-tls-apiversion'], version)
                    self.assertEqual(body['TopicId'], first)
                    if selected:
                        self.assertEqual(headers['x-tls-ismultitopicsearch'], 'true')
                        self.assertEqual(body['RegionTopics'], [
                            {'Region': 'cn-beijing', 'Topic': first}, {'Region': 'cn-shanghai', 'Topic': second},
                        ])
                    else:
                        self.assertNotIn('x-tls-ismultitopicsearch', headers)
                        self.assertNotIn('RegionTopics', body)

    def test_region_topics_overrides_its_custom_header_for_one_request(self):
        service = self.service()
        service.add_custom_header('x-tls-ismultitopicsearch', 'false')
        service.session.request = Mock(return_value=self.response({'ResultStatus': 'complete'}))
        topic_id = '22222222-2222-4222-8222-222222222222'
        for options, expected in (([RegionTopic('cn-beijing', topic_id)], 'true'), (None, 'false')):
            request = requests_model.SearchLogsRequest(topic_id, '*', 1, 2, region_topics=options)
            service.search_logs_v2(request)
            headers = service.session.request.call_args.kwargs['headers']
            actual = [value for name, value in headers.items() if name.lower() == 'x-tls-ismultitopicsearch']
            self.assertEqual(actual, [expected])

    def test_region_topics_can_replace_topic_id(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({
            'ResultStatus': 'complete', 'TotalCount': 0, 'Histogram': [],
        }))
        topic = RegionTopic('cn-beijing', '22222222-2222-4222-8222-222222222222')
        parameters = {'query': '*', 'start_time': 1, 'end_time': 2}
        for send, request_type in (
            (service.search_logs, requests_model.SearchLogsRequest),
            (service.search_logs_v2, requests_model.SearchLogsRequest),
            (service.describe_histogram_v1, requests_model.DescribeHistogramV1Request),
        ):
            with self.subTest(entry=send.__name__):
                for topic_argument in ({}, {'topic_id': None}):
                    send(request_type(region_topics=[topic], **parameters, **topic_argument))
                    captured = service.session.request.call_args.kwargs
                    body = json.loads(captured['data'])
                    self.assertNotIn('TopicId', body)
                    self.assertEqual(body['RegionTopics'], [topic.json()])
                    self.assertEqual(CaseInsensitiveDict(captured['headers'])['x-tls-ismultitopicsearch'], 'true')
                service.session.request.reset_mock()
                for no_topic in (None, ''):
                    with self.assertRaises(TLSException) as error:
                        send(request_type(no_topic, '*', 1, 2, region_topics=[]))
                    self.assertEqual(error.exception.error_code, 'InvalidArgument')
                with self.assertRaises(TLSException):
                    send(request_type(query='*', end_time=2, region_topics=[topic]))
                service.session.request.assert_not_called()

    def test_search_null_analysis_keeps_empty_logs_and_topic_errors(self):
        service = self.service()
        topic = '22222222-2222-4222-8222-222222222222'
        errors = [{'TopicId': topic, 'ErrorMsg': 'query failed'}]
        request = requests_model.SearchLogsRequest(topic, '*', 1, 2, region_topics=[RegionTopic('cn-beijing', topic)])
        service.session.request = Mock()
        for send in (service.search_logs, service.search_logs_v2):
            for error_fields in ({}, {'Errors': []}, {'Errors': errors}):
                for analysis in (None, {'Schema': [], 'Type': {}, 'Data': []}):
                    with self.subTest(entry=send.__name__, analysis=analysis, error_fields=error_fields):
                        service.session.request.return_value = self.response({
                            'ResultStatus': 'complete', 'Logs': [], 'AnalysisResult': analysis, **error_fields,
                        })
                        result = send(request).get_search_result()
                        self.assertEqual(result.get_result_status(), 'complete')
                        self.assertEqual(result.get_logs(), [])
                        self.assertEqual(result.errors, error_fields.get('Errors'))
                        if analysis is None:
                            self.assertIsNone(result.get_analysis_result())
                        else:
                            self.assertEqual(result.get_analysis_result().get_analysis_data(), [])

    def test_describe_topics_region_and_cursor_set_the_header_only_for_current_request(self):
        service = self.service()
        service.add_custom_header('x-tls-ismultitopicsearch', 'false')
        service.session.request = Mock(return_value=self.response({'Total': 0, 'Topics': []}))
        for parameters, expected_query, expected_header in (
            ({'region': 'cn-shanghai'}, {'Region': ['cn-shanghai']}, 'true'),
            ({'cursor': 'page+cursor='}, {'Cursor': ['page+cursor=']}, 'true'),
            ({}, {}, 'false'),
        ):
            with self.subTest(parameters=parameters):
                service.describe_topics(requests_model.DescribeTopicsRequest(**parameters))
                args, captured = service.session.request.call_args
                uri = urlsplit(args[1])
                self.assertEqual((args[0], uri.path), ('GET', '/DescribeTopics'))
                query = parse_qs(uri.query)
                self.assertEqual({name: query[name] for name in ('Region', 'Cursor') if name in query}, expected_query)
                self.assertEqual(query['PageNumber'], ['1'])
                values = [value for name, value in captured['headers'].items() if name.lower() == 'x-tls-ismultitopicsearch']
                self.assertEqual(values, [expected_header])

    def test_describe_cursor_sends_integer_seconds_as_text(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'Cursor': 'next'}))
        for timestamp in (1700000000, '1700000000', 'begin', 'end'):
            with self.subTest(timestamp=timestamp):
                response = service.describe_cursor(requests_model.DescribeCursorRequest('topic', 0, timestamp))
                args, captured = service.session.request.call_args
                uri = urlsplit(args[1])
                self.assertEqual((args[0], uri.path), ('POST', '/DescribeCursor'))
                self.assertEqual(parse_qs(uri.query), {'TopicId': ['topic'], 'ShardId': ['0']})
                self.assertEqual(json.loads(captured['data']), {'From': str(timestamp)})
                self.assertEqual(response.get_cursor(), 'next')

    def test_describe_alarms_query_allows_iam_project_only(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'Alarms': [], 'Total': 0}))
        cases = (
            (requests_model.DescribeAlarmsRequest(iam_project_name='audit-team'), {'IamProjectName': ['audit-team']}),
            (requests_model.DescribeAlarmsRequest('project'), {'ProjectId': ['project']}),
            (requests_model.DescribeAlarmsRequest(), {}),
        )
        for request, filters in cases:
            with self.subTest(filters=filters):
                service.describe_alarms(request)
                args, kwargs = service.session.request.call_args
                url = urlsplit(args[1])
                self.assertEqual((args[0], url.path), ('GET', '/DescribeAlarms'))
                self.assertTrue(kwargs['headers']['Authorization'])
                self.assertEqual(parse_qs(url.query, keep_blank_values=True),
                                 dict(filters, PageNumber=['1'], PageSize=['20']))

    def test_alarm_query_response_preserves_time_offset_units(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'Total': 1, 'Alarms': [{
            'QueryRequest': [{'TopicId': 'topic', 'Number': 1, 'Query': '*', 'StartTimeOffset': -2,
                              'StartTimeOffsetUnit': 'Hour', 'EndTimeOffset': 0, 'EndTimeOffsetUnit': 'Second'}],
        }]}))
        alarm = service.describe_alarms(requests_model.DescribeAlarmsRequest('project')).get_alarms()[0]
        query = alarm.get_query_request()[0]
        self.assertEqual((query.start_time_offset_unit, query.end_time_offset_unit), ('Hour', 'Second'))

    def test_import_extract_rule_preserves_extended_fields(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'TaskId': 'task'}))
        source = ImportSourceInfo(tos_source_info=TosSourceInfo('audit', 'cn-beijing', 'none', 'logs/'))
        extract = ImportExtractRule(log_regex='(.*)', enable_nanosecond=False, skip_line_count=0,
                                    filter_key_regex=[FilterKeyRegex('message', '.')], log_template=LogTemplate('Nginx', 'audit'))
        target = TargetInfo('cn-beijing', 'delimiter_log', extract_rule=extract)
        create = requests_model.CreateImportTaskRequest('topic', 'audit-import', 'tos', source, target)
        modify = requests_model.ModifyImportTaskRequest('task', 4, 'topic', 'audit-import', 'tos', source, target)
        for send, request in ((service.create_import_task, create), (service.modify_import_task, modify)):
            send(request)
            wire = json.loads(service.session.request.call_args.kwargs['data'])['TargetInfo']['ExtractRule']
            self.assertEqual(wire, {'LogRegex': '(.*)', 'EnableNanosecond': False, 'SkipLineCount': 0,
                                    'FilterKeyRegex': [{'Key': 'message', 'Regex': '.'}],
                                    'LogTemplate': {'Type': 'Nginx', 'Format': 'audit'}})
        decoded = ImportExtractRule.set_attributes(wire)
        self.assertEqual(decoded.filter_key_regex, wire['FilterKeyRegex'])
        self.assertEqual(decoded.log_template, wire['LogTemplate'])
        self.assertEqual(decoded.json(), wire)
        self.assertIsNone(ImportExtractRule.set_attributes(None))
        self.assertEqual(ImportExtractRule(',').json(), {'Delimiter': ','})

    def test_create_etl_keeps_cross_region_target_fields(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'TaskId': 'task'}))
        target = {'alias': 'output', 'topic_id': 'target', 'region': 'cn-shanghai',
                  'proxy_point': 'audit-proxy', 'endpoint': 'https://example.invalid',
                  'service_trn': 'trn:iam::account:service/audit'}
        request = requests_model.CreateETLTaskRequest('NORMAL', 'audit-etl', 'source',
                                                     'f_set("k","v")', [target], 'Resident', True)
        service.create_etl_task(request)
        wire = json.loads(service.session.request.call_args.kwargs['data'])['TargetResources'][0]
        self.assertEqual(wire, {'Alias': 'output', 'TopicId': 'target', 'Region': 'cn-shanghai',
                                'ProxyPoint': 'audit-proxy', 'Endpoint': 'https://example.invalid',
                                'ServiceTrn': 'trn:iam::account:service/audit'})

    def test_create_etl_preserves_optional_target_enable_media(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'TaskId': 'task'}))
        base = {'alias': 'output', 'topic_id': 'target', 'region': 'cn-test'}
        cases = ({}, {'EnableMedia': True}, {'EnableMedia': False},
                 {'enable_media': True}, {'enable_media': False})
        for media in cases:
            with self.subTest(media=media):
                request = requests_model.CreateETLTaskRequest(
                    'NORMAL', 'audit-etl', 'source', 'f_set("k","v")', [{**base, **media}], 'Resident', True)
                service.create_etl_task(request)
                args, kwargs = service.session.request.call_args
                self.assertEqual((args[0], urlsplit(args[1]).path), ('POST', '/CreateETLTask'))
                wire = json.loads(kwargs['data'])['TargetResources']
                expected = {'Alias': 'output', 'TopicId': 'target', 'Region': 'cn-test'}
                if media:
                    expected['EnableMedia'] = next(iter(media.values()))
                self.assertEqual(wire, [expected])

    def test_etl_create_and_modify_share_the_same_target_fields(self):
        service = self.service()
        target_id = '22222222-2222-4222-8222-222222222222'
        target = {'alias': 'output', 'topic_id': target_id, 'region': 'cn-shanghai', 'enable_media': False,
                  'service_trn': 'service-role', 'proxy_point': 'private-endpoint',
                  'endpoint': 'https://fixture.invalid'}
        expected = TargetResource(**target).json()
        described = {**expected, 'TopicName': 'output-name', 'ProjectId': 'project', 'ProjectName': 'project-name',
                     'DestinationVRegion': 'internal-region', 'Credentials': {}}
        service.session.request = Mock(return_value=self.response({'TaskId': 'task', 'TargetResources': [described]}))
        info, = service.describe_etl_task(requests_model.DescribeETLTaskRequest('task')).get_target_resources()
        self.assertEqual(info.get_topic_name(), 'output-name')

        service.session.request.return_value = self.response({'TaskId': 'task'})
        for resource in (target, TargetResource(**target), described, info):
            with self.subTest(resource_type=type(resource).__name__):
                response = service.create_etl_task(requests_model.CreateETLTaskRequest(
                    'NORMAL', 'fixture-etl', '11111111-1111-4111-8111-111111111111', 'f_set("k","v")', [resource]))
                self.assertEqual(response.get_task_id(), 'task')
                body = json.loads(service.session.request.call_args.kwargs['data'])
                self.assertEqual(body['DSLType'], 'NORMAL')
                self.assertEqual(body['TargetResources'], [expected])

                service.modify_etl_task(requests_model.ModifyETLTaskRequest('task', target_resources=[resource]))
                body = json.loads(service.session.request.call_args.kwargs['data'])
                self.assertEqual(body, {'TaskId': 'task', 'TargetResources': [expected]})

        for resources in (None, []):
            service.modify_etl_task(requests_model.ModifyETLTaskRequest('task', target_resources=resources))
            body = json.loads(service.session.request.call_args.kwargs['data'])
            self.assertEqual(body, {'TaskId': 'task'} if resources is None else {'TaskId': 'task', 'TargetResources': []})

    def test_describe_shippers_reads_service_role_and_optional_dashboard(self):
        service = self.service()
        shipper = {
            'ShipperId': 'task', 'ShipperName': 'fixture-shipper', 'ProjectId': 'project', 'ProjectName': 'fixture-project',
            'TopicId': 'topic', 'TopicName': 'fixture-topic', 'ShipperType': 'tos', 'Status': True,
            'CreateTime': '1', 'ModifyTime': '2', 'ShipperStartTime': 3, 'ShipperEndTime': None,
            'ContentInfo': {'Format': 'json'}, 'RoleTrn': 'user-role', 'ServiceTrn': 'service-role',
        }
        service.session.request = Mock()
        for dashboard in ({}, {'DashboardId': 'board'}):
            with self.subTest(dashboard=dashboard):
                detail = {**shipper, **dashboard}
                service.session.request.return_value = self.response(detail)
                result = service.describe_shipper(requests_model.DescribeShipperRequest('task'))
                self.assertEqual(result.get_service_trn(), 'service-role')
                self.assertEqual(result.get_dashboard_id(), dashboard.get('DashboardId'))
                self.assertIsNone(result.get_shipper_end_time())

                service.session.request.return_value = self.response({'Total': 1, 'Shippers': [detail]})
                item, = service.describe_shippers(requests_model.DescribeShippersRequest()).get_shippers()
                self.assertEqual(item.service_trn, 'service-role')
                self.assertEqual(item.dashboard_id, dashboard.get('DashboardId'))

    def test_project_topic_types_are_repeated_in_signed_query(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'Total': 0, 'Projects': []}))
        for topic_types, expected in ((None, None), ([], None), ([0, 2], ['0', '2'])):
            with self.subTest(topic_types=topic_types):
                req = requests_model.DescribeProjectsRequest(topic_types=topic_types)
                service.describe_projects(req)
                args, kwargs = service.session.request.call_args
                url = urlsplit(args[1])
                self.assertEqual((args[0], url.path), ('GET', '/DescribeProjects'))
                self.assertEqual(parse_qs(url.query).get('TopicTypes'), expected)
                self.assertTrue(kwargs['headers']['Authorization'])

    def test_alarm_webhook_mutations_send_lowercase_header_fields(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'AlarmWebhookIntegrationId': 'webhook'}))
        headers = [GeneralWebhookHeaderKV('X-Example', 'v')]
        create = requests_model.CreateAlarmWebhookIntegrationRequest(
            'integration', 'GeneralWebhook', 'https://example.invalid',
            webhook_method='POST', webhook_headers=headers)
        modify = requests_model.ModifyAlarmWebhookIntegrationRequest(
            'webhook', 'integration', 'GeneralWebhook', 'https://example.invalid',
            webhook_method='POST', webhook_headers=headers)
        for action, method, request in (
            ('CreateAlarmWebhookIntegration', 'POST', create),
            ('ModifyAlarmWebhookIntegration', 'PUT', modify),
        ):
            with self.subTest(action=action):
                if method == 'POST':
                    service.create_alarm_webhook_integration(request)
                else:
                    service.modify_alarm_webhook_integration(request)
                args, kwargs = service.session.request.call_args
                self.assertEqual((args[0], urlsplit(args[1]).path), (method, '/' + action))
                self.assertEqual(json.loads(kwargs['data'])['WebhookHeaders'], [{'key': 'X-Example', 'value': 'v'}])

    def test_webhook_integration_decodes_current_and_legacy_response_headers(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({
            'Total': 1,
            'WebhookIntegrations': [
                {'WebhookID': 'webhook', 'WebhookHeaders': [
                    {'key': 'current', 'value': 'v1'},
                    {'Key': 'legacy', 'Value': 'v2'},
                ]},
            ],
        }))
        result = service.describe_alarm_webhook_integrations(requests_model.DescribeAlarmWebhookIntegrationsRequest())
        headers = result.get_webhook_integrations()[0].webhook_headers
        self.assertEqual([(header.key, header.value) for header in headers], [('current', 'v1'), ('legacy', 'v2')])

    def test_web_tracks_sends_raw_lz4_block(self):
        if requests_model.lz4 is None:
            self.skipTest('LZ4 codec is not installed')

        service = self.service()
        service.session.request = Mock(return_value=self.response({}))
        logs = [{'message': '采集日志', 'value': 'a+b&c=d'}]
        req = requests_model.WebTracksRequest('project', 'topic', logs, source='192.0.2.30')
        service.web_tracks(req)
        args, kwargs = service.session.request.call_args
        url = urlsplit(args[1])
        headers = CaseInsensitiveDict(kwargs['headers'])
        raw_size = int(headers['x-tls-bodyrawsize'])
        wire = kwargs['data']
        raw = requests_model.lz4.decompress(struct.pack('<I', raw_size) + wire)
        self.assertEqual((args[0], url.path), ('POST', '/WebTracks'))
        self.assertEqual(parse_qs(url.query), {'ProjectId': ['project'], 'TopicId': ['topic']})
        self.assertEqual(headers['x-tls-compresstype'], 'lz4')
        self.assertEqual(headers['Content-Type'], 'application/json')
        self.assertEqual(raw_size, len(raw))
        self.assertEqual(json.loads(raw), {'Logs': logs, 'Source': '192.0.2.30'})

    def test_lz4_prefers_modern_backend_and_excludes_incompatible_legacy_build(self):
        legacy = ModuleType('lz4')
        legacy.__version__ = '0.7.0'
        compress, decompress = Mock(), Mock()
        legacy.compress, legacy.decompress = compress, decompress
        modern = ModuleType('lz4.block')
        legacy.block = modern

        for version in ((3, 9), (3, 10)):
            with self.subTest(version=version), patch.object(sys, 'version_info', version):
                with patch.dict(sys.modules, {'lz4': legacy, 'lz4.block': modern}):
                    self.assertIs(requests_model._load_lz4(), modern)
                with patch.dict(sys.modules, {'lz4': legacy, 'lz4.block': None}):
                    expected = legacy if version == (3, 9) else None
                    self.assertIs(requests_model._load_lz4(), expected)
        compress.assert_not_called()
        decompress.assert_not_called()

    def test_lz4_requests_fail_locally_when_codec_is_unavailable(self):
        service = self.service()
        service.session.request = Mock()
        groups = LogGroupList()
        groups.log_groups.add().logs.add(time=1)
        cases = (
            (service.put_logs, requests_model.PutLogsRequest('topic', groups)),
            (service.web_tracks, requests_model.WebTracksRequest('project', 'topic', [{'message': 'fixture'}])),
            (service.consume_logs, requests_model.ConsumeLogsRequest('topic', 0, 'cursor', compression='lz4')),
            (service.consume_logs, requests_model.ConsumeLogsRequest('topic', 0, 'cursor', compression='LZ4')),
        )
        with patch.object(requests_model, 'lz4', None):
            for call, request in cases:
                with self.subTest(method=call.__name__):
                    with self.assertRaises(TLSException) as error:
                        call(request)
                    self.assertEqual(error.exception.error_code, 'UnsupportedLZ4')
                    self.assertIn('pip install lz4', error.exception.error_message)
        service.session.request.assert_not_called()

    def test_consume_limits_omit_none_and_keep_explicit_values(self):
        for original in (False, True):
            for log_count, size in ((None, None), (0, 0), (100, 1048576)):
                with self.subTest(original=original, log_count=log_count, size=size):
                    service = self.service()
                    service.session.request = Mock(return_value=self.response({}, binary=True))
                    req = requests_model.ConsumeLogsRequest('topic', 0, 'cursor', original=original,
                                                           log_count=log_count, size=size)
                    service.consume_logs(req)
                    args, kwargs = service.session.request.call_args
                    self.assertEqual(urlsplit(args[1]).path, '/ConsumeOriginalLogs' if original else '/ConsumeLogs')
                    expected = {'Cursor': 'cursor'}
                    if log_count is not None:
                        expected.update(LogCount=log_count, Size=size)
                    self.assertEqual(json.loads(kwargs['data']), expected)

    def test_download_must_complete_is_optional_in_sent_body(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'TaskId': 'download'}))
        for must_complete in (None, False, True):
            with self.subTest(must_complete=must_complete):
                req = requests_model.CreateDownloadTaskRequest(
                    'name', 'topic', '*', 1, 2, 'json', 'asc', 10, 'zlib', must_complete=must_complete)
                service.create_download_task(req)
                args, kwargs = service.session.request.call_args
                self.assertEqual((args[0], urlsplit(args[1]).path), ('POST', '/CreateDownloadTask'))
                body = json.loads(kwargs['data'])
                if must_complete is None:
                    self.assertNotIn('MustComplete', body)
                else:
                    self.assertIs(body['MustComplete'], must_complete)

    def test_list_tags_sends_default_and_explicit_page_size(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'ResourceTags': []}))
        request_type = requests_model.ListTagsForResourcesRequest
        for request, expected in ((request_type('project'), 20),
                                  (request_type('project', max_results=None), 20),
                                  (request_type('project', max_results=30), 30)):
            service.list_tags_for_resources(request)
            args, kwargs = service.session.request.call_args
            self.assertEqual((args[0], urlsplit(args[1]).path), ('POST', '/ListTagsForResources'))
            self.assertEqual(json.loads(kwargs['data'])['MaxResults'], expected)

    def test_consumer_groups_sends_only_provided_signed_filters(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({
            'Total': 3,
            'ConsumerGroups': [
                {'ProjectID': 'project', 'topic_id': ['current-topic'], 'TopicIDList': ['ignored-topic']},
                {'ProjectID': 'project', 'topic_id': [], 'TopicIDList': ['ignored-topic']},
                {'ProjectID': 'project', 'TopicIDList': ['legacy-topic']},
            ],
        }))
        request_type = requests_model.DescribeConsumerGroupsRequest
        cases = (
            (lambda: request_type(), {'PageNumber': ['1'], 'PageSize': ['20']}),
            (lambda: request_type(project_id=None, page_number=None, page_size=None), {}),
            (lambda: request_type(topic_id='topic', page_number=None, page_size=None), {'TopicId': ['topic']}),
            (lambda: request_type('project', 2, 30, 'consumer group', 'project name', 'topic', 'topic name', 'iam'),
             {'ProjectId': ['project'], 'PageNumber': ['2'], 'PageSize': ['30'], 'ConsumerGroupName': ['consumer group'],
              'ProjectName': ['project name'], 'TopicId': ['topic'], 'TopicName': ['topic name'], 'IamProjectName': ['iam']}),
        )
        for build_request, expected in cases:
            with self.subTest(expected=expected):
                response = service.describe_consumer_groups(build_request())
                args, kwargs = service.session.request.call_args
                url = urlsplit(args[1])
                self.assertEqual((args[0], url.path), ('GET', '/DescribeConsumerGroups'))
                self.assertEqual(parse_qs(url.query, keep_blank_values=True), expected)
                self.assertTrue(kwargs['headers']['Authorization'])
                self.assertEqual(json.loads(kwargs['data']), {})
                self.assertEqual(response.get_total(), 3)
                self.assertEqual(response.consumer_groups[0].project_id, 'project')
                self.assertEqual([group.topic_id_list for group in response.consumer_groups],
                                 [['current-topic'], [], ['legacy-topic']])

    def test_index_phrase_field_request_and_response(self):
        self.assertTrue(requests_model.CreateIndexRequest('topic', enable_phrase_index=True)
                        .get_api_input()['EnablePhraseIndex'])
        self.assertFalse(requests_model.ModifyIndexRequest('topic', enable_phrase_index=False)
                         .get_api_input()['EnablePhraseIndex'])
        response = self.response({'TopicId': 'topic', 'FullText': None, 'KeyValue': [],
                                  'UserInnerKeyValue': [], 'CreateTime': '', 'ModifyTime': '',
                                  'EnablePhraseIndex': True})
        self.assertTrue(responses_model.DescribeIndexResponse(response).get_enable_phrase_index())

    def test_processor_body_and_offline_response(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'ProcessorId': 'processor-test'}))
        req = requests_model.CreateProcessorRequest('project', 'name', 'f_set("k","v")', 'ingester',
                                                    processor_dsl_type='dsl')
        response = service.create_processor(req)
        args, kwargs = service.session.request.call_args
        self.assertEqual(args[0], 'POST')
        self.assertEqual(urlsplit(args[1]).path, '/CreateProcessor')
        self.assertEqual(json.loads(kwargs['data'])['ProcessorDSLType'], 'dsl')
        self.assertEqual(response.get_processor_id(), 'processor-test')

    def test_describe_processor_functions_handles_null_map_and_group(self):
        service = self.service()
        request = requests_model.DescribeProcessorFunctionsRequest('ingester')
        service.session.request = Mock(side_effect=[
            self.response({'Functions': None}),
            self.response({'Functions': {'empty': None, 'log': [
                {'Name': 'f_get', 'Samples': None, 'Arguments': None},
            ]}}),
        ])
        self.assertEqual(service.describe_processor_functions(request).get_functions(), {})
        groups = service.describe_processor_functions(request).get_functions()
        self.assertEqual(groups['empty'], [])
        self.assertEqual((groups['log'][0].name, groups['log'][0].samples, groups['log'][0].arguments),
                         ('f_get', [], []))
        service.session.request = Mock(return_value=self.response({'Functions': ['invalid']}))
        with self.assertRaises(AttributeError):
            service.describe_processor_functions(request)

    def test_describe_lists_accept_null_collections(self):
        service = self.service()
        cases = (
            (service.describe_log_back_flow_tasks, requests_model.DescribeLogBackFlowTasksRequest(),
             'LogBackFlowTasks', 'log_back_flow_tasks'),
            (service.describe_bound_host_groups, requests_model.DescribeBoundHostGroupsRequest('rule'),
             'HostGroupInfos', 'host_group_infos'),
            (service.describe_host_groups_v2, requests_model.DescribeHostGroupsRequestV2(),
             'HostGroupHostsRulesInfos', 'host_group_hosts_rules_infos'),
        )
        for call, request, field_name, attribute in cases:
            with self.subTest(field=field_name):
                service.session.request = Mock(return_value=self.response({'Total': 1, field_name: None}))
                response = call(request)
                self.assertEqual(response.total, 1)
                self.assertEqual(getattr(response, attribute), [])
                service.session.request = Mock(return_value=self.response({'Total': 1, field_name: 7}))
                with self.assertRaises(TypeError):
                    call(request)

    def test_describe_backflow_decodes_optional_nested_lists(self):
        service = self.service()
        for values in (None, []):
            with self.subTest(value=values):
                task = {
                    'TaskId': 'task', 'ETLTaskInfo': {'Script': 'script', 'TargetResources': values},
                    'QueryParams': {'Asc': False, 'Fields': values, 'Filters': values},
                    'ShipperToAgentLoopInfo': {'EvaluationSetShipperInfo': {
                        'EvaluationSetSchema': {'FieldSchemas': values}, 'FieldMappings': values,
                    }},
                }
                service.session.request = Mock(return_value=self.response({'Total': 1, 'LogBackFlowTasks': [task]}))
                info, = service.describe_log_back_flow_tasks(
                    requests_model.DescribeLogBackFlowTasksRequest()).log_back_flow_tasks
                self.assertEqual(info.task_id, 'task')
                self.assertEqual(info.etl_task_info.target_resources, values)
                self.assertIs(info.query_params.asc, False)
                self.assertEqual(info.query_params.fields, values)
                self.assertEqual(info.query_params.filters, values)
                shipper = info.shipper_to_agent_loop_info.evaluation_set_shipper_info
                self.assertEqual(shipper.field_mappings, values)
                self.assertEqual(shipper.evaluation_set_schema.field_schemas, values)
                self.assertEqual('TargetResources' in info.etl_task_info.json(), values is not None)
                self.assertEqual('Fields' in info.query_params.json(), values is not None)
                self.assertEqual('Filters' in info.query_params.json(), values is not None)
                self.assertEqual('FieldMappings' in shipper.json(), values is not None)
                self.assertEqual('FieldSchemas' in shipper.evaluation_set_schema.json(), values is not None)

    def test_consume_processor_normal_route_and_original_rejection(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({}, binary=True))
        service.consume_logs(requests_model.ConsumeLogsRequest('topic', 0, 'cursor', processor_id='processor'))
        args, kwargs = service.session.request.call_args
        self.assertEqual(urlsplit(args[1]).path, '/ConsumeLogs')
        self.assertEqual(json.loads(kwargs['data'])['ProcessorId'], 'processor')
        service.session.request.reset_mock()
        with self.assertRaises(TLSException):
            service.consume_logs(requests_model.ConsumeLogsRequest('topic', 0, 'cursor',
                                                                   processor_id='processor', original=True))
        service.session.request.assert_not_called()

    def test_consume_original_preserves_valid_protobuf_time(self):
        service = self.service()
        service.session.request = Mock(return_value=self.raw_response())
        response = service.consume_logs(requests_model.ConsumeLogsRequest('topic', 0, 'cursor', original=True))
        self.assertEqual(urlsplit(service.session.request.call_args.args[1]).path, '/ConsumeOriginalLogs')
        log = response.get_pb_message().log_groups[0].logs[0]
        self.assertEqual(log.time, 1700000000000)
        self.assertEqual(log.TimeNs, 123456)

    def test_consume_keeps_invalid_utf8_fallback_and_timestamps(self):
        field = lambda n, b: bytes([(n << 3) | 2]) + _VarintBytes(len(b)) + b
        content = field(1, b'k') + field(2, b'\xff')
        log = b'\x08' + _VarintBytes(1700000000000) + field(2, content) + b'\x1d' + struct.pack('<I', 123456)
        unknown = (field(6, b'future') + b'\x38\x01' + b'\x41' + bytes(8)
                   + b'\x4b\x55' + bytes(4) + b'\x4c')
        data = unknown + field(1, field(1, log))
        raw = b'\x08' + _VarintBytes(len(data)) + field(5, data)
        for original in (False, True):
            with self.subTest(original=original):
                response = self.raw_response()
                response._content = field(1, raw) if original else data
                service = self.service()
                service.session.request = Mock(return_value=response)
                with patch.object(log_content_patch, 'ParseLogGroupListFromString',
                                  wraps=log_content_patch.ParseLogGroupListFromString) as fallback:
                    request = requests_model.ConsumeLogsRequest('topic', 0, 'cursor', original=original)
                    result = service.consume_logs(request)
                self.assertEqual(fallback.call_count, 1)
                restored = result.get_pb_message().log_groups[0].logs[0]
                self.assertEqual((restored.time, restored.TimeNs), (1700000000000, 123456))
                self.assertEqual(restored.contents[0].value, '\ufffd')

    def test_consume_fallback_skips_unknown_varint_in_empty_log_group_list(self):
        groups = LogGroupList()
        data = b'\x78\x07'
        self.assertEqual(log_content_patch.ParseLogGroupListFromString(groups, data), len(data))
        self.assertEqual(groups.ListFields(), [])

    def test_consume_fallback_rejects_truncated_unknown_fields(self):
        service = self.service()
        request = requests_model.ConsumeLogsRequest('topic', 0, 'cursor')
        for payload in (b'\x30\x80', b'\x32\x04ab', b'\x33\x38\x01', b'\x35a'):
            with self.subTest(payload=payload):
                response = self.raw_response()
                response._content = payload
                service.session.request = Mock(return_value=response)
                with self.assertRaises(DecodeError):
                    service.consume_logs(request)

    def test_consume_original_compressed_payload(self):
        logs = LogGroupList()
        log = logs.log_groups.add().logs.add()
        log.time, log.TimeNs = 1700000000000, 123456
        data = logs.SerializeToString()
        field = lambda n, b: bytes([(n << 3) | 2]) + _VarintBytes(len(b)) + b
        raw = b'\x08' + _VarintBytes(len(data)) + field(3, b'zlib') + field(5, zlib.compress(data))
        response = self.raw_response()
        response._content = field(1, raw)
        service = self.service()
        service.session.request = Mock(return_value=response)
        result = service.consume_logs(requests_model.ConsumeLogsRequest('topic', 0, 'cursor', original=True))
        restored = result.get_pb_message().log_groups[0].logs[0]
        self.assertEqual((restored.time, restored.TimeNs), (1700000000000, 123456))

    def test_consume_original_truncated_raw_fails(self):
        response = self.raw_response()
        response._content = b'\x0a\x05\x01'
        service = self.service()
        service.session.request = Mock(return_value=response)
        with self.assertRaises(Exception):
            service.consume_logs(requests_model.ConsumeLogsRequest('topic', 0, 'cursor', original=True))

    def test_backflow_list_repeated_query_parameters(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'Total': 0, 'LogBackFlowTasks': []}))
        service.describe_log_back_flow_tasks(requests_model.DescribeLogBackFlowTasksRequest(
            topic_id_list=['topic-a', 'topic-b'], iam_project_name='engineering'))
        args, _ = service.session.request.call_args
        self.assertEqual(args[0], 'GET')
        self.assertEqual(parse_qs(urlsplit(args[1]).query), {
            'TopicIDList': ['topic-a', 'topic-b'], 'IamProjectName': ['engineering'],
        })
        for parameter, query in (({}, {}), ({'iam_project_name': ''}, {'IamProjectName': ['']})):
            service.describe_log_back_flow_tasks(requests_model.DescribeLogBackFlowTasksRequest(**parameter))
            uri = urlsplit(service.session.request.call_args.args[1])
            self.assertEqual(parse_qs(uri.query, keep_blank_values=True), query)

    def test_create_backflow_signed_wire_preserves_optional_fields(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({'TaskId': 'backflow-task'}))
        source = LogBackFlowTaskSource('Topic', LogBackFlowTaskTopicSource(
            '11111111-1111-4111-8111-111111111111', '22222222-2222-4222-8222-222222222222'))
        target = TargetResource('target', '33333333-3333-4333-8333-333333333333')
        etl = LogBackFlowETLTaskInfo('f_set("status", "ok")', [target])
        req = requests_model.CreateLogBackFlowTaskRequest(
            'sdk-backflow-test', source, None, 1700000000, None, None, None, None, None, etl)
        result = service.create_log_back_flow_task(req)
        args, kwargs = service.session.request.call_args
        url = urlsplit(args[1])
        self.assertEqual((args[0], url.path, url.query), ('POST', '/CreateLogBackFlowTask', ''))
        self.assertTrue(kwargs['headers']['Authorization'])
        minimal = {
            'TaskName': 'sdk-backflow-test',
            'BackFlowStartTime': 1700000000,
            'LogBackFlowTaskSource': {'SourceType': 'Topic', 'LogBackFlowTaskTopicSource': {
                'ProjectId': '11111111-1111-4111-8111-111111111111',
                'TopicID': '22222222-2222-4222-8222-222222222222',
            }},
            'ETLTaskInfo': {'Script': 'f_set("status", "ok")', 'TargetResources': [
                {'Alias': 'target', 'TopicId': '33333333-3333-4333-8333-333333333333'}]},
        }
        self.assertEqual(json.loads(kwargs['data']), minimal)
        self.assertEqual(result.task_id, 'backflow-task')

        target.region = 'cn-beijing'
        target.enable_media = True
        query = LogBackFlowQueryParams(
            asc=False, limit=0, order='status', fields=[LogBackFlowQueryField('status', 'status')],
            filters=[LogBackFlowQueryFilter('status', values=[0, False, 'ok'], operator='IN'),
                     LogBackFlowQueryFilter('status', value=False, operator='=')])
        tos = LogBackFlowShipperToTosInfo(TosShipperInfo(
            'sdk-backflow-bucket', 'logs/backflow', 5, 'snappy', 300, '%Y/%m/%d'),
            ContentInfo('json', JsonInfo(enable=True, escape=False)))
        req = requests_model.CreateLogBackFlowTaskRequest(
            'sdk-backflow-test', source, query, 1700000000, None, '', None, None, tos, etl)
        service.create_log_back_flow_task(req)
        body = json.loads(service.session.request.call_args.kwargs['data'])
        self.assertEqual(body['Description'], '')
        self.assertEqual(body['ETLTaskInfo']['TargetResources'][0], {
            'Alias': 'target', 'TopicId': '33333333-3333-4333-8333-333333333333',
            'Region': 'cn-beijing', 'EnableMedia': True,
        })
        self.assertEqual(body['QueryParams'], {
            'Asc': False, 'Limit': 0, 'Order': 'status', 'Fields': [{'Column': 'status', 'Alias': 'status'}],
            'Filters': [{'Field': 'status', 'Operator': 'IN', 'Values': [0, False, 'ok']},
                        {'Field': 'status', 'Operator': '=', 'Value': False}],
        })
        self.assertEqual(body['ShipperToTosInfo'], {
            'TosShipperInfo': {'Bucket': 'sdk-backflow-bucket', 'Prefix': 'logs/backflow',
                               'MaxSize': 5, 'Compress': 'snappy', 'Interval': 300, 'PartitionFormat': '%Y/%m/%d'},
            'ContentInfo': {'Format': 'json', 'JsonInfo': {'Enable': True, 'Escape': False}},
        })
        self.assertNotIn('ScheduleSqlTaskInfo', body)

    def test_create_backflow_rejects_sql_and_role_trn_without_sending(self):
        service = self.service()
        service.session.request = Mock()
        source = LogBackFlowTaskSource('Topic', LogBackFlowTaskTopicSource(
            '11111111-1111-4111-8111-111111111111', '22222222-2222-4222-8222-222222222222'))
        target = TargetResource('target', '33333333-3333-4333-8333-333333333333')
        etl = LogBackFlowETLTaskInfo('f_set("status", "ok")', [target])
        legacy = LogBackFlowScheduleSqlTaskInfo()
        for supplied_etl in (None, etl):
            req = requests_model.CreateLogBackFlowTaskRequest(
                'sdk-backflow-test', source, None, 1700000000, None, None, None, legacy, None, supplied_etl)
            self.assertFalse(req.check_validation())
            with self.assertRaisesRegex(TLSException, 'ScheduleSqlTaskInfo'):
                req.get_api_input()
            with self.assertRaisesRegex(TLSException, 'ScheduleSqlTaskInfo'):
                service.create_log_back_flow_task(req)
        req = requests_model.CreateLogBackFlowTaskRequest(
            'sdk-backflow-test', source, back_flow_start_time=1700000000, etl_task_info=etl)
        for role in ('', 'trn:iam::123:role/backflow'):
            target.role_trn = role
            self.assertFalse(req.check_validation())
            with self.assertRaises(TLSException):
                service.create_log_back_flow_task(req)
        target.role_trn = None
        etl.target_resources.append(TargetResource('second', '44444444-4444-4444-8444-444444444444'))
        self.assertFalse(req.check_validation())
        with self.assertRaises(TLSException):
            service.create_log_back_flow_task(req)
        service.session.request.assert_not_called()

    def test_log_backflow_and_host_rule_models_exist(self):
        for name in ('CreateLogBackFlowTaskRequest', 'ModifyLogBackFlowTaskRequest',
                     'DescribeHostGroupRequestV2', 'DescribeHostGroupsRequestV2',
                     'DescribeRuleRequestV2', 'DescribeBoundHostGroupsRequest'):
            with self.subTest(model=name):
                self.assertIsNotNone(getattr(requests_model, name, None))

    def test_log_protobuf_timens_and_legacy_compatibility(self):
        logs = LogGroupList()
        log = logs.log_groups.add().logs.add()
        log.time = 123
        entry = log.contents.add()
        entry.key, entry.value = 'k', 'v'
        self.assertEqual(logs.SerializeToString().hex(), '0a0c0a0a087b12060a016b120176')
        self.assertFalse(log.HasField('TimeNs'))
        log.TimeNs = 123456
        restored = LogGroupList.FromString(logs.SerializeToString())
        self.assertEqual(restored.log_groups[0].logs[0].TimeNs, 123456)

    def test_protobuf_coexists_with_different_global_log_descriptor(self):
        code = '''
from google.protobuf import descriptor_pool, descriptor_pb2
other = descriptor_pb2.FileDescriptorProto(name="log.proto", package="pb", syntax="proto3")
other.message_type.add(name="Log")
descriptor_pool.Default().AddSerializedFile(other.SerializeToString())
from volcengine.tls.log_pb2 import LogGroupList
value = LogGroupList()
log = value.log_groups.add().logs.add()
log.time, log.TimeNs = 1700000000000, 123456
restored = LogGroupList.FromString(value.SerializeToString()).log_groups[0].logs[0]
assert (restored.time, restored.TimeNs) == (1700000000000, 123456)
assert set(descriptor_pool.Default().FindFileByName("log.proto").message_types_by_name) == {"Log"}
'''
        subprocess.run([sys.executable, '-c', code], check=True)

    def test_put_logs_v2_encodes_timens(self):
        service = self.service()
        service.session.request = Mock(return_value=self.response({}))
        logs = requests_model.PutLogsV2Logs()
        logs.add_log({'k': 'v'}, log_time=1700000000000, time_ns=123456)
        service.put_logs_v2(requests_model.PutLogsV2Request('topic-test', logs, compression=None))
        args, kwargs = service.session.request.call_args
        self.assertEqual(urlsplit(args[1]).path, '/PutLogs')
        wire = LogGroupList.FromString(kwargs['data'])
        self.assertEqual(wire.log_groups[0].logs[0].TimeNs, 123456)

    def test_producer_v2_preserves_supplied_timens(self):
        producer = object.__new__(TLSProducer)
        producer.dispatcher = Mock()
        producer.dispatcher.reject_by_open_circuit.return_value = False
        producer.stats_state = None
        producer.producer_config = ProducerConfig('example.invalid', 'cn-test', 'dummy-ak', 'dummy-sk')
        entry = requests_model.PutLogsV2LogContent(1700000000000, {'k': 'v'}, time_ns=123456)
        producer.send_logs_v2(None, 'topic-test', None, None, [entry], None)
        group = producer.dispatcher.add_batch.call_args.args[4]
        self.assertEqual(group.logs[0].TimeNs, 123456)

    def test_consume_offset_zero_omitted_and_nonzero_rejected(self):
        for original in (False, True):
            for offset in (None, 0):
                with self.subTest(original=original, offset=offset):
                    req = requests_model.ConsumeLogsRequest('topic-test', 0, 'cursor-test', offset=offset,
                                                            original=original)
                    self.assertTrue(req.check_validation())
                    self.assertNotIn('Offset', req.get_api_input()['Body'])
                    service = self.service()
                    service.session.request = Mock(return_value=self.response({}, binary=True))
                    service.consume_logs(req)
                    self.assertEqual(service.session.request.call_count, 1)
            service = self.service()
            service.session.request = Mock()
            req = requests_model.ConsumeLogsRequest('topic-test', 0, 'cursor-test', offset=1, original=original)
            with self.assertRaisesRegex(TLSException, 'Offset'):
                req.get_api_input()
            with self.assertRaisesRegex(TLSException, 'Offset'):
                service.consume_logs(req)
            service.session.request.assert_not_called()


if __name__ == '__main__':
    unittest.main()
