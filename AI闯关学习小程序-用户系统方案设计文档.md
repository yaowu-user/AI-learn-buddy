# 《AI 闯关式知识学习小程序》用户系统方案设计文档

| 项目 | 内容 |
| --- | --- |
| 文档版本 | v1.0 |
| 编写日期 | 2026-12-03 |
| 文档性质 | 用户系统技术方案设计（待人工确认） |
| 上游文档 | 《AI闯关学习小程序-用户系统需求分析文档》v1.0 |
| 关联文档 | 《AI闯关学习小程序-需求分析文档》《AI闯关学习小程序-方案设计文档》 |
| 文档状态 | 待确认，确认后再进入开发 |
| 数据库约束 | **统一使用 MySQL 8.0，不使用 SQLite（任何环境）** |

> 本文档在需求文档的 7 个批次基础上，给出总体架构、MySQL 数据模型、身份与登录、写穿持久化、接口、前端、统计口径、测试与部署方案。本文档不包含代码实现。

---

## 0. 设计摘要

### 0.1 核心结论

1. **数据库统一为 MySQL 8.0**：用户、设备、闯关记录、错题、统计全部落 MySQL；开发、测试、演示环境均不使用 SQLite。
2. **核心闭环不动，旁路写穿**：保留现有内存会话存储负责“进行中的闯关”，在出题、作答、提交、报告等关键节点把快照写穿到 MySQL，避免重构核心链路带来的回归风险。
3. **身份采用“设备 → 用户”映射**：`user_device` 记录设备与账号关系，`app_user` 记录账号。匿名设备先绑定一个匿名用户；微信登录后把 openid 绑定到该用户；若 openid 已属于其他用户，则做数据合并。
4. **按批次交付**：P0 登录 + 用户信息 + 个人中心；P1 历史 + 错题本 + 统计；P2 错题重练 + 账号增强与隐私。

### 0.2 技术选型

| 层 | 选型 | 说明 |
| --- | --- | --- |
| 后端 | Python 3.12+ / FastAPI / Pydantic v2 | 沿用现有后端 |
| ORM | SQLAlchemy 2.0（同步 Session） | 关系型建模、事务、连接池 |
| 驱动 | PyMySQL | 纯 Python，部署简单 |
| 迁移 | Alembic | 版本化建表与变更 |
| 数据库 | **MySQL 8.0** | InnoDB、`utf8mb4`、原生 JSON |
| 前端 | Taro 4 + React 18 + TypeScript | 沿用现有前端 |
| 身份 | JWT（HS256） | 无状态、跨端一致 |

### 0.3 明确不使用

- **SQLite**：任何环境（本地、测试、CI、演示）均不使用。
- 内存数据库替代品（如 H2、DuckDB）不作为业务库。
- 不引入 Redis/MQ（当前规模不需要；后续按需）。

---

## 1. 设计目标与约束

### 1.1 目标

| 目标 | 设计响应 |
| --- | --- |
| 身份可识别 | `app_user` + `user_device` + JWT |
| 数据可归属 | 所有业务表带 `user_id`，级联删除 |
| 学习可回看 | `quiz_record` 保存完整快照与报告 |
| 薄弱可复盘 | `mistake_item` 自动沉淀、去重、可标记掌握 |
| 核心闭环不退化 | 写穿失败只记日志，不阻断闯关 |
| 多端可合并 | 设备映射 + 用户合并事务 |
| 合规可删除 | 外键级联 + 注销接口 |

### 1.2 约束

- 数据库固定 MySQL 8.0，字符集 `utf8mb4`，排序规则 `utf8mb4_unicode_ci`。
- 测试使用独立 MySQL 测试库 `ai_quiz_test`，不使用 SQLite。
- 微信登录依赖 AppID/Secret；未配置时使用开发态模拟登录（仅本地/演示）。
- 现有核心闯关接口契约保持不变，新增接口只做增量。
- 用户系统异常时，匿名闯关仍可用。

### 1.3 与现有初版的衔接

现有代码已具备核心闯关闭环，并有一版用户系统初版（`app_user` / `quiz_record` / `mistake_item`）。本设计在此基础上：

- 新增 `user_device` 表，完整支持“匿名设备 → 微信账号”和“多设备同一账号”。
- 统一 JWT 载荷与用户解析规则，保留对旧 token 的兼容。
- 补齐 Alembic 迁移、索引、测试库与部署规范。
- 确认后按本文档校准实现，不改变核心闭环的用户体验。

---

## 2. 总体架构

### 2.1 分层结构

```text
┌──────────────────────────────────────────────┐
│ 客户端（Taro 4 + React 18）                   │
│  首页 / 答题 / 报告 / 海报 / 我的 / 历史 / 错题 │
└───────────────────────┬──────────────────────┘
                        │ HTTPS + JWT
┌───────────────────────▼──────────────────────┐
│ API 层（FastAPI）                             │
│  auth / sessions / reports / me               │
│  统一响应 envelope + trace_id + 错误码         │
└───────────────────────┬──────────────────────┘
                        │
┌───────────────────────▼──────────────────────┐
│ 服务层                                        │
│  identity_service / user_service              │
│  quiz_service / persistence_service           │
└───────────────┬───────────────────┬──────────┘
                │                   │
┌───────────────▼─────────┐  ┌──────▼──────────┐
│ 内存会话存储（进行中）    │  │ MySQL Repository │
│ SessionStore(dict+TTL)  │  │ SQLAlchemy 2.0   │
└─────────────────────────┘  └──────┬──────────┘
                                     │
                              ┌──────▼──────┐
                              │ MySQL 8.0   │
                              │ InnoDB      │
                              │ utf8mb4     │
                              └─────────────┘
```

### 2.2 数据流原则

- **活动会话**：继续放在内存 `SessionStore`，负责出题轮询、逐题作答、判分、报告生成中的临时状态。
- **持久化快照**：在关键节点写穿到 MySQL，保证服务重启后历史、错题、统计仍可读。
- **读路径分离**：进行中的会话读内存；历史列表、历史详情、错题本、统计读 MySQL。
- **失败降级**：MySQL 写入失败只记录结构化日志，不向用户抛错，不阻断核心闭环。

### 2.3 关键流程

```text
创建闯关：
  API → 校验额度 → SessionStore.create → INSERT quiz_record(status=queued)
      → 异步出题 → UPDATE questions/status=ready

作答：
  API → SessionStore.record_answers → UPDATE answers

提交：
  API → SessionStore.mark_submitted → UPDATE status=submitted
      → 异步报告 → UPDATE report/score/accuracy/level/correct_count/share_id
      → UPSERT mistake_item

历史/错题/统计：
  API → 根据 user_id 查询 MySQL → 返回分页/聚合结果
```

---

## 3. 数据库设计（MySQL 8.0）

### 3.1 ER 关系

```text
app_user 1 ─── n user_device
app_user 1 ─── n quiz_record
app_user 1 ─── n mistake_item
quiz_record 1 ─── n mistake_item
```

- 一个账号可绑定多个设备（微信多端）。
- 一条闯关记录属于一个账号，包含一份题目/答案/报告快照。
- 错题条目属于账号，并关联来源闯关记录；同一账号下同一题目去重。

### 3.2 表：app_user（账号）

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| id | CHAR(36) | PK | UUID |
| openid | VARCHAR(64) | UNIQUE NULL | 微信 openid；匿名用户为空 |
| unionid | VARCHAR(64) | UNIQUE NULL | 微信 unionid，可选 |
| client_id | VARCHAR(64) | UNIQUE NULL | **过渡字段**：兼容现有初版；迁移到 `user_device` 后删除 |
| nickname | VARCHAR(32) | NOT NULL | 默认“闯关同学” |
| avatar_url | VARCHAR(500) | NULL | 头像地址 |
| status | TINYINT | NOT NULL DEFAULT 1 | 1 正常，0 注销 |
| created_at | DATETIME(6) | NOT NULL | UTC |
| updated_at | DATETIME(6) | NOT NULL | UTC |
| last_login_at | DATETIME(6) | NULL | UTC |

> MySQL 唯一索引允许多个 NULL，因此匿名账号的 `openid` 为空不会冲突。`client_id` 仅作为现有初版兼容字段保留，后续统一由 `user_device` 维护设备归属。

### 3.3 表：user_device（设备映射）

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| client_id | VARCHAR(64) | PK | 客户端生成的稳定设备标识 |
| user_id | CHAR(36) | FK → app_user.id | 设备归属账号 |
| platform | VARCHAR(16) | NOT NULL | weapp / h5 / unknown |
| created_at | DATETIME(6) | NOT NULL | UTC |
| last_seen_at | DATETIME(6) | NOT NULL | UTC |

- 一个设备只能属于一个账号；一个账号可有多个设备。
- 微信登录时，把当前设备重新指向 openid 对应账号。
- token 中携带 `client_id`，服务端通过 `user_device` 解析当前账号。

### 3.4 表：quiz_record（闯关记录）

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| id | CHAR(36) | PK | 会话 id |
| user_id | CHAR(36) | FK → app_user.id | 归属账号 |
| client_id | VARCHAR(64) | NULL | 来源设备，仅审计 |
| topic | VARCHAR(500) | NOT NULL | 用户输入主题 |
| title | VARCHAR(120) | NOT NULL DEFAULT '' | AI 生成标题 |
| difficulty | VARCHAR(10) | NOT NULL | easy/normal/hard |
| question_count | TINYINT UNSIGNED | NOT NULL | 题量 |
| correct_count | TINYINT UNSIGNED | NOT NULL DEFAULT 0 | 答对数 |
| status | VARCHAR(20) | NOT NULL | queued/generating/ready/answering/submitted/done/failed |
| score | TINYINT UNSIGNED | NULL | 0–100 |
| accuracy | DECIMAL(4,3) | NULL | 0–1 |
| level | VARCHAR(10) | NULL | 优秀/良好/及格/待加强 |
| share_id | VARCHAR(16) | UNIQUE NULL | 分享短码 |
| questions | JSON | NULL | 题目快照 |
| answers | JSON | NULL | 作答快照 |
| report | JSON | NULL | 报告快照 |
| local_stats | JSON | NULL | 本地判分兜底统计 |
| created_at | DATETIME(6) | NOT NULL | UTC |
| updated_at | DATETIME(6) | NOT NULL | UTC |

**索引**

- `idx_record_user_created (user_id, created_at DESC)`：历史列表。
- `idx_record_status (status)`：卡死任务巡检。
- `uk_record_share (share_id)`：分享查询。

### 3.5 表：mistake_item（错题本）

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| id | CHAR(36) | PK | UUID |
| user_id | CHAR(36) | FK → app_user.id | 归属账号 |
| record_id | CHAR(36) | FK → quiz_record.id | 来源记录 |
| question_id | VARCHAR(64) | NOT NULL | 题目 id |
| seq | SMALLINT UNSIGNED | NOT NULL | 题目序号 |
| stem | TEXT | NOT NULL | 题干 |
| options | JSON | NULL | 选项 |
| answer | JSON | NULL | 正确答案 |
| explanation | TEXT | NULL | 解析 |
| knowledge_point | VARCHAR(100) | NOT NULL | 知识点 |
| your_answer | VARCHAR(200) | NOT NULL | 用户答案展示值 |
| mastered | TINYINT(1) | NOT NULL DEFAULT 0 | 是否掌握 |
| mastered_at | DATETIME(6) | NULL | 掌握时间 |
| review_count | INT UNSIGNED | NOT NULL DEFAULT 0 | 复习次数 |
| last_reviewed_at | DATETIME(6) | NULL | 最近复习 |
| created_at | DATETIME(6) | NOT NULL | UTC |

**索引与约束**

- `uk_mistake_user_question (user_id, question_id)`：同账号同题去重。
- `idx_mistake_user_kp (user_id, knowledge_point, mastered)`：筛选与薄弱点聚合。
- `idx_mistake_record (record_id)`：来源回查。

### 3.6 DDL（初始迁移）

```sql
CREATE DATABASE IF NOT EXISTS `ai_quiz`
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE TABLE app_user (
  id CHAR(36) NOT NULL,
  openid VARCHAR(64) NULL,
  unionid VARCHAR(64) NULL,
  nickname VARCHAR(32) NOT NULL DEFAULT '闯关同学',
  avatar_url VARCHAR(500) NULL,
  status TINYINT NOT NULL DEFAULT 1,
  created_at DATETIME(6) NOT NULL,
  updated_at DATETIME(6) NOT NULL,
  last_login_at DATETIME(6) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_user_openid (openid),
  UNIQUE KEY uk_user_unionid (unionid)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE user_device (
  client_id VARCHAR(64) NOT NULL,
  user_id CHAR(36) NOT NULL,
  platform VARCHAR(16) NOT NULL DEFAULT 'unknown',
  created_at DATETIME(6) NOT NULL,
  last_seen_at DATETIME(6) NOT NULL,
  PRIMARY KEY (client_id),
  KEY idx_device_user (user_id),
  CONSTRAINT fk_device_user FOREIGN KEY (user_id)
    REFERENCES app_user (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE quiz_record (
  id CHAR(36) NOT NULL,
  user_id CHAR(36) NOT NULL,
  client_id VARCHAR(64) NULL,
  topic VARCHAR(500) NOT NULL,
  title VARCHAR(120) NOT NULL DEFAULT '',
  difficulty VARCHAR(10) NOT NULL DEFAULT 'normal',
  question_count TINYINT UNSIGNED NOT NULL DEFAULT 0,
  correct_count TINYINT UNSIGNED NOT NULL DEFAULT 0,
  status VARCHAR(20) NOT NULL DEFAULT 'queued',
  score TINYINT UNSIGNED NULL,
  accuracy DECIMAL(4,3) NULL,
  level VARCHAR(10) NULL,
  share_id VARCHAR(16) NULL,
  questions JSON NULL,
  answers JSON NULL,
  report JSON NULL,
  local_stats JSON NULL,
  created_at DATETIME(6) NOT NULL,
  updated_at DATETIME(6) NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_record_share (share_id),
  KEY idx_record_user_created (user_id, created_at DESC),
  KEY idx_record_status (status),
  CONSTRAINT fk_record_user FOREIGN KEY (user_id)
    REFERENCES app_user (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE mistake_item (
  id CHAR(36) NOT NULL,
  user_id CHAR(36) NOT NULL,
  record_id CHAR(36) NOT NULL,
  question_id VARCHAR(64) NOT NULL,
  seq SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  stem TEXT NOT NULL,
  options JSON NULL,
  answer JSON NULL,
  explanation TEXT NULL,
  knowledge_point VARCHAR(100) NOT NULL DEFAULT '未分类',
  your_answer VARCHAR(200) NOT NULL DEFAULT '',
  mastered TINYINT(1) NOT NULL DEFAULT 0,
  mastered_at DATETIME(6) NULL,
  review_count INT UNSIGNED NOT NULL DEFAULT 0,
  last_reviewed_at DATETIME(6) NULL,
  created_at DATETIME(6) NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_mistake_user_question (user_id, question_id),
  KEY idx_mistake_user_kp (user_id, knowledge_point, mastered),
  KEY idx_mistake_record (record_id),
  CONSTRAINT fk_mistake_user FOREIGN KEY (user_id)
    REFERENCES app_user (id) ON DELETE CASCADE,
  CONSTRAINT fk_mistake_record FOREIGN KEY (record_id)
    REFERENCES quiz_record (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
```

### 3.7 迁移与初始化

- 使用 Alembic 管理：`alembic revision --autogenerate` + `alembic upgrade head`。
- 应用启动时只做连接检查，不在生产环境自动 `create_all`。
- 开发/测试环境允许一次性 `create_all` 以便快速起步，但必须与 Alembic 版本保持一致。
- 数据库账号使用最小权限：`SELECT/INSERT/UPDATE/DELETE` + 迁移所需 DDL，不使用 root 运行应用。

### 3.8 数据保留与删除

- 删除账号：`app_user` 级联删除 `user_device`、`quiz_record`、`mistake_item`。
- 软删除可选：`app_user.status=0` 先隐藏，定时任务物理删除。
- 分享记录：`share_id` 随记录删除失效。

---

## 4. 身份与登录设计

### 4.1 身份模型

| 概念 | 说明 |
| --- | --- |
| client_id | 客户端生成的稳定设备标识，存本地 Storage |
| device | `user_device` 中的一行，指向一个账号 |
| user | `app_user`，匿名账号或微信账号 |
| openid | 微信身份；匿名账号为空 |
| token | JWT，携带 user_id 与 client_id |

### 4.2 匿名身份

1. 客户端首次启动生成 `client_id` 并本地持久化。
2. 调用匿名初始化接口。
3. 服务端查 `user_device`：
   - 存在：更新 `last_seen_at`，返回对应账号。
   - 不存在：创建 `app_user`（openid 为空）+ `user_device`。
4. 返回 token 与用户信息。

### 4.3 微信登录

```text
客户端 wx.login → code
      ↓
服务端 code2Session（AppID + Secret + code）
      ↓
openid / unionid
      ↓
查找 openid 账号
  ├─ 不存在：把当前设备账号绑定 openid（升级）
  └─ 已存在：合并当前设备账号 → openid 账号
      ↓
设备重新指向 openid 账号
      ↓
签发新 token
```

**开发态模拟**

- 未配置 `WX_APPID` / `WX_SECRET` 且允许开发态登录时：
  - `openid = "dev_" + sha256(client_id)[:24]`。
  - 仅用于本地/演示，生产必须关闭。

### 4.4 用户合并算法

触发条件：微信 openid 已存在，且当前设备账号与 openid 账号不是同一个。

**事务步骤**

1. 锁定源账号与目标账号（`SELECT ... FOR UPDATE`）。
2. `quiz_record.user_id` 批量改为目标账号。
3. `user_device.user_id` 批量改为目标账号。
4. `mistake_item` 按 `(user_id, question_id)` 去重：
   - 目标账号已存在同题：保留目标条目，删除源条目；若源条目已掌握而目标未掌握，则把目标标记为已掌握。
   - 目标不存在：改为目标账号。
5. 源账号标记删除或物理删除。
6. 提交事务；失败回滚。

**幂等**：以 `openid` 唯一约束和事务保证；重复登录不产生重复账号。

### 4.5 Token 设计

| 项 | 值 |
| --- | --- |
| 算法 | HS256 |
| 载荷 | `sub`(user_id)、`did`(client_id)、`typ`(user)、`iat`、`exp` |
| 有效期 | 30 天 |
| 刷新 | 401 时客户端重新登录/匿名初始化 |
| 兼容 | 旧 token（`typ=anon`，`sub=client_id`）仍可通过 `user_device` 解析 |

**安全**

- token 只存客户端 Storage，不写入日志。
- `session_key` 只在服务端使用，绝不下发。
- 所有接口走 HTTPS；数据库账号最小权限。
- 登录接口按 IP + client_id 限流。

### 4.6 退出登录与注销（P2）

- 退出登录：客户端清除本地 token 与用户缓存；服务端可选吊销（JWT 无状态，默认不吊销）。
- 注销账号：二次确认 → 删除 `app_user`（级联删除数据）→ 客户端清除本地状态。
- 注销后同一微信再次登录视为新用户。

---

## 5. 写穿持久化设计

### 5.1 设计原则

- **内存负责“进行中”**：出题轮询、逐题作答、报告生成中的状态留在 `SessionStore`。
- **MySQL 负责“已完成”**：闯关记录、报告、错题、统计落库。
- **只增量，不重构**：不改变核心闭环接口与前端交互。
- **失败不影响主流程**：写库异常记录日志并继续。

### 5.2 写穿时机

| 时机 | 操作 | 失败处理 |
| --- | --- | --- |
| 创建会话 | INSERT `quiz_record`（status=queued） | 记日志，会话继续 |
| 出题成功 | UPDATE questions/title/status=ready | 记日志 |
| 出题失败 | UPDATE status=failed | 记日志 |
| 保存答案 | UPDATE answers | 记日志 |
| 提交 | UPDATE status=submitted | 记日志 |
| 报告成功 | UPDATE report/score/accuracy/level/correct_count/share_id | 记日志 |
| 报告失败 | UPDATE local_stats/status | 记日志 |
| 报告成功 | UPSERT `mistake_item` | 记日志 |
| 分享绑定 | UPDATE share_id | 记日志 |

### 5.3 幂等与并发

- `quiz_record.id` 为主键，统一使用 UPSERT（`INSERT ... ON DUPLICATE KEY UPDATE` 或 ORM merge）。
- `share_id` 唯一，重复生成时复用已有值。
- `mistake_item` 以 `(user_id, question_id)` 唯一约束去重。
- 写穿使用短事务，避免长事务锁表。
- 报告生成任务可能重试：以会话 id 幂等更新。

### 5.4 重启与恢复

- 已完成记录：从 MySQL 读取，历史/错题/统计不受影响。
- 进行中会话：仍在内存，服务重启后丢失；前端提示重新开始（与现有 P0 行为一致）。
- 分享报告：内存缺失时回退 MySQL `share_id` 查询。
- P2 可选：启动时扫描 `status in (queued, generating, submitted)` 的记录，标记失败或重新入队。

### 5.5 数据一致性

- 报告是判分与统计的唯一事实来源；错题从报告中的错题诊断生成。
- 统计只读 `quiz_record` 和 `mistake_item`，不重复计算报告内容。
- 报告失败时保留 `local_stats`，历史详情展示“基础统计”，不计入完整统计（口径见 §8）。

---

## 6. 接口设计

### 6.1 通用约定

- 基础路径：`/api/v1`
- 响应 envelope：

```json
{
  "code": 0,
  "message": "ok",
  "data": {},
  "trace_id": "8f3c..."
}
```

- 鉴权：`Authorization: Bearer <token>`
- 分页参数：`page`（从 1 开始）、`size`（1–100，默认 20）
- 时间：服务端存 UTC，接口返回 ISO 8601；前端按本地时区展示。
- 错误码：

| code | 含义 |
| --- | --- |
| 0 | 成功 |
| 40001 | 参数错误 |
| 40101 | 未登录或登录失效 |
| 40401 | 资源不存在 |
| 40901 | 状态冲突 |
| 42901 | 频率/额度限制 |
| 50001 | 服务内部错误 |

### 6.2 接口清单

| 方法 | 路径 | 说明 | 批次 |
| --- | --- | --- | --- |
| POST | `/auth/anonymous` | 匿名初始化，返回 token + 用户 | 1 |
| POST | `/auth/wechat` | 微信登录/绑定/合并 | 1 |
| GET | `/me` | 用户信息 + 学习概览 | 2 |
| PATCH | `/me` | 修改昵称/头像 | 2 |
| GET | `/me/stats` | 学习统计 | 5 |
| GET | `/me/history` | 历史列表（分页） | 3 |
| GET | `/me/history/{record_id}` | 历史详情（含报告） | 3 |
| GET | `/me/mistakes` | 错题列表（筛选/分页） | 4 |
| POST | `/me/mistakes/{id}/master` | 标记/取消掌握 | 4 |
| POST | `/me/mistakes/practice` | 错题重练 | 6 |
| POST | `/auth/logout` | 退出登录（P2） | 7 |
| DELETE | `/me` | 注销并删除数据（P2） | 7 |

### 6.3 关键接口契约

**POST /auth/wechat**

请求：

```json
{
  "code": "wx.login 返回的 code",
  "client_id": "设备标识",
  "nickname": "可选",
  "avatar_url": "可选"
}
```

响应：

```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "token": "jwt",
    "expires_in": 2592000,
    "user": {
      "id": "uuid",
      "nickname": "闯关同学",
      "avatar_url": null,
      "openid_bound": true,
      "created_at": "2026-12-03T03:00:00Z",
      "last_login_at": "2026-12-03T03:00:00Z"
    }
  },
  "trace_id": "..."
}
```

**GET /me**

响应 `data`：

```json
{
  "user": {},
  "stats": {
    "quiz_count": 3,
    "total_questions": 24,
    "total_correct": 18,
    "avg_score": 76,
    "xp": 180,
    "level": 2,
    "level_name": "学徒",
    "next_level_xp": 300,
    "streak_days": 2,
    "weak_points": [{ "name": "TCP 三次握手", "count": 3 }],
    "mistake_total": 6,
    "mistake_mastered": 2
  }
}
```

**GET /me/history**

响应 `data`：

```json
{
  "items": [
    {
      "id": "record-uuid",
      "topic": "TCP 三次握手",
      "title": "TCP 三次握手闯关",
      "score": 88,
      "level": "良好",
      "accuracy": 0.875,
      "correct_count": 7,
      "question_count": 8,
      "status": "done",
      "share_id": "ab12cd34",
      "created_at": "2026-12-03T03:00:00Z"
    }
  ],
  "total": 1,
  "page": 1,
  "size": 20
}
```

**GET /me/mistakes**

响应 `data`：

```json
{
  "items": [
    {
      "id": "mistake-uuid",
      "record_id": "record-uuid",
      "question_id": "q1",
      "seq": 1,
      "stem": "题干",
      "options": [{ "key": "A", "text": "选项" }],
      "answer": "A",
      "explanation": "解析",
      "knowledge_point": "TCP 三次握手",
      "your_answer": "B",
      "mastered": false,
      "review_count": 0,
      "mastered_at": null,
      "created_at": "2026-12-03T03:00:00Z"
    }
  ],
  "total": 1,
  "page": 1,
  "size": 20,
  "knowledge_points": [{ "name": "TCP 三次握手", "count": 1 }]
}
```

**POST /me/mistakes/practice**

请求：

```json
{ "knowledge_points": ["TCP 三次握手"], "limit": 8 }
```

响应：`{ "session_id": "...", "status": "queued", "topic": "错题重练：TCP 三次握手" }`

### 6.4 数据隔离

- 所有 `/me/*` 接口从 token 解析 `user_id`，不接受客户端传入的 `user_id`。
- 查询条件必须带 `user_id`。
- 历史详情、错题标记等按 `(user_id, id)` 双条件查询，越权返回 404。

---

## 7. 前端设计

### 7.1 页面与路由

| 页面 | 路由 | 批次 | 说明 |
| --- | --- | --- | --- |
| 我的 | `/pages/me/index` | 2 | 用户信息、统计概览、入口 |
| 历史记录 | `/pages/history/index` | 3 | 分页列表 |
| 历史报告 | `/pages/report/index?recordId=` | 3 | 复用报告页 |
| 错题本 | `/pages/mistakes/index` | 4 | 筛选、掌握、重练 |
| 首页入口 | 首页右上角 | 2 | 头像/昵称入口，不引入 tabBar |

### 7.2 身份流程

```text
小程序启动
  ├─ 本地有有效 token → 直接使用
  └─ 无/过期 → wx.login → /auth/wechat
                └─ 失败 → /auth/anonymous（匿名兜底）
H5/演示
  └─ /auth/anonymous
```

- token 与用户信息存本地 Storage。
- 401 时自动重新登录一次，仍失败则降级匿名。
- 用户信息在「我的」页面可刷新。

### 7.3 页面状态

每个列表页统一支持：

- 加载中：骨架/企鹅插画 + 文案。
- 空状态：插画 + 引导按钮。
- 错误状态：错误文案 + 重试。
- 分页：加载更多，避免一次性拉取。
- 下拉刷新（可选）：重新加载第一页。

### 7.4 UI 规范

- 沿用现有贴纸漫画风：`tokens.scss` 的色板、边框、阴影、圆角。
- 复用 `Mascot`、`Tag`、`btn`、`card` 等组件与样式。
- 新页面不另起视觉体系；首页只增加右上角入口，不引入底部 tabBar。
- 历史报告复用现有报告页，通过 `recordId` 加载。

### 7.5 组件结构

```text
pages/me
  ├─ ProfileCard（头像/昵称/绑定状态/编辑）
  ├─ StatGrid（闯关数/平均分/连续天数/累计答对）
  ├─ XpBar（经验/等级）
  ├─ WeakPoints（薄弱知识点）
  └─ EntryList（历史/错题入口）

pages/history
  ├─ HistoryItem（分数章/主题/时间/正确数）
  └─ LoadMore

pages/mistakes
  ├─ KnowledgeFilter（知识点 chips）
  ├─ MasteredFilter（全部/未掌握/已掌握）
  ├─ MistakeCard（题干/答案/解析/掌握）
  └─ PracticeButton
```

---

## 8. 统计口径

### 8.1 指标定义

| 指标 | 口径 |
| --- | --- |
| 闯关次数 | `quiz_record` 中 `score IS NOT NULL` 的记录数 |
| 平均分 | 上述记录 `score` 的算术平均，四舍五入取整 |
| 累计答对 | 上述记录 `correct_count` 之和 |
| 累计题数 | 上述记录 `question_count` 之和 |
| 经验 XP | `累计答对 × 10` |
| 等级 | 0–99 新手；100–299 学徒；300–599 进阶；600–999 熟练；1000+ 达人 |
| 连续天数 | 有已完成闯关的自然日集合中，从今天（或昨天）向前连续的天数 |
| 薄弱知识点 | `mistake_item` 中 `mastered=0` 按 `knowledge_point` 计数，取前 5 |
| 错题总数 | 当前账号 `mistake_item` 总数 |
| 已掌握数 | `mastered=1` 的数量 |

### 8.2 时区

- 数据库存 UTC。
- 连续天数按用户本地自然日计算（默认 `Asia/Shanghai`）。
- 实现时把 `created_at` 转为本地日期后去重计数。

### 8.3 异常口径

- 报告失败但有 `local_stats`：该记录是否计入统计需确认。建议：**不计入平均分/经验**，但保留在历史详情中展示基础统计。
- 进行中记录：不计入统计。
- 删除的记录：不计入统计。

### 8.4 性能

- 统计使用单条聚合 SQL，避免 N+1。
- 历史/错题分页查询命中组合索引。
- 数据量增大后可增加按天汇总表（`user_daily_stat`），本期不引入。

---

## 9. 非功能设计

### 9.1 性能

- 连接池：`pool_size=10`、`max_overflow=20`、`pool_recycle=1800`、`pool_pre_ping=True`。
- 列表首屏查询走 `(user_id, created_at)` 索引。
- 统计聚合限制在单用户范围。
- 接口响应目标：列表 < 300ms，统计 < 500ms（不含网络）。

### 9.2 安全

- 所有查询经 ORM 参数化，禁止拼接 SQL。
- `/me/*` 强制按 token 解析 `user_id`，不信任客户端传参。
- 数据库应用账号最小权限，生产禁用 root。
- token 不落日志；`session_key` 不下发。
- 登录/重练接口限流，防刷。

### 9.3 可用性

- MySQL 不可用时：核心闯关继续（匿名、内存态），历史/错题/统计提示稍后重试。
- 写穿失败：记录 `trace_id` 与 `session_id`，便于补偿。
- 每日 `mysqldump` 备份；保留 7 天。

### 9.4 隐私与合规

- 最小采集：只存 openid/unionid、昵称、头像、学习数据。
- 提供隐私说明入口。
- 支持注销并级联删除。
- AI 生成内容标识沿用现有合规策略。

### 9.5 可观测

- 结构化日志：`event`、`trace_id`、`user_id`、`session_id`、耗时。
- 关键事件：登录、绑定、合并、历史查询、错题标记、重练创建。
- 慢查询日志开启，阈值 200ms。

---

## 10. 测试策略（TDD）

### 10.1 测试数据库

- **必须使用 MySQL 8.0**，禁止 SQLite。
- 独立测试库：`ai_quiz_test`。
- CI 使用 MySQL 8.0 service container。
- 每个测试用例通过事务回滚或 `TRUNCATE` 隔离；禁止跨用例共享数据。

### 10.2 测试分层

| 层级 | 内容 |
| --- | --- |
| 单元测试 | 合并算法、统计口径、分页、序列化 |
| 仓储测试 | 表 CRUD、唯一约束、级联删除、JSON 往返 |
| 接口测试 | 登录、/me、历史、错题、统计、越权 |
| 集成测试 | 闯关完成 → 历史/错题/统计同步 |
| 回归测试 | 原有核心闯关闭环不退化 |

### 10.3 用例映射

| 编号 | 用例 |
| --- | --- |
| US-101 | 匿名设备首次初始化创建账号与设备映射 |
| US-102 | 微信登录绑定 openid；重复登录不重复建号 |
| US-103 | token 过期后重新登录；401 自动续期 |
| US-104 | 开发态登录可用；关闭后拒绝 |
| US-201/202 | 获取/修改用户信息；非法昵称被拒 |
| US-301/302 | 完成闯关后历史可见；详情报告一致 |
| US-303 | 分页不重复、不丢失 |
| US-304 | 跨用户查询返回 404 |
| US-401 | 答错自动入库、同题去重 |
| US-402/403 | 筛选、标记掌握 |
| US-501–504 | 统计、等级、连续天数、薄弱点 |
| US-601/602 | 重练创建、记录计入历史/统计 |
| US-701 | 多设备同 openid 合并数据 |
| US-702/703 | 退出、注销删除 |

### 10.4 验收门槛

- 后端自动化测试全部通过。
- 前端类型检查通过。
- 关键路径手动走查通过。
- 数据隔离与级联删除验证通过。
- 核心闯关闭环无回归。

---

## 11. 部署与配置

### 11.1 环境

| 环境 | 数据库 | 说明 |
| --- | --- | --- |
| 本地开发 | MySQL 8.0 `ai_quiz` | 不使用 SQLite |
| 自动化测试 | MySQL 8.0 `ai_quiz_test` | 独立库，测试后清理 |
| 演示 | MySQL 8.0 `ai_quiz_demo` | 可定期重置 |
| 生产 | MySQL 8.0 主从/单实例 + 备份 | 最小权限账号 |

### 11.2 配置项

```ini
DATABASE_URL=mysql+pymysql://ai_quiz_app:强密码@127.0.0.1:3306/ai_quiz?charset=utf8mb4
DB_ECHO=false
DB_POOL_SIZE=10
DB_MAX_OVERFLOW=20
DB_POOL_RECYCLE=1800
JWT_SECRET=至少32字节随机串
WX_APPID=
WX_SECRET=
ALLOW_DEV_LOGIN=false   # 生产必须 false
```

### 11.3 部署步骤

1. 安装/准备 MySQL 8.0，创建库与应用账号。
2. 配置环境变量。
3. 执行 `alembic upgrade head`。
4. 启动 API。
5. 健康检查：`GET /health`。
6. 配置每日备份与慢查询日志。

### 11.4 发布回滚

- 迁移只做向前兼容变更（先加列/表，再切读写，最后删旧）。
- 回滚依赖数据库备份 + 上一版本镜像。
- 禁止在发布脚本中使用 SQLite 或本地文件数据库。

---

## 12. 批次实施计划

| 批次 | 设计模块 | 主要交付 | 验收节点 |
| --- | --- | --- | --- |
| 1 登录 | `identity_service`、`app_user`、`user_device` | 匿名初始化、微信登录、token | 匿名可用、微信可绑、数据不丢 |
| 2 用户信息/个人中心 | `user_service`、`/me` | 用户信息、统计概览、首页入口 | 展示/编辑正确 |
| 3 历史 | `quiz_record`、`/me/history` | 列表、分页、详情 | 完成即可见、越权不可见 |
| 4 错题本 | `mistake_item`、`/me/mistakes` | 沉淀、筛选、掌握 | 数量一致、去重正确 |
| 5 统计 | 聚合查询、`/me/stats` | 概览、等级、连续天数、薄弱点 | 口径一致 |
| 6 错题重练 | `practice` + 现有出题链路 | 一键重练、计入记录 | 可重练、可回看 |
| 7 账号/隐私 | 合并、退出、注销 | 多端合并、注销删除 | 数据一致、可删除 |

**建议节奏**：批次 1–2 一起验收（身份与门面），批次 3–5 一起验收（学习资产），批次 6–7 作为增强迭代。

---

## 13. 风险与应对

| 风险 | 等级 | 应对 |
| --- | --- | --- |
| MySQL 不可用 | 高 | 独立实例、连接池、备份；核心闯关降级匿名可用 |
| 多端合并冲突 | 高 | 事务 + 行锁 + 唯一约束；合并前备份 |
| 数据越权 | 高 | 强制 user_id 过滤；越权返回 404；测试覆盖 |
| 写穿失败导致数据缺失 | 中高 | 幂等 UPSERT、日志与补偿任务 |
| 统计口径争议 | 中 | 文档固定口径；验收逐项核对 |
| 大 JSON 字段膨胀 | 中 | 只存必要快照；限制字符串长度；必要时归档 |
| 微信配置缺失 | 中 | 开发态登录；上线前补齐资质 |
| 迁移失误 | 中 | Alembic 版本化；先备份；向前兼容 |

---

## 14. 待确认问题

1. **多端合并范围**：`user_device` 是否本期就实现？还是先单设备、P2 再启用？
2. **历史范围**：只展示已完成记录；是否需要单条删除/清空？
3. **错题掌握规则**：重练答对后是否自动标记原错题为已掌握？
4. **统计口径**：连续天数是否固定 `Asia/Shanghai`？报告失败记录是否计入统计？
5. **报告失败记录**：历史中如何展示？是否允许重新生成报告？
6. **注销方式**：软删除保留一段时间，还是立即物理删除？
7. **UI 风格**：新增页面确认沿用现有贴纸漫画风，由开发按现有设计语言自绘？
8. **测试库**：CI 是否接受 MySQL service container（而不是 SQLite）？
9. **上线主体与类目**：企业主体、AI 类目、备案是否已准备？

---

## 15. 变更记录

| 版本 | 日期 | 说明 |
| --- | --- | --- |
| v1.0 | 2026-12-03 | 首版：基于用户系统需求文档的 MySQL 方案设计 |

---

## 附录 A：需求追溯矩阵

| 需求编号 | 设计章节 | 数据表/接口 |
| --- | --- | --- |
| US-101 | §4.2 | `app_user`、`user_device`、`/auth/anonymous` |
| US-102 | §4.3 | `/auth/wechat`、`app_user.openid` |
| US-103 | §4.5 | JWT、401 续期 |
| US-104 | §4.3 | 开发态登录开关 |
| US-201/202 | §6.3 | `/me`、`PATCH /me` |
| US-203/204 | §7 | 我的页面、首页入口 |
| US-301–304 | §3.4、§6.3 | `quiz_record`、`/me/history` |
| US-401–404 | §3.5、§6.3 | `mistake_item`、`/me/mistakes` |
| US-501–504 | §8 | `/me/stats` |
| US-601–603 | §6.3 | `/me/mistakes/practice` |
| US-701 | §4.4 | 用户合并事务、`user_device` |
| US-702/703 | §4.6 | `/auth/logout`、`DELETE /me` |
| US-704 | §9.4 | 隐私说明 |

## 附录 B：错误码与状态枚举

**quiz_record.status**

`queued` → `generating` → `ready` → `answering` → `submitted` → `done`

异常：`failed`（出题失败）、`report_failed`（报告失败但有基础统计）。

**mistake_item.mastered**

`0` 未掌握，`1` 已掌握。

**app_user.status**

`1` 正常，`0` 注销中/已注销。

## 附录 C：MySQL 实现要点

- 字符集：库、表、连接均使用 `utf8mb4`；连接串带 `charset=utf8mb4`。
- JSON：使用原生 `JSON` 类型；应用层序列化，不在 SQL 中做复杂 JSON 查询。
- 时间：`DATETIME(6)` 存 UTC；应用层转换。
- 事务：短事务；合并/注销使用行锁。
- 索引：按查询路径建组合索引；避免过多单列索引。
- 备份：每日 `mysqldump --single-transaction`，保留 7 天。
- 监控：连接数、慢查询、磁盘、主从延迟（如有）。
