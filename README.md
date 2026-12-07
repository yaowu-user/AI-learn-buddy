# AI 闯关学习 · 小夕学习搭子

一个贴纸漫画风格的 AI 学习闯关应用：输入或选择一个知识点，AI 自动出题，逐题作答并即时解析，通关后生成学习报告与分享海报。

项目同时支持 **微信小程序** 和 **H5 网页**，并内置学习搭子「小夕」、智能推荐与私有知识库 RAG。

## 功能特性

- **AI 出题闯关**：支持单选、多选、判断题型，逐题作答、即时判分与 AI 解析
- **学习搭子小夕**：根据学习进度、薄弱点和时间段给出不同对话，点击可切换
- **智能混合推荐**：继续上次、知识库资料、薄弱点、今日精选，支持一键换一批
- **私有知识库 RAG**：上传 PDF / DOCX / Markdown / TXT，建立个人知识库并基于其中内容出题
- **三种数据源**：智能选择 / 仅知识库 / 仅联网（Tavily 搜索）
- **学习闭环**：学习报告、历史记录、错题本、连续学习天数、分享海报
- **多端适配**：微信小程序原生 tabBar；H5 在桌面端按手机比例居中展示，不随窗口宽度放大
- **账号体系**：微信登录 / 匿名登录，学习数据按用户隔离

## 技术栈

**前端**

- Taro 4.3.3 + React 18 + TypeScript + Sass
- html2canvas 海报生成
- 一套代码构建微信小程序与 H5

**后端**

- FastAPI + Pydantic v2 + SQLAlchemy 2 + MySQL
- OpenAI SDK 对接 DeepSeek（OpenAI 兼容接口）
- LangChain 文档解析与切分、Chroma 向量库
- 阿里云百炼 `text-embedding-v4`（1024 维）；无 Key 时自动降级为本地确定性 hash embedding
- Tavily 联网搜索

## 目录结构

```
coder_study/
├─ client/        # Taro 前端（首页 / 闯关 / 报告 / 海报 / 我的 / 历史 / 错题 / 知识库）
├─ server/        # FastAPI 后端（app/ + tests/ + Dockerfile）
├─ deploy/        # docker-compose、MySQL 初始化脚本、Nginx 配置
├─ prototype/     # UI 高保真原型
├─ start.ps1      # Windows 一键启动脚本
└─ *.md           # 需求分析、方案设计与角色设定文档
```

## 快速开始

环境要求：Python 3.10+、Node.js 18+、pnpm。

### 1. 启动后端

```powershell
cd server
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

macOS / Linux：

```bash
cd server
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- 健康检查：<http://127.0.0.1:8000/health>
- 接口文档：<http://127.0.0.1:8000/docs>

未配置 `DEEPSEEK_API_KEY` 时自动使用内置 Mock 题库，方便前端联调。

### 2. 启动 H5

```powershell
cd client
pnpm install
pnpm dev:h5
```

打开 <http://localhost:10086>（端口被占用时会自动切换）。开发服务器会把 `/api` 代理到 `http://127.0.0.1:8000`。

### 3. 启动微信小程序

```powershell
cd client
pnpm dev:weapp
```

用微信开发者工具导入 `client` 目录，产物输出到 `client/dist/weapp/`。

### 一键启动（Windows）

```powershell
.\start.ps1          # 后端 + H5
.\start.ps1 -Mode weapp
```

## 环境变量

后端配置位于 `server/.env`（已被 Git 忽略），可从 `server/.env.example` 复制。主要变量：

| 变量 | 说明 |
| --- | --- |
| `DEEPSEEK_API_KEY` | DeepSeek Key，留空使用 Mock |
| `DEEPSEEK_BASE_URL` / `DEEPSEEK_MODEL` | DeepSeek 接口地址与模型 |
| `TAVILY_API_KEY` | 联网搜索 Key，不配置则联网数据源不可用 |
| `DASHSCOPE_API_KEY` | 百炼 Embedding Key，留空使用本地 hash embedding |
| `DATABASE_URL` | MySQL 连接串；连不上时降级为内存模式 |
| `JWT_SECRET` | 登录 Token 签名密钥，生产环境务必修改 |
| `ALLOW_DEV_LOGIN` | 是否允许匿名/开发登录，生产环境建议关闭 |
| `WX_APPID` / `WX_SECRET` | 微信小程序登录凭证 |

知识库相关默认值：单文件 10MB、单用户 20 篇、分块 700 字符、召回 Top 6，可在 `.env` 中调整。

## 测试

```powershell
cd server
.\.venv\Scripts\python.exe -m pytest -q
```

前端类型检查：

```powershell
cd client
pnpm typecheck
```

## 部署

### Docker Compose

```bash
cd client && pnpm install && pnpm build:h5
cd ../deploy
cp ../server/.env.example ../server/.env   # 填写 Key / JWT_SECRET / 数据库配置
docker compose up -d --build
```

访问 <http://localhost:8080>，Nginx 托管 H5 静态文件并反向代理 `/api`、`/health`。

### 微信云托管

`server/Dockerfile` 可直接用于云托管构建，默认暴露 `8000` 端口。环境变量可在控制台通过 JSON 批量导入。

> 注意：容器内 `CHROMA_DIR`、`KNOWLEDGE_DIR` 为临时存储，生产环境建议挂载持久化存储，避免重启后知识库数据丢失。

## 说明

- 仓库不包含任何真实密钥，`.env`、云托管环境变量导出文件与部署压缩包均已加入 `.gitignore`
- 本项目用于学习与个人实践，AI 生成内容仅供参考
