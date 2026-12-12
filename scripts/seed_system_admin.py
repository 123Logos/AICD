"""幂等初始化系统管理员账号（ADR-035）。

用法：
    uv run python -m scripts.seed_system_admin
    uv run python scripts/seed_system_admin.py

行为：
- 若目标账号已存在：不做任何修改，不重置密码、不覆盖原有信息；
- 若目标账号不存在：在开发 / Beta 环境可使用内置初始值，生产环境须通过
  `INITIAL_SYSTEM_ADMIN_PASSWORD` 环境变量显式注入密码，绝不回落硬编码默认口令；
- 绝不在标准输出或日志中打印明文密码。
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import get_settings
from app.services.dependencies import bootstrap_initial_system_admin


def main() -> int:
    settings = get_settings()
    username = settings.initial_system_admin_username.strip().lower()
    created = bootstrap_initial_system_admin(settings)
    if created:
        print(f"已创建初始系统管理员账号：{username}（首次登录后请修改初始密码）。")
    else:
        print(f"初始系统管理员账号未创建（已存在或当前环境未配置初始密码）：{username}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
