# P5.1 开源技术选型

> 信息抓取时间：2026-12-08。来源：PyPI JSON API、GitHub 仓库 README/PyPI 元数据、官方文档。
> 本机安装版本取自 `backend/.venv`，用于核对兼容性，不做推测。
> 分类口径：
> **Adopt** = 直接引入并作为依赖；**Adapt** = 借鉴实现或只取其中一部分封装；
> **Reference** = 只读设计，不引入代码；**Reject** = 不引入。

## 1. 总表

| 项目 | 最新版本 | 许可证 | 与本项目关系 | 结论 |
| --- | --- | --- | --- | --- |
| LangGraph | 1.2.25 | MIT | **已使用**（1.2.22），唯一执行引擎 | **Adopt** |
| Deep Agents (`deepagents`) | 0.7.46 | MIT | 与现有 Harness 重叠，安全模型不匹配 | **Reference** |
| OpenAI Agents SDK (`openai-agents`) | 0.26.2 | MIT | 另一套运行时，且与 `openai==2.46.0` 硬冲突 | **Reject** |
| LangMem | 0.0.30 | MIT | 记忆抽取原语，功能停滞 | **Reference** |
| Mem0 (`mem0ai`) | 2.2.1 | Apache-2.0 | 完整记忆层，与现有存储双写 | **Reject** |
| Docling | 2.156.0 | MIT（代码）/ CDLA-Permissive-2.0（权重） | 文档解析 | **Adopt** |
| MarkItDown | 0.1.10 | MIT | 轻量 Office 转换 | **Reference**（兜底可选） |
| Phoenix (`arize-phoenix`) | 22.1.0 | **Elastic-2.0** | LLM/Agent 观测 | **Adapt**（有条件，需法务确认） |

## 2. 运行时

### 2.1 LangGraph —— Adopt（维持现状，收紧约束）

- 当前安装 1.2.22，依赖 `langchain-core>=1.4.7`、`langgraph-checkpoint>=4.3.0`（本机 4.3.2）。
- 本项目全部执行能力（计划、并行、Checkpoint、interrupt）都建立其上，无替代必要。
- 动作：`pyproject.toml` 把 `>=0.2.31` 收紧为 `>=1.2.22,<2`，其余 LangChain 系列同样收紧；
  避免下次 `uv sync` 无声跨大版本。

### 2.2 Deep Agents —— Reference（借鉴，不引入）

**核实过的依赖事实**（PyPI `deepagents` 0.7.46，MIT，Python >=3.11,<4）：

```text
langchain>=1.5.2,<2          # 本机 1.5.0 → 需升级
langchain-core>=1.9.1,<2     # 本机 1.8.1 → 需升级
langchain-anthropic>=1.9.0   # 未安装 → 新增
langchain-google-genai>=4.4.3# 未安装 → 新增
langgraph>=1.2.25,<2         # 本机 1.2.22 → 需升级
langsmith>=0.16.8            # 本机 0.14.17 → 需升级
wcmatch>=11.0
```

**结论与理由**：

1. **能力高度重叠，且它的规划能力已不是默认项**：`create_deep_agent` 自 0.7.0 起**不再内置** todo/planning
   中间件（需手动挂 `TodoListMiddleware`），而本项目有服务端确定性计划 DAG
   （`harness/planning.py` 的依赖、绑定、冻结参数与状态校验）。sub-agents / filesystem / context management /
   skills / HITL 在本项目均有对应实现（`contracts.child()`、`middleware._project_tool`、`harness/skills.py`、`harness/approval.py`）。
2. **替换成本高且会丢安全边界**：Deep Agents 的安全模型是 `FilesystemPermission` + `interrupt_on`，
   本项目是 `required_permissions` / `side_effect` / 幂等键 / `scope_keys` 冻结 / 结果范围复核 / 证据域校验。
   以它为中心等于把执行层改写成 `create_agent` 形态，安全保证会被削弱而不是增强。
3. **引入无用负担**：硬依赖 `langchain-anthropic` 与 `langchain-google-genai`（本项目只用 OpenAI 兼容端点），
   并强制升级 langchain / langchain-core / langgraph / langsmith 四个核心包。
4. **技术上并非不可行**：用本机约束做联合求解可以通过（约 88 个包，`httpx` / `openai` /
   `langgraph-checkpoint-postgres` 均保持不变）。所以拒绝理由不是「装不上」，而是**架构与安全边界不匹配**。
5. **真正值得借鉴的四点**（Reference 的具体内容，按现有代码风格重写，不 import 该包）：

   | 借鉴点 | Deep Agents 的做法 | 本项目的落法 |
   | --- | --- | --- |
   | 长工具结果卸载 | 结果 >20k token 写盘，上下文只留文件指针 + 10 行摘要，`state.messages` 保持完整可回放 | P5.3 若出现上下文压力，在 `middleware._project_tool` 上增加「按 id 可回读」而非直接截断 |
   | Skills 工具门控 | `metadata.include_tools`：读完 SKILL.md 才解锁对应工具 | 现有 `SkillCatalog.load` 已做「工具必须全部获准才加载」，方向一致，暂不增加按需解锁 |
   | 摘要压缩策略 | 达 `max_input_tokens` 的 85% 触发、保留最近 10%、溢出异常时压缩重试；只改出站请求不改持久化状态 | 现有 `context.prepare_messages` 是直接裁剪，P5.3 视上下文压力再引入摘要 |
   | 子智能体两种隔离模式 | `isolated` 全新上下文只回结论；`fork` 继承历史并对齐 prompt 前缀以命中缓存 | 本方案采用 `isolated`（见架构文档 §4.2）；`fork` 在需要缓存命中时再评估 |

**触发重新评估的条件**：若 P5.3 实测发现上下文膨胀导致计划被截断，且上述「按需回读 + 摘要」自研收益不足，
再评估引入 `FilesystemMiddleware` / `SummarizationMiddleware` 两个中间件本体。

### 2.3 OpenAI Agents SDK —— Reject

- `openai-agents` 0.26.2，MIT，Python >=3.10；依赖 `openai>=3.0.0`、`mcp>=1.30`、`starlette>=1.3.1`、`httpx2`。
- **硬版本冲突**：`openai-agents>=0.21.0` 起要求 `openai>=3.0.0`，而本项目固定 `openai==2.46.0`；
  用本机约束求解会把它降级到 0.20.0。要用最新版必须把 OpenAI SDK 跨大版本升级，风险外溢到所有直连 OpenAI 的代码。
- **默认外发 trace**：内建 tracing 默认上报 OpenAI 后端，与内网部署要求冲突，必须显式关闭或替换 processor。
- 它是自带 Runner/Handoff/Guardrails 的**完整运行时**，与 LangGraph 生态并列而非互补；
  引入即意味着第二套 Runtime，违反「禁止重复建设多套 Agent Runtime」。
- 其 Handoff / Guardrails 思想已被本方案以 `AgentSpec` + `ToolSpec.required_permissions` 表达，无需引入。

## 3. 记忆

### 3.1 LangMem —— Reference（借鉴抽取方式，自研实现）

- 0.0.30（PyPI，2025-10-27），MIT；仓库近半年提交基本只有依赖机器人，**功能停滞**。
- 硬依赖 8 个，其中 `langsmith`、`langchain-openai`、`langchain-anthropic` 会再拉一遍供应商 SDK。
- 可取之处：`create_memory_manager` 是**纯函数**——输入对话，输出结构化记忆条目，存储完全由调用方决定。
- 方案：
  - 只借鉴其「LLM 并行 tool-calling 抽取 + Pydantic schema 约束」的做法，**自研一个抽取函数**放在
    `app/modules/ai/memory/extract.py`，不引入 `langmem` 包本体；
  - 记忆写入现有 PostgreSQL（新表 `ai_memory`，见架构文档 §10），**不引入 LangGraph Store**；
  - 若坚持引入包体：锁定 `langmem==0.0.30`，并强制 `LANGSMITH_TRACING=false`。
- 判断依据：记忆的价值在「抽取质量 + 隔离与确认流程」，不在库本身；引入一个停滞的库换取一个
  函数，收益低于自研。

### 3.2 Mem0 —— Reject

- `mem0ai` 2.2.1（2026-09-25），Apache-2.0，56 个依赖。
- 拒绝理由：
  1. **图记忆已是云平台专属**，OSS 包内无 graph 模块；
  2. **遥测默认开启**（向 PostHog 上报生命周期事件），内网需额外加固；
  3. 默认写 `~/.mem0/history.db`（SQLite）+ 独立 collection，与现有 `ai_*` 向量表和 `tenant_id` 强制约束双写；
  4. 每次 `add` 至少 1 次 LLM + 1 次 embedding，成本进主链路；
  5. OSS 发布已停更约 2.5 个月，公开基准为托管平台成绩。
- 可作为「记忆分层与冲突处理」的设计参考，不引入代码。

### 3.3 记忆选型结论

**自建 Memory Service**，借鉴 LangMem 的抽取方式与 Mem0 的分层概念；存储复用 PostgreSQL + pgvector；
严格区分 `proposed / active / superseded / rejected` 四态，模型不能直接写 `active`。

## 4. 文档解析

### 4.1 Docling —— Adopt（唯一主解析器）

- 2.156.0（2026-12-02），**代码 MIT**；模型权重 CDLA-Permissive-2.0 + Apache-2.0（需在合规清单单列）。
- 官方明确支持 air-gapped；无遥测；CPU 可跑。
- 能力：PDF/DOCX/XLSX/PPTX/图片/HTML 等；表格结构还原 TEDS 93.6（简单表 95.4 / 复杂表 90.1）；
  OCR 引擎可选，默认 RapidOCR 即简体中文 PP-OCR；输出 Markdown / JSON / **Chunks(JSONL)**。
- 代价：
  - 依赖 `torch`（CPU wheel 仍需数百 MB）；
  - 模型权重约 341.6 MB，必须预置进镜像并用 `artifacts_path` 指向本地，否则内网首次运行会去 HF 拉取失败；
  - CPU 吞吐约 1.2–1.5 页/秒（官方基准，无 OCR），一份 50 页合约约 35–45 秒。
- 落地方式：**独立解析 worker（进程/容器）**，输出结构化 JSON + Chunks，再写现有 RAG 向量表（带 `tenant_id`）。
  不在主 API 进程同步调用。

### 4.2 MarkItDown —— Reference（可选兜底）

- 0.1.10（2026-12-03），MIT，39 个依赖但多为 extra，无 ML 依赖、毫秒级启动。
- 局限：PDF 表格靠 pdfminer/pdfplumber 的**几何启发式**，无版面模型；核心无 OCR；
  `markitdown-ocr` 插件未注入 LLM 客户端时**静默跳过 OCR**（静默降级，风险高）。
- 结论：**不作为合约主解析器**。仅在「无 torch 环境且只需 Office 文本」时作为兜底通道。

### 4.3 中文文档对比结论

| 场景 | Docling | MarkItDown |
| --- | --- | --- |
| 中文原生 PDF | ✅ 版面 + 阅读顺序 + 表格模型 | ⚠️ 纯文本 + 几何表格 |
| 中文扫描件 | ✅ RapidOCR 默认简体中文 | ❌ 无 OCR，或需外接视觉模型 |
| 合并单元格/复杂表 | ✅ 学习模型还原 | ⚠️ 易塌成文本 |
| Office 三件套 | ✅ 原生后端，无需权重 | ✅ 轻量 |
| 体积 | 重（torch + 341.6 MB 权重） | 极轻 |

经营合约以表格、条款编号、盖章扫描件为主，**选 Docling**。

## 5. 可观测

### 5.1 Phoenix —— Adapt（有条件）

- `arize-phoenix` 22.1.0（2026-11-26），**许可证 Elastic-2.0（非 OSI）**，83 个依赖，镜像约 316 MB。
- 优点：OTel 标准接入（OpenInference 语义约定）、PostgreSQL 存储、支持内网自定义模型评估、
  `PHOENIX_TELEMETRY_ENABLED=false` 可关遥测。
- 风险：ELv2 限制「对外提供托管服务」，自用/内网自托管不受限但**需法务书面确认**；
  额外维护一个数据库与一套服务。
- 方案：
  1. P10.2 先做**旁路试点**：只导出 LLM 调用与 Agent 步骤 span 到内网 Phoenix，不替换现有 SSE 与 `extra.trace`；
  2. 若法务不通过，退回 **OpenTelemetry SDK + 现有 PostgreSQL** 自建 span 表，仍采用 OpenInference 字段命名，
     后续可无缝接 Phoenix。
     退路是可行的：LangGraph 侧已支持 `langsmith[otel]` + `LANGSMITH_OTEL_ENABLED=true` 直接导出 OTLP
     （`LANGSMITH_OTEL_ONLY=true` 可只走 OTLP），因此「不部署 Phoenix」不等于「不可观测」。

## 6. 许可证合规清单

| 组件 | 许可证 | 合规动作 |
| --- | --- | --- |
| LangGraph / LangChain | MIT | 无 |
| Deep Agents（不引入） | MIT | — |
| LangMem（不引入包体） | MIT | — |
| Docling 代码 | MIT | 保留版权声明 |
| Docling 模型权重 | CDLA-Permissive-2.0 + Apache-2.0 | 合规清单单列；随镜像分发需附许可证 |
| MarkItDown（不引入） | MIT | — |
| Phoenix | **Elastic-2.0** | **法务确认后方可部署**；不得对外提供托管服务 |

## 7. 依赖变更影响

若按本方案执行，`pyproject.toml` 的实际变更只有两类：

1. **收紧现有约束**（不改行为）：`langchain>=1.5,<2`、`langchain-core>=1.8,<2`、`langgraph>=1.2.22,<2`、
   `langgraph-checkpoint-postgres>=3.2,<4`。
2. **新增（P7.2 阶段才引入）**：`docling`（CPU 版），且放在**独立的可选 extra**
   `[project.optional-dependencies] docling = [...]`，不进入主服务安装集，避免主镜像被 torch 拖大。

不新增：`deepagents`、`openai-agents`、`mem0ai`、`langmem`、`markitdown`、`arize-phoenix`。

## 8. 结论

- **执行框架不变**：LangGraph + 现有 Harness 是唯一 Runtime。
- **多智能体自学自建**：借鉴 Deep Agents 的上下文隔离思想，用现有 `RunContext.child()` 实现，不引包。
- **文档解析引 Docling**，但隔离在独立 worker 与可选 extra。
- **记忆自建**，借鉴 LangMem 抽取方式、Mem0 分层概念。
- **可观测先自建 OTel 旁路**，Phoenix 视法务结论再定。

> 说明：本节所有版本号与依赖约束来自 2026-12-08 的实际抓取；若后续版本变化，以重新核对为准，
> 不在文档中保留过期数字。
