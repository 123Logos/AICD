/**
 * `ForcePasswordChangeModal.vue` 单测（ADR-035：初始系统管理员首次登录强制改密）。
 */

import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia, type Pinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { authApi } from '@/api'
import ForcePasswordChangeModal from '@/components/ForcePasswordChangeModal.vue'
import { useAuthStore } from '@/stores/auth'

let pinia: Pinia

function makeRouter() {
  const blank = { template: '<div />' }
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/dashboard', name: 'dashboard', component: blank },
      { path: '/login', name: 'login', component: blank },
    ],
  })
}

beforeEach(() => {
  pinia = createPinia()
  setActivePinia(pinia)
  document.body.innerHTML = ''
})

afterEach(() => {
  vi.restoreAllMocks()
  document.body.innerHTML = ''
})

describe('ForcePasswordChangeModal', () => {
  it('mustChangePassword 为 false 时不渲染弹窗', async () => {
    const auth = useAuthStore()
    auth.token = 'tok'
    auth.mustChangePassword = false
    const router = makeRouter()
    const wrapper = mount(ForcePasswordChangeModal, { global: { plugins: [pinia, router] } })
    expect(document.body.querySelector('[data-testid="force-password-modal"]')).toBeNull()
    wrapper.unmount()
  })

  it('mustChangePassword 为 true 时渲染弹窗，修改成功后清会话并跳登录页', async () => {
    const spy = vi.spyOn(authApi, 'changePassword').mockResolvedValue(undefined)
    const auth = useAuthStore()
    auth.token = 'tok'
    auth.mustChangePassword = true
    const router = makeRouter()
    await router.push('/dashboard')
    await router.isReady()

    const wrapper = mount(ForcePasswordChangeModal, { global: { plugins: [pinia, router] } })
    const modal = document.body.querySelector('[data-testid="force-password-modal"]')
    expect(modal).not.toBeNull()

    const inputs = modal!.querySelectorAll('input')
    ;(inputs[0] as HTMLInputElement).value = '12345678'
    inputs[0]!.dispatchEvent(new Event('input'))
    ;(inputs[1] as HTMLInputElement).value = 'NewPass!2026'
    inputs[1]!.dispatchEvent(new Event('input'))
    ;(inputs[2] as HTMLInputElement).value = 'NewPass!2026'
    inputs[2]!.dispatchEvent(new Event('input'))
    await flushPromises()

    modal!.querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }))
    await flushPromises()

    expect(spy).toHaveBeenCalledWith({
      current_password: '12345678',
      new_password: 'NewPass!2026',
    })
    expect(auth.token).toBeNull()
    expect(router.currentRoute.value.name).toBe('login')
    wrapper.unmount()
  })

  it('三个密码框均复用登录页一致的显隐切换按钮并支持独立切换与无障碍状态', async () => {
    const auth = useAuthStore()
    auth.token = 'tok'
    auth.mustChangePassword = true
    const router = makeRouter()
    await router.push('/dashboard')
    await router.isReady()

    const wrapper = mount(ForcePasswordChangeModal, { global: { plugins: [pinia, router] } })
    const modal = document.body.querySelector('[data-testid="force-password-modal"]')
    expect(modal).not.toBeNull()

    const inputs = Array.from(modal!.querySelectorAll<HTMLInputElement>('input.password-input'))
    const toggles = Array.from(
      modal!.querySelectorAll<HTMLButtonElement>('button.password-toggle'),
    )
    expect(inputs).toHaveLength(3)
    expect(toggles).toHaveLength(3)

    for (let i = 0; i < 3; i += 1) {
      expect(inputs[i]!.type).toBe('password')
      expect(toggles[i]!.getAttribute('aria-label')).toBe('显示密码')
      expect(toggles[i]!.getAttribute('aria-pressed')).toBe('false')
      expect(toggles[i]!.getAttribute('title')).toBe('显示密码')
    }

    // 切换第 2 个密码框：仅第 2 个变为可见，其余保持隐藏
    toggles[1]!.click()
    await flushPromises()
    expect(inputs[0]!.type).toBe('password')
    expect(inputs[1]!.type).toBe('text')
    expect(inputs[2]!.type).toBe('password')
    expect(toggles[1]!.getAttribute('aria-label')).toBe('隐藏密码')
    expect(toggles[1]!.getAttribute('aria-pressed')).toBe('true')
    expect(toggles[1]!.getAttribute('title')).toBe('隐藏密码')

    // 再次点击恢复隐藏
    toggles[1]!.click()
    await flushPromises()
    expect(inputs[1]!.type).toBe('password')
    expect(toggles[1]!.getAttribute('aria-pressed')).toBe('false')
    wrapper.unmount()
  })
})
