# Tasks

## 1. 文本拼装工具

- [x] 1.1 在 `client/src/utils/format.ts` 新增 `formatMistakeForCopy`，按「知识点/题目/选项/你的答案/正确答案/解析」拼装文本，选项或解析为空时跳过；验证方式：`npm run typecheck` 通过，并用本地 `tsc` 编译后跑「带选项」「无解析」「多选数组答案」三组样例核对输出。

## 2. 页面接入

- [x] 2.1 在错题卡片 `mi-foot` 区域新增「复制」按钮，点击时阻止事件冒泡，不影响「标记掌握」；验证方式：`npm run typecheck` 通过，代码中复制按钮与标记掌握为两个独立点击区域。
- [x] 2.2 接入 `Taro.setClipboardData`，成功提示「已复制题目和解析」，失败提示「复制失败，请重试」；验证方式：`npm run build:weapp` 成功，且成功/失败两条分支都有对应提示。

## 3. 样式

- [x] 3.1 在 `client/src/pages/mistakes/index.scss` 增加复制按钮样式，与「标记掌握」并排且不挤压卡片布局；验证方式：构建通过，按现有 `mi-foot` 样式规则检查间距与点击区域。

## 4. 集成验证

- [x] 4.1 在 `client` 目录运行 `npm run typecheck` 和 `npm run build:weapp`，确认全部通过；验证方式：两条命令退出码均为 0。

## Workflow follow-up

- 代码验证通过后运行 `/openspec-sync-specs` 合并规格。
- 运行 `/openspec-archive-change` 归档本次改动。
