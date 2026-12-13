<script setup lang="ts">
/**
 * 首次登录强制修改初始密码弹窗（ADR-035）。
 *
 * 当 `/auth/me` 返回 `must_change_password: true`（例如初始系统管理员首次登录）时显示，
 * 不允许通过点击遮罩或 Esc 跳过；修改成功后按 `POST /auth/password` 的既有契约退出并跳回登录页。
 */
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import { authApi, isApiError } from '@/api'
import PasswordInput from '@/components/PasswordInput.vue'
import { useAuthStore } from '@/stores/auth'

const PASSWORD_MIN = 8
const PASSWORD_MAX_BYTES = 72

const auth = useAuthStore()
const router = useRouter()

const currentPassword = ref('')
const newPassword = ref('')
const confirmPassword = ref('')
const submitting = ref(false)
const errorMessage = ref('')

function validate(): string | null {
  if (!currentPassword.value) return '请输入当前密码。'
  if (newPassword.value.length < PASSWORD_MIN) return `新密码至少 ${PASSWORD_MIN} 位。`
  if (new TextEncoder().encode(newPassword.value).length > PASSWORD_MAX_BYTES) {
    return '新密码过长（UTF-8 编码后不得超过 72 字节）。'
  }
  if (newPassword.value === currentPassword.value) return '新密码不能与当前密码相同。'
  if (newPassword.value !== confirmPassword.value) return '两次输入的新密码不一致。'
  return null
}

async function submit(): Promise<void> {
  if (submitting.value) return
  errorMessage.value = ''
  const invalid = validate()
  if (invalid) {
    errorMessage.value = invalid
    return
  }

  submitting.value = true
  try {
    await authApi.changePassword({
      current_password: currentPassword.value,
      new_password: newPassword.value,
    })
    auth.logout()
    await router.replace({ name: 'login' })
  } catch (error) {
    errorMessage.value = isApiError(error) ? error.message : '修改密码失败，请稍后重试。'
  } finally {
    submitting.value = false
  }
}

async function handleSignOut(): Promise<void> {
  await auth.signOut()
  await router.replace({ name: 'login' })
}
</script>

<template>
  <Teleport to="body">
    <Transition name="ui-fade">
      <div
        v-if="auth.isAuthenticated && auth.mustChangePassword"
        class="ui-overlay"
        data-testid="force-password-modal"
      >
        <section
          class="ui-panel force-password-panel"
          role="dialog"
          aria-modal="true"
          aria-labelledby="force-password-heading"
        >
          <h2 id="force-password-heading" class="modal-title">请修改初始密码</h2>
          <p class="modal-intro">首次登录请先修改初始密码，修改后需重新登录。</p>

          <form class="password-form" @submit.prevent="submit">
            <label class="modal-field">
              <span>当前密码</span>
              <PasswordInput
                v-model="currentPassword"
                autocomplete="current-password"
                placeholder="请输入初始密码"
                :disabled="submitting"
              />
            </label>
            <label class="modal-field">
              <span>新密码</span>
              <PasswordInput
                v-model="newPassword"
                autocomplete="new-password"
                placeholder="至少 8 位，且与当前密码不同"
                :disabled="submitting"
              />
            </label>
            <label class="modal-field">
              <span>确认新密码</span>
              <PasswordInput
                v-model="confirmPassword"
                autocomplete="new-password"
                placeholder="再次输入新密码"
                :disabled="submitting"
              />
            </label>

            <p v-if="errorMessage" class="modal-error" role="alert">{{ errorMessage }}</p>

            <div class="modal-actions">
              <button class="modal-button" type="button" :disabled="submitting" @click="handleSignOut">
                退出登录
              </button>
              <button
                class="modal-button modal-button--primary"
                type="submit"
                :disabled="submitting"
              >
                {{ submitting ? '保存中…' : '确认修改' }}
              </button>
            </div>
          </form>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.force-password-panel {
  width: min(460px, 100%);
}

.password-form {
  display: grid;
  gap: 12px;
  margin-top: 12px;
}
</style>
