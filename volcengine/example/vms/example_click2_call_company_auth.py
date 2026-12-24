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
        "businessLicensePicUrl": "your license url",
        "businessLicensePicFilename": "license.jpg",
        "proprietorIdcardPicUrl": "your proprietor id url",
        "proprietorIdcardPicFilename": "proprietor.jpg",
        "operatorIdcardPicUrl": "your operator id url",
        "operatorIdcardPicFilename": "operator.jpg",
        "operatorIdcardInhandPicUrl": "your operator inhand url",
        "operatorIdcardInhandPicFilename": "inhand.jpg",
        "networkaccessCommitmentletterPicUrl": "your commitment url",
        "networkaccessCommitmentletterPicFilename": "commitment.jpg",
        "numberapplicationOfficialletterPicUrl": "your application url",
        "numberapplicationOfficialletterPicFilename": "application.jpg",
        "calleeSource": "your callee source",
        "businessCarrier": "your business carrier",
        "scriptList": [
            {
                "scriptScene": "快递",
                "scriptContent": "您好，您的快递已送达。"
            }
        ]
    }
    print(vms_service.click2_call_company_auth(body))
