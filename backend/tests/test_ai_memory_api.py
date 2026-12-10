"""P10.2 记忆治理接口：候选 → 确认 → 列表 → 纠错 → 撤销（SQLite TestClient）。

权限由超级管理员会话覆盖；服务层隔离用例见 ``test_ai_memory.py``。
"""

from fastapi.testclient import TestClient


def _candidate(test_client: TestClient, auth_headers: dict[str, str], content: str) -> dict:
    response = test_client.post(
        "/ai/memory/candidate",
        headers=auth_headers,
        json={"content": content, "kind": "semantic", "scope": "personal"},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_memory_api_lifecycle(test_client: TestClient, auth_headers: dict[str, str]) -> None:
    created = _candidate(test_client, auth_headers, "报表单位统一使用万元")
    assert created["status"] == "candidate"
    memory_id = created["memory_id"]

    listing = test_client.get("/ai/memory/list", headers=auth_headers, params={"page_no": 1, "page_size": 10})
    assert listing.status_code == 200, listing.text
    assert listing.json()["data"]["total"] == 1

    confirmed = test_client.post("/ai/memory/confirm", headers=auth_headers, json={"ids": [memory_id]})
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["data"][0]["status"] == "active"

    corrected = test_client.put(
        f"/ai/memory/update/{memory_id}",
        headers=auth_headers,
        json={"content": "报表单位统一使用元"},
    )
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["data"]["version"] == 2

    stats = test_client.get("/ai/memory/stats", headers=auth_headers)
    assert stats.status_code == 200 and stats.json()["data"]["active"] == 1, stats.text

    revoked = test_client.post(
        "/ai/memory/revoke",
        headers=auth_headers,
        json={"ids": [memory_id], "reason": "口径调整"},
    )
    assert revoked.status_code == 200, revoked.text

    detail = test_client.get(f"/ai/memory/detail/{memory_id}", headers=auth_headers)
    assert detail.status_code == 200 and detail.json()["data"]["status"] == "revoked", detail.text

    deleted = test_client.request(
        "DELETE", "/ai/memory/delete", headers=auth_headers, json={"ids": [memory_id]}
    )
    assert deleted.status_code == 200, deleted.text
    assert (
        test_client.get("/ai/memory/list", headers=auth_headers, params={"page_no": 1, "page_size": 10})
        .json()["data"]["total"]
        == 0
    )


def test_memory_candidate_rejects_sensitive_and_unauthenticated(test_client: TestClient, auth_headers: dict[str, str]) -> None:
    sensitive = test_client.post(
        "/ai/memory/candidate",
        headers=auth_headers,
        json={"content": "联系我 13800138000", "scope": "personal"},
    )
    assert sensitive.status_code != 200, sensitive.text

    anonymous = test_client.get("/ai/memory/list")
    assert anonymous.status_code in {401, 403}, anonymous.text


def test_memory_duplicate_is_idempotent(test_client: TestClient, auth_headers: dict[str, str]) -> None:
    first = _candidate(test_client, auth_headers, "季度复盘以终稿为准")
    second = _candidate(test_client, auth_headers, "季度复盘以终稿为准")
    assert first["memory_id"] == second["memory_id"]
    total = (
        test_client.get("/ai/memory/list", headers=auth_headers, params={"page_no": 1, "page_size": 10})
        .json()["data"]["total"]
    )
    assert total == 1
