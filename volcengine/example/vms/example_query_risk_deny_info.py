# coding:utf-8

import hashlib
import uuid

from volcengine.vms.VmsService import VmsService

if __name__ == '__main__':
    vms_service = VmsService()
    vms_service.set_scheme("https")
    vms_service.set_ak("your ak")
    vms_service.set_sk("your sk")

    mobile = "your mobile"
    if len(mobile) != 11 or not mobile.isascii() or not mobile.isdigit():
        raise ValueError("请填写 11 位手机号码")

    body = {
        "Mobile": hashlib.md5(mobile.encode("utf-8")).hexdigest(),
        "AccountRequestId": uuid.uuid4().hex,
        "EncryptType": 1
    }
    print(vms_service.query_risk_deny_info(body))
