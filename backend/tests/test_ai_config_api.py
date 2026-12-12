"""AI 通用配置接口用例：模型配置与 Prompt 模板（SQLite TestClient）。"""

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage


def test_model_config_api_flow(test_client: TestClient, auth_headers: dict[str, str], monkeypatch, legacy_model_env) -> None:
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

    assert test_client.get("/ai/model/bindings").status_code in {401, 403}
    bound = test_client.put(f"/ai/model/bindings/{data['id']}", headers=auth_headers, json={"purposes": ["fast", "fallback"]})
    assert bound.status_code == 200
    assert {item["purpose"] for item in bound.json()["data"]} == {"fast", "fallback"}
    assert "sk-api-test" not in bound.text

    class ProbeModel:
        async def ainvoke(self, messages):
            return AIMessage(content="OK")

    monkeypatch.setattr("app.modules.ai.config.service.build_chat_client", lambda *_args, **_kw: ProbeModel())
    before = test_client.get("/ai/model/usage", headers=auth_headers).json()["data"]
    probe = test_client.post(f"/ai/model/probe/{data['id']}", headers=auth_headers)
    assert probe.status_code == 200 and probe.json()["data"]["ok"] is True
    assert "sk-api-test" not in probe.text
    assert test_client.get("/ai/model/usage", headers=auth_headers).json()["data"] == before

    deleted = test_client.request(
        "DELETE", "/ai/model/delete", headers=auth_headers, json=[data["id"]]
    )
    assert deleted.status_code == 200, deleted.text
    assert test_client.get("/ai/model/bindings", headers=auth_headers).json()["data"] == []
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


def test_effective_model_api(test_client, auth_headers, monkeypatch, legacy_model_env):
    from app.config.setting import settings

    monkeypatch.setattr(settings, "AI_MAIN_MODEL", "env-only")
    monkeypatch.setattr(settings, "AI_MAIN_THINKING", True)
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "private-test-value")
    assert test_client.get("/ai/model/effective").status_code in {401, 403}
    result = test_client.get("/ai/model/effective", headers=auth_headers)
    assert "private-test-value" not in result.text
    models = {item["purpose"]: item for item in result.json()["data"]}
    assert models["main"]["source"] == "environment"
    assert models["main"]["model_name"] == "env-only"
    assert models["main"]["thinking_mode"] == "on"
    assert models["embedding"]["model_name"] == settings.RAG_EMBEDDING_MODEL

    class Probe:
        async def ainvoke(self, messages):
            return AIMessage(content="OK")

    monkeypatch.setattr("app.modules.ai.config.service.build_chat_client", lambda *_args, **_kw: Probe())
    probe = test_client.post("/ai/model/probe?purpose=main", headers=auth_headers)
    assert probe.json()["data"]["ok"] and probe.json()["data"]["model_name"] == "env-only"
