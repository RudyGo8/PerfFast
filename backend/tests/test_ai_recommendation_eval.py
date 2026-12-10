"""P11.2 推荐评估集（**合成标注**）。

说明：本文件里的「相关指标」标注由指标名称与查询词的人工对应关系构造，属于**合成评估集**，
用于防止排序逻辑漂移和度量性能，**不代表真实业务推荐准确率**。真实效果需要业务人员在
真实指标库上标注后才能统计，未获得标注前不得对外声称准确率。

度量口径：
- Precision@K：返回的前 K 条里相关指标数 / K
- Recall@K：返回的前 K 条覆盖的相关指标数 / 该查询全部相关指标数
- HitRate@K：至少命中 1 条相关指标的查询占比
- 证据完整率：带推荐依据（basis）的推荐占比
"""

from __future__ import annotations

from types import SimpleNamespace

from app.modules.perf.index.schema import IndexOutSchema
from app.modules.perf.index_ai.service import IndexAdvisorService, recommend_weights
from app.modules.perf.index_ai.terms import terms as _terms

K = 3


def _index(index_id: int, name: str, category: str, depts: str, definition: str, usage: int = 0) -> IndexOutSchema:
    return IndexOutSchema(
        id=index_id,
        name=name,
        index_type="业务指标",
        category=category,
        attribute="权重指标",
        depts=depts,
        definition=definition,
        target_ref="年度目标",
        status=0,
        version=1,
        usage_count=usage,
    )


CATALOG = [
    _index(1, "供应链成本下降率", "成本", "运营部", "统计周期内供应链成本较基期下降比例", 3),
    _index(2, "供应商准时交付率", "交付", "运营部", "供应商按约定日期交付批次占比", 2),
    _index(3, "库存周转天数", "成本", "运营部", "平均库存金额与日均出库成本之比", 1),
    _index(4, "采购降本金额", "成本", "采购部", "集中采购带来的成本节约金额", 2),
    _index(5, "产品一次交付合格率", "质量", "研发部", "首次交付即通过验收的批次占比", 1),
    _index(6, "研发项目按期完成率", "效率", "研发部", "按计划里程碑完成的项目占比", 2),
    _index(7, "人员流失率", "组织", "人力资源部", "统计周期内离职人数占在岗人数比例"),
    _index(8, "人均产出", "效率", "人力资源部", "营业收入与在岗人数的比值", 1),
    _index(9, "客户满意度", "客户", "营销部", "客户调研满意度平均分"),
    _index(10, "新增有效客户数", "客户", "营销部", "当期新签并产生收入的客户数量"),
    _index(11, "合同回款及时率", "回款", "财务部", "按约定账期完成的回款金额占比", 2),
    _index(12, "预算执行偏差率", "成本", "财务部", "实际支出与预算金额的偏差比例"),
    _index(13, "战略项目落地完成率", "战略", "通用", "战略重点项目按期落地的比例", 3),
    _index(14, "安全生产事故数", "安全", "工程管理部", "统计周期内安全生产事故数量"),
    _index(15, "工程质量一次验收合格率", "质量", "工程管理部", "工程一次性验收合格的批次占比"),
    _index(16, "数据质量合格率", "数据", "通用", "数据校验通过的字段占比"),
    _index(17, "AI应用成果数量", "创新", "通用", "通过验收的AI应用成果数量", 1),
    _index(18, "数字化流程覆盖率", "创新", "通用", "已线上化流程占全部流程的比例"),
]

# 合成标注：查询 → 相关指标名称（构造时确定，不做人工真实标注）
EVAL_CASES = [
    {"query": "供应链成本下降", "dept": "运营部", "relevant": {"供应链成本下降率", "库存周转天数"}},
    {"query": "供应商准时交付", "dept": "运营部", "relevant": {"供应商准时交付率"}},
    {"query": "研发按期交付与质量", "dept": "研发部", "relevant": {"研发项目按期完成率", "产品一次交付合格率"}},
    {"query": "人力效率 人均产出", "dept": "人力资源部", "relevant": {"人均产出", "人员流失率"}},
    {"query": "客户满意度与新增客户", "dept": "营销部", "relevant": {"客户满意度", "新增有效客户数"}},
    {"query": "回款及时率", "dept": "财务部", "relevant": {"合同回款及时率"}},
    {"query": "战略项目落地", "dept": "运营部", "relevant": {"战略项目落地完成率"}},
    {"query": "工程质量验收", "dept": "工程管理部", "relevant": {"工程质量一次验收合格率", "安全生产事故数"}},
]


def _rank(case: dict) -> list:
    service = IndexAdvisorService(SimpleNamespace(identity={"dept_id": None}), db=None)  # type: ignore[arg-type]
    weights = recommend_weights()
    wanted = _terms(case["query"])
    scored = []
    for item in CATALOG:
        candidate = service._score_candidate(
            item,
            terms=wanted,
            keyword=case["query"],
            dept_id=None,
            dept_name=case["dept"],
            strategy_names=[],
            history_names=[],
            semantic_score=None,
            weights=weights,
        )
        if candidate is not None:
            scored.append(candidate)
    return sorted(scored, key=lambda item: (-item.score, item.id))


def test_synthetic_eval_metrics_meet_floor():
    precision, recall, hits, evidence = [], [], 0, []
    for case in EVAL_CASES:
        ranked = _rank(case)[:K]
        names = [item.name for item in ranked]
        relevant = case["relevant"]
        found = set(names) & relevant
        precision.append(len(found) / K)
        recall.append(len(found) / len(relevant))
        evidence.extend(1 if item.basis else 0 for item in ranked)
        if found:
            hits += 1
    hit_rate = hits / len(EVAL_CASES)
    avg_precision = sum(precision) / len(precision)
    avg_recall = sum(recall) / len(recall)
    completeness = sum(evidence) / len(evidence) if evidence else 0.0

    # 合成集上的保守下限：只防止排序逻辑退化，不作为真实准确率对外使用。
    assert hit_rate >= 0.8, f"HitRate@{K}={hit_rate:.2f}"
    assert avg_precision >= 0.4, f"P@{K}={avg_precision:.2f}"
    assert avg_recall >= 0.5, f"R@{K}={avg_recall:.2f}"
    # 每条推荐都必须能说清依据，否则「可解释」无从谈起。
    assert completeness == 1.0


def test_department_match_outranks_other_departments():
    """部门匹配是加分项：库里按部门预筛，排序再给本部门/通用指标加权。"""
    ranked = _rank(EVAL_CASES[1])
    assert ranked
    own = ranked[0]
    assert own.depts in {"运营部", "通用", "全部"}
    assert any(item["source"] == "dept" for item in own.basis)


def test_deterministic_ranking_is_repeatable():
    first = [(item.id, item.score) for item in _rank(EVAL_CASES[0])]
    second = [(item.id, item.score) for item in _rank(EVAL_CASES[0])]
    assert first == second
