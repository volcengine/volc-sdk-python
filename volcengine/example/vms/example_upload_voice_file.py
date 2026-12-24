# coding:utf-8

from pathlib import Path

from volcengine.vms.VmsService import VmsService

if __name__ == '__main__':
    vms_service = VmsService()
    vms_service.set_scheme("https")
    vms_service.set_ak("your ak")
    vms_service.set_sk("your sk")

    # 支持 WAV 或 MP3，文件最大 5 MiB。
    voice = Path("notify.wav")
    body = {
        "FileName": voice.name,
        "File": voice.read_bytes(),
    }
    print(vms_service.upload_voice_file(body))
