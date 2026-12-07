# OpenSpec 傻瓜使用教程

> 一句话理解：**OpenSpec 是"先和 AI 把需求写成文档、你确认后再让 AI 写代码"的工具。**
> 它不写代码，只负责让 AI 别自作主张。

---

## 一、先记 3 句话

1. **终端里敲 `openspec ...`** —— 只用来安装、初始化、查看。
2. **Trae 聊天框里敲 `/openspec-...`** —— 日常提需求、写代码、归档都用这个。
3. **所有东西都在 `openspec/` 文件夹里** —— 全是 Markdown，随时能看、能改、能提交 Git。

整个流程就 6 步：

```text
安装(一次) → 初始化(每个项目一次)
   ↓
① 想清楚   /openspec-explore
② 写方案   /openspec-propose
③ 改方案   /openspec-update-change      (不满意才用)
④ 写代码   /openspec-apply-change
⑤ 合并规格 /openspec-sync-specs
⑥ 归档     /openspec-archive-change
```

你真正每天要做的，只有 **② → ④ → ⑥**。

---

## 二、安装（整台电脑只做一次）

打开 PowerShell，逐行执行：

```powershell
node --version
# 要求 >= 22.20.0，你的电脑是 v24.21.0，可以直接装

npm install -g @fission-ai/openspec@latest
openspec --version
```

最后一行能打印出版本号，就装好了。

> 如果提示"无法识别 openspec"：把终端关掉重新打开，再试一次。
> 也可以用官方安装脚本：`irm https://openspec.dev/cli/install.ps1 | iex`

---

## 三、初始化（每个项目只做一次）

先进入项目根目录，再初始化：

```powershell
cd d:\Trae\coder_study
openspec init --scope project --tools trae-cn --language zh-CN
```

- `--tools trae-cn` 表示给 Trae CN 安装技能；国际版 Trae 用 `trae`。
- `--scope project` 表示把技能放进项目里，跟着 Git 走，换电脑也能用。
- `--language zh-CN` 表示让生成的方案文档默认写中文。
- 本项目已经用上面的命令初始化完成，这一步不用再跑。

初始化后会多出这些文件：

```text
openspec/
├── config.yaml        # 项目配置：可以补项目背景、硬性规范
├── specs/             # 项目"现在是什么样"的说明书
└── changes/           # 正在做的改动，做完移到 archive/
    └── archive/

.agents/skills/        # OpenSpec 的技能本体
.trae/skills/          # 给 Trae 用的技能入口
```

**重要：初始化完重启一次 Trae（或新开一个对话）**，否则它认不出这些技能。

验证方法：在 Trae 聊天框输入 `/openspec-`，能看到补全就说明成功。

> 网上老教程写的是 `/opsx:propose`，那是 1.x 旧版本。
> 现在（2.x）统一用 `/openspec-propose` 这种写法。

---

## 四、日常开发 5 个动作

| 你想干什么 | 在哪输入 | 输入什么 |
| --- | --- | --- |
| 需求还很模糊，想先聊聊 | Trae 聊天 | `/openspec-explore 我想加一个 XXX` |
| 提需求，让 AI 写方案 | Trae 聊天 | `/openspec-propose 给错题本加导出图片` |
| 方案不满意，要改 | Trae 聊天 | `/openspec-update-change 把 XXX 改成 YYY` |
| 方案确认了，开始写代码 | Trae 聊天 | `/openspec-apply-change` |
| 代码写完了，合并规格 | Trae 聊天 | `/openspec-sync-specs` |
| 收工，归档 | Trae 聊天 | `/openspec-archive-change` |

终端里还有几个查看命令（可记可不记）：

```powershell
openspec list                 # 当前有哪些改动
openspec show <改动名>         # 看某个改动的详情
openspec validate <改动名>     # 检查文档格式对不对
openspec view                 # 打开可视化面板
```

---

## 五、跟着做一遍（真实例子）

假设要给"错题本"加一个功能：**把错题导出成一张分享图**。

### 第 1 步：提需求

在 Trae 聊天框输入：

```text
/openspec-propose 给错题本页面增加"导出分享图"功能：
- 点击按钮生成一张图片，包含错题数量、知识点、小夕形象
- 生成后可以保存到相册
- 只改前端，不动后端接口
```

### 第 2 步：看 AI 生成了什么

AI 会创建 `openspec/changes/<改动名>/`，里面有 4 个文件：

| 文件 | 作用 | 你要看什么 |
| --- | --- | --- |
| `proposal.md` | 为什么做、做什么、不做什么 | 范围有没有跑偏 |
| `specs/<模块>/spec.md` | 验收标准（新增/修改/删除） | 每条要求能不能验证 |
| `design.md` | 技术方案 | 有没有用错技术栈 |
| `tasks.md` | 带勾选框的任务清单 | 顺序对不对、能不能落地 |

**这一步只写文档，一行代码都不会改。** 所以可以放心让它生成。

检查 3 件事：

1. **范围**：有没有偷偷加你没要的功能？
2. **验收**：是不是写成了"用户点击后出现 XX"这种能测试的句子？
3. **任务**：`tasks.md` 拆分得够不够细？

不满意就直接说，例如：

```text
/openspec-update-change 去掉"保存到相册"，改成生成后长按保存
```

也可以自己手动改这几个 `.md` 文件，改完告诉 AI"我手动改了，重新读一下"。

### 第 3 步：确认没问题，开始写代码

```text
/openspec-apply-change
```

AI 会照着 `tasks.md` 一条条实现，并自动打勾。
中途发现方案不对，随时可以停下来说"先改方案"，不要硬写。

### 第 4 步：合并规格 + 归档

代码写完、你自己测过之后：

```text
/openspec-sync-specs
/openspec-archive-change
```

- `sync`：把这次的"改动说明"合并进 `openspec/specs/`，成为项目新的"现状说明书"。
- `archive`：把改动文件夹移到 `openspec/changes/archive/`，留作历史记录。

以后再让 AI 做新功能，它会先读 `openspec/specs/`，**不会把你之前做过的功能改坏**。这就是 OpenSpec 最大的价值。

---

## 六、提需求的 3 个口诀

1. **一次只提一个功能**，别把"导出图片 + 接入数据库 + 改 UI"混在一起。
2. **说清楚"不做什么"**，比如"只改前端，不动后端接口"。
3. **结果要能验证**，写"点击后 3 秒内生成图片"，不要写"优化体验"。

---

## 七、常见问题

**Q1：输入 `/openspec-propose` 没反应？**
重启 Trae；确认初始化时用了 `--tools trae`；还不行就直接说"用 openspec-propose 技能给错题本加导出图"。

**Q2：AI 生成了一堆看不懂的英文？**
直接说：`/openspec-update-change 把所有文档改成中文，并精简到初学者能看懂`。

**Q3：`proposal.md` 太啰嗦？**
说：`/openspec-update-change 精简 design.md，只保留关键决策和文件清单`。

**Q4：这些文件要提交 Git 吗？**
要。`openspec/`、`.agents/skills/`、`.trae/skills/` 一起提交，团队和以后的你都能看到需求历史。

**Q5：它会不会不经过我同意就改代码？**
不会。`propose` 只写文档；只有你输入 `/openspec-apply-change` 才会动代码。

**Q6：项目里已有《方案设计文档》怎么办？**
别重写。直接说：`先读 AI闯关学习小程序-方案设计文档.md，再按 OpenSpec 流程提需求`。

---

## 八、给这个项目的第一次尝试建议

第一次别碰"接入 MySQL"这种大改动，先用一个**纯前端小功能**练手，比如：

- 错题本导出分享图
- 历史记录按时间筛选
- 答题页增加"收藏本题"

跑通一次完整流程（propose → apply → sync → archive），你就彻底会了。

---

## 九、最小记忆卡

```text
装一次：  npm install -g @fission-ai/openspec
开项目：  openspec init --scope project --tools trae
提需求：  /openspec-propose 想做什么
写代码：  /openspec-apply-change
收工：    /openspec-sync-specs  →  /openspec-archive-change
```

就这 5 行，够用很久。
