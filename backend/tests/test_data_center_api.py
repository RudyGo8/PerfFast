"""数据中心 API 冒烟：状态、同步、快照、质量扫描与数据源门禁。"""

from fastapi.testclient import TestClient


def test_status_sync_and_snapshot_flow(test_client: TestClient, auth_headers: dict[str, str]) -> None:
    status = test_client.get("/perf/data-center/status", headers=auth_headers)
    assert status.status_code == 200, status.text
    body = status.json()["data"]
    assert [item["domain"] for item in body["domains"]] == [
        "index_library",
        "contract",
        "org_performance",
        "feishu_org",
    ]

    synced = test_client.post(
        "/perf/data-center/sync",
        headers=auth_headers,
        json={"domain": "index_library"},
    )
    assert synced.status_code == 200, synced.text
    assert synced.json()["data"]["status"] == "completed"

    snapshots = test_client.get(
        "/perf/data-center/snapshots",
        headers=auth_headers,
        params={"page_no": 1, "page_size": 10},
    )
    assert snapshots.status_code == 200, snapshots.text
    assert snapshots.json()["data"]["total"] >= 1

    manual = test_client.post(
        "/perf/data-center/snapshots",
        headers=auth_headers,
        json={"domain": "index_library"},
    )
    assert manual.status_code == 200, manual.text
    assert manual.json()["data"]["trigger"] == "manual"


def test_quality_scan_and_summary(test_client: TestClient, auth_headers: dict[str, str]) -> None:
    scan = test_client.post("/perf/data-center/quality/scan", headers=auth_headers, json={})
    assert scan.status_code == 200, scan.text
    assert scan.json()["data"]["domain"] == "all"

    summary = test_client.get("/perf/data-center/quality/summary", headers=auth_headers)
    assert summary.status_code == 200, summary.text
    assert summary.json()["data"]["open_count"] >= 0

    issues = test_client.get(
        "/perf/data-center/quality/issues",
        headers=auth_headers,
        params={"page_no": 1, "page_size": 10, "status": "open"},
    )
    assert issues.status_code == 200, issues.text


def test_source_gate_and_builtin_readonly(test_client: TestClient, auth_headers: dict[str, str]) -> None:
    listing = test_client.get(
        "/perf/data-center/sources",
        headers=auth_headers,
        params={"page_no": 1, "page_size": 20},
    )
    assert listing.status_code == 200, listing.text
    items = listing.json()["data"]["items"]
    builtin = next(item for item in items if item["is_builtin"])

    forbidden = test_client.put(
        f"/perf/data-center/sources/{builtin['id']}",
        headers=auth_headers,
        json={"name": "不允许改名"},
    )
    assert forbidden.status_code == 400, forbidden.text

    primary = test_client.post(
        "/perf/data-center/sources",
        headers=auth_headers,
        json={
            "name": "Phase 2 未启用主来源",
            "domain": "index_library",
            "provider": "feishu_bitable",
            "base_token": "bascn-test",
            "table_id": "tbl-test",
            "view_id": "vew-test",
            "enabled": True,
            "is_primary": True,
        },
    )
    assert primary.status_code == 400, primary.text

    created = test_client.post(
        "/perf/data-center/sources",
        headers=auth_headers,
        json={
            "name": "API 冒烟飞书源",
            "domain": "index_library",
            "provider": "feishu_bitable",
            "base_token": "bascn-test",
            "table_id": "tbl-test",
            "view_id": "vew-test",
            "field_mapping": {"name": "fld-test"},
            "enabled": True,
            "is_primary": False,
        },
    )
    assert created.status_code == 200, created.text
    source_id = created.json()["data"]["id"]

    validated = test_client.post(
        f"/perf/data-center/sources/{source_id}/validate",
        headers=auth_headers,
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["data"]["valid"] is False
    assert "FEISHU_APP_ID" in validated.json()["data"]["message"]

    deleted = test_client.delete(f"/perf/data-center/sources/{source_id}", headers=auth_headers)
    assert deleted.status_code == 200, deleted.text
