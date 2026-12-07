# Proposal

## Why

大模型的训练数据有时限，且缺少主题消歧步骤，遇到新术语或跨领域词时会凭空作答。例如用户输入「Harness Engineering」，模型把它归到另一个领域，生成整套错误题目和讲解，直接摧毁学习产品的信任。现有出题链路（`quiz_v1` prompt）完全依赖模型内部知识，没有任何外部证据，也没有「不确定就不出」的硬约束。

## What Changes

- 把单次 prompt 出题升级为「主题解析 → 联网检索取证 → 基于证据出题 → 事实校验」的 grounded 出题链路。
- 接入博查 Bocha Web Search API，新增可插拔 `WebSearchProvider`（含 Mock 实现），出题前检索网页并压缩为带编号的证据包。
- 主题解析输出规范化主题、领域、别名、歧义候选与置信度；低置信或存在歧义时进入 `need_confirm` 状态，由用户在输入页确认/修改后再出题。
- 出题只允许使用证据中明确支持的事实；每题输出 `source_refs` 与 `evidence_quote`，服务端把引用映射为真实来源，模型不得自造 URL。
- 生成后增加事实校验：逐题核对答案与证据是否一致，不支持的题目先定向修复，修不好则剔除；主题整体无法核实时明确拒绝并给建议。
- 题目与解析新增「来源」「资料时效（as_of）」展示；生成阶段新增「检索资料」「核对来源」。
- 保留旧链路作为降级开关，prompt 升级为 `quiz-v2`。
- **BREAKING**：会话可能进入 `need_confirm` / `unverifiable` 等新状态，客户端不能再假设创建后只会 `queued → generating → ready`；新增 `POST /sessions/{id}/confirm`；`SessionView` 增加 `stage`、`stages`、`topic_resolution`、`as_of`、`freshness`、`dropped_count`、`error{code,message,suggestions}`。

## Capabilities

### New Capabilities

- `quiz-generation`: AI 出题能力，包括主题解析与消歧、联网检索取证、证据约束出题、事实校验、来源标注、低置信确认与无法核实拒答。

### Modified Capabilities

<!-- 无：现有 `mistake-book` 能力的需求不变 -->

## Impact

- 后端 AI 层：新增检索 provider、主题解析器、grounded prompt v2、校验器 v2、事实校验器；改造 `quiz_ai.py`、`quiz_job.py`、`quiz_service.py`、`session_store.py`、`schemas/api.py`、`core/config.py`；`pyproject.toml` 增加 `httpx` 运行时依赖。
- 接口：`POST /sessions`、`GET /sessions/{id}` 增加字段与状态；新增 `POST /sessions/{id}/confirm`；新增 `need_confirm` / `unverifiable` 状态与结构化错误体。
- 前端：首页新增主题确认弹层；答题页新增检索/校验阶段与无法核实态；`AnalysisCard` 展示来源与时效；同步 `types/api.ts`、`services/api.ts`。
- 配置：新增 `BOCHA_API_KEY`、`BOCHA_BASE_URL`、`SEARCH_*`、`GROUNDING_*`、`FACT_CHECK_*`、`TOPIC_CONFIRM_THRESHOLD` 等环境变量。
- 文档：同步更新《方案设计文档》§7 AI 层设计与附录 ADR-07（由「P0 不接联网搜索」改为 grounded 检索）。
- 不影响：用户系统、MySQL 表结构（题目存储在 JSON 字段中，新增字段无需迁移）、报告分数与掌握度的本地计算口径。
