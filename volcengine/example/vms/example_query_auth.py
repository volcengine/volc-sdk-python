# coding:utf-8

from volcengine.vms.VmsService import VmsService

if __name__ == '__main__':
    vms_service = VmsService()
    vms_service.set_scheme("https")
    vms_service.set_ak("your ak")
    vms_service.set_sk("your sk")

    # phone 使用与 A 路报备一致的 AES 加密号码。
    form = {
        "phone": "your encrypted phone"
    }
    print(vms_service.query_auth(form))
