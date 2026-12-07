-- =============================================================
-- AI 闯关学习小程序 - 用户系统数据库初始化
-- 文件：deploy/mysql/001_init_schema.sql
-- 数据库：MySQL 8.0+
-- 字符集：utf8mb4 / utf8mb4_unicode_ci
-- 引擎：InnoDB
--
-- 说明：
--   1. 本脚本用于全新初始化，会重建用户系统四张表；
--      执行前请确认库中没有需要保留的数据。
--   2. 项目统一使用 MySQL 8.0，不使用 SQLite。
--   3. app_user.client_id 为过渡字段：兼容现有初版代码，
--      代码迁移到 user_device 映射后可删除。
--   4. 执行方式（任选其一）：
--      mysql --default-character-set=utf8mb4 -u root -p \
--        -e "source deploy/mysql/001_init_schema.sql"
--      或在 MySQL 客户端内执行：
--      SOURCE deploy/mysql/001_init_schema.sql;
-- =============================================================

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

CREATE DATABASE IF NOT EXISTS `ai_quiz`
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

USE `ai_quiz`;

DROP TABLE IF EXISTS `mistake_item`;
DROP TABLE IF EXISTS `quiz_record`;
DROP TABLE IF EXISTS `user_device`;
DROP TABLE IF EXISTS `app_user`;

SET FOREIGN_KEY_CHECKS = 1;

-- -------------------------------------------------------------
-- 1. 用户账号
-- -------------------------------------------------------------
CREATE TABLE `app_user` (
  `id`            CHAR(36)     NOT NULL                COMMENT '用户ID',
  `openid`        VARCHAR(64)  NULL                    COMMENT '微信 openid，匿名用户为空',
  `unionid`       VARCHAR(64)  NULL                    COMMENT '微信 unionid',
  `client_id`     VARCHAR(64)  NULL                    COMMENT '过渡字段：兼容初版，迁移完成后删除',
  `nickname`      VARCHAR(32)  NOT NULL DEFAULT '闯关同学' COMMENT '昵称',
  `avatar_url`    VARCHAR(500) NULL                    COMMENT '头像地址',
  `status`        TINYINT      NOT NULL DEFAULT 1      COMMENT '1正常 0注销',
  `created_at`    DATETIME(6)  NOT NULL                COMMENT '创建时间(UTC)',
  `updated_at`    DATETIME(6)  NOT NULL                COMMENT '更新时间(UTC)',
  `last_login_at` DATETIME(6)  NULL                    COMMENT '最近登录时间(UTC)',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_user_openid` (`openid`),
  UNIQUE KEY `uk_user_unionid` (`unionid`),
  UNIQUE KEY `uk_user_client` (`client_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='用户账号';

-- -------------------------------------------------------------
-- 2. 设备与账号映射（支持多端登录）
-- -------------------------------------------------------------
CREATE TABLE `user_device` (
  `client_id`    VARCHAR(64) NOT NULL                COMMENT '设备标识',
  `user_id`      CHAR(36)    NOT NULL                COMMENT '归属用户',
  `platform`     VARCHAR(16) NOT NULL DEFAULT 'unknown' COMMENT 'weapp/h5/unknown',
  `created_at`   DATETIME(6) NOT NULL                COMMENT '创建时间(UTC)',
  `last_seen_at` DATETIME(6) NOT NULL                COMMENT '最近访问时间(UTC)',
  PRIMARY KEY (`client_id`),
  KEY `idx_device_user` (`user_id`),
  CONSTRAINT `fk_device_user` FOREIGN KEY (`user_id`)
    REFERENCES `app_user` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='设备与账号映射';

-- -------------------------------------------------------------
-- 3. 闯关记录（题目/答案/报告快照）
-- -------------------------------------------------------------
CREATE TABLE `quiz_record` (
  `id`             CHAR(36)      NOT NULL                COMMENT '会话ID',
  `user_id`        CHAR(36)      NOT NULL                COMMENT '归属用户',
  `client_id`      VARCHAR(64)   NULL                    COMMENT '来源设备，仅审计',
  `topic`          VARCHAR(500)  NOT NULL                COMMENT '用户输入主题',
  `title`          VARCHAR(120)  NOT NULL DEFAULT ''     COMMENT 'AI 生成标题',
  `difficulty`     VARCHAR(10)   NOT NULL DEFAULT 'normal' COMMENT 'easy/normal/hard',
  `question_count` TINYINT UNSIGNED NOT NULL DEFAULT 0   COMMENT '题量',
  `correct_count`  TINYINT UNSIGNED NOT NULL DEFAULT 0   COMMENT '答对数',
  `status`         VARCHAR(20)   NOT NULL DEFAULT 'queued' COMMENT '闯关状态',
  `score`          TINYINT UNSIGNED NULL                 COMMENT '得分 0-100',
  `accuracy`       DECIMAL(4,3)  NULL                    COMMENT '正确率 0-1',
  `level`          VARCHAR(10)   NULL                    COMMENT '等级文案',
  `share_id`       VARCHAR(16)   NULL                    COMMENT '分享短码',
  `questions`      JSON          NULL                    COMMENT '题目快照',
  `answers`        JSON          NULL                    COMMENT '作答快照',
  `report`         JSON          NULL                    COMMENT '报告快照',
  `local_stats`    JSON          NULL                    COMMENT '本地判分兜底统计',
  `created_at`     DATETIME(6)   NOT NULL                COMMENT '创建时间(UTC)',
  `updated_at`     DATETIME(6)   NOT NULL                COMMENT '更新时间(UTC)',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_record_share` (`share_id`),
  KEY `idx_record_user_created` (`user_id`, `created_at` DESC),
  KEY `idx_record_status` (`status`),
  CONSTRAINT `fk_record_user` FOREIGN KEY (`user_id`)
    REFERENCES `app_user` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='闯关记录';

-- -------------------------------------------------------------
-- 4. 错题本
-- -------------------------------------------------------------
CREATE TABLE `mistake_item` (
  `id`               CHAR(36)      NOT NULL                COMMENT '错题ID',
  `user_id`          CHAR(36)      NOT NULL                COMMENT '归属用户',
  `record_id`        CHAR(36)      NOT NULL                COMMENT '来源闯关记录',
  `question_id`      VARCHAR(64)   NOT NULL                COMMENT '题目ID',
  `seq`              SMALLINT UNSIGNED NOT NULL DEFAULT 0  COMMENT '题目序号',
  `stem`             TEXT          NOT NULL                COMMENT '题干',
  `options`          JSON          NULL                    COMMENT '选项',
  `answer`           JSON          NULL                    COMMENT '正确答案',
  `explanation`      TEXT          NULL                    COMMENT '解析',
  `knowledge_point`  VARCHAR(100)  NOT NULL DEFAULT '未分类' COMMENT '知识点',
  `your_answer`      VARCHAR(200)  NOT NULL DEFAULT ''     COMMENT '用户答案展示值',
  `mastered`         TINYINT(1)    NOT NULL DEFAULT 0      COMMENT '是否掌握',
  `mastered_at`      DATETIME(6)   NULL                    COMMENT '掌握时间(UTC)',
  `review_count`     INT UNSIGNED  NOT NULL DEFAULT 0      COMMENT '复习次数',
  `last_reviewed_at` DATETIME(6)   NULL                    COMMENT '最近复习时间(UTC)',
  `created_at`       DATETIME(6)   NOT NULL                COMMENT '创建时间(UTC)',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_mistake_user_question` (`user_id`, `question_id`),
  KEY `idx_mistake_user_kp` (`user_id`, `knowledge_point`, `mastered`),
  KEY `idx_mistake_record` (`record_id`),
  CONSTRAINT `fk_mistake_user` FOREIGN KEY (`user_id`)
    REFERENCES `app_user` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_mistake_record` FOREIGN KEY (`record_id`)
    REFERENCES `quiz_record` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='错题本';

-- -------------------------------------------------------------
-- 初始化完成
-- -------------------------------------------------------------
SELECT 'ai_quiz schema initialized' AS result;
