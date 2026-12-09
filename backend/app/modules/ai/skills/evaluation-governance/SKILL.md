---
{
  "name": "evaluation-governance",
  "description": "经营合约评价上下文、数据证据、自评草稿、RulePack 审查、评分差异与审核简报的使用口径",
  "version": "1.0.0",
  "tools": [
    "perf_evaluation_context",
    "perf_evaluation_evidence",
    "perf_evaluation_self_draft",
    "perf_evaluation_review",
    "perf_evaluation_diff",
    "perf_evaluation_brief"
  ],
  "agents": [
    "evaluation"
  ],
  "scenarios": [
    "评价上下文查询",
    "数据证据匹配与质量",
    "智能自评草稿",
    "评价 RulePack 审查",
    "评分差异分析",
    "评价审核简报"
  ]
}
---

适用场景：查询部门当前评价状态与指标实际值；核对数据证据是否支撑自评；生成自评说明草稿；初审/复核前做规则审查；解释自评与初审/最终分的差异；审批人按需获取审核简报。

输入要求：必须有明确的考核周期与部门。优先使用页面上下文；用户没有给出时先问清，不要用默认周期或他人部门猜测。

执行流程：
- 上下文与状态：`perf_evaluation_context`，先看自评/初审/述职阶段与缺失项。
- 数据证据：`perf_evaluation_evidence`，区分已确认、待确认、冲突、无证据；名称正文命中只是候选。
- 自评草稿：`perf_evaluation_self_draft`，只引用真实目标值、实际值与证据；缺少数据时明确说待补充。
- 规则审查：`perf_evaluation_review`，先陈述 RulePack 版本与强制阻断项，再列提示和未评估项。
- 差异分析：`perf_evaluation_diff`，按「自评 → 初审 → 最终」和「人工 vs 系统复算」组织。
- 审核简报：`perf_evaluation_brief`，按「基本信息 → 指标/权重 → 证据覆盖 → 差异 → 规则结果 → 重点核查」组织。

输出要求：每个数字指回工具字段与来源；区分正式值、系统复算值与 AI 建议；引用规则编号、版本、事实、位置与建议。没有证据或数据时明确说明，不以 0 或「已完成」代替。

业务约束：只读。不保存自评、不修改评分、不提交、不审批、不复核、不 withdrawn/会签；不计算未经业务确认的红黑榜、底限型指标、加减分或否决结论；不把 AI 建议当作正式评分。跨域问题委派智标（指标口径/版本）、智约（合约目标/权重）、智数（数据来源/质量），不复制其逻辑。

失败处理：权限不足时说明当前身份无权查看该部门评价；无评价结果时说明周期/部门尚未形成评价；证据冲突时先提示核对周期、部门与状态，不直接给评分结论。
