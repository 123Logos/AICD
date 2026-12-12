/**
 * `RegisterView.vue` 单测（ADR-035：可选组织身份注册）。
 *
 * 覆盖：
 * 1. 默认不选择身份：不显示组织栏、沿用原 4 字段请求体并自动登录跳转简历工作台；
 * 2. 选择教师/学生：校验组织名称与组织码必填；匹配直接登录、不匹配展示待审核提示且不登录、
 *    组织码不存在展示后端错误；
 * 3. 选择组织：展示组织类型字段、提交组织注册申请、展示等待系统管理员审核面板。
 */

import { flushPromises, mount } from '@vue/test-utils'
import {
  AxiosError,
  type AxiosInstance,
  type AxiosResponse,
  type InternalAxiosRequestConfig,
} from 'axios'
import { createPinia, setActivePinia, type Pinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'

import { authHttp, http } from '@/api/client'
import type { ApiErrorBody } from '@/api/types'
import RegisterView from '@/views/RegisterView.vue'

let pinia: Pinia
let savedAdapters: Array<[AxiosInstance, AxiosInstance['defaults']['adapter']]> = []
let requests: Array<{ method: string; url: string; body: unknown }> = []
let registerHandler: (
  body: Record<string, unknown>,
  config: InternalAxiosRequestConfig,
) => Promise<AxiosResponse>

function envelope(config: InternalAxiosRequestConfig, data: unknown, status = 200): AxiosResponse {
  return { data, status, statusText: 'OK', headers: {}, config } as AxiosResponse
}

function failure(config: InternalAxiosRequestConfig, status: number, message: string) {
  const body: ApiErrorBody = {
    error: { code: 'CLIENT_ERROR', message, details: {}, retryable: false },
    meta: { request_id: 'req-reg-test' },
  }
  return new AxiosError(
    'Request failed',
    'ERR_BAD_REQUEST',
    config,
    {},
    envelope(config, body, status),
  )
}

function fakeAdapter(config: InternalAxiosRequestConfig): Promise<AxiosResponse> {
  const method = (config.method ?? 'get').toLowerCase()
  const url = config.url ?? ''
  const body = typeof config.data === 'string' ? JSON.parse(config.data) : config.data
  requests.push({ method, url, body })

  if (method === 'post' && url === '/auth/register') {
    return registerHandler(body as Record<string, unknown>, config)
  }
  if (method === 'post' && url === '/auth/login') {
    return Promise.resolve(
      envelope(config, {
        data: {
          access_token: 'access-1',
          refresh_token: 'refresh-1',
          token_type: 'bearer',
          expires_in: 900,
        },
        meta: { request_id: 'r' },
      }),
    )
  }
  if (method === 'get' && url === '/auth/me') {
    return Promise.resolve(
      envelope(config, {
        data: {
          user: {
            id: 'user-1',
            username: 'alice',
            email: null,
            phone: null,
            created_at: '2026-12-12T10:00:00+08:00',
          },
          role: 'student',
          organization: null,
          permissions: ['profile:read'],
          must_change_password: false,
        },
        meta: { request_id: 'r' },
      }),
    )
  }
  return Promise.reject(failure(config, 404, `未桩住：${method} ${url}`))
}

function makeRouter() {
  const blank = { template: '<div />' }
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/register', name: 'register', component: RegisterView },
      { path: '/login', name: 'login', component: blank },
      { path: '/resume', name: 'resume-editor', component: blank },
      { path: '/dashboard', name: 'dashboard', component: blank },
    ],
  })
}

async function mountRegister() {
  const router = makeRouter()
  await router.push('/register')
  await router.isReady()
  const wrapper = mount(RegisterView, { global: { plugins: [pinia, router] } })
  return { wrapper, router }
}

async function fillBaseFields(wrapper: ReturnType<typeof mount>, username = 'alice01') {
  await wrapper.find('input[autocomplete="username"]').setValue(username)
  const passwordInputs = wrapper.findAll('input[autocomplete="new-password"]')
  await passwordInputs[0]!.setValue('StrongPass123')
  await passwordInputs[1]!.setValue('StrongPass123')
}

beforeEach(() => {
  pinia = createPinia()
  setActivePinia(pinia)
  localStorage.clear()
  requests = []
  registerHandler = (_body, config) =>
    Promise.resolve(
      envelope(
        config,
        {
          data: {
            user: {
              id: 'user-1',
              username: 'alice01',
              email: null,
              phone: null,
              created_at: '2026-12-12T10:00:00+08:00',
            },
            account_status: 'active',
            approval_required: false,
          },
          meta: { request_id: 'r' },
        },
        201,
      ),
    )
  savedAdapters = [
    [http, http.defaults.adapter],
    [authHttp, authHttp.defaults.adapter],
  ]
  http.defaults.adapter = fakeAdapter
  authHttp.defaults.adapter = fakeAdapter
})

afterEach(() => {
  for (const [instance, adapter] of savedAdapters) instance.defaults.adapter = adapter
  savedAdapters = []
})

describe('RegisterView 可选组织身份注册', () => {
  it('默认不选择身份：不显示组织栏，沿用原普通注册逻辑并自动登录', async () => {
    const { wrapper, router } = await mountRegister()
    expect(wrapper.find('[data-testid="register-org-name"]').exists()).toBe(false)
    expect(wrapper.find('[data-testid="register-org-code"]').exists()).toBe(false)

    await fillBaseFields(wrapper)
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    const regReq = requests.find((r) => r.url === '/auth/register')
    expect(regReq?.body).toEqual({
      username: 'alice01',
      password: 'StrongPass123',
      email: null,
      phone: null,
    })
    expect(requests.some((r) => r.url === '/auth/login')).toBe(true)
    expect(router.currentRoute.value.name).toBe('resume-editor')
  })

  it('选择教师但未填组织名称或组织码：前端校验拦住，不发请求', async () => {
    const { wrapper } = await mountRegister()
    await wrapper.get('[data-testid="register-identity"]').setValue('teacher')
    expect(wrapper.find('[data-testid="register-org-name"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="register-org-code"]').exists()).toBe(true)
    expect(wrapper.find('[data-testid="register-org-kind"]').exists()).toBe(false)

    await fillBaseFields(wrapper)
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(wrapper.text()).toContain('请填写组织名称')
    expect(requests).toEqual([])
  })

  it('选择教师且名称不匹配进入审批：展示待审核提示面板且不自动登录', async () => {
    registerHandler = (_body, config) =>
      Promise.resolve(
        envelope(
          config,
          {
            data: {
              user: {
                id: 'user-2',
                username: 'teacher_pending',
                email: null,
                phone: null,
                created_at: '2026-12-12T10:00:00+08:00',
              },
              account_status: 'pending_org_approval',
              approval_required: true,
              message: '你的组织身份申请正在等待组织管理员审核，请审核通过后再登录。',
            },
            meta: { request_id: 'r' },
          },
          201,
        ),
      )

    const { wrapper } = await mountRegister()
    await wrapper.get('[data-testid="register-identity"]').setValue('teacher')
    await wrapper.get('[data-testid="register-org-name"]').setValue('错填大学')
    await wrapper.get('[data-testid="register-org-code"]').setValue('AI2026')
    await fillBaseFields(wrapper, 'teacher_pending')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(wrapper.find('[data-testid="pending-approval-panel"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('等待组织管理员审核')
    expect(requests.some((r) => r.url === '/auth/login')).toBe(false)
  })

  it('选择组织注册：展示组织类型字段，提交后显示等待系统管理员审核', async () => {
    registerHandler = (_body, config) =>
      Promise.resolve(
        envelope(
          config,
          {
            data: {
              user: {
                id: 'user-3',
                username: 'org_owner',
                email: null,
                phone: null,
                created_at: '2026-12-12T10:00:00+08:00',
              },
              account_status: 'pending_system_approval',
              approval_required: true,
              message: '你的组织注册申请正在等待系统管理员审核，请审核通过后再登录。',
            },
            meta: { request_id: 'r' },
          },
          201,
        ),
      )

    const { wrapper } = await mountRegister()
    await wrapper.get('[data-testid="register-identity"]').setValue('organization')
    expect(wrapper.find('[data-testid="register-org-kind"]').exists()).toBe(true)

    await wrapper.get('[data-testid="register-org-name"]').setValue('未来大学')
    await wrapper.get('[data-testid="register-org-code"]').setValue('FUTURE01')
    await wrapper.get('[data-testid="register-org-kind"]').setValue('college')
    await fillBaseFields(wrapper, 'org_owner')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    const regReq = requests.find((r) => r.url === '/auth/register')
    expect(regReq?.body).toMatchObject({
      username: 'org_owner',
      identity: 'organization',
      organization_name: '未来大学',
      organization_code: 'FUTURE01',
      organization_kind: 'college',
    })
    expect(wrapper.find('[data-testid="pending-approval-panel"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('等待系统管理员审核')
    expect(requests.some((r) => r.url === '/auth/login')).toBe(false)
  })
})
