# AICD — AI 赋能职业发展和面试指导平台

[English Edition (README.md)](README.md)

面向高校人工智能及相关专业师生与学校管理者的前后端分离职业成长平台，覆盖学生能力档案、A4 简历编辑与 AI 润色、外部 PDF 简历导入、岗位库与可解释人岗匹配、标准化能力测评、文本/语音模拟面试以及教师端学情分析看板。

> **当前阶段：Beta 测试阶段**
> MVP 核心功能（7 个业务模块、23 张数据表、28 个 Alembic 迁移修订、34 份 ADR）已完成交付并经过本地 Windows 与生产 Docker 环境验证。现阶段工作重心为真实用户试用、缺陷修复、体验打磨与安全加固，距离正式发布（v1.0）仍有明确的已知限制与收口事项，详见 [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md)。

---

## 当前可用功能（Beta）

| 模块 | 主要能力 | 可见角色 |
|---|---|---|
| **工作台 (`/dashboard`)** | 按角色展示概览统计与模块入口；未加入班级的学生顶部显示「加入班级」邀请码入口 | 全部登录角色 |
| **简历工作台 (`/resume`)** | 多份档案管理（最多 20 份）、六组档案数据、A4 实时预览与纸面就地编辑、纯模板生成、版本历史与结构差异对比、按岗位定制、BYOK AI 润色、外部 PDF 导入（文字层 + 本地 RapidOCR 兜底）、导出前隐私检查、PDF 导出、回收站 | 全部登录角色 |
| **岗位库 (`/jobs`)** | 岗位录入、草稿/待审/上架审核流、回收站、BYOK JD 技能提取、可解释人岗匹配与逐条要求状态 | 全部登录角色 |
| **能力测评 (`/assessment`)** | 50 题标准化题库（`v2`，5 项技能）、规则判分、能力画像标签（已验证/待验证/待提升）、AI 或模板能力概述 | 全部登录角色 |
| **模拟面试 (`/interviews`)** | 文本回合制模拟面试、录音转写回合制语音面试（浏览器录音直连转写，不上传/不留存音频），AI 不可用时可见降级 | 全部登录角色 |
| **学情看板 (`/teacher`)** | 班级能力标签分布与岗位技能覆盖率只读看板（不含隐私与简历正文）、可下载简历清单、单份 PDF 导出与异步批量 ZIP 下载（含审计） | `teacher`、`school_admin`、`platform_admin` |
| **组织管理 (`/organization`)** | 组织概览、成员列表与角色管理、可撤销邀请码及兑换追踪、不可变审计日志 | `teacher`、`school_admin`、`platform_admin` |

---

## 本地快速启动（Windows）

前置条件（只需安装一次）：
- [Node.js](https://nodejs.org/zh-cn) 22 及以上（自带 `npm`）
- [uv](https://docs.astral.sh/uv/)（Python 3.13 包管理工具）
- 本机 MySQL 8.0+ 已启动（默认端口 `3306`）
- 初始化业务库与测试库（只需建一次）：

```sql
CREATE DATABASE IF NOT EXISTS resume_mvp_dev  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE IF NOT EXISTS resume_mvp_test CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

1. 复制环境配置模板并填写 `.env` 中的 `DATABASE_URL`：

```powershell
Copy-Item .env.example .env
```

2. **一键启动（推荐，Windows 下无需管理员权限）**：
   双击项目根目录的 `start.bat`（或在 PowerShell 中运行 `powershell -NoProfile -ExecutionPolicy Bypass -File .\start-local.ps1`）。

   脚本会自动检查依赖、执行 `uv run alembic upgrade head` 同步表结构、启动后端（`:8000`）与前端（`:5173`），健康检查通过后自动打开浏览器。
   - **本地无需安装 Redis（`ADR-034`）**：`development` 环境下未配置 `REDIS_URL` 时，PDF 导入与批量导出自动走进程内内存运行时，前端交互与生产一致（202 + 轮询）。

3. **手动启动（Windows / macOS / Linux）**：

```powershell
# 后端（alembic/env.py 只读进程环境变量，迁移前需先导出 DATABASE_URL）
uv venv --python 3.13
uv sync
$env:DATABASE_URL = (Get-Content .env | Where-Object { $_ -match '^DATABASE_URL=' }) -replace '^DATABASE_URL=', ''
uv run alembic upgrade head
uv run uvicorn app.main:app --reload

# 前端（另开终端）
cd frontend
npm install
npm run dev
```

| 入口 | 本地地址 |
|---|---|
| Web 界面 | http://localhost:5173 |
| 后端健康检查 | http://127.0.0.1:8000/api/v1/health |
| OpenAPI 文档 | http://127.0.0.1:8000/docs |

---

## Beta 测试指南

### 获取与进入测试版本
- **本地试用**：按上方「本地快速启动」拉起服务，可在界面直接注册学生账号体验主链路。
- **局域网 / 云端 Beta 测试**：请向项目负责人获取测试地址以及教师/管理员账号或班级邀请码（出于公开仓库安全要求，仓库文档不登载测试口令与邀请码）。

### AI 功能使用方式（BYOK）
所有 AI 能力均采用 **BYOK（用户自带密钥）** 模式（`ADR-009`）：
1. 点击顶栏右侧 **「账户」→「设置」→「AI 密钥」**，填入你自己的 DeepSeek API Key；
2. 密钥仅存于当前标签页的浏览器 `sessionStorage`（关闭标签页即清除），且仅向白名单端点发送（`frontend/src/api/client.ts`），服务端不落明文库、不写日志；
3. **不填密钥时的预期行为**：模板生成简历、档案编辑、岗位浏览、能力测评答题与导出均可正常使用；依赖 AI 的功能会明确提示配置密钥，或在能力概述/面试等场景中以可见方式降级为本地模板。

### 已知限制与预期行为
- **编辑与保存**：A4 纸面支持点击就地编辑，改动先保存在页面草稿中，需点击 **「保存修改」** 才写入数据库。
- **一页 A4 约束**：内容超出单页时不会截断或强行缩字，预览区会出现虚线预警提示，导出 PDF 时自动自然分页并避免段落被腰斩。
- **能力测评长度**：当前 `v2` 题库一次测评包含全部 50 道题（按技能抽样与难度分层规划在 Beta 之后）。
- **语音模拟面试**：采用「录音 → 浏览器直连转写 → 文本提交」回合制，不是实时电话/WebRTC 通话；音频转写后即丢弃，不支持录音回放。
- **浏览器与设备**：已支持桌面（1280px+）与移动端（375px+）响应式界面；Safari / iOS 的录音兼容性矩阵仍在 Beta 实测清单中。
- **教师确认技能**：后端端点（`POST /teacher/skills/confirm`）已实现，前端独立操作界面尚未开发。

### 如何反馈问题与提交复现步骤
发现缺陷或体验卡点时，请按以下要素提交反馈（完整缺陷模板见 [docs/TESTING.md](docs/TESTING.md)）：
1. **角色与环境**：登录角色（学生/教师/学校管理员）、浏览器及版本、设备或视口宽度（如手机 375px / 电脑 1280px）；
2. **复现步骤**：所在页面与具体操作顺序；
3. **预期结果 vs 实际结果**：附上界面截图与完整提示文案；
4. **辅助定位信息**：接口报错响应中的 `request_id`（如有），以及是否已配置 AI 密钥。

---

## 生产环境部署（Docker Compose）

仓库提供生产编排 `docker-compose.prod.yml`（6 个容器：`db`、`redis`、`web`、`worker-ocr`、`worker-pdf`、`frontend`），已在 Ubuntu 22.04 云主机实机验证（`ADR-008`）。完整环境变量说明、Redis/ARQ 队列与运维细节见 [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md)。

### 1. 准备 `.env`（缺项启动即失败）
生产环境必须显式配置：
- `MYSQL_PASSWORD`、`MYSQL_DATABASE`（可选 `MYSQL_USER`）
- `JWT_SECRET_KEY`（至少 32 位强随机字符串，可用 `openssl rand -hex 32` 生成）
- `PUBLIC_ORIGIN`（对外访问域名，如 `https://career.example.com`）
- 小内存主机（如 2 vCPU / 4 GiB）建议设置 `WORKER_PDF_MAX_JOBS=1`、`WORKER_OCR_MAX_JOBS=2`；构建镜像慢时可按需配置 `APT_MIRROR`（默认官方源 `deb.debian.org`）。

### 2. 构建并启动

```bash
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml ps
```

### 3. 卷权限：`task-temp` / `task-downloads`
新建命名卷会自动继承镜像中 `appuser`（uid `10001`）的属主；若从历史 root 属主的老卷升级，请手工赋权一次：

```bash
docker compose -f docker-compose.prod.yml run --rm --no-deps --user root web \
  sh -c "chown -R 10001:10001 /app/temp /app/downloads"
```

### 4. 部署验收

```bash
curl -fsS http://127.0.0.1/api/v1/health
docker compose -f docker-compose.prod.yml exec redis redis-cli ping
docker compose -f docker-compose.prod.yml exec web sh -c 'command -v chromium'
docker compose -f docker-compose.prod.yml exec worker-pdf sh -c 'command -v chromium'
```

> 严禁提交真实 `.env`、密钥、数据库备份或测试口令。建校与管理员初始化一律通过运维脚本（如 `scripts/seed_organization.py`）执行，不开放自助建校 HTTP 接口。

---

## 文档总入口

每项事实遵循「单一权威来源」原则，按治理优先级排列：

| 文档 | 唯一职责 |
|---|---|
| [AGENTS.md](AGENTS.md) | Agent 身份、权限边界、信息优先级与高效开发协作章程 |
| [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md) | 当前真实实现状态、验证证据、Beta 已知问题与技术债 |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Beta 阶段优先级、v1.0 路线图与退出条件 |
| [docs/adr/](docs/adr/README.md) | 架构决策记录（ADR-001 至 ADR-034） |
| [docs/PRD.md](docs/PRD.md) | 产品目标、用户角色、功能需求与 AI 治理规范 |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | 实际技术栈、目录结构、本地/生产运行方式与安全设计 |
| [docs/API.md](docs/API.md) | 当前真实 REST API 契约、响应信封、错误码与权限矩阵 |
| [docs/DATABASE.md](docs/DATABASE.md) | 当前 23 张数据表结构、状态约束与 Alembic 迁移原则 |
| [docs/TESTING.md](docs/TESTING.md) | 测试体系、分层验证命令、缺陷反馈模板与发布质量门槛 |
| [docs/FRONTEND_DESIGN.md](docs/FRONTEND_DESIGN.md) | 前端设计与交互规范及机械门禁口径 |
| [docs/MVP_SCOPE.md](docs/MVP_SCOPE.md) | Phase 1 历史范围基线（已完成，仅作追溯，不再限制当前开发） |
| [docs/archive/](docs/archive/) | 已归档的早期开发日志、交接快照与原始产品设想文档 |

## 声明

> 本项目在人类负责人监督下由 AI 辅助开发与维护。
