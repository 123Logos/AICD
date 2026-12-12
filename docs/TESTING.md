# 测试体系与质量门禁（TESTING）

> **权威职责**：本文件定义 AICD 的 **分层测试策略、实际验证命令、真实错误码契约、Beta 缺陷报告模板与发布质量门槛**。
> 当前测试结果与已知失败项记录在 [`PROJECT_STATUS.md`](PROJECT_STATUS.md)。

---

## 1. 测试架构与当前覆盖

| 层级 | 实际工具 | 覆盖范围 | 当前规模（2026-12-12） |
|---|---|---|---|
| **静态与架构门禁** | Ruff（format + check）、mypy、`import-linter`（5 contracts）、ESLint、`vue-tsc` | 风格、类型、后端分层依赖、前端禁 `alert/confirm` 与直写 `<textarea>` | 全部接入 CI |
| **文案与设计门禁** | `scripts/check_ui_copy.py`(G1)、`check_error_copy.py`(G3)、`check_design_tokens.py`(G4)、`check_route_reachability.py`(G5)、`check_docs_citations.py` | 禁 emoji/黑话、错误文案表、新增样式令牌、无孤儿视图、文档代码引用不漂移 | 5 道脚本门禁全部接入 CI |
| **后端测试** | `pytest` + 真实 MySQL（`resume_mvp_test`）+ `fakeredis`（真实 `arq.Worker`） | 鉴权、组织隔离、动作闸、审计、简历/版本/定制/导入、岗位审核与匹配、测评、面试、教师端导出、异步任务四态与内存降级、迁移双向验证、部署配置耦合 | **909 tests collected**（针对性实跑 `test_deployment_config.py`：`47 passed`；全量 909 条在纯文档收尾未执行） |
| **前端单测与源码闸** | Vitest + Vue Test Utils（jsdom） | Store、组件、页面交互、BYOK 两张 fail-closed 白名单、布局/动效/表单/纸面分页四族源码闸 | 历史完整执行记录（2026-12-12）：**48 spec 文件，569 passed** |
| **真浏览器多视口验证** | 宿主机无头 Edge + CDP（手工/脚本） | 375px / 1280px / 1440px 响应式断点、无横向溢出、焦点陷阱与抽屉层级 | 布局改动时按需执行 |
| **E2E / 压测 / 真 Key 回归** | 暂无自动化 E2E（未引入 Playwright） | 真实 DeepSeek Key 效果、Safari/iOS 语音兼容、真机班级试用 | Beta 人工验证清单 |

> **测试库硬性隔离**：`tests/conftest.py` 拒绝使用业务库，并在每个用例前后按外键安全顺序清空业务表（`assessment_questions` 除外）。**禁止两个 `pytest` 进程共用同一个 `resume_mvp_test`**；并行开发须通过 `TEST_DATABASE_URL` 指定独立测试库。

---

## 2. 分层验证策略与常用命令（减少无效全量等待）

日常开发按改动面执行**最小充分验证**，不在每次局部修改后重复跑完整 900+ 用例或等待 ~8–10 分钟的远端 CI：

### L0：纯文档改动（秒级）

```powershell
uv run python scripts/check_docs_citations.py
```

### L1：日常局部开发（快速闭环，数秒至数十秒）

```powershell
# 后端：只跑受影响模块的 pytest + 改动文件的静态检查
uv run pytest tests/test_<目标模块>.py -q
uv run ruff check <改动路径>
uv run mypy <改动路径>

# 若改动涉及分层、错误文案或迁移，对应补跑：
uv run lint-imports
uv run python scripts/check_error_copy.py
uv run pytest tests/test_migrations.py -q

# 前端（先进入 frontend/）：只跑目标 spec + 类型检查
cd frontend
npx vitest run src/<目标路径>.spec.ts
npm run typecheck
```

### L2：大功能收尾 / 跨模块改动 / PR 合入前全量验收

```powershell
# 后端全套
uv run ruff format --check app tests alembic scripts
uv run ruff check app tests scripts
uv run mypy app scripts
uv run lint-imports
uv run pytest -q

# 五道脚本门禁
uv run python scripts/check_ui_copy.py
uv run python scripts/check_error_copy.py
uv run python scripts/check_design_tokens.py
uv run python scripts/check_route_reachability.py
uv run python scripts/check_docs_citations.py

# 前端全套（frontend/ 下）
npm run lint
npm run typecheck
npm run test
npm run build
```

> **异步任务测试说明（`ADR-033` / `ADR-034`）**：`tests/conftest.py` 自动将任务运行时注入为 `fakeredis` + 真实 `arq.Worker`（`tests/task_support.py` 提供 `run_all_workers()`、`drop_job()`、`read_secret()` 校验密文消费即删）；`tests/test_inline_runtime.py` 专门覆盖本地内存降级语义。测试中严禁真实访问外部 AI 网络。

---

## 3. 真实统一错误信封与错误码（`app/main.py`）

API 错误响应统一结构：

```json
{
  "error": {
    "code": "CLIENT_ERROR",
    "message": "面向用户的可执行提示文案",
    "details": {"reason": "OPTIONAL_ENUM_REASON"},
    "retryable": false
  },
  "meta": {"request_id": "req_xxxxxxxx"}
}
```

面向用户的 `message` 统一来自 `app/core/error_messages.py`（G3 门禁守护）；4xx 若携带合法人写中文单行提示允许透传，5xx 严禁透传内部异常细节。当前真实会返回的 8 个 `error.code`：

| `error.code` | HTTP | 触发场景 |
|---|---:|---|
| `VALIDATION_ERROR` | 422 | FastAPI / Pydantic 请求参数校验失败 |
| `NOT_FOUND` | 404 | 资源不存在或跨组织/越权不可见（不泄露目标是否存在） |
| `CLIENT_ERROR` | 4xx | 业务状态冲突、凭据错误、重名、缺少组织绑定等客户端拒绝 |
| `RATE_LIMITED` | 429 | 触发 `slowapi` 速率限制（响应头含 `Retry-After: 60`） |
| `AI_KEY_MISSING` | 401 | 调用 BYOK 端点未携带用户 API Key |
| `AI_KEY_INVALID` | 401 | 用户 API Key 被上游模型服务商拒绝 |
| `AI_SERVICE_UNAVAILABLE` | 502 | 上游 AI 超时、不可达或输出不可解析 |
| `INTERNAL_ERROR` | 5xx | 未分类服务端内部错误（详细栈仅写入服务端日志） |

> 外部 PDF 导入失败统一返回 422 并细分为 `PDF_TOO_LARGE` / `PDF_INVALID` / `AI_KEY_MISSING` / `AI_SERVICE_UNAVAILABLE` / `AI_OUTPUT_INVALID`（见 `docs/API.md` §6）。

---

## 4. 安全与 AI 质量验证清单

### 自动化已覆盖的 P0 安全项
- **对象级越权（BOLA）与组织隔离**：跨用户/跨组织访问档案、简历版本、岗位审核、面试会话、测评、教师看板、任务下载统一 403/404 且零字段泄露；
- **角色与提权防护**：自助注册拒绝角色与组织码注入（`extra="forbid"`），邀请码禁发 `school_admin`，管理员不可自降级；
- **凭据与隐私边界**：密码不进响应/日志；BYOK 白名单 fail-closed 单测覆盖；异步任务密钥密文在 Worker 消费后立即删除；AI 提示词不拼接无关隐私字段；
- **限流与迁移**：认证及润色接口 429 限流用例；空库 `upgrade head` → `downgrade base` 可逆验证。

### Beta 需人工重点核验的项
- 真实 DeepSeek API Key 下的事实不虚构性（不编造指标/经历）、JSON 稳定性与 429 提示；
- 真实浏览器（含 Safari / iOS）录音转写、文件下载与 A4 打印分页；
- 生产/演示环境弱口令账号清理核查。

---

## 5. Beta 缺陷反馈与测试报告模板

### 缺陷反馈模板（Beta 测试人员 / 维护团队通用）

```text
标题：[模块] 简述现象（如：[简历工作台] 手机端导入 PDF 后表单未更新）
严重度：P0（阻断/安全/数据泄露） / P1（主链路故障） / P2（体验瑕疵） / P3（建议）
测试环境：本地 / 云端 Beta | 浏览器与版本 | 设备或视口宽度（如 375px / 1280px）
登录角色：student / teacher / school_admin | 是否配置 AI Key：是 / 否
复现步骤：
1. ...
2. ...
实际结果：（附界面提示原文或截图）
预期结果：
request_id / 日志摘要：（如有）
```

### 版本验收报告模板（发布前归档）

```text
验收批次：BETA-YYYYMMDD-NN
版本提交：<git-sha>
测试范围与执行命令：
自动化结果：后端 X passed / Y failed | 前端 X passed | 5 道脚本门禁状态
真机/真 Key 人工核验结果：
遗留 P0/P1/P2 缺陷与风险接受人：
发布结论：通过 / 有条件通过 / 不通过
```

---

## 6. 发布质量门槛

### Beta 测试阶段门槛（日常迭代）
1. 变更所涉模块的增量单测/集成测试与对应静态门禁通过；
2. 合并至 `master` 的 PR 通过完整 CI 检查；
3. 不得新增 P0 安全、越权、凭据泄露或数据损坏缺陷。

### v1.0 正式发布门槛
1. P0 缺陷为 0；P1 缺陷为 0（或由人类负责人书面确认风险接受与修复排期）；
2. 全量后端测试、前端测试、迁移双向验证、全部静态与文案门禁绿灯；
3. 生产配置无示例密钥与弱口令测试账号，BYOK 密钥不落日志与明文库；
4. 真实用户班级 Beta 试用反馈闭环，测试报告与备份恢复演练记录归档。
