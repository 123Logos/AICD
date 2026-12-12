"""认证业务逻辑：注册、登录、刷新、登出、改密、令牌换用户。

本层不接触 HTTP：错误以域异常抛出，由 API 层映射为状态码。

用户名归一（Phase 2 · D1，见 docs/adr/ADR-005）：
`register` / `login` 一进来就把用户名归一成 `strip().lower()`，其余逻辑只用归一后的值。
在此之前，大小写不敏感是 MySQL 的 `utf8mb4_0900_ai_ci` 隐式给的——
代码里没有一行表达这个意图，换排序规则就会静默翻转，且没有任何测试守护。
现在归一写在业务层，数据库里存的是小写，比较也是小写对小写，行为不再依赖 collation。

双 Token（Phase 2 · D2.1，ADR-005 方案 A-1）：
登录签发 access（15 分钟，无状态）+ refresh（7 天，落库可撤销）；
`refresh` 每次都**轮换**——旧记录立刻置 `revoked_at`，换发一对全新的令牌。
这样一条 refresh token 只能用一次，被截获后重放会在第二次直接 401。

**批次 B6 收口（`ADR-025`）后本文件的两处结构性变化**：

1. `register` 不再解析组织码、不再接受角色：注册就是「当散人」，一条 INSERT + 一条审计。
   角色只由邀请码在加入组织时给定（`ADR-023`）。旧的 `_resolve_organization`
   与两个组织码异常随「注册带码」入口一起删除（`ADR-025` §1.1）。
2. `login` 的入参是一个 `identifier`，按 `ADR-025` §2.3 的优先级解析：
   **用户名 > 邮箱 > 手机号**。用户名优先不是为了好看——存量库里可能真的有人叫 `a@b`，
   按形状先判邮箱会让这个人从上线那天起再也登不进来。
"""

import json
from dataclasses import dataclass
from datetime import datetime
from typing import NoReturn

from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.datetime_display import utc_now
from app.core.error_messages import ErrorMessage
from app.core.permissions import UserRole, permissions_for
from app.core.security import (
    REFRESH_TOKEN_TYPE,
    TokenError,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    refresh_token_expires_at,
    token_hash,
    verify_password,
)
from app.repositories.approval_repository import ApprovalRepository
from app.repositories.audit_log_repository import AuditAction, AuditLogRepository
from app.repositories.organization_repository import OrganizationRepository, normalize_code
from app.repositories.refresh_token_repository import RefreshToken, RefreshTokenRepository
from app.repositories.user_repository import AccountStatus, User, UserRepository
from app.schemas.auth import (
    ChangePasswordRequest,
    CurrentUserData,
    LoginRequest,
    OrganizationBrief,
    RegisterRequest,
    RegisterResponseData,
    TokenResponse,
    UserRead,
    normalize_phone,
)


class AuthError(Exception):
    """认证域错误基类。"""


class UsernameAlreadyExistsError(AuthError):
    """用户名已被占用。"""


class EmailAlreadyExistsError(AuthError):
    """邮箱已被占用。"""


class PhoneAlreadyExistsError(AuthError):
    """手机号已被占用（`ADR-025` §2.3）。与邮箱同档：三个登录标识都必须唯一。"""


class InvalidCredentialsError(AuthError):
    """标识不存在或口令错误（对外不区分，避免账号枚举）。"""


class InvalidTokenError(AuthError):
    """令牌无效、已过期、类型不符、已被撤销或指向不存在的用户。"""


class PasswordMismatchError(AuthError):
    """改密时「当前密码」不对（`ADR-025` §2.4）。

    与 `InvalidCredentialsError` 分开：改密发生在**已登录**状态下，
    此刻不存在账号枚举的问题，而「当前密码错了」和「登录失败」是两件需要
    不同下一步动作的事（前者重输一次，后者去登录）。
    """


class PasswordUnchangedError(AuthError):
    """新密码与旧密码相同（`ADR-025` §2.4）：「改密成功但没改」是最坏的一种成功。"""


class OrganizationCodeNotFoundError(AuthError):
    """教师/学生注册时填写的组织码不存在，禁止提交申请（ADR-035）。"""


class OrganizationCodeAlreadyExistsError(AuthError):
    """组织注册申请填写的组织码已被正式组织占用（ADR-035）。"""


class OrganizationCodePendingError(AuthError):
    """组织注册申请填写的组织码已有待审核申请（ADR-035）。"""


class AccountPendingOrgApprovalError(AuthError):
    """账号的组织身份申请正在等待组织管理员审批（ADR-035）。"""


class AccountPendingSystemApprovalError(AuthError):
    """账号的组织注册申请正在等待系统管理员审批（ADR-035）。"""


class AccountApplicationRejectedError(AuthError):
    """账号的注册申请已被管理员拒绝（ADR-035）。"""

    def __init__(self, review_note: str | None = None) -> None:
        self.review_note = review_note
        super().__init__(review_note or "application rejected")


@dataclass(frozen=True)
class CurrentUserContext:
    """一次请求里的「我是谁 + 我在哪个组织 + 我能做什么」。

    单独成型而不是塞进 `UserRead`：`user` 只来自 `users` 表，角色与组织来自
    `organization_members`——两种来源合成一个可校验的模型，`model_validate(orm_user)`
    就再也对不上了（`ADR-021` §2.6）。
    """

    user: UserRead
    role: UserRole
    organization: OrganizationBrief | None
    permissions: list[str]
    must_change_password: bool = False

    def to_response_data(self) -> CurrentUserData:
        return CurrentUserData(
            user=self.user,
            role=self.role,
            organization=self.organization,
            permissions=self.permissions,
            must_change_password=self.must_change_password,
        )


class AuthService:
    def __init__(
        self,
        repository: UserRepository,
        refresh_tokens: RefreshTokenRepository,
        organizations: OrganizationRepository,
        audit: AuditLogRepository,
        approvals: ApprovalRepository | None = None,
    ) -> None:
        self._repository = repository
        self._refresh_tokens = refresh_tokens
        self._organizations = organizations
        self._audit = audit
        self._approvals = approvals

    def register(self, payload: RegisterRequest, *, ip: str | None = None) -> RegisterResponseData:
        """注册（ADR-025 + ADR-035）：

        - `identity is None`：完全沿用原普通注册逻辑，直接创建普通活跃账号；
        - `identity in ('student', 'teacher')`：严格以组织码查找组织——
          不存在则拒绝提交；名称匹配直接注册并入组；名称不匹配则挂起账号并提交给组织码对应组织审批；
        - `identity == 'organization'`：创建待系统管理员审批的组织注册申请，审批前不可登录。
        """
        username = payload.username.strip().lower()
        self._check_existing_identifiers(username, payload.email, payload.phone)

        if payload.identity is None:
            return self._register_plain(payload, username=username, ip=ip)
        if payload.identity in ("student", "teacher"):
            return self._register_member_identity(payload, username=username, ip=ip)
        return self._register_organization_applicant(payload, username=username, ip=ip)

    def _check_existing_identifiers(
        self, username: str, email: str | None, phone: str | None
    ) -> None:
        """查重（用户名 / 邮箱 / 手机号）：若命中待审核账号，返回明确待审核提示且不重复创建。"""
        checks: list[tuple[User | None, type[AuthError], str]] = [
            (self._repository.get_by_username(username), UsernameAlreadyExistsError, username),
        ]
        if email is not None:
            checks.append((self._repository.get_by_email(email), EmailAlreadyExistsError, email))
        if phone is not None:
            checks.append((self._repository.get_by_phone(phone), PhoneAlreadyExistsError, phone))
        for existing, conflict_exc, value in checks:
            if existing is None:
                continue
            if existing.account_status == AccountStatus.PENDING_ORG_APPROVAL:
                raise AccountPendingOrgApprovalError(existing.username)
            if existing.account_status == AccountStatus.PENDING_SYSTEM_APPROVAL:
                raise AccountPendingSystemApprovalError(existing.username)
            raise conflict_exc(value)

    def _register_plain(
        self, payload: RegisterRequest, *, username: str, ip: str | None
    ) -> RegisterResponseData:
        password_hash = hash_password(payload.password)
        try:
            user = self._repository.create_user(
                username=username,
                password_hash=password_hash,
                email=payload.email,
                phone=payload.phone,
                account_status=AccountStatus.ACTIVE,
                commit=False,
            )
            self._audit.record(
                action=AuditAction.USER_REGISTER,
                actor_user_id=user.id,
                organization_id=None,
                target_type="user",
                target_id=user.id,
                detail='{"organization":null}',
                ip=ip,
            )
            self._repository.commit()
        except IntegrityError as error:
            self._raise_conflict(error)
        return RegisterResponseData(
            user=UserRead.model_validate(user),
            account_status=AccountStatus.ACTIVE,
            approval_required=False,
        )

    def _register_member_identity(
        self, payload: RegisterRequest, *, username: str, ip: str | None
    ) -> RegisterResponseData:
        assert payload.identity in ("student", "teacher")
        assert payload.organization_code is not None
        assert payload.organization_name is not None
        normalized_code = normalize_code(payload.organization_code)
        submitted_name = payload.organization_name.strip()

        # 核心规则：始终仅按组织码查找组织，绝不按填写的组织名称查找其他组织。
        organization = self._organizations.get_by_code(normalized_code)
        if organization is None:
            raise OrganizationCodeNotFoundError(normalized_code)

        password_hash = hash_password(payload.password)
        name_matches = organization.name.strip() == submitted_name
        if name_matches:
            try:
                user = self._repository.create_user(
                    username=username,
                    password_hash=password_hash,
                    email=payload.email,
                    phone=payload.phone,
                    account_status=AccountStatus.ACTIVE,
                    commit=False,
                )
                self._organizations.add_member(
                    organization_id=organization.id,
                    user_id=user.id,
                    role=payload.identity,
                )
                self._audit.record(
                    action=AuditAction.USER_REGISTER,
                    actor_user_id=user.id,
                    organization_id=organization.id,
                    target_type="user",
                    target_id=user.id,
                    detail=json.dumps(
                        {"organization": organization.code, "identity": payload.identity},
                        ensure_ascii=False,
                    ),
                    ip=ip,
                )
                self._audit.record(
                    action=AuditAction.MEMBER_JOIN,
                    actor_user_id=user.id,
                    organization_id=organization.id,
                    target_type="user",
                    target_id=user.id,
                    detail=json.dumps(
                        {"role": payload.identity, "source": "registration_direct"},
                        ensure_ascii=False,
                    ),
                    ip=ip,
                )
                self._repository.commit()
            except IntegrityError as error:
                self._raise_conflict(error)
            return RegisterResponseData(
                user=UserRead.model_validate(user),
                account_status=AccountStatus.ACTIVE,
                approval_required=False,
                organization=OrganizationBrief.model_validate(organization),
            )

        if self._approvals is None:
            raise RuntimeError("approval repository is required for pending applications")
        try:
            user = self._repository.create_user(
                username=username,
                password_hash=password_hash,
                email=payload.email,
                phone=payload.phone,
                account_status=AccountStatus.PENDING_ORG_APPROVAL,
                commit=False,
            )
            application = self._approvals.create_membership_application(
                user_id=user.id,
                organization_id=organization.id,
                requested_role=payload.identity,
                submitted_organization_code=normalized_code,
                submitted_organization_name=submitted_name,
            )
            self._audit.record(
                action=AuditAction.USER_REGISTER,
                actor_user_id=user.id,
                organization_id=organization.id,
                target_type="user",
                target_id=user.id,
                detail=json.dumps(
                    {
                        "organization": organization.code,
                        "identity": payload.identity,
                        "status": AccountStatus.PENDING_ORG_APPROVAL,
                    },
                    ensure_ascii=False,
                ),
                ip=ip,
            )
            self._audit.record(
                action=AuditAction.MEMBERSHIP_APPLICATION_CREATE,
                actor_user_id=user.id,
                organization_id=organization.id,
                target_type="membership_application",
                target_id=application.id,
                detail=json.dumps(
                    {
                        "requested_role": payload.identity,
                        "submitted_organization_name": submitted_name,
                    },
                    ensure_ascii=False,
                ),
                ip=ip,
            )
            self._repository.commit()
        except IntegrityError as error:
            self._raise_conflict(error)
        return RegisterResponseData(
            user=UserRead.model_validate(user),
            account_status=AccountStatus.PENDING_ORG_APPROVAL,
            approval_required=True,
            message=str(ErrorMessage.ACCOUNT_PENDING_ORG_LOGIN),
        )

    def _register_organization_applicant(
        self, payload: RegisterRequest, *, username: str, ip: str | None
    ) -> RegisterResponseData:
        assert payload.organization_code is not None
        assert payload.organization_name is not None
        if self._approvals is None:
            raise RuntimeError("approval repository is required for organization registration")
        normalized_code = normalize_code(payload.organization_code)
        submitted_name = payload.organization_name.strip()
        kind = payload.organization_kind or "school"

        if self._organizations.get_by_code(normalized_code) is not None:
            raise OrganizationCodeAlreadyExistsError(normalized_code)
        if (
            self._approvals.get_pending_organization_registration_by_code(normalized_code)
            is not None
        ):
            raise OrganizationCodePendingError(normalized_code)

        password_hash = hash_password(payload.password)
        try:
            user = self._repository.create_user(
                username=username,
                password_hash=password_hash,
                email=payload.email,
                phone=payload.phone,
                account_status=AccountStatus.PENDING_SYSTEM_APPROVAL,
                commit=False,
            )
            application = self._approvals.create_organization_registration(
                applicant_user_id=user.id,
                organization_name=submitted_name,
                organization_code=normalized_code,
                organization_kind=kind,
            )
            self._audit.record(
                action=AuditAction.USER_REGISTER,
                actor_user_id=user.id,
                organization_id=None,
                target_type="user",
                target_id=user.id,
                detail=json.dumps(
                    {
                        "identity": "organization",
                        "organization_code": normalized_code,
                        "status": AccountStatus.PENDING_SYSTEM_APPROVAL,
                    },
                    ensure_ascii=False,
                ),
                ip=ip,
            )
            self._audit.record(
                action=AuditAction.ORG_REGISTRATION_CREATE,
                actor_user_id=user.id,
                organization_id=None,
                target_type="org_registration",
                target_id=application.id,
                detail=json.dumps(
                    {
                        "organization_code": normalized_code,
                        "organization_name": submitted_name,
                        "organization_kind": kind,
                    },
                    ensure_ascii=False,
                ),
                ip=ip,
            )
            self._repository.commit()
        except IntegrityError as error:
            self._raise_conflict(error)
        return RegisterResponseData(
            user=UserRead.model_validate(user),
            account_status=AccountStatus.PENDING_SYSTEM_APPROVAL,
            approval_required=True,
            message=str(ErrorMessage.ACCOUNT_PENDING_SYSTEM_LOGIN),
        )

    def login(self, payload: LoginRequest, *, ip: str | None = None) -> TokenResponse:
        """三种标识共用一个入口（`ADR-025` §2.1–§2.3 + `ADR-035` 待审核拦截）。"""
        user = self._resolve_identifier(payload.identifier)
        if user is None or not verify_password(payload.password, user.password_hash):
            # 标识不存在与密码错误共用一句：两者对调用方是同一件事，
            # 而区分它们等于送出一个「这个账号存不存在」的探针。
            raise InvalidCredentialsError(payload.identifier)
        if user.account_status == AccountStatus.PENDING_ORG_APPROVAL:
            raise AccountPendingOrgApprovalError(user.username)
        if user.account_status == AccountStatus.PENDING_SYSTEM_APPROVAL:
            raise AccountPendingSystemApprovalError(user.username)
        if user.account_status == AccountStatus.REJECTED:
            raise AccountApplicationRejectedError(self._latest_rejection_note(user.id))
        self._audit.record(
            action=AuditAction.USER_LOGIN,
            actor_user_id=user.id,
            organization_id=self._organization_id_of(user.id),
            target_type="user",
            target_id=user.id,
            ip=ip,
        )
        # 登录本身没有别的业务写入，所以这一次提交只提交审计。
        self._repository.commit()
        return self._issue_token_pair(user.id)

    def _latest_rejection_note(self, user_id: str) -> str | None:
        if self._approvals is None:
            return None
        membership_app = self._approvals.get_latest_membership_application_for_user(user_id)
        if membership_app is not None and membership_app.review_note:
            return membership_app.review_note
        org_app = self._approvals.get_latest_organization_registration_for_user(user_id)
        if org_app is not None and org_app.review_note:
            return org_app.review_note
        return None

    def change_password(
        self,
        user_id: str,
        payload: ChangePasswordRequest,
        *,
        ip: str | None = None,
    ) -> int:
        """改密（`ADR-025` §2.4）：换哈希 + 撤销全部 refresh token + 写审计，一次提交。

        返回被撤销的会话条数（调用方用不上，但它是**测试能断言的事实**：
        「撤销真的发生了」不该只由「旧令牌 401」间接证明——那条链路里还有
        验签、轮换、过期三道闸，任何一道都能让测试在撤销没生效时照样变绿）。

        当前 access token 不会被主动作废（无状态 JWT 的既有契约，`ADR-004`），
        所以客户端拿到的下一件事是「改密成功 → 跳登录页 → 用新密码登录」。
        """
        user = self._repository.get_by_id(user_id)
        if user is None:
            # 令牌合法但用户已被删：与 `refresh` 同一口径（`InvalidTokenError` → 401）。
            raise InvalidTokenError("token subject does not exist")
        if not verify_password(payload.current_password, user.password_hash):
            raise PasswordMismatchError(user.id)
        if verify_password(payload.new_password, user.password_hash):
            raise PasswordUnchangedError(user.id)
        self._repository.update_password(user, hash_password(payload.new_password))
        revoked = self._refresh_tokens.revoke_all_for_user(user.id)
        self._audit.record(
            action=AuditAction.PASSWORD_CHANGE,
            actor_user_id=user.id,
            organization_id=self._organization_id_of(user.id),
            target_type="user",
            target_id=user.id,
            detail=f'{{"revoked_sessions":{revoked}}}',
            ip=ip,
        )
        self._repository.commit()
        return revoked

    def refresh(self, refresh_token: str) -> TokenResponse:
        """用 refresh token 换一对新令牌（旧 refresh 立即作废）。

        四道闸门缺一不可，且都统一抛 `InvalidTokenError`（→ 401）：
        1. 验签 + 过期 + 类型必须是 refresh（挡住拿 access token 来刷）；
        2. 库里必须有这个哈希（挡住自签 / 从别处伪造的合法 JWT）；
        3. 未被撤销（挡住「同一条 token 用第二次」的重放）；
        4. 主体用户仍存在（用户注销后令牌不该继续可用）。
        """
        now = utc_now()
        try:
            payload = decode_token(refresh_token, expected_type=REFRESH_TOKEN_TYPE)
        except TokenError as error:
            raise InvalidTokenError(str(error)) from error

        record = self._refresh_tokens.get_by_hash(token_hash(refresh_token))
        if record is None or record.revoked_at is not None:
            # 不区分「不存在」和「已撤销」：两者对调用方都是「重新登录」，
            # 差异化文案只会告诉攻击者「这条 token 曾经真实存在过」。
            raise InvalidTokenError("refresh token is unknown or already revoked")
        # JWT 的 exp 与库里的 expires_at 同源，这里再判一次是为了不依赖
        # 「PyJWT 一定先拒绝」这个隐含前提（时钟漂移、提前轮换都更稳妥）。
        if record.expires_at <= now:
            raise InvalidTokenError("refresh token has expired")

        user = self._repository.get_by_id(str(payload["sub"]))
        if user is None or user.account_status != AccountStatus.ACTIVE:
            raise InvalidTokenError("token subject does not exist or is inactive")
        # 记录里的 user_id 必须与令牌主体一致：防止「A 的 token + B 的 sub」这类
        # 签名合法但语义错位的组合（正常流程下不可能，但校验成本为零）。
        if record.user_id != user.id:
            raise InvalidTokenError("refresh token does not belong to the subject")

        return self._rotate_token_pair(record, user, now)

    def logout(self, refresh_token: str) -> None:
        """作废一条 refresh token（幂等）。

        刻意**不验签**：撤销是「让某个值失效」的动作，即便令牌已过期或签名段
        对不上，只要哈希命中了记录就该作废它。验签反而会让「客户端存了个旧
        token」变成 401，逼用户在登出时看到一条无意义的报错。
        也刻意不区分「记录不存在」——登出接口对任何输入都返回成功，
        避免它变成一个「这个 token 是否有效」的探测接口。
        """
        record = self._refresh_tokens.get_by_hash(token_hash(refresh_token))
        if record is None:
            return
        self._refresh_tokens.revoke(record)

    def get_current_user(self, token: str) -> UserRead:
        return UserRead.model_validate(self._load_user(token))

    def get_current_context(self, token: str) -> CurrentUserContext:
        """「我是谁 + 我在哪个组织 + 我能做什么」，一次请求只算一次。

        角色来自 `organization_members`；**没有成员关系时按 `student` 处理**，
        而不是报错——学生可以暂不绑定组织（`ADR-021` §2.4 的边界）。
        注册入口收口之后，**所有新注册账号**都从这里出发：`role=student`、
        `organization=null`，直到有人用邀请码把他们加进组织。
        """
        user = self._load_user(token)
        member = self._organizations.get_member(user.id)
        if user.is_system_admin:
            role = UserRole.SYSTEM_ADMIN
        elif member is not None:
            role = UserRole(member.role)
        else:
            role = UserRole.STUDENT
        organization = (
            self._organizations.get_by_id(member.organization_id) if member is not None else None
        )
        return CurrentUserContext(
            user=UserRead.model_validate(user),
            role=role,
            organization=(
                OrganizationBrief.model_validate(organization) if organization is not None else None
            ),
            permissions=permissions_for(role),
            must_change_password=bool(user.must_change_password),
        )

    def _resolve_identifier(self, identifier: str) -> User | None:
        """一个字符串 → 一行用户（`ADR-025` §2.3）。

        顺序**写死**在代码里，不靠「哪个查得到用哪个」：

        1. 先按用户名查（小写归一）。存量库里可能有人叫 `a@b`、甚至叫 `13800000000`，
           用户名优先是唯一不伤存量用户的顺序；
        2. 含 `@` 才查邮箱——不含 `@` 的字符串在邮箱列里不可能命中，
           多查一次只是白跑一条 SQL；
        3. 能归一成大陆手机号才查手机号。

        第 2、3 步**只在第 1 步落空时执行**：这不是优化，而是语义——
        「用户名命中了就别再看别的列」，否则同一个字符串在两个列里各有一行时，
        命中哪一行取决于查询顺序，而那种不确定性会在生产里表现为「今天能登、明天不能」。
        """
        raw = identifier.strip().lower()
        if not raw:
            return None
        user = self._repository.get_by_username(raw)
        if user is not None:
            return user
        if "@" in raw:
            return self._repository.get_by_email(raw)
        try:
            phone = normalize_phone(raw)
        except ValueError:
            return None
        return self._repository.get_by_phone(phone)

    def _load_user(self, token: str) -> User:
        try:
            payload = decode_token(token)
        except TokenError as error:
            raise InvalidTokenError(str(error)) from error
        user: User | None = self._repository.get_by_id(str(payload["sub"]))
        if user is None or user.account_status != AccountStatus.ACTIVE:
            raise InvalidTokenError("token subject does not exist or is inactive")
        return user

    def _organization_id_of(self, user_id: str) -> str | None:
        member = self._organizations.get_member(user_id)
        return member.organization_id if member is not None else None

    def _issue_token_pair(self, user_id: str, now: datetime | None = None) -> TokenResponse:
        """签发一对令牌，并把 refresh 的哈希落库。"""
        issued_at = now or utc_now()
        refresh_token = create_refresh_token(user_id, now=issued_at)
        self._refresh_tokens.issue(
            user_id=user_id,
            token_hash=token_hash(refresh_token),
            expires_at=refresh_token_expires_at(now=issued_at),
            now=issued_at,
        )
        return self._build_response(user_id, refresh_token, issued_at)

    def _rotate_token_pair(
        self,
        record: RefreshToken,
        user: User,
        now: datetime,
    ) -> TokenResponse:
        """轮换：撤销旧记录 + 插入新记录（同一事务），再返回新的双 Token。"""
        refresh_token = create_refresh_token(user.id, now=now)
        self._refresh_tokens.rotate(
            record,
            token_hash=token_hash(refresh_token),
            expires_at=refresh_token_expires_at(now=now),
            now=now,
        )
        return self._build_response(user.id, refresh_token, now)

    def _build_response(
        self,
        user_id: str,
        refresh_token: str,
        issued_at: datetime,
    ) -> TokenResponse:
        settings = get_settings()
        return TokenResponse(
            access_token=create_access_token(user_id, now=issued_at),
            refresh_token=refresh_token,
            expires_in=settings.jwt_expire_seconds,
        )

    def _raise_conflict(self, error: IntegrityError) -> NoReturn:
        """唯一键冲突 → 精确到「哪个标识被占了」（`ADR-025` §2.3 末）。

        三个标识各有一句不同的文案：说「用户名重复」而实际撞的是手机号，
        会让用户改十次用户名也过不去。
        """
        detail = str(error.orig).lower()
        if "phone" in detail:
            raise PhoneAlreadyExistsError("phone already registered") from error
        if "email" in detail:
            raise EmailAlreadyExistsError("email already registered") from error
        raise UsernameAlreadyExistsError("username already registered") from error
