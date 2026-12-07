# Proposal

## Why

现有 grounded 出题只支持“关键词 → 博查搜索”，无法处理用户直接粘贴网页链接的场景，也不能让模型根据主题复杂度、语言与地区自主选择检索工具和参数。随着新术语和非中英文资料增多，固定检索链路容易漏掉网页全文，国内外用户的搜索质量差异也较大。

LangChain 已提供 `langchain-tavily` 集成，包含 `TavilySearch` 与 `TavilyExtract` 两个工具，并可通过 `create_agent` 交给模型自主调用。现在引入检索 Agent，可以在不改变出题与事实核对确定性流程的前提下，同时支持关键词搜索与网页全文提取。

## What Changes

- 新增“检索 Agent”：把 `tavily_search`、`tavily_extract` 及按复杂度/地区预配置的工具变体交给 AI，由模型决定调用顺序与参数。
- 支持网页链接输入：同一输入框自动识别 `http(s)` 链接，优先调用 `tavily_extract` 读取整页内容；失败时回退到按标题/域名搜索。
- 支持关键词搜索：AI 根据主题复杂度选择 quick / deep 搜索，动态决定搜索深度、结果条数、是否包含全文、是否限定域名。
- 动态地区策略：结合用户 locale 与主题语言选择 `country` / `language`；Tavily 仅支持国家级 `country`，城市范围通过 query 地名与本地站点域名近似。
- 新增检索预算与兜底：最多 4 次工具调用、45 秒、8 条证据；模型未调用工具或调用失败时重试一次，仍失败则走确定性检索，不静默退回无来源出题。
- 新增 `retrieving` 会话阶段与 `input_type / source_url / locale / retrieval_plan / tool_trace` 等字段；前端阶段条展示“检索资料 / 读取网页”。
- 扩展证据包：搜索摘要与网页全文按 URL 去重合并，网页全文分块截取；`evidence_quote` 校验范围扩展到全文。
- 保持生成链路不变：Agent 只产出证据与工具轨迹，服务端构建证据包后继续使用 quiz-v2 出题、结构校验与事实核对；模型不得输出 URL。
- 搜索供应商采用 Tavily 主 + 博查兜底：Tavily 负责搜索与全文提取；博查仅在 Tavily 失败且为中文关键词时兜底；URL 提取始终走 Tavily。

## Capabilities

### New Capabilities

- `grounded-retrieval`: 定义关键词与网页链接两种输入的统一检索行为，包括 AI 工具选择策略、Tavily 搜索/提取参数、地区与语言适配、检索预算、证据包合并、失败兜底与可观测字段。

### Modified Capabilities

无。现有 `quiz-generation` 尚未同步到主 specs；本变更不改变出题与事实核对的行为契约，只新增检索能力。

## Impact

- 服务端 AI 层：新增 Tavily 工具封装与检索 Agent，扩展 evidence 构建与检索编排。
- 服务端会话与任务：新增 `retrieving` 阶段、URL 识别、`tool_trace` 与检索失败兜底。
- 配置与依赖：新增 `TAVILY_API_KEY`、`SEARCH_PROVIDER`、地区/语言与检索预算配置；引入 `langchain`、`langchain-tavily`、`langchain-openai`、`tavily-python`。
- 前端：首页自动识别 URL，答题页阶段条与来源 chip 增加“网页全文”标识。
- 测试与评测：新增 Mock Tavily 工具、URL 成功/失败、复杂/简单主题、国内外主题与预算兜底用例。
- 兼容性：保留博查 provider 与现有 grounded 出题链路；未配置 Tavily Key 时按 `SEARCH_PROVIDER` 决定是否回退。
