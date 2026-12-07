import Taro from '@tarojs/taro'

import {
  ensureClientId,
  getToken,
  getTokenExp,
  getUser,
  isLoggedOut,
  setLoggedOut,
  setToken,
  setUser,
} from '@/services/storage'
import { API_BASE, IS_H5 } from '@/utils/env'
import type {
  AnswerValue,
  AuthResponse,
  HistoryDetail,
  HistoryItem,
  HistoryList,
  KnowledgeDocument,
  KnowledgeList,
  MeResponse,
  MistakeItem,
  MistakeList,
  QuestionType,
  RecommendationResponse,
  ReportResponse,
  SessionView,
  SharedReport,
  SigninResult,
  SigninStatus,
  SourceMode,
  User,
  UserStats,
} from '@/types/api'

interface Envelope<T> {
  code: number
  message: string
  data: T
  trace_id: string
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  data?: unknown
  auth?: boolean
}

const BASE_URL = API_BASE

export class ApiError extends Error {
  code: number

  constructor(code: number, message: string) {
    super(message)
    this.code = code
  }
}

async function acquireToken(): Promise<{ token: string; expiresIn: number }> {
  const clientId = ensureClientId()

  // 只有已经绑定微信的用户才静默续登；新用户先以游客身份进入，
  // 由“微信一键登录”显式授权后，才能拿到头像与昵称。
  if (!IS_H5 && !isLoggedOut() && getUser()?.openid_bound) {
    try {
      const login = await Taro.login()
      if (login.code) {
        const data = await rawRequest<AuthResponse>('/api/v1/auth/wechat', {
          method: 'POST',
          data: { client_id: clientId, code: login.code },
          auth: false,
        })
        setUser(data.user)
        return { token: data.token || data.anon_token, expiresIn: data.expires_in }
      }
    } catch {
      // 微信登录失败时退回匿名登录，保证主流程可用
    }
  }

  const data = await rawRequest<AuthResponse>('/api/v1/auth/anonymous', {
    method: 'POST',
    data: { client_id: clientId },
    auth: false,
  })
  setUser(data.user)
  return { token: data.token || data.anon_token, expiresIn: data.expires_in }
}

async function ensureToken(force = false): Promise<string> {
  const token = getToken()
  const expiresAt = getTokenExp()
  if (!force && token && expiresAt > Date.now() + 60_000) {
    return token
  }
  const result = await acquireToken()
  setToken(result.token, result.expiresIn)
  return result.token
}

async function rawRequest<T>(
  path: string,
  options: RequestOptions = {},
  retried = false,
): Promise<T> {
  const header: Record<string, string> = {
    'Content-Type': 'application/json',
  }
  if (options.auth !== false) {
    header.Authorization = `Bearer ${await ensureToken()}`
  }

  let response
  try {
    response = await Taro.request({
      url: `${BASE_URL}${path}`,
      method: options.method || 'GET',
      data: options.data as Record<string, unknown> | undefined,
      header,
      timeout: 20_000,
    })
  } catch {
    throw new ApiError(-1, '网络连接失败，请检查后端服务')
  }

  const body = response.data as Envelope<T>
  if (!body || typeof body.code !== 'number') {
    throw new ApiError(-1, '服务返回格式异常')
  }

  if (body.code === 40101 && !retried) {
    await ensureToken(true)
    return rawRequest<T>(path, options, true)
  }

  if (body.code !== 0) {
    throw new ApiError(body.code, body.message || '请求失败')
  }

  return body.data
}

interface WechatProfile {
  nickname?: string
  avatarUrl?: string
}

/** 尝试读取微信资料；不支持或用户拒绝时静默降级，不阻断登录。 */
async function fetchWechatProfile(): Promise<WechatProfile | null> {
  if (IS_H5) {
    return null
  }
  try {
    const res = await Taro.getUserProfile({
      desc: '用于展示你的学习头像与昵称',
    })
    const nickname = res.userInfo?.nickName?.trim()
    const avatarUrl = res.userInfo?.avatarUrl?.trim()
    return {
      nickname: nickname && nickname !== '微信用户' ? nickname : undefined,
      avatarUrl: avatarUrl || undefined,
    }
  } catch {
    return null
  }
}

export const api = {
  createSession(payload: {
    topic: string
    question_count: number
    difficulty: string
    question_types?: QuestionType[]
    source?: SourceMode
  }) {
    return rawRequest<{ session_id: string; status: string }>(
      '/api/v1/sessions',
      { method: 'POST', data: payload },
    )
  },

  getSession(sessionId: string) {
    return rawRequest<SessionView>(`/api/v1/sessions/${sessionId}`)
  },

  confirmSession(
    sessionId: string,
    payload: {
      choice: 'confirm' | 'custom'
      topic?: string
      domain?: string
    },
  ) {
    return rawRequest<{ session_id: string; status: string }>(
      `/api/v1/sessions/${sessionId}/confirm`,
      { method: 'POST', data: payload },
    )
  },

  saveAnswers(
    sessionId: string,
    answers: Array<{
      question_id: string
      selected: AnswerValue
      time_spent_ms: number
    }>,
  ) {
    return rawRequest<{ received: number }>(
      `/api/v1/sessions/${sessionId}/answers`,
      { method: 'POST', data: { answers } },
    )
  },

  submit(sessionId: string) {
    return rawRequest<{ report_status: string }>(
      `/api/v1/sessions/${sessionId}/submit`,
      { method: 'POST' },
    )
  },

  getReport(sessionId: string) {
    return rawRequest<ReportResponse>(
      `/api/v1/sessions/${sessionId}/report`,
    )
  },

  getSharedReport(shareId: string) {
    return rawRequest<SharedReport>(
      `/api/v1/reports/share/${shareId}`,
      { auth: false },
    )
  },

  feedback(
    questionId: string,
    type: string,
    comment = '',
  ) {
    return rawRequest<{ received: boolean }>(
      `/api/v1/questions/${questionId}/feedback`,
      { method: 'POST', data: { type, comment } },
    )
  },

  events(events: Array<Record<string, unknown>>) {
    return rawRequest<{ received: number }>('/api/v1/events', {
      method: 'POST',
      data: { events },
    })
  },

  // ===== 用户系统 =====

  async loginWechat(): Promise<User | null> {
    const clientId = ensureClientId()
    const profile = await fetchWechatProfile()
    const login = await Taro.login()
    const data = await rawRequest<AuthResponse>('/api/v1/auth/wechat', {
      method: 'POST',
      data: {
        client_id: clientId,
        code: login.code || '',
        nickname: profile?.nickname,
        avatar_url: profile?.avatarUrl,
      },
      auth: false,
    })
    setToken(data.token || data.anon_token, data.expires_in)
    setUser(data.user)
    setLoggedOut(false)
    return data.user
  },

  async uploadAvatar(filePath: string): Promise<{ user: User; avatar_url: string }> {
    const token = await ensureToken()
    return new Promise((resolve, reject) => {
      Taro.uploadFile({
        url: `${BASE_URL}/api/v1/me/avatar`,
        filePath,
        name: 'file',
        header: { Authorization: `Bearer ${token}` },
        success: (res) => {
          try {
            const body = JSON.parse(res.data) as Envelope<{
              user: User
              avatar_url: string
            }>
            if (body.code !== 0) {
              reject(new ApiError(body.code, body.message || '头像上传失败'))
              return
            }
            resolve(body.data)
          } catch {
            reject(new ApiError(-1, '头像上传失败'))
          }
        },
        fail: () => reject(new ApiError(-1, '头像上传失败')),
      })
    })
  },

  logout() {
    return rawRequest<{ ok: boolean }>('/api/v1/auth/logout', { method: 'POST' })
  },

  deleteAccount() {
    return rawRequest<{ deleted: boolean }>('/api/v1/me', { method: 'DELETE' })
  },

  me() {
    return rawRequest<MeResponse>('/api/v1/me')
  },

  updateMe(payload: { nickname?: string; avatar_url?: string | null }) {
    return rawRequest<{ user: User }>('/api/v1/me', {
      method: 'PATCH',
      data: payload,
    })
  },

  stats() {
    return rawRequest<UserStats>('/api/v1/me/stats')
  },

  signinStatus() {
    return rawRequest<SigninStatus>('/api/v1/me/signin')
  },

  signin() {
    return rawRequest<SigninResult>('/api/v1/me/signin', { method: 'POST' })
  },

  history(page = 1, size = 20) {
    return rawRequest<HistoryList>(
      `/api/v1/me/history?page=${page}&size=${size}`,
    )
  },

  historyDetail(recordId: string) {
    return rawRequest<HistoryDetail>(`/api/v1/me/history/${recordId}`)
  },

  renameHistory(recordId: string, title: string) {
    return rawRequest<HistoryItem>(`/api/v1/me/history/${recordId}`, {
      method: 'PATCH',
      data: { title },
    })
  },

  deleteHistory(recordId: string) {
    return rawRequest<{ deleted: boolean; id: string }>(
      `/api/v1/me/history/${recordId}`,
      { method: 'DELETE' },
    )
  },

  clearHistory() {
    return rawRequest<{ deleted: number; count: number }>(
      '/api/v1/me/history',
      { method: 'DELETE' },
    )
  },

  mistakes(params: {
    page?: number
    size?: number
    knowledge_point?: string
    mastered?: boolean
  } = {}) {
    const page = params.page || 1
    const size = params.size || 20
    const query = [`page=${page}`, `size=${size}`]
    if (params.knowledge_point) {
      query.push(`knowledge_point=${encodeURIComponent(params.knowledge_point)}`)
    }
    if (params.mastered !== undefined) {
      query.push(`mastered=${params.mastered}`)
    }
    return rawRequest<MistakeList>(`/api/v1/me/mistakes?${query.join('&')}`)
  },

  masterMistake(mistakeId: string, mastered = true) {
    return rawRequest<{ item: MistakeItem }>(
      `/api/v1/me/mistakes/${mistakeId}/master`,
      { method: 'POST', data: { mastered } },
    )
  },

  practiceMistakes(payload: { knowledge_points?: string[]; limit?: number } = {}) {
    return rawRequest<{ session_id: string; status: string; topic: string }>(
      '/api/v1/me/mistakes/practice',
      { method: 'POST', data: payload },
    )
  },

  // ===== 私有知识库 =====

  knowledgeList() {
    return rawRequest<KnowledgeList>('/api/v1/knowledge')
  },

  // ===== 首页主题推荐 =====

  topicRecommendations(params: {
    source: SourceMode
    limit?: number
    exclude?: string[]
  }) {
    const limit = params.limit ?? 4
    const exclude = params.exclude?.length
      ? `&exclude=${encodeURIComponent(params.exclude.join(','))}`
      : ''
    return rawRequest<RecommendationResponse>(
      `/api/v1/recommendations/topics?source=${params.source}&limit=${limit}${exclude}`,
    )
  },

  /** 小程序端：选择会话文件后上传 */
  uploadKnowledge(filePath: string, fileName: string) {
    return ensureToken().then(
      (token) =>
        new Promise<KnowledgeDocument>((resolve, reject) => {
          Taro.uploadFile({
            url: `${BASE_URL}/api/v1/knowledge/documents`,
            filePath,
            name: 'file',
            fileName,
            header: { Authorization: `Bearer ${token}` },
            success: (res) => {
              try {
                const body = JSON.parse(res.data) as Envelope<KnowledgeDocument>
                if (body.code !== 0) {
                  reject(new ApiError(body.code, body.message || '上传失败'))
                  return
                }
                resolve(body.data)
              } catch {
                reject(new ApiError(-1, '上传失败'))
              }
            },
            fail: () => reject(new ApiError(-1, '上传失败')),
          })
        }),
    )
  },

  /** H5 端：浏览器 File 对象上传 */
  uploadKnowledgeFile(file: File) {
    return uploadKnowledgeViaFetch(file)
  },

  retryKnowledge(docId: string) {
    return rawRequest<KnowledgeDocument>(
      `/api/v1/knowledge/documents/${docId}/retry`,
      { method: 'POST' },
    )
  },

  deleteKnowledge(docId: string) {
    return rawRequest<{ deleted: boolean; id: string }>(
      `/api/v1/knowledge/documents/${docId}`,
      { method: 'DELETE' },
    )
  },
}

async function uploadKnowledgeViaFetch(
  file: File,
  retried = false,
): Promise<KnowledgeDocument> {
  const token = await ensureToken()
  const form = new FormData()
  form.append('file', file, file.name)

  let response: Response
  try {
    response = await fetch(`${BASE_URL}/api/v1/knowledge/documents`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
      body: form,
    })
  } catch {
    throw new ApiError(-1, '网络连接失败，请检查后端服务')
  }

  let body: Envelope<KnowledgeDocument>
  try {
    body = (await response.json()) as Envelope<KnowledgeDocument>
  } catch {
    throw new ApiError(-1, '服务返回格式异常')
  }
  if (!body || typeof body.code !== 'number') {
    throw new ApiError(-1, '服务返回格式异常')
  }
  if (body.code === 40101 && !retried) {
    await ensureToken(true)
    return uploadKnowledgeViaFetch(file, true)
  }
  if (body.code !== 0) {
    throw new ApiError(body.code, body.message || '上传失败')
  }
  return body.data
}
