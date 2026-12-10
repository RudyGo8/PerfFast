"""P11.2 档案接口测试：登记、编辑、失效、删除与鉴权。

复用 conftest 的 TestClient（临时 SQLite + 超级管理员会话），不连接外部服务。
"""

from __future__ import annotations

from fastapi.testclient import TestClient


def _create(client: TestClient, headers: dict[str, str], **overrides) -> dict:
    payload = {
        "scope_type": "personal",
        "title": "我的业务档案",
        "summary": "负责供应链成本与交付",
        "content": {"duty": "负责供应链成本下降与交付周期管理", "focus": "降本增效"},
    }
    payload.update(overrides)
    response = client.post("/perf/profile/create", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_profile_crud_and_lifecycle(test_client: TestClient, auth_headers: dict[str, str]):
    created = _create(test_client, auth_headers)
    profile_id = created["profile_id"]
    assert created["status"] == "active" and created["version"] == 1

    listed = test_client.get("/perf/profile/list", headers=auth_headers)
    assert listed.status_code == 200
    assert any(item["profile_id"] == profile_id for item in listed.json()["data"]["items"])

    detail = test_client.get(f"/perf/profile/detail/{profile_id}", headers=auth_headers)
    assert detail.status_code == 200
    assert detail.json()["data"]["content"]["duty"].startswith("负责供应链")

    updated = test_client.put(
        f"/perf/profile/{profile_id}",
        headers=auth_headers,
        json={"content": {"duty": "负责新的业务流程改造"}},
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["version"] == 2

    archived = test_client.post(f"/perf/profile/{profile_id}/archive", headers=auth_headers)
    assert archived.status_code == 200
    assert archived.json()["data"]["status"] == "archived"

    deleted = test_client.delete(f"/perf/profile/{profile_id}", headers=auth_headers)
    assert deleted.status_code == 200
    gone = test_client.get(f"/perf/profile/detail/{profile_id}", headers=auth_headers)
    assert gone.status_code != 200


def test_profile_create_validates_permissions(test_client: TestClient, auth_headers: dict[str, str]):
    response = test_client.post(
        "/perf/profile/create",
        headers=auth_headers,
        json={"scope_type": "personal", "required_permissions": ["bad-permission"]},
    )
    assert response.status_code != 200


def test_profile_endpoints_require_auth(test_client: TestClient):
    response = test_client.get("/perf/profile/list")
    assert response.status_code in {401, 403}
