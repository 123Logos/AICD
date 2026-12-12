# 架构决策记录索引（ADR）

> 本目录保存 AICD 从 Phase 1 至 Beta 阶段的 35 份架构决策记录（`ADR-001` 至 `ADR-035`）。
> **维护原则**：ADR 记录的是「何时、为何作出某项决策」，**本身不代表该功能已经实现**；历史 ADR 保持原貌，不改写原始决策，决策变更通过新增 ADR 或明确 superseded 关系记录。当前实现状态请查 [`../PROJECT_STATUS.md`](../PROJECT_STATUS.md)。

| 编号 | 主题 | 文件 |
|---|---|---|
| ADR-001 | MVP 形态选择响应式 Web | [ADR-001-mvp-responsive-web.md](ADR-001-mvp-responsive-web.md) |
| ADR-002 | Phase 1 AI 先用模板/Stub（后续由 ADR-009/010 演进） | [ADR-002-ai-stub-first.md](ADR-002-ai-stub-first.md) |
| ADR-003 | 开发依赖与架构/类型检查（import-linter / mypy） | [ADR-003-dev-dependencies-import-linter-mypy.md](ADR-003-dev-dependencies-import-linter-mypy.md) |
| ADR-004 | 注册/登录采用 JWT 无状态鉴权 | [ADR-004-auth-jwt.md](ADR-004-auth-jwt.md) |
| ADR-005 | Phase 2 高优先级三项设计（用户名归一 / 双 Token / 显式保存） | [ADR-005-phase2-high-priority-design.md](ADR-005-phase2-high-priority-design.md) |
| ADR-006 | 多份简历与档案库设计 | [ADR-006-multiple-resumes-design.md](ADR-006-multiple-resumes-design.md) |
| ADR-007 | 简历 DIY 个性化（纸张 / 配色 / 排版） | [ADR-007-diy-customization.md](ADR-007-diy-customization.md) |
| ADR-008 | Docker 工程配置入库与生产编排实机验收演进 | [ADR-008-docker-configs-unverified.md](ADR-008-docker-configs-unverified.md) |
| ADR-009 | DeepSeek BYOK 非流式接入（AI 写文案、模板管排版） | [ADR-009-deepseek-byok-nonstream.md](ADR-009-deepseek-byok-nonstream.md) |
| ADR-010 | AI 润色与简历生成解耦、四档润色与草稿态确认制 | [ADR-010-decouple-ai-polish-from-generate.md](ADR-010-decouple-ai-polish-from-generate.md) |
| ADR-011 | 岗位库与 AI 技能提取 | [ADR-011-job-board-and-skill-extraction.md](ADR-011-job-board-and-skill-extraction.md) |
| ADR-012 | 前端 ESLint 门禁与 CI 集成 | [ADR-012-frontend-eslint-gate.md](ADR-012-frontend-eslint-gate.md) |
| ADR-013 | 人岗匹配 v1 与技能证据评分重构 | [ADR-013-job-matching-and-evidence-scoring.md](ADR-013-job-matching-and-evidence-scoring.md) |
| ADR-014 | Phase 1 冻结清单全面解除 | [ADR-014-global-unfreeze-of-frozen-list.md](ADR-014-global-unfreeze-of-frozen-list.md) |
| ADR-015 | 档案多值子表模型与简历版本头指针 | [ADR-015-profile-multivalue-and-resume-version-pointer.md](ADR-015-profile-multivalue-and-resume-version-pointer.md) |
| ADR-016 | 技能别名层与匹配器版本化 | [ADR-016-skill-alias-layer-and-matcher-versioning.md](ADR-016-skill-alias-layer-and-matcher-versioning.md) |
| ADR-017 | 岗位过期与可用性的跨端点契约 | [ADR-017-expired-job-visibility-across-endpoints.md](ADR-017-expired-job-visibility-across-endpoints.md) |
| ADR-018 | 润色字数目标与超限可见标注（取消硬截断） | [ADR-018-polish-word-count-target-not-hard-truncation.md](ADR-018-polish-word-count-target-not-hard-truncation.md) |
| ADR-019 | 简历待补充标记边界与导出前隐私检查 | [ADR-019-b2-pending-field-markers-and-privacy-check.md](ADR-019-b2-pending-field-markers-and-privacy-check.md) |
| ADR-020 | 匹配响应时间戳与数据新鲜度 | [ADR-020-match-response-generated-at-and-data-freshness.md](ADR-020-match-response-generated-at-and-data-freshness.md) |
| ADR-021 | 组织、角色与不可变审计日志 | [ADR-021-organizations-roles-and-audit-log.md](ADR-021-organizations-roles-and-audit-log.md) |
| ADR-022 | 文本模拟面试会话存储与可见降级 | [ADR-022-text-interview-sessions.md](ADR-022-text-interview-sessions.md) |
| ADR-023 | 组织邀请制与行锁兑换 | [ADR-023-organization-invitations.md](ADR-023-organization-invitations.md) |
| ADR-024 | 岗位四态审核工作流 | [ADR-024-job-review-workflow.md](ADR-024-job-review-workflow.md) |
| ADR-025 | 多登录标识（用户名/邮箱/手机号）与改密 | [ADR-025-login-identifiers-and-password-change.md](ADR-025-login-identifiers-and-password-change.md) |
| ADR-026 | 简历版本结构对比与按岗位定制 | [ADR-026-resume-version-diff-and-job-customization.md](ADR-026-resume-version-diff-and-job-customization.md) |
| ADR-027 | 技能元数据（来源与最近使用时间） | [ADR-027-skill-metadata-source-and-last-used.md](ADR-027-skill-metadata-source-and-last-used.md) |
| ADR-028 | 标准化题库测评与 AI 能力画像 | [ADR-028-standardized-assessment-and-ai-profile.md](ADR-028-standardized-assessment-and-ai-profile.md) |
| ADR-029 | 教师端学情看板与批量下载/导出审计 | [ADR-029-teacher-dashboard-and-batch-export.md](ADR-029-teacher-dashboard-and-batch-export.md) |
| ADR-030 | 回合制语音模拟面试（浏览器直连 ASR/TTS，音频零留存） | [ADR-030-turn-based-voice-interview.md](ADR-030-turn-based-voice-interview.md) |
| ADR-031 | 外部 PDF 简历导入（pypdf + RapidOCR 兜底 + DeepSeek 结构化） | [ADR-031-pdf-resume-import.md](ADR-031-pdf-resume-import.md) |
| ADR-032 | 测试时钟冻结（freezegun） | [ADR-032-test-clock-freezing.md](ADR-032-test-clock-freezing.md) |
| ADR-033 | 异步任务队列（Redis + ARQ）与资源隔离并发上限 | [ADR-033-async-tasks-redis-arq.md](ADR-033-async-tasks-redis-arq.md) |
| ADR-034 | 本地零依赖内存运行时降级 | [ADR-034-local-zero-dependency-inline-runtime.md](ADR-034-local-zero-dependency-inline-runtime.md) |
| ADR-035 | 可选组织身份注册、轻量审批流与系统管理员引导 | [ADR-035-optional-org-identity-registration-and-approvals.md](ADR-035-optional-org-identity-registration-and-approvals.md) |
