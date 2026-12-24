# coding:utf-8

from volcengine.vms.VmsService import VmsService

if __name__ == '__main__':
    vms_service = VmsService()
    vms_service.set_scheme("https")
    vms_service.set_ak("your ak")
    vms_service.set_sk("your sk")

    # 材料的 FileCode 使用 upload_qualification_file 的返回值，SDK 默认补充 ReqSourceType 为 3。
    body = {
        "QualificationMainInfoFormDO": {
            "QualificationEntity": "your company name",
            "CertificateThreeInOne": 1,
            "UnitSocialCreditCode": "your credit code",
            "EnterpriseAddress": "your company address",
            "LegalRepresentativeName": "your legal representative name",
            "LegalRepresentativeId": "your legal representative id",
            "LegalRepresentativeFrontIdPhotoFileCode": "your front photo file code",
            "LegalRepresentativeBackIdPhotoFileCode": "your back photo file code",
            "ThreeInOneBusinessLicensePhotoFileCode": "your license file code",
            "DocOfNumberApplyPhotoFileCode": "your application file code",
            "CommitmentLetterOfNetAccessPhotoFileCode": "your commitment file code"
        },
        "QualificationAdminInfoFormDO": {
            "Name": "your admin name",
            "ContactNumber": "your contact number",
            "IdCardNumber": "your admin id",
            "IdCardFrontPhotoFileCode": "your admin front photo file code",
            "IdCardBackPhotoFileCode": "your admin back photo file code",
            "IdCardPhotoWithPeopleFileCode": "your admin inhand photo file code"
        },
        "QualificationScenarioInfoFormDOList": [
            {
                "SceneType": 22,
                "Description": "快递配送通知",
                "ScenarioOfCalling": "您好，您的快递已送达。"
            }
        ]
    }
    print(vms_service.add_qualification(body))
