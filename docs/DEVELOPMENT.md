# 开发与架构文档（DEVELOPMENT）

> **权威职责**：本文件描述 AICD **实际运行的技术栈、仓库目录结构、AI/异步任务运行时、配置安全与本地/生产部署方式**。
> 当前模块交付状态与已知局限见 [`PROJECT_STATUS.md`](PROJECT_STATUS.md)，测试命令见 [`TESTING.md`](TESTING.md)，架构决策见 [`adr/`](adr/README.md)。

---

## 1. 实际技术栈

| 层级 | 当前运行选型 | 说明 |
|---|---|---|
| **前端** | Vue 3、TypeScript、Vite、Element Plus、Pinia、Vue Router | 响应式 Web（`ADR-001`），外框统一由 `frontend/src/components/AppLayout.vue` 承载，设计令牌集中在 `frontend/src/styles.css` |
| **后端** | Python 3.13、`uv`、FastAPI、Pydantic v2、SQLAlchemy 2、Alembic | 包根位于仓库根目录 `app/`（同步 SQLAlchemy + PyMySQL） |
| **数据库** | MySQL 8.0+（`utf8mb4`） | 本地业务库 `resume_mvp_dev`、测试库 `resume_mvp_test`；23 张表 / 28 个 Alembic 修订 |
| **异步任务** | Redis + ARQ（`ADR-033`）+ 本地内存降级（`ADR-034`） | 三条队列（`ocr` / `pdf` / `default`），承载外部 PDF 导入与批量简历打包 |
| **AI 集成** | DeepSeek BYOK 非流式（`ADR-009`） | 文本模型 `deepseek-flash`；语音面试采用浏览器直连 DeepSeek ASR/TTS（`ADR-030`） |
| **文件与 PDF** | 本地目录（`temp/imports`、`downloads`）+ 无头 Chromium/Edge | 导出 PDF 由宿主机/容器无头浏览器渲染（`ADR-029`）；外部 PDF 先用 `pypdf` 读文字层，缺失时本地 `pypdfium2` + `RapidOCR` 识别（`ADR-031`）。未接入 S3 对象存储 |
| **部署** | 本地 Windows `start.bat` / 生产 `docker-compose.prod.yml` | 生产编排（6 容器）已在 Ubuntu 22.04 实机验收（`ADR-008`）；开发版 `docker-compose.yml` 未实机验证 |

---

## 2. 系统总体架构

```text
浏览器（Vue 3 响应式 SPA）
  ├─ 常规业务与 BYOK 代理请求 ──► Nginx / Vite Dev ──► FastAPI (app/)
  │                                                      ├─ api/v1/          协议、鉴权与状态码
  │                                                      ├─ services/        业务编排（不接触 HTTP 对象）
  │                                                      ├─ repositories/    SQLAlchemy 模型与事务边界
  │                                                      └─ integrations/    DeepSeek / PDF / OCR / 任务适配器
  │                                                           ├─ MySQL 8.0（唯一持久化库）
  │                                                           └─ Redis + ARQ Worker（本地无 Redis 时进程内降级）
  └─ 回合制语音转写直连 ────────► api.deepseek.com（/v1/tools/asr、/v1/tools/tts，音频不经过我方后端）
```

后端分层依赖方向由 `import-linter` 在 CI 强制校验：`api/ → services/ → repositories/ → integrations/`。

---

## 3. 仓库实际目录结构

```text
.
├── app/
│   ├── api/                 # 路由注册与 v1 端点（10 个业务路由文件）+ 依赖装配
│   ├── core/                # 配置、JWT/密码、权限表、动作闸、限流、错误文案表(G3)、样式/期限/时间工具
│   ├── schemas/             # Pydantic 请求/响应模型
│   ├── repositories/        # SQLAlchemy ORM 模型（23 张表）与仓储查询（含 session_scope）
│   ├── services/            # 领域服务与任务执行器（含 inline_runtime）
│   ├── integrations/        # 外部与工具适配器：copy_writer / skill_extractor / evidence_scorer /
│   │                        # interview_coach / profile_summarizer / resume_generator / pdf_renderer /
│   │                        # pdf_text / pdf_ocr / resume_structurer / task_queue / task_inline
│   ├── worker.py            # ARQ Worker 入口（OcrWorkerSettings / PdfWorkerSettings / DefaultWorkerSettings）
│   └── main.py              # FastAPI 应用入口、异常信封处理、生命周期迁移核对
├── alembic/                 # 数据库迁移环境与 28 个修订脚本（表结构唯一真相）
├── frontend/
│   └── src/
│       ├── api/             # 模块 API 封装 + client.ts（双 Token 续期与 BYOK fail-closed 白名单）
│       ├── components/      # 公共组件（AppLayout / ModuleNav / AppTopBar / OverlayPanel / DrawerPanel / AutoTextarea 等）
│       ├── composables/     # useViewport.ts（全站唯一断点 matchMedia）与轮询工具
│       ├── config/          # modules.ts（全站唯一模块入口与角色可见性表）
│       ├── router/          # 嵌套路由与唯一 401 跳转出口
│       ├── stores/          # Pinia 状态管理
│       ├── views/           # 14 个业务视图
│       └── styles.css       # 全局设计令牌与样式
├── tests/                   # 后端单元测试、集成测试、迁移测试与部署配置耦合测试
├── scripts/                 # 5 道静态/文档门禁脚本与本地运维种子脚本
├── docs/                    # 权威文档体系、adr/（34 份）、design/ 与 archive/
├── docker/                  # Nginx 反向代理配置
├── docker-compose.prod.yml  # 生产六容器一键编排
├── docker-compose.yml       # 开发形态编排（未实机验证）
├── start.bat / start-local.ps1  # Windows 本地一键启动入口
└── .env.example             # 环境变量模板（不含真实密钥）
```

---

## 4. 配置与安全边界

### 4.1 环境划分、必填配置与启动自检

从 `.env.example` 复制生成本地 `.env`（严禁提交 `.env`）。推荐的环境与 JWT 密钥配置规范如下：

| 环境 | `ENVIRONMENT` | 配置原则 |
|---|---|---|
| 本机开发 | `development` / `local` | 可以使用开发环境配置 |
| 自动化测试 | `test` | 由测试夹具注入测试密钥 |
| Beta 测试 | `beta` | 必须使用独立配置的强随机密钥 |
| 预发布 | `staging` | 必须使用独立配置的强随机密钥 |
| 正式生产 | `production` | 必须使用独立配置的强随机密钥 |

> **不要为了触发密钥校验而把 `beta` 或 `staging` 伪装成 `production`**；同时，多 Worker 部署时所有 Worker 必须共享同一份 `JWT_SECRET_KEY`（若未来引入开发环境自动生成密钥，也不应让各 Worker 各自独立随机生成而导致 JWT 验签与 `app/core/task_secrets.py` 异步密文解密不一致）。

**当前代码实际行为（2026-12-12 核对，未改代码）**：
- `app/core/config.py` 当前仅在 `ENVIRONMENT == "production"` 时强制执行启动 fail-fast 检查：
  - `DATABASE_URL`：缺失拒绝启动；
  - `REDIS_URL`：缺失拒绝启动（生产禁用内存降级）；
  - `JWT_SECRET_KEY`：缺失或长度 < 32 位拒绝启动；
- 当 `ENVIRONMENT != "production"` 且未设置 `JWT_SECRET_KEY` 时，当前代码会回落至内置开发占位密钥；`beta` / `staging` 的自动强校验**尚未在代码中实现**（已记为改进建议，见 [`ROADMAP.md`](ROADMAP.md)）；
- `FRONTEND_URL` / `ALLOWED_ORIGINS`（生产编排由 `PUBLIC_ORIGIN` 注入）用于配置 CORS 白名单；
- `app/main.py` 启动生命周期会核对数据库 `alembic_version` 与代码最新 head：开发/测试环境打印告警，**生产环境不一致直接拒绝启动**。

> 注意：`.env.example` 中的 `DEEPSEEK_API_KEY`、`S3_*` 与 `MAX_UPLOAD_MB` 当前不被任何运行代码读取（PDF 导入真实上限为 `app/services/resume_import.py::MAX_PDF_BYTES` = 5 MiB，Nginx 反代上限 10m）。

### 4.2 DeepSeek BYOK 安全模型

- 用户在前端「账户 → 设置 → AI 密钥」录入自己的 DeepSeek API Key，仅保存在浏览器 `sessionStorage`（关闭标签页即清除，不落 `localStorage`）。
- 请求携带 Key 受 `frontend/src/api/client.ts` 中两张 **fail-closed 白名单**约束：
  - 同源代理（`X-DeepSeek-Key`）：`POST /resumes/polish`、`POST /jobs/extract-skills`、`POST /resumes/import-pdf`、`POST /jobs/{uuid}/match`、`POST /interviews/{uuid}/messages`、`POST /assessments/sessions/{uuid}/summary`；
  - 浏览器直连 `api.deepseek.com`（`Authorization`）：`/v1/tools/asr`、`/v1/tools/tts`。
- 服务端仅在当次请求内存中持有凭据，不落明文库、不写日志、不进异常文本；异步 PDF 导入任务的凭据以 `JWT_SECRET_KEY` 派生的 Fernet 密文暂存 Redis，Worker 读到即删且带任务超时 TTL（`ADR-033`）。
- 所有 AI 端点遵循可见降级原则：调用失败或未配置凭据时明确提示或可见回落模板，绝不静默伪造成功。

### 4.3 鉴权、隔离与限流

- 密码采用 bcrypt 哈希；Access Token（15 分钟）+ Refresh Token（库内存 SHA-256 哈希，支持轮换与主动注销）；前端通过 single-flight 提前 10 秒静默续期。
- 路由层通过 `require_permission(...)` 校验角色权限，服务层校验组织/用户归属与 `app/core/action_gate.py::require_organization` 动作闸。
- 登录、注册、改密与 AI 润色配置了 `slowapi` 速率限制（当前为进程内计数，多 Worker 部署前须迁至 Redis）。

---

## 5. 本地开发环境运行

### 5.1 数据库迁移

表结构由 `alembic/versions/` 定义，应用启动不会自动建表。`alembic/env.py` 只读取进程环境变量而不直接读 `.env`，执行迁移前请先导出 `DATABASE_URL`：

```powershell
# PowerShell
$env:DATABASE_URL = (Get-Content .env | Where-Object { $_ -match '^DATABASE_URL=' }) -replace '^DATABASE_URL=', ''
uv run alembic upgrade head
uv run alembic current
```

```bash
# Bash / macOS / Linux
export DATABASE_URL="$(grep -E '^DATABASE_URL=' .env | cut -d= -f2-)"
uv run alembic upgrade head
uv run alembic current
```

### 5.2 异步任务两种运行形态（`ADR-033` / `ADR-034`）

| 形态 | 触发条件 | 执行位置 | 适用场景 |
|---|---|---|---|
| **内存降级（本地默认）** | `.env` 未配置 `REDIS_URL` 且 `ENVIRONMENT` 为 `development` / `local` | Web 进程内异步任务 + 线程池 | 日常本地开发，`start.bat` 或 `uvicorn` 开箱即用（仅限单进程，不应用并发上限） |
| **Redis + ARQ Worker** | `.env` 配置了 `REDIS_URL` | 独立 Worker 进程 | 联调完整队列、并发上限与生产部署 |

启用 Redis 形态时需另开终端启动 Worker（配置 `REDIS_URL` 却不启 Worker 会导致任务一直停在 `pending`）：

```bash
uv run arq app.worker.OcrWorkerSettings       # PDF 导入队列（默认并发 4）
uv run arq app.worker.PdfWorkerSettings       # 批量打包队列（默认并发 2，防 Chromium OOM）
uv run arq app.worker.DefaultWorkerSettings   # 预留队列（默认并发 10）
```

| 关键环境变量 | 默认值 | 说明 |
|---|---|---|
| `REDIS_URL` | 空 | 留空在本地开发自动内存降级；`production` 缺项启动即失败 |
| `WORKER_OCR_MAX_JOBS` | `4` | OCR 队列并发（全进程共享单 RapidOCR 实例，2 vCPU/4 GiB 建议 `2`） |
| `WORKER_PDF_MAX_JOBS` | `2` | PDF 渲染队列并发（每任务起无头浏览器子进程，2 vCPU/4 GiB 建议 `1`） |
| `WORKER_JOB_TIMEOUT_SECONDS` | `900` | 单任务超时秒数（兼作 BYOK 密文 TTL） |
| `WORKER_TASK_TTL_SECONDS` | `1800` | 任务记录保留时长秒数 |
| `WORKER_IMPORT_DIR` / `WORKER_DOWNLOAD_DIR` | `temp/imports` / `downloads` | 任务临时文件与产物目录（均已 gitignore） |

### 5.3 真浏览器多视口实测方法（375px / 1280px）

jsdom 不执行 CSS 媒体查询；涉及响应式布局或视觉断点改动时，使用宿主机无头 Edge + CDP 实测：
1. 启动后端（`:8000`）与前端（`:5173`）；
2. 启动无头浏览器：`msedge --headless=new --remote-debugging-port=9222 --user-data-dir=<临时目录>`；
3. 使用 Node 原生 `WebSocket` 连接 CDP，通过 `Emulation.setDeviceMetricsOverride` 切换 `375×812` 与 `1280×900`（以及 `1440×900` 侧栏档），核查 `document.documentElement.scrollWidth <= innerWidth`、元素未出屏与关键交互。

---

## 6. 生产部署与运维要点（`docker-compose.prod.yml`）

生产编排包含 6 个容器：`db`（MySQL 8）、`redis`（开启 AOF）、`web`（Uvicorn，挂载 `backend` 网络别名并安装 Chromium 支撑单份同步导出）、`worker-ocr`、`worker-pdf`（安装 Chromium + `fonts-noto-cjk`）、`frontend`（Nginx 静态托管与 `/api/` 反代）。

核心运维注意事项：
- **时区口径**：应用容器统一设置 `TZ: Asia/Shanghai`（镜像显式安装 `tzdata`），`db` 保持 UTC，与库内 naive UTC 写入一致（`app/core/datetime_display.py`）。
- **卷权限**：`task-temp`（`/app/temp`）与 `task-downloads`（`/app/downloads`）由 `appuser`（uid `10001`）读写；新卷自动继承，老卷升级须手工 `chown -R 10001:10001 /app/temp /app/downloads`。
- **Worker 行为**：Worker 禁用 HTTP 健康检查（不监听 8000），停机宽限 10 秒；重启时未完成任务会收敛为 `TASK_LOST`，不会伪造成功。
- **队列观测**：暂未接入指标系统，可通过 `docker compose -f docker-compose.prod.yml exec redis redis-cli zcard arq:queue:ocr` / `arq:queue:pdf` 观察积压。
- **单机限制**：导出产物落本地卷，暂不支持多机部署；变更 `JWT_SECRET_KEY` 会使在途任务的 BYOK 密文失效，需避开任务高峰操作。
- **组织初始化**：建校通过运维脚本 `uv run python -m scripts.seed_organization --code <CODE> --name "<名称>"` 执行。

---

## 7. 分支协作与文档规范

- `master` 为主干分支，通过 PR 合入并由 GitHub Actions CI 验收，不直接推送或强推 `master`。
- 为避免频繁触发 ~8–10 分钟的串行 CI，同一开发轨的相关改动建议在同一分支连续提交、统一开 PR 验收；合并后清理分支。
- 文本文件统一使用 **UTF-8 无 BOM**（含中文的 `.ps1` 脚本除外，Windows PowerShell 5.1 需 UTF-8 with BOM）。
- 前端视觉与交互细节规范以 [`FRONTEND_DESIGN.md`](FRONTEND_DESIGN.md) 为准，本文件不重复定义。
