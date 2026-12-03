"""P2.5 待办中心路由：权限、参数绑定与响应结构。"""

from fastapi.testclient import TestClient


def test_inbox_meta_lists_business_flows(test_client: TestClient, auth_headers: dict[str, str]) -> None:
    response = test_client.get("/perf/inbox/meta", headers=auth_headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert {flow["biz_type"] for flow in data["flows"]} == {
        "contract",
        "contract_sign",
        "index_change",
        "review",
    }
    assert [kind["value"] for kind in data["kinds"]] == ["todo", "done", "initiated", "cc"]


def test_inbox_list_and_counts_are_bound_as_query_params(
    test_client: TestClient, auth_headers: dict[str, str]
) -> None:
    response = test_client.get(
        "/perf/inbox/list",
        headers=auth_headers,
        params={"kind": "todo", "page_no": 1, "page_size": 5, "flow_type": "contract"},
    )
    assert response.status_code == 200, response.text
    page = response.json()["data"]
    assert {"total", "items", "page_no", "page_size"} <= set(page)

    counts = test_client.get("/perf/inbox/counts", headers=auth_headers)
    assert counts.status_code == 200, counts.text
    assert {"todo", "done", "initiated", "cc"} <= set(counts.json()["data"])


def test_inbox_list_rejects_unknown_kind(test_client: TestClient, auth_headers: dict[str, str]) -> None:
    response = test_client.get(
        "/perf/inbox/list", headers=auth_headers, params={"kind": "unknown", "page_no": 1, "page_size": 5}
    )
    assert response.status_code == 400


def test_inbox_detail_requires_participation(test_client: TestClient, auth_headers: dict[str, str]) -> None:
    response = test_client.get(
        "/perf/inbox/detail",
        headers=auth_headers,
        params={"biz_type": "contract", "biz_id": 999999},
    )
    assert response.status_code in {403, 404}, response.text
