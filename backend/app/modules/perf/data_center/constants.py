"""数据中心 · 数据域、同步方式与质量规则目录。

目录是代码常量而不是用户可建的「域」：新增域必须同时补指标构造器、质量规则和权限，
避免出现有页面没有数据来源的空壳域。
"""

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class DataDomain:
    """一个数据域的静态定义。"""

    key: str
    label: str
    provider: str
    sync_mode: str
    route: str
    tables: tuple[str, ...]
    stale_after_hours: int


DATA_DOMAINS: Final[dict[str, DataDomain]] = {
    "index_library": DataDomain(
        key="index_library",
        label="指标库",
        provider="internal",
        sync_mode="aggregate",
        route="/index/library",
        tables=("biz_index_library", "biz_index_library_dept", "biz_index_library_version", "biz_index_change"),
        stale_after_hours=168,
    ),
    "contract": DataDomain(
        key="contract",
        label="经营合约",
        provider="internal",
        sync_mode="aggregate",
        route="/contract/summary",
        tables=("biz_contract", "biz_contract_target", "biz_contract_version", "biz_contract_approval"),
        stale_after_hours=168,
    ),
    "org_performance": DataDomain(
        key="org_performance",
        label="组织绩效",
        provider="internal",
        sync_mode="aggregate",
        route="/review/summary",
        tables=("biz_perf_summary", "biz_perf_summary_snapshot", "biz_self_eval", "biz_score_review", "biz_presentation_score"),
        stale_after_hours=168,
    ),
    "feishu_org": DataDomain(
        key="feishu_org",
        label="飞书组织",
        provider="feishu_push",
        sync_mode="status",
        route="/perf-system/feishu-dept",
        tables=("biz_feishu_dept",),
        stale_after_hours=168,
    ),
}

DOMAIN_KEYS: Final[tuple[str, ...]] = tuple(DATA_DOMAINS)
INTERNAL_DOMAINS: Final[frozenset[str]] = frozenset(
    key for key, domain in DATA_DOMAINS.items() if domain.provider == "internal"
)

PROVIDER_INTERNAL: Final = "internal"
PROVIDER_FEISHU_PUSH: Final = "feishu_push"
PROVIDER_FEISHU_BITABLE: Final = "feishu_bitable"

SNAPSHOT_TRIGGER_MANUAL: Final = "manual"
SNAPSHOT_TRIGGER_SYNC: Final = "sync"
SNAPSHOT_STATUS_COMPLETED: Final = "completed"
SNAPSHOT_STATUS_PARTIAL: Final = "partial"
SNAPSHOT_STATUS_FAILED: Final = "failed"

QUALITY_OPEN: Final = "open"
QUALITY_RESOLVED: Final = "resolved"
QUALITY_IGNORED: Final = "ignored"
QUALITY_STATUSES: Final[tuple[str, ...]] = (QUALITY_OPEN, QUALITY_RESOLVED, QUALITY_IGNORED)
QUALITY_SEVERITIES: Final[tuple[str, ...]] = ("high", "medium", "low")

SCAN_DOMAIN_ALL: Final = "all"
