# P12.1 多模型路由与响应性能

## 配置

在 **AI 助手 → 模型配置** 中创建或编辑配置，保存后从模型行操作选择 **用途绑定**。每种用途最多绑定一个启用的配置，同一配置可绑定多种用途。重新绑定会替换该用途的上一条绑定。停用或删除配置会释放对应绑定。每轮问答和后台任务启动时读取最新配置。

| 用途 | 执行规则 |
| --- | --- |
| Fast | 优先用于未命中规则的意图分类、L1 回答和简单 L2 协作。 |
| Main | 用于复杂规划、带依赖或至少三步的 L2 综合回答，以及 L3 综合回答。L3 执行等级在有意图或计划后才能确定，前置意图分类仍可用 Fast。 |
| Fallback | 对话模型发生连接异常、超时或可恢复 HTTP 错误后，可在同一轮切换一次，后续对话调用沿用该备用模型。 |
| Embedding | 绑定沿用现有模型标识和服务地址，可独立管理密钥。读写继续使用原嵌入维度与向量索引。 |
| Vision | 图片视觉解析启用后读取用途绑定。未绑定时使用全局默认，环境回退时沿用已配置的专用视觉模型。 |

L0 通过现有规则和确定性计划匹配，执行工具、证据核验，再直接呈现核验结果。该等级禁用 Chat 和 Embedding 模型调用。

对话用途未绑定时查找全局默认，再读取 `OPENAI_*`。未显式绑定不同的 Fallback 时返回原调用错误。备用模型仅对超时、连接问题和 HTTP 408、429、500、502、503、504 生效。每次尝试独立计入调用次数、Token 和剩余时长。已经向浏览器发送正文的流式调用保留现有流中断处理，避免将两个模型的正文混在一起。结构化输出为空时，原有自动工具选择兼容路径仍在预算内执行。

单次尝试的默认上限是 `AI_MODEL_ATTEMPT_TIMEOUT_SECONDS`，默认 45 秒。模型配置可覆盖该值，任务总时长仍受 Harness 总预算约束。用量缺失会保留预算预留，Trace 区分供应商已报告用量和未知用量。

思考模式默认为关闭。Anthropic 默认省略扩展思考配置，开启时支持固定预算和自适应协议。DeepSeek 原生端点自动使用其思考开关。共享的 OpenAI 兼容网关可以同时服务普通、可关闭思考和强制思考的模型，因此需要在模型配置里声明兼容协议。DashScope 可设为 **通义 enable_thinking**，强制思考模型可选 **由供应商决定**。本地基准中的 GLM-5.3 属于后者。 [阿里云 OpenAI 兼容接口](https://www.alibabacloud.com/help/en/model-studio/qwen-api-via-openai-chat-completions) · [DeepSeek 思考模式](https://api-docs.deepseek.com/guides/thinking_mode/) · [LangChain Anthropic 集成](https://docs.langchain.com/oss/python/integrations/chat/anthropic)

**连通性测试**使用固定测试输入，按用途走对话、嵌入或图片请求。模型配置返回密钥的配置状态。错误详情仅显示归类后的原因。**模型调用统计**读取近 1、7 或 30 天保存在助手消息中的调用 Trace，按模型和请求用途汇总调用量、成功量、备用调用量、P50/P95 耗时和已报告 Token。独立的连通性测试和未落库的会话调用不计入该统计。问答页高级 Trace 可以查看模型、选择原因、耗时、Token 和切换原因。

## 升级与验证

本地开发 PostgreSQL 已执行 `7301311bdbf8`，迁移新增 `ai_model_binding`。既有向量数据仍是知识库 17 个向量、指标库 59 个向量，实际嵌入请求验证维度为 1536。基准绑定只写入临时 SQLite。全局默认模型回退另外使用 2 个真实供应商样本验证，两轮都成功。

后端接口回归中的 `test_session_api_crud` 缺少 `identity.kind`，相同失败已在基线 `5a5aac3` 单独复现。P12.1 的模型绑定、连通性测试、统计和 SSE 接口用例均已通过。

## 性能对照

复用 `backend/scripts/bench_agent.py`，以 `5a5aac3` 为基线。计时覆盖会话受理、意图、计划、合成工具返回、最终 SSE 正文及落库。每份基准使用相同的问题和工具返回，持久化到临时 SQLite。P50/P95 按最近秩计算。成功要求收到结束事件、无错误、正文与落库一致，且执行完成或返回预期的通用回答和澄清。预期澄清属于本测试集的成功结果。

| 组别 | 样本 | 首段 P50 / P95 | 总耗时 P50 / P95 | 模型调用 | 成功率 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 固定延迟基线 Main 160 ms | 120 | 186 / 511 ms | 191 / 517 ms | 130 | 120/120 |
| 固定延迟路由 Main 160 ms、Fast 30 ms | 120 | 55 / 380 ms | 59 / 386 ms | 120 | 120/120 |
| 真实供应商基线 GLM-5.3 | 12 | 5,555 / 31,521 ms | 7,080 / 33,070 ms | 10 | 12/12 |
| 真实供应商路由 Main GLM-5.3、Fast Qwen3.8 Flash | 12 | 30 / 2,141 ms | 35 / 2,997 ms | 6 | 12/12 |

固定延迟基准含澄清、单域、跨域、复杂任务和多轮问答。专为验证 L0 添加的规则证据用例覆盖旧版在规则执行后仍调用生成模型的情况，10 轮由 10 次降为 0 次。复杂任务仍使用 Main 生成计划和综合回答。真实供应商组抽取 6 个用例各 2 轮，包含零调用规则，因此整体 P50 受用例分布影响。该组只使用合成数据，样本量较小，结果用于比较当前实验条件下的链路表现。

可在基线代码目录和当前代码目录使用同一脚本。以下命令从对应的 `backend` 目录运行。

```bash
ENVIRONMENT=dev BENCH_DB=$(mktemp) uv run --no-sync python scripts/bench_agent.py \
  --model fake --main-ms 160 --repeat 10 --tag before

ENVIRONMENT=dev BENCH_DB=$(mktemp) uv run --no-sync python scripts/bench_agent.py \
  --model fake --main-ms 160 --fast-ms 30 --repeat 10 --tag after

ENVIRONMENT=dev BENCH_DB=$(mktemp) uv run --no-sync python scripts/bench_agent.py \
  --model real --cases general,simple_org,cross_domain,rule_evidence,todo_rule,navigate_rule \
  --repeat 2 --tag real-before

ENVIRONMENT=dev BENCH_DB=$(mktemp) uv run --no-sync python scripts/bench_agent.py \
  --model real --fast-model qwen3.8-flash --fast-thinking-protocol enable_thinking \
  --cases general,simple_org,cross_domain,rule_evidence,todo_rule,navigate_rule \
  --repeat 2 --tag real-fast
```
