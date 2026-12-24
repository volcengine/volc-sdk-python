# coding:utf-8

from volcengine.vms.VmsService import VmsService

if __name__ == '__main__':
    vms_service = VmsService()
    vms_service.set_scheme("https")
    vms_service.set_ak("your ak")
    vms_service.set_sk("your sk")

    body = {
        "companyName": "your company name",
        "companyCreditCode": "your credit code",
        "action": "add",
        "aNumbers": "your number 1,your number 2",
        "businessUsageCommitmentletterPicUrl": "your commitment url",
        "businessUsageCommitmentletterPicFilename": "commitment.jpg",
        "scriptScene": "快递",
        "script": "您好，您的快递已送达。"
    }
    print(vms_service.click2_call_number_auth(body))
