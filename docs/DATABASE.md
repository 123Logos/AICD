# 数据库设计（DATABASE）

> **权威职责**：本文件描述 AICD **当前真实存在的 23 张 MySQL 数据表、关系模型、状态约束与迁移原则**。
> 表结构的唯一机器真相是 `alembic/versions/` 下的 28 个迁移修订；[`design/schema-draft.sql`](design/schema-draft.sql) 仅保留作早期领域设计草案，**不是迁移源**。

---

## 1. 数据库基础约定

- **库名**：本地与演示库 `resume_mvp_dev`，集成测试库 `resume_mvp_test`（由 `DATABASE_URL` / `TEST_DATABASE_URL` 决定，`MYSQL_DATABASE` 不被应用代码读取）。
- **引擎与编码**：MySQL 8.0+、InnoDB、`utf8mb4`、`DATETIME(6)`；时间由应用层统一写入 naive UTC（`app/core/datetime_display.py::utc_now`），对外按东八区（`+08:00`）序列化。
- **主键**：除 `audit_logs.id` 使用自增 `BIGINT` 外，业务表主键统一使用 UUID 字符串（`CHAR(36)` / `VARCHAR(36)`）。
- **组织与用户隔离**：`jobs`（可空，渐进式强制，提交审核时校验）、`organizations`、`organization_members`、`organization_invitations`、`audit_logs` 带有组织归属；学生档案、简历、测评与面试按 `user_id` 归属，跨组织隔离由后端 `action_gate` 与服务层成员校验强制执行。
- **软删除**：档案与子项、岗位等业务对象使用 `deleted_at` 软删除；`audit_logs` 只追加、不可修改或软删除；邀请撤销使用 `revoked_at` 标记。

---

## 2. 当前 23 张真实表总览

按业务域分组（与 `app/repositories/*.py` 及 `alembic/versions/` 28 个修订完全一致）：

| 业务域 | 数据表（共 23 张） | 核心关系与关键设计 |
|---|---|---|
| **账号与会话 (2)** | `users`、`refresh_tokens` | `users` 含归一化小写 `username`、可选 `email` 与 11 位 `phone`（均唯一）；`refresh_tokens` 仅存 SHA-256 `token_hash`，支持轮换与撤销（`ADR-004`/`005`/`025`） |
| **档案与多值子表 (7)** | `student_profiles`、`skills`、`experiences`、`educations`、`profile_certificates`、`portfolio_links`、`profile_city_preferences` | 1 名用户最多 20 份档案（含 `title`/`is_default`/`deleted_at`/`resume_version_seq`、纸张/主题/排版配置）；子表全量替换配合软删除；`skills` 含 `source` / `last_used_on` / `first_added_at` 元数据（`ADR-006`/`007`/`015`/`027`） |
| **简历与画像标签 (2)** | `resumes`、`profile_tags` | `resumes` 以同表自引用表达版本链：`version_no`、`current_version_id`（`ON DELETE SET NULL`）、生成列 `is_head` + `UNIQUE(student_profile_id, is_head)`、`origin`（`generated`/`customized`）、`target_job_id`（`ADR-015`/`026`）；`profile_tags` 存能力画像三态标签（`ADR-028`） |
| **岗位库与匹配 (3)** | `jobs`、`job_skills`、`skill_aliases` | `jobs` 含四态审核流、`organization_id`（可空）、`review_note` 与 `deleted_at`；`job_skills` 含 `evidence_text` 与派生的 `origin`；`skill_aliases` 提供标准化技能别名映射（`ADR-011`/`016`/`024`） |
| **组织与治理 (4)** | `organizations`、`organization_members`、`organization_invitations`、`audit_logs` | `organization_members` 承载角色（`student`/`teacher`/`school_admin`/`platform_admin`），`user_id` 当前唯一；`organization_invitations` 支持次数/过期/撤销及 `FOR UPDATE` 行锁兑换；`audit_logs` 无 `updated_at`，记录成功与 `denied` 越权尝试（`ADR-021`/`023`） |
| **标准化测评 (3)** | `assessment_questions`、`assessment_sessions`、`assessment_answers` | 题库按 `bank_version` 版本化（`v1` 12 题保留，`v2` 50 题 / 5 技能）；会话锁定 `question_ids` 与 `ai_summary` / `source`（`ai`/`fallback`），`assessment_answers` 保留原始作答（`ADR-028`） |
| **模拟面试 (2)** | `interview_sessions`、`interview_turns` | `interview_sessions` 维护 `active`/`ended` 状态与目标方向；`interview_turns` 按 `sequence` 有序记录对话、`input_mode`（`text`/`voice`）与可见降级字段 `ai_degrade_reason`；不存音频文件（`ADR-022`/`030`） |

### 领域关系概览

```text
users ──┬── refresh_tokens
        ├── organization_members ── organizations ── organization_invitations
        ├── audit_logs (actor_user_id SET NULL)
        ├── student_profiles ──┬── skills / experiences / educations
        │                      ├── profile_certificates / portfolio_links / profile_city_preferences
        │                      ├── profile_tags
        │                      └── resumes (self-ref current_version_id, target_job_id -> jobs)
        ├── jobs (organization_id -> organizations) ── job_skills
        ├── assessment_sessions ── assessment_answers (question_id -> assessment_questions)
        └── interview_sessions ── interview_turns
```

> **说明**：早期概念设计稿中的 `memberships`/`roles`、`resume_versions`/`resume_shares`、`match_runs`、`growth_plans`、`ai_jobs`、`consents`、`files`、`media_rooms`、`interview_reports` 等表**在当前数据库中不存在**。其中简历版本由 `resumes` 同表自引用实现，人岗匹配为同步纯计算不落库，异步任务状态由 Redis 承载，WebRTC 相关表已由 `ADR-030` 明确否决。

---

## 3. 核心状态机与一致性约束

1. **岗位状态机（`jobs.status`，`ADR-024`）**：
   - 数据库 `ck_jobs_status` 约束四态：`draft`、`pending_review`、`published`、`rejected`；
   - 流转：`draft`/`rejected` → `pending_review` → `published` 或 `rejected`；编辑 `pending_review` 自动退回 `draft`；`published` 可下架回 `draft`；
   - **无 `expired` 状态**：岗位过期统一在读侧与动作层由 `app/core/deadline.py::is_expired` 判定（`ADR-017`）。
2. **简历版本头指针（`resumes`，`ADR-015`/`026`）**：
   - 版本号取自 `student_profiles.resume_version_seq` 递增计数器，不靠 `max(version_no)+1`；
   - 仅生成新简历移动链头（`is_head=1`），按岗位定制（`origin='customized'`）写入历史但不移动链头。
3. **组织角色与审计（`ADR-021`/`023`）**：
   - 邀请码角色仅限 `student`/`teacher`（不允许自助提权为 `school_admin`）；
   - 兑换使用事务内 `SELECT ... FOR UPDATE` 防超额；
   - 审计写入与业务操作同事务，失败同回滚；越权拒绝亦记录 `result='denied'`。
4. **外键与历史保留**：
   - `interview_sessions` 与 `interview_turns` 均使用 `ON DELETE RESTRICT`，删除账号或岗位不会连带抹掉面试历史；
   - `jobs.organization_id` 使用 `ON DELETE RESTRICT`，防止审核链断裂；
   - `resumes.current_version_id` 与 `resumes.target_job_id` 使用 `ON DELETE SET NULL`。

---

## 4. 索引与查询原则

- 列表查询优先复合索引：如 `ix_jobs_org_status (organization_id, status)`、`ix_organization_invitations_organization_created (organization_id, created_at)`、`ix_interview_sessions_user_status (user_id, status, updated_at)`、`ix_interview_turns_session_sequence (session_id, sequence)`、`audit_logs` 的 `(organization_id, created_at)` 与 `(actor_user_id, created_at)`。
- 避免为无跨组织全局时间查询的表建单列 `created_at` 索引（防写放大）。
- 在 MySQL 中为已有外键列建复合索引时，先建复合索引再建外键，以复用索引避免冗余单列索引。
- 所有业务查询通过 SQLAlchemy ORM 参数化执行；Service 与 Repository 协同保障租户和用户隔离。

---

## 5. 迁移与备份纪律

- **唯一变更路径**：所有 DDL 变更必须通过 `alembic/versions/` 新增迁移脚本执行，严禁修改已合入的历史迁移文件或手工改生产表结构。
- **可逆验证**：每个新迁移必须实现 `downgrade()`（确属不可逆的数据清洗须在脚本 docstring 明确标注）；`tests/test_migrations.py` 验证空库 `upgrade head` → `downgrade base` 双向闭环。
- **并行迁移合并**：多线并行产生分叉 head 时，合入前运行 `alembic merge` 收敛为单一 head，并验证降级到分叉点再升级至 head。
- **生产运维**：单副本由 `web` 启动时执行 `alembic upgrade head`；多副本部署前须独立执行一次迁移容器避免并发 DDL 竞争；生产环境需配置加密日备份与定期恢复演练。
