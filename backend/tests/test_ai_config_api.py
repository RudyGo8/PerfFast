"""AI 通用配置接口用例：模型配置与 Prompt 模板（SQLite TestClient）。"""

from fastapi.testclient import TestClient


def test_model_config_api_flow(test_client: TestClient, auth_headers: dict[str, str]) -> None:
    created = test_client.post(
        "/ai/model/create",
        headers=auth_headers,
        json={
            "name": "接口验收模型",
            "provider": "openai",
            "model_name": "gpt-4o",
            "api_key": "sk-api-test",
            "is_default": True,
            "status": 0,
        },
    )
    assert created.status_code == 200, created.text
    data = created.json()["data"]
    assert data["api_key_masked"] == "已配置"
    assert "api_key" not in data and "api_key_encrypted" not in data, "接口不得回读密钥"

    listing = test_client.get("/ai/model/list", headers=auth_headers, params={"page_no": 1, "page_size": 10})
    assert listing.status_code == 200, listing.text
    assert listing.json()["data"]["total"] == 1

    updated = test_client.put(
        f"/ai/model/update/{data['id']}",
        headers=auth_headers,
        json={"remark": "接口修改"},
    )
    assert updated.status_code == 200 and updated.json()["data"]["remark"] == "接口修改", updated.text

    defaulted = test_client.patch(f"/ai/model/default/{data['id']}", headers=auth_headers)
    assert defaulted.status_code == 200 and defaulted.json()["data"]["is_default"] is True, defaulted.text

    deleted = test_client.request(
        "DELETE", "/ai/model/delete", headers=auth_headers, json=[data["id"]]
    )
    assert deleted.status_code == 200, deleted.text
    assert (
        test_client.get("/ai/model/list", headers=auth_headers, params={"page_no": 1, "page_size": 10})
        .json()["data"]["total"]
        == 0
    )


def test_prompt_template_api_flow(test_client: TestClient, auth_headers: dict[str, str]) -> None:
    created = test_client.post(
        "/ai/prompt/create",
        headers=auth_headers,
        json={
            "code": "api.acceptance",
            "name": "接口验收模板",
            "scene": "chat",
            "content": "请总结 {dept} 的绩效",
            "variables": ["dept"],
        },
    )
    assert created.status_code == 200, created.text
    template = created.json()["data"]
    assert template["variables"] == ["dept"]

    invalid = test_client.post(
        "/ai/prompt/create",
        headers=auth_headers,
        json={"code": "Bad Code", "name": "非法编码"},
    )
    assert invalid.status_code == 422, invalid.text

    updated = test_client.put(
        f"/ai/prompt/update/{template['id']}", headers=auth_headers, json={"content": "新内容 {dept}"}
    )
    assert updated.status_code == 200 and updated.json()["data"]["content"] == "新内容 {dept}", updated.text

    deleted = test_client.request(
        "DELETE", "/ai/prompt/delete", headers=auth_headers, json=[template["id"]]
    )
    assert deleted.status_code == 200, deleted.text
