<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

import { isApiError } from '@/api'
import type { OrganizationKind, RegisterRequest, RegistrationIdentity } from '@/api/types'
import { useAuthStore } from '@/stores/auth'
import { useResumeStore } from '@/stores/resume'

/** 与后端 `RegisterRequest` 的约束保持一致：用户名 3–100 且不含空白。 */
const USERNAME_MIN = 3
const PASSWORD_MIN = 8
const PASSWORD_MAX_BYTES = 72

type IdentityChoice = '' | RegistrationIdentity

const IDENTITY_OPTIONS: ReadonlyArray<{ value: IdentityChoice; label: string }> = [
  { value: '', label: '不选择身份' },
  { value: 'student', label: '学生' },
  { value: 'teacher', label: '教师' },
  { value: 'organization', label: '组织' },
]

const ORGANIZATION_KIND_OPTIONS: ReadonlyArray<{ value: OrganizationKind; label: string }> = [
  { value: 'school', label: '学校' },
  { value: 'college', label: '学院' },
  { value: 'company', label: '企业' },
]

const auth = useAuthStore()
const resume = useResumeStore()
const router = useRouter()

const username = ref('')
const email = ref('')
const phone = ref('')
const password = ref('')
const confirmPassword = ref('')
const identity = ref<IdentityChoice>('')
const organizationName = ref('')
const organizationCode = ref('')
const organizationKind = ref<OrganizationKind>('school')
const errorMessage = ref('')
const pendingMessage = ref('')

const needsOrganizationFields = computed(() => identity.value !== '')
const isOrganizationRegistration = computed(() => identity.value === 'organization')
const submitButtonText = computed(() => {
  if (auth.submitting) return '提交中…'
  if (isOrganizationRegistration.value) return '提交组织注册申请'
  if (needsOrganizationFields.value) return '注册'
  return '注册并登录'
})

/**
 * 密码可见性：两个输入框各自独立。
 *
 * 与登录页完全一致的做法——自建常驻眼睛按钮，而不是浏览器的 reveal
 * （后者在输入为空 / 失焦时会自己消失，两个框还会互相抢状态）。
 * `false` = 隐藏（显示闭眼图标），`true` = 可见（显示睁眼图标）。
 */
const passwordVisible = ref(false)
const confirmVisible = ref(false)

/**
 * 手机号的**前端预归一**（与后端 `app/schemas/auth.py::normalize_phone` 同一规则）。
 *
 * 只用来「早点告诉用户写错了」，不做权威判定：真正的归一与唯一性都在后端。
 * 前端若比后端宽松，用户会在提交后吃一个 422；若比后端严格，用户会被自己的页面
 * 拦住一个后端本来接受的输入。所以这里刻意只剥 `+86` / `86`、空格与横线，
 * 然后套同一个 `1[3-9]` + 9 位的规则。
 */
function normalizePhone(raw: string): string | null {
  let candidate = raw.replace(/[\s-]/g, '')
  if (candidate.startsWith('+86')) candidate = candidate.slice(3)
  else if (candidate.startsWith('86')) candidate = candidate.slice(2)
  return /^1[3-9]\d{9}$/.test(candidate) ? candidate : null
}

function localValidate(): string | null {
  const name = username.value.trim()
  if (name.length < USERNAME_MIN) return `用户名至少 ${USERNAME_MIN} 个字符。`
  if (/\s/.test(name)) return '用户名不能包含空格。'
  if (phone.value.trim() && !normalizePhone(phone.value.trim())) {
    return '手机号格式不正确，请填写中国大陆 11 位手机号，或留空。'
  }
  if (password.value.length < PASSWORD_MIN) return `密码至少 ${PASSWORD_MIN} 位。`
  if (new TextEncoder().encode(password.value).length > PASSWORD_MAX_BYTES) {
    return '密码过长（UTF-8 编码后不得超过 72 字节）。'
  }
  if (password.value !== confirmPassword.value) return '两次输入的密码不一致。'
  if (needsOrganizationFields.value) {
    if (!organizationName.value.trim()) return '请填写组织名称。'
    if (!organizationCode.value.trim()) return '请填写组织码。'
  }
  return null
}

async function submit(): Promise<void> {
  errorMessage.value = ''
  pendingMessage.value = ''
  const invalid = localValidate()
  if (invalid) {
    errorMessage.value = invalid
    return
  }

  try {
    resume.reset()
    const trimmedPhone = phone.value.trim()
    const payload: RegisterRequest = {
      username: username.value.trim(),
      password: password.value,
      email: email.value.trim() ? email.value.trim() : null,
      // 留空就发 `null` 而不是 `''`：空串与「没填」在后端是同一件事，
      // 但发空串会让日志里出现一个看起来像「填过但被清空」的值。
      phone: trimmedPhone ? normalizePhone(trimmedPhone) : null,
    }
    if (identity.value) {
      payload.identity = identity.value
      payload.organization_name = organizationName.value.trim()
      payload.organization_code = organizationCode.value.trim()
      if (identity.value === 'organization') {
        payload.organization_kind = organizationKind.value
      }
    }

    const result = await auth.register(payload)
    if (result.approval_required) {
      pendingMessage.value =
        result.message ||
        (identity.value === 'organization'
          ? '你的组织注册申请正在等待系统管理员审核，请审核通过后再登录。'
          : '你的组织身份申请正在等待组织管理员审核，请审核通过后再登录。')
      return
    }

    // 注册直接生效时自动登录，避免让用户再输一次密码。
    await auth.login({ identifier: username.value.trim(), password: password.value })
    await router.replace({ name: identity.value ? 'dashboard' : 'resume-editor' })
  } catch (error) {
    errorMessage.value = isApiError(error) ? error.message : '注册失败，请稍后重试。'
  }
}
</script>

<template>
  <main class="auth-page">
    <section class="auth-card">
      <p class="eyebrow">AI 职业发展助手</p>
      <h1>创建账号</h1>
      <p class="intro">注册后即可填写档案并生成简历，档案保存在数据库中，换设备也能继续编辑。</p>

      <div v-if="pendingMessage" class="pending-panel" role="status" data-testid="pending-approval-panel">
        <p class="pending-title">申请已提交，等待审核</p>
        <p class="pending-body">{{ pendingMessage }}</p>
        <RouterLink class="primary-button primary-link" :to="{ name: 'login' }">前往登录页</RouterLink>
      </div>

      <form v-else class="auth-form" @submit.prevent="submit">
        <label class="field">
          <span>注册身份（选填）</span>
          <select v-model="identity" class="select-input" data-testid="register-identity">
            <option v-for="option in IDENTITY_OPTIONS" :key="option.value" :value="option.value">
              {{ option.label }}
            </option>
          </select>
        </label>

        <template v-if="needsOrganizationFields">
          <label class="field">
            <span>组织名称</span>
            <input
              v-model="organizationName"
              maxlength="100"
              :placeholder="isOrganizationRegistration ? '填写待注册的组织全称' : '填写所属组织的名称'"
              data-testid="register-org-name"
            />
          </label>
          <label class="field">
            <span>组织码</span>
            <input
              v-model="organizationCode"
              maxlength="50"
              :placeholder="isOrganizationRegistration ? '设置唯一组织码（如 AI2026）' : '填写所属组织的组织码'"
              data-testid="register-org-code"
            />
          </label>
          <label v-if="isOrganizationRegistration" class="field">
            <span>组织类型</span>
            <select v-model="organizationKind" class="select-input" data-testid="register-org-kind">
              <option
                v-for="option in ORGANIZATION_KIND_OPTIONS"
                :key="option.value"
                :value="option.value"
              >
                {{ option.label }}
              </option>
            </select>
          </label>
          <p class="identity-hint">
            {{
              isOrganizationRegistration
                ? '提交后将由系统管理员审核，审核通过后组织正式生效，你将成为该组织管理员。'
                : '组织码与组织名称一致时将直接完成注册并加入组织；名称不一致时将提交给该组织管理员审核。'
            }}
          </p>
        </template>

        <label class="field">
          <span>用户名</span>
          <input v-model="username" autocomplete="username" placeholder="3 个字符以上，不含空格" />
        </label>
        <label class="field">
          <span>邮箱（选填）</span>
          <input v-model="email" type="email" autocomplete="email" placeholder="用于找回账号" />
        </label>
        <label class="field">
          <!-- 手机号成为登录标识之一（`ADR-025` §2.1），而不只是档案里的联系方式。 -->
          <span>手机号（选填）</span>
          <input
            v-model="phone"
            type="tel"
            inputmode="tel"
            autocomplete="tel"
            placeholder="填了就可以用手机号登录"
          />
        </label>
        <label class="field">
          <span>密码</span>
          <div class="password-field">
            <input
              v-model="password"
              :type="passwordVisible ? 'text' : 'password'"
              autocomplete="new-password"
              placeholder="至少 8 位"
            />
            <button
              class="password-toggle"
              type="button"
              :aria-label="passwordVisible ? '隐藏密码' : '显示密码'"
              :aria-pressed="passwordVisible"
              :title="passwordVisible ? '隐藏密码' : '显示密码'"
              @mousedown.prevent
              @click.stop.prevent="passwordVisible = !passwordVisible"
            >
              <!-- 睁眼：当前密码可见，点击隐藏（与登录页同一套 SVG） -->
              <svg
                v-if="passwordVisible"
                width="18"
                height="18"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
              >
                <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7Z" />
                <circle cx="12" cy="12" r="3" />
              </svg>
              <!-- 闭眼：当前密码隐藏，点击显示 -->
              <svg
                v-else
                width="18"
                height="18"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
              >
                <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7Z" />
                <circle cx="12" cy="12" r="3" />
                <line x1="4" y1="20" x2="20" y2="4" />
              </svg>
            </button>
          </div>
        </label>
        <label class="field">
          <span>确认密码</span>
          <div class="password-field">
            <input
              v-model="confirmPassword"
              :type="confirmVisible ? 'text' : 'password'"
              autocomplete="new-password"
              placeholder="再输入一次"
            />
            <button
              class="password-toggle"
              type="button"
              :aria-label="confirmVisible ? '隐藏密码' : '显示密码'"
              :aria-pressed="confirmVisible"
              :title="confirmVisible ? '隐藏密码' : '显示密码'"
              @mousedown.prevent
              @click.stop.prevent="confirmVisible = !confirmVisible"
            >
              <svg
                v-if="confirmVisible"
                width="18"
                height="18"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
              >
                <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7Z" />
                <circle cx="12" cy="12" r="3" />
              </svg>
              <svg
                v-else
                width="18"
                height="18"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="1.8"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
              >
                <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7Z" />
                <circle cx="12" cy="12" r="3" />
                <line x1="4" y1="20" x2="20" y2="4" />
              </svg>
            </button>
          </div>
        </label>

        <p v-if="errorMessage" class="feedback feedback--error">{{ errorMessage }}</p>

        <button class="primary-button" type="submit" :disabled="auth.submitting">
          {{ submitButtonText }}
        </button>
      </form>

      <p class="switch-hint">
        已有账号？
        <RouterLink :to="{ name: 'login' }">去登录</RouterLink>
      </p>
    </section>
  </main>
</template>

<style scoped>
/* 居中同 LoginView：flex + `margin:auto`，注册卡片更高，矮视口上不能被切掉标题。 */
.auth-page { display: flex; min-height: 100vh; padding: 32px 20px; background: var(--ui-canvas); }
.auth-card { margin: auto; width: min(420px, 100%); border: 1px solid var(--ui-border); border-radius: var(--ui-radius); padding: 40px 36px; background: var(--ui-surface); }
.eyebrow { margin: 0 0 12px; color: var(--theme-rule); font-size: var(--text-sm); letter-spacing: .12em; }
h1 { margin: 0; font-size: var(--text-5xl); font-weight: 650; }
.intro { margin: 10px 0 26px; color: var(--ui-ink-muted); font-size: var(--text-base); line-height: 1.6; }
.auth-form { display: grid; gap: 16px; }
.field { display: grid; gap: 6px; }
.field span { color: var(--ui-ink-muted); font-size: var(--text-sm); }
input,
.select-input { width: 100%; border: 1px solid var(--ui-border-strong); border-radius: var(--ui-radius); padding: 11px 12px; color: var(--ui-ink); background: var(--ui-surface); font: inherit; font-size: var(--text-md); outline: 0; }
input:focus,
.select-input:focus { border-color: var(--theme-rule); box-shadow: 0 0 0 2px var(--theme-fade); }
.identity-hint { margin: 0; border-left: 3px solid var(--theme-rule); padding: 8px 12px; color: var(--ui-ink-muted); background: var(--ui-surface-soft); font-size: var(--text-sm); line-height: 1.6; }
.pending-panel { display: grid; gap: 12px; border: 1px solid var(--ui-warning-border); border-left: 4px solid var(--ui-warning-border); border-radius: var(--ui-radius); padding: 16px; background: var(--ui-warning-soft); }
.pending-title { margin: 0; color: var(--ui-warning); font-size: var(--text-lg); font-weight: 650; }
.pending-body { margin: 0; color: var(--ui-ink); font-size: var(--text-base); line-height: 1.6; }
.primary-link { display: inline-flex; justify-content: center; text-decoration: none; }

/* ---- 密码可见性切换（与 LoginView 完全一致） ---- */
.password-field { position: relative; display: block; }
.password-field input { padding-right: 44px; }
/* 关掉浏览器/Vendor 自带的 reveal 按钮，避免与自建按钮并存或自行消失。 */
.password-field input::-ms-reveal,
.password-field input::-ms-clear { display: none; width: 0; height: 0; }
.password-toggle {
  position: absolute;
  top: 50%;
  right: 4px;
  transform: translateY(-50%);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border: 0;
  padding: 0;
  color: var(--theme-rule);
  background: transparent;
  cursor: pointer;
}
.password-toggle:hover { color: var(--theme-primary-deep); }
.password-toggle:active { color: var(--ui-ink); }
.password-toggle:focus-visible { outline: 2px solid var(--theme-rule); outline-offset: 1px; }
.primary-button { border: 0; border-radius: var(--ui-radius); padding: 12px; color: var(--theme-on-primary); background: var(--theme-primary); cursor: pointer; font: inherit; font-size: var(--text-md); line-height: 1.4; }
.primary-button:hover:not(:disabled) { background: var(--theme-primary-hover); }
.primary-button:disabled { opacity: .6; cursor: progress; }
.feedback { margin: 0; font-size: var(--text-base); line-height: 1.5; }
.feedback--error { color: var(--ui-danger); }
.switch-hint { margin: 22px 0 0; color: var(--ui-ink-muted); font-size: var(--text-base); }
.switch-hint a { color: var(--theme-primary); }
</style>
