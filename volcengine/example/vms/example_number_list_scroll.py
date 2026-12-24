# coding:utf-8

from volcengine.vms.VmsService import VmsService

if __name__ == '__main__':
    vms_service = VmsService()
    vms_service.set_scheme("https")
    vms_service.set_ak("your ak")
    vms_service.set_sk("your sk")

    params = {
        "NumberPoolNo": "your number pool no",
        "Limit": 10,
    }
    while True:
        response = vms_service.number_list_scroll(params)
        error = response.get("ResponseMetadata", {}).get("Error")
        if error:
            raise RuntimeError(error)
        page = response["Result"]
        print(page["Records"])
        if not page.get("HasMore"):
            break
        # 保留原筛选条件，直接传回 NextToken，无需自行编码。
        token = page.get("NextToken")
        if not token or token == params.get("NextToken"):
            raise ValueError("NextToken 为空或未更新")
        params["NextToken"] = token
