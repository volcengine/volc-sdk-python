# coding:utf-8

from volcengine.vms.VmsService import VmsService

if __name__ == '__main__':
    vms_service = VmsService()
    vms_service.set_scheme("https")
    vms_service.set_ak("your ak")
    vms_service.set_sk("your sk")

    body = {
        "ApprovalStatus": 2,
        "QualificationNoList": [
            "your qualification no"
        ],
        "Limit": 20,
        "Offset": 0
    }
    print(vms_service.query_qualification(body))
