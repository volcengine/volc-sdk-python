# coding:utf-8

from pathlib import Path

from volcengine.vms.VmsService import VmsService

if __name__ == '__main__':
    vms_service = VmsService()
    vms_service.set_scheme("https")
    vms_service.set_ak("your ak")
    vms_service.set_sk("your sk")

    license_file = Path("license.jpg")
    body = {
        "FileType": "ThreeInOneBusinessLicensePhoto",
        "FileName": license_file.name,
        "File": license_file.read_bytes(),
    }
    print(vms_service.upload_qualification_file(body))
