# Proposal

## Why

用户复习错题时，经常需要把题目和解析粘贴到笔记、聊天或文档里。现在只能长按选择文字，容易漏掉选项、正确答案和解析，操作也繁琐。提供一键复制可以明显提升错题复盘效率。

## What Changes

- 在错题本每张错题卡片底部新增「复制」操作。
- 复制内容按固定格式拼装：知识点、题干、选项（如有）、你的答案、正确答案、解析。
- 复制成功或失败时给出轻提示。
- 仅改前端，不新增或修改后端接口、数据结构。
- 不改变现有「标记掌握」「重练」「筛选」等行为。

## Capabilities

### New Capabilities

- `mistake-book`: 错题本的浏览、筛选与复习辅助能力，包括本次新增的一键复制。

### Modified Capabilities

<!-- 无 -->

## Impact

- 影响页面：`client/src/pages/mistakes/index.tsx`、`client/src/pages/mistakes/index.scss`
- 可能新增一个纯文本拼装工具函数，便于复用和测试。
- 依赖：使用 Taro 自带的 `Taro.setClipboardData`，不新增第三方依赖。
- 后端、数据库、接口协议均无影响。
