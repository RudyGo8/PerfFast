# 合约 / 绩效子流程接入公共工作流引擎：映射与实施计划

> 背景：`docs/flows/` 共 9 张图，流程设计器（`biz_workflow_definition`）当前只有 5 条定义。
> 本文给出 5 条未接入子流程的**节点映射、接入点与实施顺序**，确认后按阶段落地。

## 一、现状对照

| 流程图 | 设计器定义 | 状态 |
| --- | --- | --- |
| 1.1 指标新增审批 | `index_create` | 已接入 |
| 1.2 指标变更/废弃审批 | `index_update` / `index_delete` | 已接入（一图拆两条） |
| 1.3 指标收录审批 | `index_inclusion` | 已接入 |
| 2.1.2 经营合约目标审批 | `contract_approval` | 已接入 |
| 2.1.1 / 2.1.3 / 3.1.1 / 3.1.2 / 3.1.3 | 无 | **待接入** |

## 二、接入方式（沿用指标 / 合约模块既有做法）

每条流程五件套，缺一不可：

1. **流程定义**：`biz_workflow_definition` + `biz_workflow_version`（published），节点图见下。
2. **业务适配器**：实现 `BusinessAdapter`（build_context / validate_submit / validate_action /
   on_node_enter / on_node_complete / on_reject / on_terminal），注册到 `workflow_adapters`。
3. **服务钩子**：业务提交/审批入口在同一事务内调用 `WorkflowRuntimeEngine.start/act`，
   状态由适配器投影回业务表；**对外 HTTP 接口保持不变**，前端无需改调用。
4. **待办投影**：在 `inbox/sources.py` 增加该 `biz_type` 的来源，待办中心可查、可跳转。
5. **测试**：PG 集成测试覆盖「发起 → 审批 → 驳回 → 重提 → 终态」与幂等。

## 三、五条子流程的节点映射

### 3.1 3.1.2 经营合约初审与校准（建议第一个做）

图：开始 → 进入合约初审 → 总裁办运营初审 → 通过 → 进入待校准 → EMT校准 → 结束

```text
start ──▶ ops_initial_review ──approve──▶ emt_calibration ──approve──▶ end
             │ reject                         │ reject
             ▼                                ▼
         （退回乙方自评）                  （退回运营初审）
```

- biz_type：`review_initial`；biz_id：按「考核周期 + 部门」聚合的自评批次。
- 钩子：`submit_self_eval`（start）、`approve_initial_review` / `reject_initial_review`（act 运营节点）、
  `approve_score_review` / `reject_score_review` 的 EMT 阶段（act 校准节点）。
- 需确认：得分评审现有 `emt → coo → finalized` 三段，图中只画到 EMT 校准；
  COO 段按 3.1.3 处理，是否从 `approve_score_review` 拆出去。

### 3.2 3.1.3 绩效汇总与签批归档

图：EMT校准结果 + 述职数据 → 绩效汇总 → COO终批 / CEO终批（并行）→ 乙方提交审批 → 结束

```text
start ──▶ summary ──┬─▶ coo_confirm ─┐
                    └─▶ ceo_confirm ─┴─join─▶ party_b_submit ──▶ archive ──▶ end
```

- biz_type：`perf_summary`；biz_id：汇总批次（period）。
- 钩子：`performance/service.py` 的 `coo_review` / `ceo_review` / `archive`。
- 说明：引擎需要 JOIN（并行汇聚），运行时已支持；COO / CEO 仍可先于对方完成（与现网一致）。

### 3.3 2.1.3 经营合约签约归档

图：开始 → 运营发起签约 → 乙方签约（拒签→运营）→ 甲方签约（拒签→运营）→ 进入归档 → 结束

```text
start ──▶ party_b_sign ──▶ party_a_sign ──▶ archive ──▶ end
             │ reject            │ reject
             ▼                   ▼
         back_to_ops         back_to_ops
```

- biz_type：`contract_sign`；biz_id：合约。
- 钩子：`pending-sign` 的签署 / 拒签 / 归档接口；`can_sign` 改由任务快照 + 实时校验决定。

### 3.4 2.1.1 经营合约编制 / 3.1.1 合约自评（填报型，非审批）

图里是「运营发起 → 财务 / 人力BP / 乙方分段填报 → 乙方核对提交」的多角色协作，不是审批链。

- biz_type：`contract_drafting` / `review_self`。
- 建议用 **APPROVAL 节点承载「填报并提交」**（动作 = 提交该段填报），或用 SERVICE 节点 + 任务，
  需确认是否接受这种「填报即节点」的建模；不接受则这两条继续留在业务状态机里，只在设计器里登记为说明性流程。

## 四、实施顺序与验收

1. **3.1.2 初审与校准**（本轮）
2. **3.1.3 汇总与签批归档**
3. **2.1.3 签约归档**
4. **2.1.1 / 3.1.1 填报型流程**（按第三节第 3.4 条的确认结果）

每阶段交付：定义（含版本发布）、适配器、服务钩子、待办投影、PG 集成测试、设计器截图。

## 五、风险

- 初审 / 校准目前靠「角色 + 字段权限」直接授权，接入后改由**任务 + 实时身份校验**授权；
  需保证 HTTP 接口与返回结构不变，现有 E2E 与前端不改调用。
- 得分评审的 `emt → coo → finalized` 与 3.1.2 / 3.1.3 的边界需要一次性定清楚，避免同一动作被两套状态机推进。
- 现有 5 条定义是本机手工建的，没有种子迁移；新定义会补一个**幂等种子脚本**并纳入初始化说明。
