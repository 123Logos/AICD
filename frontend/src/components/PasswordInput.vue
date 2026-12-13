<script setup lang="ts">
/**
 * 统一密码输入框与常驻显隐切换按钮。
 *
 * 样式与交互以登录页（`LoginView.vue`）为唯一标准：自建 18×18 眼睛图标按钮、
 * 禁用浏览器自带 `::-ms-reveal` / `::-ms-clear`、支持键盘操作与 `aria-pressed` 状态同步。
 * 登录页、注册页与首次登录强制修改密码弹窗共用同一组件，避免多套独立实现产生视觉与行为分叉。
 */
import { ref } from 'vue'

defineProps<{
  modelValue: string
  autocomplete?: string
  placeholder?: string
  disabled?: boolean
}>()

const emit = defineEmits<{
  'update:modelValue': [value: string]
}>()

const visible = ref(false)

function onInput(event: Event): void {
  emit('update:modelValue', (event.target as HTMLInputElement).value)
}
</script>

<template>
  <div class="password-field">
    <input
      class="password-input"
      :value="modelValue"
      :type="visible ? 'text' : 'password'"
      :autocomplete="autocomplete"
      :placeholder="placeholder"
      :disabled="disabled"
      @input="onInput"
    />
    <button
      class="password-toggle"
      type="button"
      :disabled="disabled"
      :aria-label="visible ? '隐藏密码' : '显示密码'"
      :aria-pressed="visible"
      :title="visible ? '隐藏密码' : '显示密码'"
      @mousedown.prevent
      @click.stop.prevent="visible = !visible"
    >
      <!-- 睁眼：当前密码可见，点击隐藏 -->
      <svg
        v-if="visible"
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
</template>

<style scoped>
.password-field {
  position: relative;
  display: block;
}

.password-input {
  width: 100%;
  border: 1px solid var(--ui-border-strong);
  border-radius: var(--ui-radius);
  padding: 11px 44px 11px 12px;
  color: var(--ui-ink);
  background: var(--ui-surface);
  font: inherit;
  font-size: var(--text-md);
  outline: 0;
}

.password-input:focus {
  border-color: var(--theme-rule);
  box-shadow: 0 0 0 2px var(--theme-fade);
}

/* 关掉浏览器/Vendor 自带的 reveal 按钮，避免与自建按钮并存或自行消失。 */
.password-input::-ms-reveal,
.password-input::-ms-clear {
  display: none;
  width: 0;
  height: 0;
}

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

.password-toggle:hover:not(:disabled) {
  color: var(--theme-primary-deep);
}

.password-toggle:active:not(:disabled) {
  color: var(--ui-ink);
}

.password-toggle:focus-visible {
  outline: 2px solid var(--theme-rule);
  outline-offset: 1px;
}

.password-toggle:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
</style>
