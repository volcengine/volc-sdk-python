import hashlib
import json
import os
import unittest
from copy import deepcopy
from email import policy
from email.parser import BytesParser
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from requests import Response

from volcengine.vms.VmsService import VmsService


class VmsServiceTest(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, VOLC_ACCESSKEY="local", VOLC_SECRETKEY="local"):
            self.client = VmsService()
        self.addCleanup(self.client.session.close)
        self.client.session.trust_env = False
        self.response = Response()
        self.response.status_code = 200
        self.response._content = b'{"Result":{"Extra":0}}'
        send = patch.object(self.client.session, "send", return_value=self.response)
        self.send = send.start()
        self.addCleanup(send.stop)

    def call(self, method, data, action, http_method="POST"):
        original = deepcopy(data)
        self.send.reset_mock()
        self.assertEqual(method(data), {"Result": {"Extra": 0}})
        self.assertEqual(data, original)
        self.send.assert_called_once()
        request = self.send.call_args[0][0]
        url = urlsplit(request.url)
        query = parse_qs(url.query, keep_blank_values=True)
        self.assertEqual(url.hostname, "cloud-vms.volcengineapi.com")
        self.assertEqual(url.path, "/")
        self.assertEqual(request.method, http_method)
        self.assertEqual(query.pop("Action"), [action])
        self.assertEqual(query.pop("Version"), ["2022-01-01"])
        self.assertIn("/vms/request", request.headers["Authorization"])
        payload = request.body or b""
        if isinstance(payload, str):
            payload = payload.encode()
        self.assertEqual(request.headers["X-Content-Sha256"], hashlib.sha256(payload).hexdigest())
        if http_method == "POST":
            self.assertEqual(query, {})
        return request

    def test_json(self):
        client = self.client
        company = {"companyName": "示例", "scriptList": [{"scriptScene": "通知", "scriptContent": "测试"}]}
        number = {"aNumbers": "A,B", "action": "add", "companyCreditCode": "example"}
        risk = {"EncryptType": 0, "Mobile": "sample", "AccountRequestId": "test"}
        for method, action, data in [
            (client.click2_call_company_auth, "Click2CallCompanyAuth", company),
            (client.click2_call_number_auth, "Click2CallNumberAuth", number),
            (client.query_risk_deny_info, "QueryRiskDenyInfo", risk),
            (client.query_task_list, "QueryTaskList", {"Limit": 2, "Offset": 1, "State": [0, 2]}),
            (client.query_qualification, "QueryQualification", {"Limit": 1, "Offset": 0, "ApprovalStatus": 0}),
        ]:
            with self.subTest(action=action):
                request = self.call(method, data, action)
                self.assertEqual(request.headers["Content-Type"], "application/json")
                self.assertEqual(json.loads(request.body), data)

    def test_defaults_and_explicit_values(self):
        for method, action, limit in [(self.client.query_task_list, "QueryTaskList", 10),
                                      (self.client.query_qualification, "QueryQualification", 20)]:
            with self.subTest(action=action):
                self.assertEqual(json.loads(self.call(method, {}, action).body), {"Limit": limit, "Offset": 0})
                data = {"Limit": 0, "Offset": 1}
                self.assertEqual(json.loads(self.call(method, data, action).body), data)

    def test_empty_task_filters(self):
        data = {"Keyword": "", "State": None, "ResourceType": 0}
        req = self.call(self.client.query_task_list, data, "QueryTaskList")
        self.assertEqual(json.loads(req.body), {"Keyword": "", "ResourceType": 0, "Limit": 10, "Offset": 0})

    def test_qualification(self):
        for method, action in [(self.client.add_qualification, "AddQualification"),
                               (self.client.update_qualification, "UpdateQualification")]:
            with self.subTest(action=action):
                key = "QualificationMainInfoFormDO"
                data = {key: {"QualificationEntity": "示例"}, "QualificationScenarioInfoFormDOList": [{"SceneType": 1}]}
                expected = deepcopy(data)
                expected[key]["ReqSourceType"] = 3
                self.assertEqual(json.loads(self.call(method, data, action).body), expected)
                data[key]["ReqSourceType"] = 0
                self.assertEqual(json.loads(self.call(method, data, action).body), data)
                partial = {"QualificationAdminInfoFormDO": {"Name": "示例"}}
                self.assertEqual(json.loads(self.call(method, partial, action).body), partial)

    def test_omit_none_in_new_json_requests(self):
        company = {"companyName": "示例", "businessCarrier": None,
                   "scriptList": [{"scriptScene": "通知", "scriptContent": None}]}
        for method, action, data, expected in [
            (self.client.click2_call_company_auth, "Click2CallCompanyAuth", company,
             {"companyName": "示例", "scriptList": [{"scriptScene": "通知"}]}),
            (self.client.click2_call_number_auth, "Click2CallNumberAuth",
             {"action": "add", "aNumbers": "A", "script": None}, {"action": "add", "aNumbers": "A"}),
            (self.client.query_risk_deny_info, "QueryRiskDenyInfo",
             {"Mobile": "A", "EncryptType": None}, {"Mobile": "A"}),
            (self.client.query_task_list, "QueryTaskList",
             {"State": [], "Keyword": "", "ResourceType": 0, "Limit": None},
             {"State": [], "Keyword": "", "ResourceType": 0, "Offset": 0}),
            (self.client.query_qualification, "QueryQualification",
             {"ApprovalStatus": None, "Offset": None, "QualificationNoList": []},
             {"Limit": 20, "QualificationNoList": []}),
        ]:
            with self.subTest(action=action):
                self.assertEqual(json.loads(self.call(method, data, action).body), expected)

    def test_omit_none_preserves_false_and_zero(self):
        body = {"State": [0, None, 2], "ResourceType": 0, "Keyword": "", "Limit": 0, "Offset": None}
        req = self.call(self.client.query_task_list, body, "QueryTaskList")
        self.assertEqual(json.loads(req.body), {"State": [0, None, 2], "ResourceType": 0, "Keyword": "", "Limit": 0})
        data = {"scriptList": [], "extra": {"flag": False, "optional": None}}
        req = self.call(self.client.click2_call_company_auth, data, "Click2CallCompanyAuth")
        result = json.loads(req.body)
        self.assertEqual(result, {"scriptList": [], "extra": {"flag": False}})
        self.assertIs(result["extra"]["flag"], False)

    def test_omit_none_in_qualification(self):
        main = "QualificationMainInfoFormDO"
        scenes = "QualificationScenarioInfoFormDOList"
        data = {
            main: {"QualificationEntity": "示例", "ReqSourceType": None, "CertificateThreeInOne": 0},
            "QualificationAdminInfoFormDO": None,
            scenes: [{"SceneType": 22, "Description": None}, {"SceneType": 21, "Description": ""}],
        }
        expected = {
            main: {"QualificationEntity": "示例", "CertificateThreeInOne": 0},
            scenes: [{"SceneType": 22}, {"SceneType": 21, "Description": ""}],
        }
        for method, action in [(self.client.add_qualification, "AddQualification"),
                               (self.client.update_qualification, "UpdateQualification")]:
            with self.subTest(action=action):
                self.assertEqual(json.loads(self.call(method, data, action).body), expected)
                request = self.call(method, {main: None, scenes: []}, action)
                self.assertEqual(json.loads(request.body), {scenes: []})

    def test_legacy_none_values(self):
        for method, action, data in [
            (self.client.create_task, "CreateTask", {"Start": None, "FinishWhenListEnd": False}),
            (self.client.query_open_get_resource, "QueryOpenGetResource", {"State": None, "Type": 0}),
            (self.client.single_batch_append, "SingleBatchAppend", {"List": [{"MaxQueueWaitMinutes": None}]}),
        ]:
            with self.subTest(action=action):
                self.assertEqual(json.loads(self.call(method, data, action).body), data)

    def test_query_auth(self):
        data = {"phone": "A+B/=&"}
        req = self.call(self.client.query_auth, data, "QueryAuth")
        self.assertEqual(req.headers["Content-Type"], "application/x-www-form-urlencoded")
        self.assertEqual(parse_qs(req.body), {"phone": [data["phone"]]})

        req = self.call(self.client.query_auth, {"phone": None}, "QueryAuth")
        self.assertFalse(req.body)

    def test_number_list_scroll(self):
        data = {"NextToken": "a+b/= %&中", "NumberList": ["A", "B"], "Limit": 5, "NumberStatusCode": 0,
                "Number": None, "Action": "wrong", "Version": "old"}
        req = self.call(self.client.number_list_scroll, data, "NumberListScroll", "GET")
        params = parse_qs(urlsplit(req.url).query)
        self.assertEqual(params["NumberList"], ["A,B"])
        self.assertEqual(params["NextToken"], [data["NextToken"]])
        self.assertEqual(params["NumberStatusCode"], ["0"])
        self.assertNotIn("Number", params)
        self.assertIsNone(req.body)

    def test_uploads(self):
        for method, action, field, form, name in [
            (self.client.upload_voice_file, "UploadVoiceFile", "voiceFile", {"ReqSourceType": "3"}, "通知 1.wav"),
            (self.client.upload_qualification_file, "UploadQualificationFile", "file", {"fileType": "sample"}, "材料.png"),
        ]:
            with self.subTest(action=action):
                data = {"File": b"a\x00b\xff", "FileName": name}
                if field == "file":
                    data["FileType"] = "sample"
                req = self.call(method, data, action)
                header = "Content-Type: " + req.headers["Content-Type"] + "\r\n\r\n"
                msg = BytesParser(policy=policy.default).parsebytes(header.encode() + req.body)
                parts = {p.get_param("name", header="content-disposition"): p for p in msg.iter_parts()}
                part = parts.pop(field)
                self.assertEqual(part.get_filename(), name)
                self.assertEqual(part.get_content_type(), "application/octet-stream")
                self.assertEqual(part.get_payload(decode=True), data["File"])
                self.assertEqual({k: p.get_payload(decode=True).decode() for k, p in parts.items()}, form)

    def test_invalid_upload(self):
        for name in (None, "", "  ", "x\r.wav", "x\n.wav"):
            with self.assertRaises(ValueError):
                self.client.upload_voice_file({"FileName": name, "File": b"x"})
        for content in (None, "path.wav"):
            with self.assertRaises(ValueError):
                self.client.upload_voice_file({"FileName": "x.wav", "File": content})
        with self.assertRaises(ValueError):
            self.client.upload_qualification_file({"FileName": "x.png", "File": b"x"})
        with self.assertRaises(ValueError):
            self.client.upload_qualification_file({"FileName": "x.png", "File": b"x", "FileType": None})
        self.send.assert_not_called()

    def test_write_failure_is_not_retried(self):
        self.response.status_code = 500
        self.response._content = b"failed"
        with self.assertRaisesRegex(Exception, "failed"):
            self.client.add_qualification({})
        self.send.assert_called_once()

    def test_legacy_zero_values(self):
        for method, action, data in [
            (self.client.create_task, "CreateTask", {}),
            (self.client.create_task, "CreateTask", {"Start": False, "FinishWhenListEnd": False}),
            (self.client.query_open_get_resource, "QueryOpenGetResource", {"Type": 0, "State": 0}),
            (self.client.single_batch_append, "SingleBatchAppend", {"List": [{"MaxQueueWaitMinutes": 0}]}),
        ]:
            with self.subTest(action=action, data=data):
                self.assertEqual(json.loads(self.call(method, data, action).body), data)
