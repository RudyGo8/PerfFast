---
{
  "name": "contract-governance",
  "description": "经营合约编制上下文、RulePack 审查、审核简报与版本对比的使用口径",
  "version": "1.0.0",
  "tools": [
    "perf_contract_context",
    "perf_contract_review",
    "perf_contract_brief",
    "perf_contract_compare"
  ],
  "agents": [
    "contract"
  ],
  "scenarios": [
    "合约编制与指标推荐",
    "提交前规则审查",
    "EMT/运营审核简报",
    "版本与历史合约对比"
  ]
}
---

适用场景：编制经营合约时了解部门战略、历史指标与当前草稿；提交前检查规则；审批人快速了解合约结构与风险；对比版本或历史合约。

输入要求：优先使用页面上下文中的合约 ID、部门与考核周期；用户没有给出时先问清部门与周期，不要猜。

执行流程：
- 编制上下文与缺口：`perf_contract_context`；需要推荐指标时委派智标调用 `perf_metric_recommend`，不要在智约里重复推荐逻辑。
- 提交前审查：`perf_contract_review`，先陈述 RulePack 版本与强制阻断项，再列提示项。
- 审核简报：`perf_contract_brief`，按「结构 → 权重 → 战略 → 版本差异 → 重点核查」组织。
- 版本/历史对比：`perf_contract_compare`。

输出要求：每个数字都能指回工具返回字段；强制阻断与提示分开表述；没有历史数据时明确说「没有可对比的历史合约」，不以空表推断无风险。

业务约束：只读。不保存草稿、不提交、不审批、不签署、不改变任何提交条件；规则版本与事实原样引用；AI 语义审查只作提示，不能覆盖确定性规则结论。

失败处理：权限不足时说明当前身份无权查看该合约；合约未保存时说明需要先保存草稿再审查；文档解析失败时给出真实原因（格式不支持、扫描件无 OCR、结构损坏），不把失败伪装成成功。
