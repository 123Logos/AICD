# ADR-035：可选组织身份注册、轻量审批流与系统管理员引导

- **状态**：已接受（2026-12-12）
- **关联文档**：[`ADR-021`](ADR-021-organizations-roles-and-audit-log.md)、[`ADR-023`](ADR-023-organization-invitations.md)、[`ADR-025`](ADR-025-login-identifiers-and-password-change.md)

## 1. 背景

`ADR-025` 将注册收口为仅创建无组织普通账号（需注册后再凭邀请码入组）。在 Beta 试用阶段，高校师生和试点组织期望在注册时按需直接选择身份：
- 不选择身份：完整保留原有普通注册与立即登录体验；
- 选择教师或学生：凭组织码与组织名称申请加入已有组织，名称匹配时直接入组生效，名称不一致时以组织码唯一确定目标组织并进入该组织管理员的轻量审批队列，组织码不存在时禁止提交；
- 选择组织：提交组织注册申请，由独立的系统管理员（`system_admin`）审批，审批通过后组织生效且申请人成为该组织的管理员。

## 2. 决策

### 2.1 账号状态与系统管理员字段（`users` 表增量列）

向 `users` 表增量添加 3 列（带安全默认值，向后兼容全部存量用户与既有测试）：
- `account_status VARCHAR(32) NOT NULL DEFAULT 'active'`，带 CHECK 约束限定为 `active` / `pending_org_approval` / `pending_system_approval` / `rejected`；
- `is_system_admin TINYINT(1) NOT NULL DEFAULT 0`：标识全局系统管理员，不依赖任何组织成员关系；
- `must_change_password TINYINT(1) NOT NULL DEFAULT 0`：标识首次登录必须修改初始密码，在 `POST /auth/password` 成功后自动清零。

### 2.2 两种审批关系物理隔离（两张轻量审批表）

明确拆分两种不同审批边界，不设计复杂通用审批引擎：
1. `organization_membership_applications`：记录教师/学生注册时「组织码存在但组织名称不一致」的入组申请，外键指向 `organizations.id`（始终仅由组织码解析）与 `users.id`，仅允许该组织的 `school_admin` 审批；
2. `organization_registration_applications`：记录「组织」注册申请（组织名称、组织码、组织类型），仅允许具备 `system:org:approve` 权限的 `system_admin`（或 `platform_admin`）审批；审批通过后原子创建 `organizations` 与申请人的 `school_admin` 成员关系。

### 2.3 待审核与已拒绝账号拦截

- `POST /auth/login` 在校验密码正确后检查 `account_status`：非 `active` 一律拒绝登录（HTTP 403）并返回明确状态文案；
- `AuthService._load_user` 与 `AuthService.refresh` 同步校验 `account_status == 'active'`，防止任何待审核或已拒绝用户借令牌绕过 API 限制；
- 重复注册（用户名、邮箱、手机号任一命中）若命中待审核账号，返回明确待审核提示，不重复创建用户或申请。

### 2.4 初始系统管理员引导

- 提供幂等引导逻辑 `ensure_initial_system_admin`，在应用启动生命周期（非 `test` 环境）及运维脚本 `scripts/seed_system_admin.py` 中复用；
- 账号已存在时不重置密码、不覆盖任何既有字段；密码使用现有 bcrypt 安全哈希入库，不写日志、不进响应、不写公开文档；
- 生产环境禁止回落硬编码默认初始密码，必须通过环境变量 `INITIAL_SYSTEM_ADMIN_PASSWORD` 显式注入。

## 3. 后果与取舍

- 正向：不破坏现有普通注册与邀请码机制，审批边界清晰，迁移完全可逆；
- 代价：新增两张审批表与三个用户状态列，需在 `tests/conftest.py`、`tests/test_migrations.py` 及审计动作映射表同步维护。
