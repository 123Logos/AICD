"""可选组织身份注册、两级审批流与系统管理员引导集成测试（ADR-035）。

覆盖任务四的全部验收场景：
1. 普通注册：不选择身份完全沿用原逻辑；
2. 教师/学生注册：情况 A（名称与组织码匹配直接生效）、情况 B（组织码存在但名称不一致，
   严格以组织码确定目标组织进入审批队列，绝不按组织名称改找其他组织）、情况 C（组织码不存在禁止提交）；
3. 待审核账号限制：用户名/邮箱/手机号登录均返回明确待审核提示、禁止直接持 JWT 绕过 API、
   重复注册不创建重复用户或申请；
4. 组织管理员审批：通过后正式建立成员关系并激活登录、拒绝后无成员关系且登录展示明确拒绝原因、
   跨组织及非管理员越权审批一律 403；
5. 组织注册：提交待系统管理员审批、审批前不可登录、系统管理员审批通过后组织生效且申请人成为
   `school_admin`、普通组织管理员与普通用户不得执行系统级审批；
6. 初始系统管理员账户：幂等创建 `admin123`、安全哈希入库、重复初始化不重置密码、首次改密清零标记、
   生产环境不回落硬编码默认口令。
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import Settings
from app.core.error_messages import ErrorMessage
from app.core.security import create_access_token, verify_password
from app.repositories.user_repository import UserRepository, get_engine, session_scope
from app.services.system_admin_service import ensure_initial_system_admin
from tests.accounts import PASSWORD, create_organization, join, login, me, register

API = "/api/v1"
REGISTER_URL = f"{API}/auth/register"
LOGIN_URL = f"{API}/auth/login"
ME_URL = f"{API}/auth/me"
PASSWORD_URL = f"{API}/auth/password"


def _seed_system_admin(
    username: str = "admin123",
    password: str = "12345678",
    environment: str = "development",
) -> bool:
    settings = Settings(
        environment=environment,
        initial_system_admin_username=username,
        initial_system_admin_password=password if environment == "production" else None,
    )
    with session_scope() as session:
        return ensure_initial_system_admin(UserRepository(session), settings)


def _login_headers(client: TestClient, identifier: str, password: str = PASSWORD) -> dict[str, str]:
    response = client.post(LOGIN_URL, json={"identifier": identifier, "password": password})
    assert response.status_code == 200, response.text
    token = response.json()["data"]["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _table_count(table: str) -> int:
    with get_engine().connect() as connection:
        return int(connection.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one())


# ------------------------------ 1. 普通注册 ------------------------------


def test_plain_registration_preserves_original_behavior(client: TestClient) -> None:
    response = register(client, "plain_user01", email="plain01@example.com")
    assert response.status_code == 201, response.text
    data = response.json()["data"]
    assert data["approval_required"] is False
    assert data["account_status"] == "active"
    assert "role" not in data

    profile = me(client, "plain_user01")
    assert profile["role"] == "student"
    assert profile["organization"] is None
    assert profile["must_change_password"] is False


# ------------------------ 2. 教师与学生注册（A/B/C） ------------------------


def test_teacher_and_student_direct_registration_when_org_matches(client: TestClient) -> None:
    org_id = create_organization("AI2026", "示例大学")

    teacher_resp = client.post(
        REGISTER_URL,
        json={
            "username": "direct_teacher",
            "password": PASSWORD,
            "identity": "teacher",
            "organization_name": "示例大学",
            "organization_code": "ai2026",  # 大小写归一
        },
    )
    assert teacher_resp.status_code == 201, teacher_resp.text
    assert teacher_resp.json()["data"]["approval_required"] is False
    assert teacher_resp.json()["data"]["organization"]["id"] == org_id

    teacher_me = me(client, "direct_teacher")
    assert teacher_me["role"] == "teacher"
    assert teacher_me["organization"]["id"] == org_id
    assert "org:member:read" in teacher_me["permissions"]
    assert "system:org:approve" not in teacher_me["permissions"]

    student_resp = client.post(
        REGISTER_URL,
        json={
            "username": "direct_student",
            "password": PASSWORD,
            "identity": "student",
            "organization_name": "示例大学",
            "organization_code": "AI2026",
        },
    )
    assert student_resp.status_code == 201, student_resp.text
    assert student_resp.json()["data"]["approval_required"] is False
    student_me = me(client, "direct_student")
    assert student_me["role"] == "student"
    assert student_me["organization"]["id"] == org_id
    assert "org:member:read" not in student_me["permissions"]


def test_mismatched_org_name_routes_strictly_by_org_code_and_blocks_login(
    client: TestClient,
) -> None:
    """情况 B：即使填写的组织名称恰好等于另一个组织的名字，审批对象仍必须唯一由组织码决定。"""
    org_a_id = create_organization("CODE_A", "甲大学")
    org_b_id = create_organization("CODE_B", "乙大学")
    admin_a_headers = join(client, "admin_a", organization_id=org_a_id, role="school_admin")
    admin_b_headers = join(client, "admin_b", organization_id=org_b_id, role="school_admin")

    response = client.post(
        REGISTER_URL,
        json={
            "username": "pending_teacher",
            "password": PASSWORD,
            "email": "pending_t@example.com",
            "phone": "13800001111",
            "identity": "teacher",
            "organization_code": "CODE_A",
            # 故意填写乙大学的名字：必须发给 CODE_A（甲大学），绝不能发给乙大学！
            "organization_name": "乙大学",
        },
    )
    assert response.status_code == 201, response.text
    data = response.json()["data"]
    assert data["approval_required"] is True
    assert data["account_status"] == "pending_org_approval"
    pending_user_id = data["user"]["id"]

    # 审批前不得建立成员关系。
    with get_engine().connect() as connection:
        member_count = connection.execute(
            text("SELECT COUNT(*) FROM organization_members WHERE user_id = :uid"),
            {"uid": pending_user_id},
        ).scalar_one()
    assert int(member_count) == 0

    # 使用用户名 / 邮箱 / 手机号登录均返回明确待审核提示。
    for identifier in ("pending_teacher", "pending_t@example.com", "13800001111"):
        blocked = client.post(LOGIN_URL, json={"identifier": identifier, "password": PASSWORD})
        assert blocked.status_code == 403, f"{identifier}: {blocked.text}"
        assert blocked.json()["error"]["message"] == ErrorMessage.ACCOUNT_PENDING_ORG_LOGIN

    # 密码错误仍然返回 401，不泄露账号状态。
    wrong_pwd = client.post(
        LOGIN_URL, json={"identifier": "pending_teacher", "password": "Wrong!12"}
    )
    assert wrong_pwd.status_code == 401

    # 即使伪造/持有有效签名 JWT，待审核账号也不能直接调受保护 API 绕过限制。
    forged = create_access_token(pending_user_id)
    bypass = client.get(ME_URL, headers={"Authorization": f"Bearer {forged}"})
    assert bypass.status_code == 401, bypass.text

    # 相同用户名 / 邮箱 / 手机号重复注册：提示等待审核，且不产生重复用户或申请。
    users_before = _table_count("users")
    apps_before = _table_count("organization_membership_applications")
    for dup_payload in (
        {"username": "pending_teacher", "password": PASSWORD},
        {"username": "another_u1", "password": PASSWORD, "email": "pending_t@example.com"},
        {"username": "another_u2", "password": PASSWORD, "phone": "13800001111"},
    ):
        dup = client.post(REGISTER_URL, json=dup_payload)
        assert dup.status_code == 409, dup.text
        assert dup.json()["error"]["message"] == ErrorMessage.ACCOUNT_PENDING_ORG_DUPLICATE
    assert _table_count("users") == users_before
    assert _table_count("organization_membership_applications") == apps_before

    # 申请只出现在甲大学（CODE_A），绝不出现在乙大学（CODE_B）！
    apps_a = client.get(f"{API}/organizations/{org_a_id}/applications", headers=admin_a_headers)
    assert apps_a.status_code == 200, apps_a.text
    items_a = apps_a.json()["data"]["items"]
    assert len(items_a) == 1
    assert items_a[0]["username"] == "pending_teacher"
    assert items_a[0]["submitted_organization_name"] == "乙大学"
    assert items_a[0]["submitted_organization_code"] == "CODE_A"
    assert items_a[0]["requested_role"] == "teacher"
    app_id = items_a[0]["id"]

    apps_b = client.get(f"{API}/organizations/{org_b_id}/applications", headers=admin_b_headers)
    assert apps_b.status_code == 200, apps_b.text
    assert apps_b.json()["data"]["items"] == []

    # 乙大学管理员不能跨组织审批甲大学的申请。
    cross = client.post(
        f"{API}/organizations/{org_a_id}/applications/{app_id}/approve",
        json={},
        headers=admin_b_headers,
    )
    assert cross.status_code == 403, cross.text
    cross_via_own_url = client.post(
        f"{API}/organizations/{org_b_id}/applications/{app_id}/approve",
        json={},
        headers=admin_b_headers,
    )
    assert cross_via_own_url.status_code == 403, cross_via_own_url.text

    # 甲大学管理员审批通过 → 账号激活并正式成为甲大学教师。
    approved = client.post(
        f"{API}/organizations/{org_a_id}/applications/{app_id}/approve",
        json={"review_note": "核实为本校教师"},
        headers=admin_a_headers,
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["data"]["status"] == "approved"

    now_me = me(client, "pending_teacher")
    assert now_me["role"] == "teacher"
    assert now_me["organization"]["id"] == org_a_id
    assert "org:member:read" in now_me["permissions"]


def test_nonexistent_org_code_is_blocked_and_creates_nothing(client: TestClient) -> None:
    """情况 C：组织码不存在禁止提交，即使组织名称匹配已有组织也不创建用户或申请。"""
    create_organization("REAL01", "真实大学")
    users_before = _table_count("users")

    response = client.post(
        REGISTER_URL,
        json={
            "username": "ghost_student",
            "password": PASSWORD,
            "identity": "student",
            "organization_name": "真实大学",
            "organization_code": "NO_SUCH_CODE",
        },
    )
    assert response.status_code == 400, response.text
    assert response.json()["error"]["message"] == ErrorMessage.ORGANIZATION_CODE_NOT_FOUND
    assert _table_count("users") == users_before
    assert _table_count("organization_membership_applications") == 0


def test_org_admin_rejects_membership_application(client: TestClient) -> None:
    org_id = create_organization("REJ01", "示例学院")
    admin_headers = join(client, "rej_admin", organization_id=org_id, role="school_admin")
    teacher_headers = join(client, "rej_teacher", organization_id=org_id, role="teacher")

    created = client.post(
        REGISTER_URL,
        json={
            "username": "rejected_student",
            "password": PASSWORD,
            "identity": "student",
            "organization_code": "REJ01",
            "organization_name": "写错的学院名",
        },
    )
    assert created.status_code == 201, created.text
    user_id = created.json()["data"]["user"]["id"]

    # 普通教师不能审批申请。
    apps = client.get(f"{API}/organizations/{org_id}/applications", headers=admin_headers)
    app_id = apps.json()["data"]["items"][0]["id"]
    teacher_try = client.post(
        f"{API}/organizations/{org_id}/applications/{app_id}/reject",
        json={"review_note": "越权"},
        headers=teacher_headers,
    )
    assert teacher_try.status_code == 403, teacher_try.text

    # 组织管理员拒绝。
    rejected = client.post(
        f"{API}/organizations/{org_id}/applications/{app_id}/reject",
        json={"review_note": "非本院在册学生"},
        headers=admin_headers,
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["data"]["status"] == "rejected"

    # 不获得组织成员关系，登录返回明确拒绝信息。
    with get_engine().connect() as connection:
        member_count = connection.execute(
            text("SELECT COUNT(*) FROM organization_members WHERE user_id = :uid"),
            {"uid": user_id},
        ).scalar_one()
    assert int(member_count) == 0

    login_attempt = client.post(
        LOGIN_URL, json={"identifier": "rejected_student", "password": PASSWORD}
    )
    assert login_attempt.status_code == 403, login_attempt.text
    assert "非本院在册学生" in login_attempt.json()["error"]["message"]


# ------------------------ 3. 组织注册与系统管理员审批 ------------------------


def test_organization_registration_approval_flow_and_role_isolation(client: TestClient) -> None:
    assert _seed_system_admin() is True
    sys_headers = _login_headers(client, "admin123", "12345678")

    # 另一个已存在的组织管理员（用于校验组织管理员不得执行系统级审批）。
    existing_org_id = create_organization("OLD01", "既有大学")
    school_admin_headers = join(
        client, "old_school_admin", organization_id=existing_org_id, role="school_admin"
    )
    normal_user_headers = login(client, "normal_u1") if False else None
    assert register(client, "normal_u1").status_code == 201
    normal_user_headers = login(client, "normal_u1")

    # 提交组织注册申请。
    created = client.post(
        REGISTER_URL,
        json={
            "username": "new_org_owner",
            "password": PASSWORD,
            "email": "owner@newuni.edu.cn",
            "phone": "13900002222",
            "identity": "organization",
            "organization_name": "未来科技大学",
            "organization_code": "FUTURE2026",
            "organization_kind": "school",
        },
    )
    assert created.status_code == 201, created.text
    data = created.json()["data"]
    assert data["approval_required"] is True
    assert data["account_status"] == "pending_system_approval"
    applicant_id = data["user"]["id"]

    # 审批前组织尚未生效。
    with get_engine().connect() as connection:
        org_count = connection.execute(
            text("SELECT COUNT(*) FROM organizations WHERE code = 'FUTURE2026'")
        ).scalar_one()
    assert int(org_count) == 0

    # 审批前登录被拦截（用户名/邮箱/手机号）。
    for identifier in ("new_org_owner", "owner@newuni.edu.cn", "13900002222"):
        blocked = client.post(LOGIN_URL, json={"identifier": identifier, "password": PASSWORD})
        assert blocked.status_code == 403, blocked.text
        assert blocked.json()["error"]["message"] == ErrorMessage.ACCOUNT_PENDING_SYSTEM_LOGIN

    # 重复注册同一账号/邮箱/手机号不重复创建。
    dup = client.post(
        REGISTER_URL,
        json={
            "username": "new_org_owner",
            "password": PASSWORD,
            "identity": "organization",
            "organization_name": "未来科技大学",
            "organization_code": "OTHER99",
        },
    )
    assert dup.status_code == 409, dup.text
    assert dup.json()["error"]["message"] == ErrorMessage.ACCOUNT_PENDING_SYSTEM_DUPLICATE
    assert _table_count("organization_registration_applications") == 1

    # 同一待审组织码也不允许重复申请。
    dup_code = client.post(
        REGISTER_URL,
        json={
            "username": "second_owner",
            "password": PASSWORD,
            "identity": "organization",
            "organization_name": "冒名大学",
            "organization_code": "future2026",
        },
    )
    assert dup_code.status_code == 400, dup_code.text
    assert dup_code.json()["error"]["message"] == ErrorMessage.ORGANIZATION_CODE_PENDING

    # 组织管理员与普通用户均无权访问或审批系统级组织注册队列。
    for forbidden_headers in (school_admin_headers, normal_user_headers):
        assert (
            client.get(
                f"{API}/system/organization-applications", headers=forbidden_headers
            ).status_code
            == 403
        )

    # 系统管理员查看并审批通过。
    listed = client.get(f"{API}/system/organization-applications", headers=sys_headers)
    assert listed.status_code == 200, listed.text
    items = listed.json()["data"]["items"]
    assert len(items) == 1
    app_id = items[0]["id"]
    assert items[0]["organization_code"] == "FUTURE2026"
    assert items[0]["applicant_username"] == "new_org_owner"

    # 组织管理员尝试越权审批该条申请 → 403。
    assert (
        client.post(
            f"{API}/system/organization-applications/{app_id}/approve",
            json={},
            headers=school_admin_headers,
        ).status_code
        == 403
    )

    approved = client.post(
        f"{API}/system/organization-applications/{app_id}/approve",
        json={"review_note": "资质核验通过"},
        headers=sys_headers,
    )
    assert approved.status_code == 200, approved.text
    created_org_id = approved.json()["data"]["organization_id"]
    assert created_org_id

    # 审批通过后：申请人可以正常登录，拥有新组织的 school_admin 权限，但仍没有系统管理员权限。
    owner_me = me(client, "new_org_owner")
    assert owner_me["user"]["id"] == applicant_id
    assert owner_me["role"] == "school_admin"
    assert owner_me["organization"]["id"] == created_org_id
    assert owner_me["organization"]["code"] == "FUTURE2026"
    assert "org:application:review" in owner_me["permissions"]
    assert "system:org:approve" not in owner_me["permissions"]

    # 新组织管理员不能通过改角色给自己授予 system_admin。
    owner_headers = login(client, "new_org_owner")
    grant_sys = client.patch(
        f"{API}/organizations/{created_org_id}/members/{applicant_id}",
        json={"role": "system_admin"},
        headers=owner_headers,
    )
    assert grant_sys.status_code == 422, grant_sys.text


def test_system_admin_rejects_organization_registration(client: TestClient) -> None:
    assert _seed_system_admin() is True
    sys_headers = _login_headers(client, "admin123", "12345678")

    created = client.post(
        REGISTER_URL,
        json={
            "username": "bad_org_owner",
            "password": PASSWORD,
            "identity": "organization",
            "organization_name": "无效机构",
            "organization_code": "BADORG01",
            "organization_kind": "company",
        },
    )
    assert created.status_code == 201, created.text

    listed = client.get(f"{API}/system/organization-applications", headers=sys_headers)
    app_id = listed.json()["data"]["items"][0]["id"]

    rejected = client.post(
        f"{API}/system/organization-applications/{app_id}/reject",
        json={"review_note": "组织信息不完整"},
        headers=sys_headers,
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["data"]["status"] == "rejected"

    with get_engine().connect() as connection:
        org_count = connection.execute(
            text("SELECT COUNT(*) FROM organizations WHERE code = 'BADORG01'")
        ).scalar_one()
    assert int(org_count) == 0

    blocked = client.post(LOGIN_URL, json={"identifier": "bad_org_owner", "password": PASSWORD})
    assert blocked.status_code == 403, blocked.text
    assert "组织信息不完整" in blocked.json()["error"]["message"]


# ------------------------ 4. 初始系统管理员账户 ------------------------


def test_initial_system_admin_is_idempotent_hashed_and_requires_password_change(
    client: TestClient,
) -> None:
    assert _seed_system_admin() is True
    # 重复初始化：幂等，不重复创建。
    assert _seed_system_admin() is False
    assert _table_count("users") == 1

    # 数据库中保存的是 bcrypt 哈希，非明文。
    with get_engine().connect() as connection:
        row = connection.execute(
            text(
                "SELECT password_hash, is_system_admin, must_change_password "
                "FROM users WHERE username = 'admin123'"
            )
        ).one()
    assert row.password_hash.startswith("$2b$")
    assert row.password_hash != "12345678"
    assert verify_password("12345678", row.password_hash)
    assert bool(row.is_system_admin) is True
    assert bool(row.must_change_password) is True

    # 首次登录返回 must_change_password=True 且 role=system_admin。
    headers = _login_headers(client, "admin123", "12345678")
    current = client.get(ME_URL, headers=headers)
    assert current.status_code == 200, current.text
    me_data = current.json()["data"]
    assert me_data["role"] == "system_admin"
    assert me_data["must_change_password"] is True
    assert "system:org:approve" in me_data["permissions"]

    # 修改初始密码后，must_change_password 清零；再次初始化绝不重置新密码。
    changed = client.post(
        PASSWORD_URL,
        json={"current_password": "12345678", "new_password": "NewAdminPassword!2026"},
        headers=headers,
    )
    assert changed.status_code == 204, changed.text
    assert _seed_system_admin() is False

    # 旧密码已失效，新密码生效且 must_change_password 为 False。
    old_login = client.post(LOGIN_URL, json={"identifier": "admin123", "password": "12345678"})
    assert old_login.status_code == 401
    new_headers = _login_headers(client, "admin123", "NewAdminPassword!2026")
    after_me = client.get(ME_URL, headers=new_headers).json()["data"]
    assert after_me["must_change_password"] is False


def test_production_never_falls_back_to_default_system_admin_password() -> None:
    prod_without_pwd = Settings(
        environment="production",
        database_url="mysql+pymysql://test",
        redis_url="redis://127.0.0.1:6379/0",
        jwt_secret_key="production-secret-key-with-at-least-32-chars",
        initial_system_admin_password=None,
    )
    assert prod_without_pwd.resolved_initial_system_admin_password() is None
    with session_scope() as session:
        assert ensure_initial_system_admin(UserRepository(session), prod_without_pwd) is False
    assert _table_count("users") == 0

    prod_with_pwd = Settings(
        environment="production",
        database_url="mysql+pymysql://test",
        redis_url="redis://127.0.0.1:6379/0",
        jwt_secret_key="production-secret-key-with-at-least-32-chars",
        initial_system_admin_password="InjectedProdPassword!99",
    )
    with session_scope() as session:
        assert ensure_initial_system_admin(UserRepository(session), prod_with_pwd) is True
    with get_engine().connect() as connection:
        stored_hash = connection.execute(
            text("SELECT password_hash FROM users WHERE username = 'admin123'")
        ).scalar_one()
    assert verify_password("InjectedProdPassword!99", stored_hash)
