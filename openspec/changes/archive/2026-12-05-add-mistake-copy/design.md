# Design

## Context

- 错题本页面为 `client/src/pages/mistakes/index.tsx`，使用 Taro 4 + React + TypeScript。
- 列表接口已经返回完整字段：`knowledge_point`、`stem`、`options`、`your_answer`、`answer`、`explanation`，无需新增请求。
- 页面已有 `correctAnswerText` 负责把答案转成「正确/错误/选项」文案，但只用于渲染。
- 现有工具文件 `client/src/utils/format.ts` 已承担纯格式化逻辑，适合放置可测试的文本拼装函数。

## Goals / Non-Goals

**Goals:**
- 用一个纯函数把错题拼装成可复制的多行文本。
- 在错题卡片上增加低干扰的复制入口，并给出成功/失败提示。
- 保持现有筛选、标记掌握、重练逻辑不变。

**Non-Goals:**
- 不做批量复制、复制分享图或复制到指定笔记应用。
- 不修改后端接口和错题数据结构。
- 不调整错题本整体布局与视觉风格。

## Decisions

### 1. 文本拼装放在 `utils/format.ts`

新增 `formatMistakeForCopy(item: MistakeItem): string`，纯函数、不依赖 Taro，便于直接单测或在其他页面复用。

固定格式：

```text
【知识点】xxx
【题目】xxx
【选项】
A. xxx
B. xxx
【你的答案】B
【正确答案】A
【解析】xxx
```

- 没有选项时整段不输出。
- 没有解析时整段不输出。
- 正确答案的布尔值转为「正确/错误」，多选数组转成「A、C」。
- 选择 `format.ts` 而不是新建文件，避免为一个函数增加模块。

备选方案：把拼装逻辑直接写在页面里。缺点是页面继续膨胀，且无法脱离 Taro 环境测试，因此不采用。

### 2. 复制入口放在卡片底部，与「标记掌握」并排

在 `mi-foot` 中增加一个次级按钮「复制」，使用与「标记掌握」一致的点击区域和样式语言，但不改变其选中态。点击时调用 `event.stopPropagation()`，避免误触卡片其他区域。

备选方案：长按卡片复制。缺点是可发现性差，且会与未来长按操作冲突，不采用。

### 3. 使用 `Taro.setClipboardData` 并统一提示

```ts
await Taro.setClipboardData({ data: text })
Taro.showToast({ title: '已复制题目和解析', icon: 'none' })
```

失败时捕获异常并提示「复制失败，请重试」，不修改列表状态。微信小程序复制成功后系统本身可能弹默认提示，保持 `icon: 'none'` 避免双重弹窗过于打断。

## Risks / Trade-offs

- [部分平台剪贴板权限受限] → 失败时给出明确提示，用户可手动长按复制，功能可降级。
- [题干或解析过长] → 剪贴板本身无长度压力；提示文案不展示内容，避免页面卡顿。
- [答案格式不统一] → 拼装函数集中处理布尔、字符串、数组三种情况，后续新增题型只需改一处。
