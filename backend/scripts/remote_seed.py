"""远端 PerfFast 只读盘点：复用真实账号的登录态，先看清现有数据再决定造什么。

安全约定：
- `--auth` 只接受本地文件，脚本不打印令牌、Cookie 或请求头；
- 当前只实现 `recon`（全部 GET），不会写任何业务数据；
- 登录态必须由人工登录远端后导出，脚本不做验证码绕过，也不自动登录非回环实例。

用法：
    cd backend
    .venv/bin/python -m scripts.remote_seed recon \
        --auth=~/.config/perffast/e2e/remote-ops.json \
        --base=http://172.16.36.41:5181 \
        --out=/tmp/perffast-remote-recon.json

`--auth` 支持两种文件：
- 纯 access_token 文本（可带 "Bearer " 前缀）；
- Playwright storageState JSON（取 origins[].localStorage 中的 access_token）。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import httpx

API = "/api/v1"
DEFAULT_BASE = os.environ.get("PERFFAST_REMOTE_BASE", "http://172.16.36.41:5181")


def load_token(path: Path) -> str:
    """从纯令牌文件或 storageState JSON 中读取 access_token。"""
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        raise SystemExit(f"登录态文件为空：{path}")
    if raw.startswith("{"):
        try:
            state = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"登录态文件不是合法 JSON：{path}") from exc
        for origin in state.get("origins") or []:
            for item in origin.get("localStorage") or []:
                if item.get("name") == "access_token" and item.get("value"):
                    return str(item["value"]).strip()
        raise SystemExit(f"storageState 中没有 access_token：{path}")
    return re.sub(r"^Bearer\s+", "", raw, flags=re.IGNORECASE).strip()


def count_by(rows: list[dict[str, Any]], key: str) -> dict[str, int]:
    return dict(sorted(Counter(str(row.get(key) or "—") for row in rows).items()))


class Client:
    def __init__(self, base: str, token: str, timeout: float) -> None:
        self.base = base.rstrip("/")
        self.client = httpx.Client(
            base_url=self.base,
            timeout=timeout,
            headers={"Authorization": f"Bearer {token}"},
            follow_redirects=True,
        )
        self.failures: list[dict[str, Any]] = []

    def close(self) -> None:
        self.client.close()

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """返回 data；失败时记录路径与业务消息，不记录请求头。"""
        try:
            response = self.client.get(f"{API}{path}", params=params)
        except httpx.HTTPError as exc:
            self.failures.append({"path": path, "status": None, "msg": type(exc).__name__})
            return None
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code >= 400 or body.get("success") is False:
            self.failures.append(
                {
                    "path": path,
                    "status": response.status_code,
                    "msg": body.get("msg") or response.reason_phrase,
                }
            )
            return None
        return body.get("data")

    def post(self, path: str, payload: dict[str, Any]) -> Any:
        try:
            response = self.client.post(f"{API}{path}", json=payload)
        except httpx.HTTPError as exc:
            self.failures.append({"path": path, "status": None, "msg": type(exc).__name__})
            return None
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code >= 400 or body.get("success") is False:
            self.failures.append(
                {"path": path, "status": response.status_code, "msg": body.get("msg") or response.reason_phrase}
            )
            return None
        return body.get("data")


def list_items(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, dict):
        items = data.get("items")
        return items if isinstance(items, list) else []
    return data if isinstance(data, list) else []


def build_report(client: Client, base: str) -> dict[str, Any]:
    me = client.get("/system/user/current/info") or {}
    identities = client.get("/perf/user/identity/options") or {}
    periods = list_items(client.get("/perf/period/list", {"page_no": 1, "page_size": 100}))
    depts = client.get("/perf/dept/tree") or []
    contract_options = client.get("/perf/contract/options") or {}
    contracts = list_items(client.get("/perf/contract/list", {"page_no": 1, "page_size": 100}))
    review_options = client.get("/perf/review/options") or {}
    summaries = list_items(client.get("/perf/summary/list", {"page_no": 1, "page_size": 100}))
    inbox_counts = client.get("/perf/inbox/counts") or {}
    inbox_meta = client.get("/perf/inbox/meta") or {}
    indexes = client.get("/perf/index/list", {"page_no": 1, "page_size": 1}) or {}
    index_changes = client.get("/perf/index/change/list", {"page_no": 1, "page_size": 1}) or {}
    demands = list_items(client.get("/perf/demand/list", {"page_no": 1, "page_size": 100}))
    users = client.get("/perf/user/list", {"page_no": 1, "page_size": 1}) or {}
    roles = client.get("/perf/role/list") or []

    signed = [row for row in contracts if row.get("sign_status") == "both_signed"]
    evaluable = [row for row in signed if not row.get("evaluation_launched_at")]
    return {
        "base": base,
        "me": {
            "id": me.get("id"),
            "username": me.get("username"),
            "name": me.get("name"),
        },
        "identities": {
            "active": identities.get("active"),
            "options": [
                {"key": item.get("key"), "name": item.get("name")}
                for item in (identities.get("items") or [])
            ],
        },
        "periods": {
            "total": len(periods),
            "items": [
                {
                    "id": row.get("id"),
                    "period_code": row.get("period_code"),
                    "name": row.get("name"),
                    "is_current": row.get("is_current"),
                    "status": row.get("status"),
                }
                for row in periods
            ],
        },
        "depts": {
            "root_count": len(depts) if isinstance(depts, list) else 0,
            "roots": [
                {"id": row.get("id"), "name": row.get("name")}
                for row in (depts if isinstance(depts, list) else [])
            ][:30],
        },
        "contract_options": {
            "periods": len(contract_options.get("periods") or []),
            "writable_depts": [
                {"id": row.get("id"), "name": row.get("name")}
                for row in (contract_options.get("depts") or [])
            ][:50],
        },
        "contracts": {
            "total": len(contracts),
            "by_approval": count_by(contracts, "approval_status"),
            "by_sign": count_by(contracts, "sign_status"),
            "signed": len(signed),
            "evaluable_not_launched": len(evaluable),
            "samples": [
                {
                    "id": row.get("id"),
                    "dept_id": row.get("dept_id"),
                    "dept_name": row.get("dept_name"),
                    "period_code": row.get("period_code"),
                    "approval_status": row.get("approval_status"),
                    "sign_status": row.get("sign_status"),
                    "party_b_id": row.get("party_b_id"),
                    "party_a_id": row.get("party_a_id"),
                    "emt_id": row.get("emt_id"),
                    "target_count": row.get("target_count"),
                    "evaluation_launched_at": row.get("evaluation_launched_at"),
                }
                for row in contracts[:20]
            ],
        },
        "review": {
            "periods": len(review_options.get("periods") or []),
            "depts": len(review_options.get("depts") or []),
            "summary_total": len(summaries),
            "summary_by_status": count_by(summaries, "status"),
        },
        "inbox": {
            "counts": inbox_counts,
            "flows": [
                {"biz_type": flow.get("biz_type"), "label": flow.get("label")}
                for flow in (inbox_meta.get("flows") or [])
            ],
        },
        "index": {
            "total": indexes.get("total") if isinstance(indexes, dict) else None,
            "changes_total": index_changes.get("total") if isinstance(index_changes, dict) else None,
        },
        "demand": {
            "total": len(demands),
            "by_status": count_by(demands, "status"),
        },
        "users": {
            "total": users.get("total") if isinstance(users, dict) else None,
            "roles": len(roles) if isinstance(roles, list) else None,
        },
        "failures": client.failures,
    }


def recon(args: argparse.Namespace) -> int:
    auth = Path(args.auth).expanduser()
    if not auth.is_file():
        print(f"登录态文件不存在：{auth}", file=sys.stderr)
        return 2
    token = load_token(auth)
    if not token:
        print("登录态文件没有可用令牌", file=sys.stderr)
        return 2

    client = Client(args.base, token, args.timeout)
    try:
        if args.identity_key:
            active = client.post("/perf/user/identity/switch", {"key": args.identity_key})
            if active is None:
                print(f"身份切换失败，可在报告 failures 中查看：{args.identity_key}", file=sys.stderr)
        report = build_report(client, args.base.rstrip("/"))
    finally:
        client.close()

    if report["me"].get("id") is None and client.failures:
        print("登录态不可用或已过期，未取得当前用户信息。", file=sys.stderr)
        print(json.dumps(client.failures[:3], ensure_ascii=False, indent=2), file=sys.stderr)
        return 2

    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if args.out:
        out = Path(args.out).expanduser()
        out.write_text(text + "\n", encoding="utf-8")
        out.chmod(0o600)
        print(f"\n报告已写入 {out}（600）", file=sys.stderr)
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="远端 PerfFast 数据盘点（只读）")
    sub = parser.add_subparsers(dest="command", required=True)

    recon_parser = sub.add_parser("recon", help="只读盘点周期、部门、合约、评价与运营数据")
    recon_parser.add_argument("--base", default=DEFAULT_BASE, help=f"远端地址，默认 {DEFAULT_BASE}")
    recon_parser.add_argument("--auth", required=True, help="纯 access_token 文件或 Playwright storageState JSON")
    recon_parser.add_argument("--identity-key", default="", help="可选：盘点前切换到的绩效身份 key")
    recon_parser.add_argument("--timeout", type=float, default=20.0)
    recon_parser.add_argument("--out", default="", help="可选：把报告写入文件（600）")
    recon_parser.set_defaults(func=recon)

    args = parser.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
