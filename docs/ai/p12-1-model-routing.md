# P12.1 多模型路由与响应性能

## Env-First 配置

本地后端使用 [backend/env/.env.example](../../backend/env/.env.example) 对应的 `backend/env/.env.dev`，容器使用 [docker/.env.example](../../docker/.env.example) 对应的 `PERFFAST_ENV_FILE`。同名进程变量优先于文件。把百炼密钥写入未跟踪的环境文件或由部署环境注入，切勿提交密钥。修改后重启后端及任务 Worker，容器需重建以重新读取环境。前端无需保存密钥。

公共配置为 `OPENAI_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1`、`OPENAI_API_KEY` 和 `OPENAI_MODEL=qwen3.8-flash`。下表每一列的后缀拼接在用途前缀之后，例如 `AI_MAIN_TIMEOUT=90`。表中是模板建议值，旧安装不自动启用。

| 前缀 | MODEL | THINKING | TEMPERATURE | MAX_TOKENS | TIMEOUT（秒） |
| --- | --- | --- | --- | --- | --- |
| AI_FAST_ | qwen3.8-flash | false | 0.1 | 4096 | 20 |
| AI_MAIN_ | qwen4-max | true | 0.2 | 16384 | 90 |
| AI_FALLBACK_ | glm-5.3 | true | 0.2 | 8192 | 60 |
| AI_VISION_ | qwen3.8-flash | false | 0.2 | 4096 | 30 |

1. 显式配置用途模型后，客户端使用公共环境连接与该用途的参数，忽略历史绑定。密钥缺失时该模型不可用。后台不可重绑已接管的用途。
2. 未指定用途模型时，依次使用启用的用途绑定、启用的数据库全局默认、`OPENAI_MODEL`。Vision 在最后一步优先使用旧的 `KNOWLEDGE_VISION_MODEL`。Fallback 仅在明确配置用途模型或绑定时启用。数据库中不同端点保留自身凭据，OpenAI 同端点优先使用环境密钥。
3. 单独设置的用途参数优先于数据库参数。空白代表未设置，`false` 和温度 `0` 有效。温度范围为 0 至 2，输出上限为正整数，超时为 1 至 180 秒。删除相应用途的全部变量并重启即可恢复原有绑定及参数。
4. Embedding 继续使用现有绑定和 `RAG_EMBEDDING_*`。如旧部署复用公共端点，切换供应商前先在嵌入专用变量中固定原端点和凭据，保留模型、维度与索引。

**AI 助手 → 模型配置** 上方展示各用途生效模型、配置来源和参数。卡片测试生效模型，下方行测试数据库候选配置。数据库的创建、编辑、默认设置仅影响未接管的配置。连通性测试最长 12 秒，日常调用独立使用用途超时。

## 路由与预算

| 用途 | 执行规则 |
| --- | --- |
| Fast | 优先用于未命中规则的意图分类、L1 回答和简单 L2 协作。 |
| Main | 用于复杂规划、带依赖或至少三步的 L2 综合回答，以及 L3 综合回答。L3 执行等级在有意图或计划后才能确定，前置意图分类仍可用 Fast。 |
| Fallback | 对话模型发生连接异常、超时或可恢复 HTTP 错误后，可在同一轮切换一次，后续对话调用沿用该备用模型。 |
| Embedding | 绑定沿用现有模型标识和服务地址，可独立管理密钥。读写继续使用原嵌入维度与向量索引。 |
| Vision | 图片视觉解析启用后读取用途绑定。未绑定时使用全局默认，环境回退时沿用已配置的专用视觉模型。 |

L0 通过现有规则和确定性计划匹配，执行工具、证据核验，再直接呈现核验结果。该等级禁用 Chat 和 Embedding 模型调用。

未显式绑定不同的 Fallback 时返回原调用错误。备用模型仅对超时、连接问题和 HTTP 408、429、500、502、503、504 生效。每次尝试独立计入调用次数、Token 和剩余时长。已经向浏览器发送正文的流式调用保留现有流中断处理，避免将两个模型的正文混在一起。结构化输出为空时，原有自动工具选择兼容路径仍在预算内执行。

单次尝试的默认上限是 `AI_MODEL_ATTEMPT_TIMEOUT_SECONDS`，默认 45 秒。用途超时可覆盖该值。Harness 仍取调用限制、用途上限与任务剩余预算中的较小值。默认单次输出预算 `AI_HARNESS_OUTPUT_TOKENS=2048`，模型上限不会扩大这个预算。用量缺失会保留预算预留，Trace 区分供应商已报告用量和未知用量。

在百炼端点设置用途 THINKING 后，按 [OpenAI 兼容接口](https://help.aliyun.com/zh/model-studio/qwen-api-via-openai-chat-completions) 传递 `enable_thinking`。模板按 [GLM 思考模式说明](https://help.aliyun.com/zh/model-studio/glm-zhipu) 为 GLM-5.3 开启思考。未设置时沿用原协议。Anthropic 默认省略扩展思考配置，开启时支持固定预算和自适应协议。DeepSeek 原生端点自动使用其思考开关。共享的 OpenAI 兼容网关可以同时服务普通、可关闭思考和强制思考的模型，因此需要在模型配置里声明兼容协议。DashScope 可设为 **通义 enable_thinking**，强制思考模型可选 **由供应商决定**。 [阿里云 OpenAI 兼容接口](https://www.alibabacloud.com/help/en/model-studio/qwen-api-via-openai-chat-completions) · [DeepSeek 思考模式](https://api-docs.deepseek.com/guides/thinking_mode/) · [LangChain Anthropic 集成](https://docs.langchain.com/oss/python/integrations/chat/anthropic)

**连通性测试**使用固定测试输入，按用途走对话、嵌入或图片请求。模型配置返回密钥的配置状态。错误详情仅显示归类后的原因。**模型调用统计**读取近 1、7 或 30 天保存在助手消息中的调用 Trace，按模型和请求用途汇总调用量、成功量、备用调用量、P50/P95 耗时和已报告 Token。独立的连通性测试和未落库的会话调用不计入该统计。问答页高级 Trace 可以查看模型、选择原因、耗时、Token 和切换原因。

## 回归验证

在 backend 目录执行以下命令。真实模型基准使用合成问题和工具数据，触发供应商计费。执行前确认本地凭据和用途模型已配置。

```bash
.venv/bin/python -m pytest -q tests/test_ai_config.py tests/test_ai_config_api.py tests/test_ai_model_routing.py
ENVIRONMENT=dev .venv/bin/python scripts/bench_agent.py --model real --tag env-first --cases simple_org,general,clarify,rule_evidence,cross_domain,complex_parallel --repeat 2
```

基准输出按各轮的 `models` 和 Trace 核对实际路由。规则命中可能为零调用。超时测试仅在测试上下文中缩短首次尝试时间，检查第二次调用的 `fallback_reason` 和 `total_tokens`。

## 历史升级与验证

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
