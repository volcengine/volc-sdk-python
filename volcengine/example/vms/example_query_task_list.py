# coding:utf-8

from volcengine.vms.VmsService import VmsService

if __name__ == '__main__':
    vms_service = VmsService()
    vms_service.set_scheme("https")
    vms_service.set_ak("your ak")
    vms_service.set_sk("your sk")

    # 不传 ResourceType 时不按资源类型筛选，传 0 会保留该条件。
    body = {
        "State": [
            0,
            2
        ],
        "ResourceType": 0,
        "Limit": 10,
        "Offset": 0
    }
    print(vms_service.query_task_list(body))
