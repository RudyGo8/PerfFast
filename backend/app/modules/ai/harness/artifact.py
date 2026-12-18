"""结构化产物（Artifact）：服务端确定性生成，前端只负责渲染。

约束：
- 数据只来自证据册已核验事实或业务服务返回值，模型不能改写数值；
- 每类载荷都是严格模型（``extra="forbid"``、禁止 NaN/Inf），构建时即校验；
- 产物携带 ``evidence_ids`` 与版本信息，前端可回溯到证据。

载荷类型：metric_cards / table / line_chart / bar_chart / checklist / brief / evidence_list / navigation。
其中 checklist 与 brief 由业务规则（P7.3 审查、P7.4 简报）产出，本阶段只提供契约与构建器；
navigation 承载「可跳转页面」，路径必须由业务侧按真实菜单与权限解析后写入。
"""

from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.locale import localize

ArtifactType = Literal[
    "metric_cards",
    "table",
    "line_chart",
    "bar_chart",
    "checklist",
    "brief",
    "evidence_list",
    "navigation",
]
ArtifactStatus = Literal["verified", "partial", "insufficient"]
Severity = Literal["block", "warn", "info"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)


class MetricItem(_Strict):
    label: str = Field(min_length=1, max_length=64)
    value: str = Field(min_length=1, max_length=32)
    unit: str = Field(default="", max_length=16)
    subject: str = Field(default="", max_length=128)
    period: str = Field(default="", max_length=32)
    evidence_ids: list[str] = Field(default_factory=list, max_length=8)


class MetricCards(_Strict):
    items: list[MetricItem] = Field(min_length=1, max_length=12)


class TableColumn(_Strict):
    key: str = Field(min_length=1, max_length=32)
    label: str = Field(min_length=1, max_length=32)
    align: Literal["left", "right", "center"] = "left"


class TableData(_Strict):
    columns: list[TableColumn] = Field(min_length=1, max_length=12)
    rows: list[dict] = Field(min_length=1, max_length=50)
    total_count: int = Field(ge=0)

    @model_validator(mode="after")
    def _check(self):
        keys = [column.key for column in self.columns]
        if len(set(keys)) != len(keys):
            raise ValueError("表格列 key 必须唯一")
        for row in self.rows:
            if not set(row).issubset(keys):
                raise ValueError("表格行包含未声明的列")
        if self.total_count < len(self.rows):
            raise ValueError("表格 total_count 不能小于已返回行数")
        return self


class SeriesItem(_Strict):
    name: str = Field(min_length=1, max_length=64)
    values: list[float] = Field(min_length=1, max_length=120)


class ChartData(_Strict):
    categories: list[str] = Field(min_length=1, max_length=120)
    series: list[SeriesItem] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def _check(self):
        if any(len(series.values) != len(self.categories) for series in self.series):
            raise ValueError("图表系列长度必须与分类一致")
        return self


class ChecklistItem(_Strict):
    code: str = Field(min_length=1, max_length=64)
    severity: Severity
    message: str = Field(min_length=1, max_length=500)
    evidence_ids: list[str] = Field(default_factory=list, max_length=8)


class ChecklistData(_Strict):
    items: list[ChecklistItem] = Field(min_length=1, max_length=50)


class BriefSection(_Strict):
    title: str = Field(min_length=1, max_length=64)
    content: str = Field(min_length=1, max_length=4000)
    evidence_ids: list[str] = Field(default_factory=list, max_length=16)


class BriefData(_Strict):
    sections: list[BriefSection] = Field(min_length=1, max_length=12)


class EvidenceRow(_Strict):
    metric: str = Field(min_length=1, max_length=128)
    subject: str = Field(default="", max_length=256)
    period: str = Field(default="", max_length=32)
    value: str = Field(min_length=1, max_length=32)
    unit: str = Field(default="", max_length=16)
    status: str = Field(min_length=1, max_length=16)
    evidence_id: str = Field(default="", max_length=64)


class EvidenceListData(_Strict):
    items: list[EvidenceRow] = Field(min_length=1, max_length=50)


class NavigationItem(_Strict):
    """一个可跳转页面：路径只能来自真实菜单，权限为访问该页面所需的权限标识。"""

    title: str = Field(min_length=1, max_length=64)
    path: str = Field(min_length=1, max_length=200)
    subtitle: str = Field(default="", max_length=120)
    reason: str = Field(default="", max_length=200)
    permission: str = Field(default="", max_length=100)

    @model_validator(mode="after")
    def _check(self):
        if not self.path.startswith("/") or ".." in self.path:
            raise ValueError("导航路径必须是站内绝对路径")
        return self


class NavigationData(_Strict):
    items: list[NavigationItem] = Field(min_length=1, max_length=12)


PAYLOADS: dict[str, type[_Strict]] = {
    "metric_cards": MetricCards,
    "table": TableData,
    "line_chart": ChartData,
    "bar_chart": ChartData,
    "checklist": ChecklistData,
    "brief": BriefData,
    "evidence_list": EvidenceListData,
    "navigation": NavigationData,
}


class Artifact(BaseModel):
    """对外与落库统一的产物结构；``data`` 已按类型校验。"""

    model_config = ConfigDict(extra="forbid")

    artifact_id: str = Field(min_length=8, max_length=64)
    type: ArtifactType
    title: str = Field(min_length=1, max_length=128)
    status: ArtifactStatus
    data: dict
    evidence_ids: list[str] = Field(default_factory=list, max_length=50)
    version: dict[str, str] = Field(default_factory=dict)

    @classmethod
    def build(
        cls,
        *,
        artifact_type: ArtifactType,
        title: str,
        status: ArtifactStatus,
        data: dict,
        evidence_ids: list[str] | None = None,
        version: dict[str, str] | None = None,
    ) -> "Artifact":
        """按类型校验载荷并生成稳定 ID；载荷非法直接失败，不降级为自由文本。"""
        payload = PAYLOADS[artifact_type].model_validate(data)
        normalized = payload.model_dump()
        evidence = list(dict.fromkeys(evidence_ids or []))
        digest = sha256(f"{artifact_type}:{title}:{normalized}".encode()).hexdigest()[:24]
        return cls(
            artifact_id=digest,
            type=artifact_type,
            title=title,
            status=status,
            data=normalized,
            evidence_ids=evidence,
            version=dict(version or {}),
        )


def _number(text: str) -> Decimal | None:
    try:
        return Decimal(str(text).replace(",", ""))
    except (InvalidOperation, ValueError):
        return None


def _aggregate_status(rows: list[dict]) -> ArtifactStatus:
    statuses = [row.get("verification_status") for row in rows]
    if statuses and all(status == "verified" for status in statuses):
        return "verified"
    return "partial" if any(status in {"verified", "partial"} for status in statuses) else "insufficient"


def build_from_evidence(book, *, title: str = "数据结果", version: dict[str, str] | None = None) -> list[Artifact]:
    """从证据册生成可展示产物：指标卡、表格、趋势/分布图、证据清单。

    只采纳 ``verified`` / ``partial`` 的事实；``insufficient`` 一律不进入产物。
    """
    if title == "数据结果":
        title = localize(title, "Results")
    rows = [item for item in book.report() if item.get("verification_status") in {"verified", "partial"}]
    if not rows:
        return []
    status = _aggregate_status(rows)
    artifacts: list[Artifact] = []

    metrics = [row for row in rows if row.get("verification_status") == "verified"][:8]
    if metrics:
        items = [
            {
                "label": row["metric"],
                "value": str(row["value"]),
                "unit": row.get("unit") or "",
                "subject": row.get("subject") or "",
                "period": row.get("period") or "",
                "evidence_ids": list(row.get("evidence_ids") or [])[:8],
            }
            for row in metrics
        ]
        artifacts.append(
            Artifact.build(
                artifact_type="metric_cards",
                title=title,
                status="verified",
                data={"items": items},
                evidence_ids=[item for row in metrics for item in row.get("evidence_ids") or []],
                version=version,
            )
        )

    table_rows = [
        {
            "metric": row["metric"],
            "subject": row.get("subject") or "",
            "period": row.get("period") or "",
            "value": str(row["value"]),
            "unit": row.get("unit") or "",
            "status": row.get("verification_status"),
        }
        for row in rows[:50]
    ]
    artifacts.append(
        Artifact.build(
            artifact_type="table",
            title=localize("明细", "Details"),
            status=status,
            data={
                "columns": [
                    {"key": "metric", "label": localize("指标", "Metric"), "align": "left"},
                    {"key": "subject", "label": localize("对象", "Subject"), "align": "left"},
                    {"key": "period", "label": localize("期间", "Period"), "align": "left"},
                    {"key": "value", "label": localize("数值", "Value"), "align": "right"},
                    {"key": "unit", "label": localize("单位", "Unit"), "align": "left"},
                    {"key": "status", "label": localize("核验", "Verification"), "align": "center"},
                ],
                "rows": table_rows,
                "total_count": len(rows),
            },
            evidence_ids=[item for row in rows for item in row.get("evidence_ids") or []],
            version=version,
        )
    )

    chart = _trend_chart(rows) or _distribution_chart(rows)
    if chart is not None:
        chart_type, chart_title, chart_data = chart
        artifacts.append(
            Artifact.build(
                artifact_type=chart_type,
                title=chart_title,
                status=status,
                data=chart_data,
                evidence_ids=[item for row in rows for item in row.get("evidence_ids") or []],
                version=version,
            )
        )

    artifacts.append(
        Artifact.build(
            artifact_type="evidence_list",
            title=localize("证据清单", "Evidence"),
            status=status,
            data={
                "items": [
                    {
                        "metric": row["metric"],
                        "subject": row.get("subject") or "",
                        "period": row.get("period") or "",
                        "value": str(row["value"]),
                        "unit": row.get("unit") or "",
                        "status": row.get("verification_status") or "",
                        "evidence_id": (row.get("evidence_ids") or [""])[0],
                    }
                    for row in rows[:50]
                ]
            },
            evidence_ids=[item for row in rows for item in row.get("evidence_ids") or []],
            version=version,
        )
    )
    return artifacts


def _trend_chart(rows: list[dict]) -> tuple[str, str, dict] | None:
    """同一指标 + 对象有 2 个以上期间时生成趋势图。"""
    grouped: dict[tuple[str, str], dict[str, dict]] = {}
    for row in rows:
        value = _number(str(row["value"]))
        period = row.get("period") or ""
        if value is None or not period:
            continue
        key = (row["metric"], row.get("unit") or "")
        subject = row.get("subject") or ""
        grouped.setdefault(key, {}).setdefault(subject, {})[period] = value
    for (metric, _unit), subjects in grouped.items():
        periods = sorted({period for series in subjects.values() for period in series})
        if len(periods) < 2:
            continue
        series = [
            {"name": subject or metric, "values": [float(series_data[p]) for p in periods]}
            for subject, series_data in list(subjects.items())[:8]
            if all(period in series_data for period in periods)
        ]
        if series:
            return "line_chart", localize(f"{metric}趋势", f"{metric} trend"), {"categories": periods, "series": series}
    return None


def _distribution_chart(rows: list[dict]) -> tuple[str, str, dict] | None:
    """同一指标 + 期间有 2 个以上对象时生成对比柱状图。"""
    grouped: dict[tuple[str, str, str], dict[str, Decimal]] = {}
    for row in rows:
        value = _number(str(row["value"]))
        period = row.get("period") or ""
        if value is None or not period:
            continue
        key = (row["metric"], period, row.get("unit") or "")
        grouped.setdefault(key, {})[row.get("subject") or row["metric"]] = value
    for (metric, period, _unit), subjects in grouped.items():
        if len(subjects) < 2:
            continue
        names = list(subjects)[:8]
        return (
            "bar_chart",
            localize(f"{metric}对比（{period}）", f"{metric} comparison ({period})"),
            {"categories": names, "series": [{"name": period, "values": [float(subjects[name]) for name in names]}]},
        )
    return None


def build_checklist(items: list[dict], *, title: str = "检查清单", version: dict[str, str] | None = None) -> Artifact:
    """审查结论清单（P7.3 使用）：只接受已确定的严重度与文案。"""
    return Artifact.build(
        artifact_type="checklist",
        title=title,
        status="verified",
        data={"items": items},
        evidence_ids=[item for row in items for item in row.get("evidence_ids") or []],
        version=version,
    )


def build_brief(sections: list[dict], *, title: str, status: ArtifactStatus = "verified", version: dict[str, str] | None = None) -> Artifact:
    """分析简报（P7.4 / P9.1 使用）：章节内容必须由确定性数据或已核验证据生成。"""
    return Artifact.build(
        artifact_type="brief",
        title=title,
        status=status,
        data={"sections": sections},
        evidence_ids=[item for row in sections for item in row.get("evidence_ids") or []],
        version=version,
    )


def build_navigation(items: list[dict], *, title: str = "可以打开这些页面", version: dict[str, str] | None = None) -> Artifact:
    """导航产物：条目由业务侧按真实菜单与权限解析，前端只提供跳转动作。"""
    return Artifact.build(
        artifact_type="navigation",
        title=title,
        status="verified",
        data={"items": items},
        version=version,
    )


ArtifactExtractor = Callable[[dict], list[Artifact]]
ARTIFACT_EXTRACTORS: dict[str, ArtifactExtractor] = {}


def register_artifact_extractor(tool_name: str):
    """登记「工具结果 → 产物」转换规则；与证据提取器同构，同一工具只允许一个。"""

    def decorator(func: ArtifactExtractor) -> ArtifactExtractor:
        if tool_name in ARTIFACT_EXTRACTORS:
            raise ValueError(f"工具已登记产物提取器：{tool_name}")
        ARTIFACT_EXTRACTORS[tool_name] = func
        return func

    return decorator


def extract_artifacts(tool_name: str, payload: dict | None) -> list[Artifact]:
    """按工具登记规则生成产物；载荷非法或未登记返回空，不影响其余产物。"""
    extractor = ARTIFACT_EXTRACTORS.get(tool_name)
    if extractor is None or not isinstance(payload, dict):
        return []
    try:
        return extractor(payload)
    except ValueError:
        return []
