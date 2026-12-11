"""P11.1 制度知识库接口测试：上传入库、检索、条款预览、版本更新与删除。

复用 conftest 的 TestClient（临时 SQLite + 超级管理员会话），上传目录切到临时目录，
不写真实文件、不调用外部模型与嵌入服务。
"""

from __future__ import annotations

import json
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.config.setting import settings

POLICY = """# 组织绩效管理制度

## 第一章 总则

第一条 为规范组织绩效管理，明确考核责任，制定本制度。

第二条 组织绩效按半年度考核，考核结果与合约完成情况联动。

## 第二章 指标与权重

第三条 部门绩效指标不得超过 15 项，权重合计必须等于 100%。
"""


@pytest.fixture(autouse=True)
def _upload_root(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_FILE_PATH", tmp_path)
    return tmp_path


def _upload(client: TestClient, headers: dict[str, str], meta: dict, filename: str = "policy.md", *, publish_new: bool = False) -> dict:
    response = client.post(
        "/ai/knowledge/documents",
        headers=headers,
        files={"file": (filename, POLICY.encode("utf-8"), "text/markdown")},
        data={"meta": json.dumps(meta, ensure_ascii=False), "publish_new": str(publish_new)},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_upload_indexes_search_and_previews(test_client: TestClient, auth_headers: dict[str, str]):
    uploaded = _upload(
        test_client,
        auth_headers,
        {"title": "组织绩效管理制度", "category": "performance", "status": "effective", "is_current": True},
    )
    assert uploaded["status"] == "indexed" and uploaded["clauses"] == 3
    document_id = uploaded["document_id"]

    found = test_client.post(
        "/ai/knowledge/search",
        headers=auth_headers,
        json={"query": "部门绩效指标 权重 合计", "top_k": 3},
    )
    assert found.status_code == 200, found.text
    hits = found.json()["data"]["hits"]
    assert hits and hits[0]["document_id"] == document_id
    assert hits[0]["clause_no"] == "第三条"
    assert "第二章" in hits[0]["section_path"]

    detail = test_client.get(f"/ai/knowledge/documents/{document_id}", headers=auth_headers)
    assert detail.status_code == 200
    assert detail.json()["data"]["clause_count"] == 3

    clauses = test_client.get(f"/ai/knowledge/documents/{document_id}/clauses", headers=auth_headers)
    assert clauses.status_code == 200
    assert clauses.json()["data"]["total"] == 3

    listed = test_client.get("/ai/knowledge/documents", headers=auth_headers)
    assert any(row["document_id"] == document_id for row in listed.json()["data"]["documents"])


def test_update_version_takes_effect_and_delete_cleans_up(test_client: TestClient, auth_headers: dict[str, str]):
    uploaded = _upload(
        test_client,
        auth_headers,
        {"title": "组织绩效管理制度", "category": "performance", "status": "draft"},
    )
    document_id = uploaded["document_id"]

    # 草稿不参与制度回答：即使条款已入库，也不能被检索到。
    before = test_client.post("/ai/knowledge/search", headers=auth_headers, json={"query": "部门绩效指标 权重"})
    assert before.json()["data"]["hits"] == []

    updated = test_client.put(
        f"/ai/knowledge/documents/{document_id}",
        headers=auth_headers,
        json={"status": "effective", "is_current": True, "version_label": "V2.0"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["status"] == "effective"

    after = test_client.post("/ai/knowledge/search", headers=auth_headers, json={"query": "部门绩效指标 权重"})
    hits = after.json()["data"]["hits"]
    assert hits and hits[0]["version_label"] == "V2.0"

    deleted = test_client.delete(f"/ai/knowledge/documents/{document_id}", headers=auth_headers)
    assert deleted.status_code == 200
    gone = test_client.post("/ai/knowledge/search", headers=auth_headers, json={"query": "部门绩效指标 权重"})
    assert gone.json()["data"]["hits"] == []


def test_upload_rejects_magic_mismatch(test_client: TestClient, auth_headers: dict[str, str]):
    response = test_client.post(
        "/ai/knowledge/documents",
        headers=auth_headers,
        files={"file": ("policy.pdf", b"not a pdf", "application/pdf")},
        data={"meta": "{}"},
    )
    assert response.status_code != 200 or response.json()["code"] != 200


def test_pdf_upload_indexes_search_and_preview(test_client: TestClient, auth_headers: dict[str, str]):
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        }
    )
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 72 720 Td (Quarterly planning policy) Tj ET")
    page[NameObject("/Contents")] = content
    pdf = BytesIO()
    writer.write(pdf)

    uploaded = test_client.post(
        "/ai/knowledge/documents",
        headers=auth_headers,
        files={"file": ("policy.pdf", pdf.getvalue(), "application/pdf")},
        data={"publish_new": "true"},
    )
    assert uploaded.status_code == 200, uploaded.text
    document = uploaded.json()["data"]
    assert document["status"] == "indexed" and document["clauses"] == 1

    clauses = test_client.get(f"/ai/knowledge/documents/{document['document_id']}/clauses", headers=auth_headers)
    clause = clauses.json()["data"]["items"][0]
    assert clause["page_number"] == 1 and clause["text"] == "Quarterly planning policy"

    found = test_client.post("/ai/knowledge/search", headers=auth_headers, json={"query": "quarterly planning"})
    assert found.json()["data"]["hits"][0]["document_id"] == document["document_id"]


def test_knowledge_requires_auth(test_client: TestClient):
    response = test_client.get("/ai/knowledge/documents")
    assert response.status_code in {401, 403}


def test_batch_upload_publishes_only_new_documents(test_client: TestClient, auth_headers: dict[str, str]):
    uploaded = _upload(test_client, auth_headers, {"title": "组织绩效管理制度"}, publish_new=True)
    path = f"/ai/knowledge/documents/{uploaded['document_id']}"
    listed = test_client.get("/ai/knowledge/documents", headers=auth_headers, params={"keyword": "POLICY.MD"})
    documents = listed.json()["data"]["documents"]
    assert [row["document_id"] for row in documents] == [uploaded["document_id"]]
    assert documents[0]["status"] == "effective"
    assert documents[0]["is_current"]

    updated = test_client.put(path, headers=auth_headers, json={"status": "expired"})
    assert updated.status_code == 200
    reuploaded = _upload(test_client, auth_headers, {}, publish_new=True)
    assert reuploaded["document_id"] == uploaded["document_id"]
    assert test_client.get(path, headers=auth_headers).json()["data"]["status"] == "expired"
