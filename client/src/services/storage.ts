import Taro from '@tarojs/taro'

import type {
  LastSession,
  QuestionType,
  QuizSettings,
  SavedQuizState,
  SourceMode,
  TopicRecommendation,
  User,
} from '@/types/api'

const KEYS = {
  clientId: 'aiq_client_id',
  token: 'aiq_token',
  tokenExp: 'aiq_token_exp',
  user: 'aiq_user',
  loggedOut: 'aiq_logged_out',
  lastSession: 'aiq_last_session',
  exampleTopics: 'aiq_example_topics',
  quizSettings: 'aiq_quiz_settings',
  pendingTopic: 'aiq_pending_topic',
  recommendations: 'aiq_topic_recommendations',
  quizState: (sessionId: string) => `aiq_quiz_${sessionId}`,
}

const QUESTION_TYPES: QuestionType[] = ['single', 'multiple', 'judge']

export function getStorage<T>(key: string, fallback: T): T {
  try {
    const value = Taro.getStorageSync(key)
    if (value === '' || value === null || value === undefined) {
      return fallback
    }
    return value as T
  } catch {
    return fallback
  }
}

export function setStorage(key: string, value: unknown): void {
  try {
    Taro.setStorageSync(key, value)
  } catch {
    // 本地存储失败不阻断主流程
  }
}

export function removeStorage(key: string): void {
  try {
    Taro.removeStorageSync(key)
  } catch {
    // ignore
  }
}

export function ensureClientId(): string {
  const existing = getStorage<string>(KEYS.clientId, '')
  if (existing) {
    return existing
  }
  const created = `c-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
  setStorage(KEYS.clientId, created)
  return created
}

export function getToken(): string {
  return getStorage<string>(KEYS.token, '')
}

export function setToken(token: string, expiresInSeconds: number): void {
  setStorage(KEYS.token, token)
  setStorage(KEYS.tokenExp, Date.now() + expiresInSeconds * 1000)
}

export function getTokenExp(): number {
  return getStorage<number>(KEYS.tokenExp, 0)
}

export function getUser(): User | null {
  return getStorage<User | null>(KEYS.user, null)
}

export function setUser(user: User | null): void {
  if (user) {
    setStorage(KEYS.user, user)
  } else {
    removeStorage(KEYS.user)
  }
}

export function clearAuth(): void {
  removeStorage(KEYS.token)
  removeStorage(KEYS.tokenExp)
  removeStorage(KEYS.user)
}

/** 主动退出后不再自动静默微信登录，直到用户手动登录。 */
export function isLoggedOut(): boolean {
  return getStorage<boolean>(KEYS.loggedOut, false)
}

export function setLoggedOut(value: boolean): void {
  if (value) {
    setStorage(KEYS.loggedOut, true)
  } else {
    removeStorage(KEYS.loggedOut)
  }
}

/** 退出/注销后换一个设备标识，避免匿名请求继续命中旧账号。 */
export function resetClientId(): void {
  removeStorage(KEYS.clientId)
}

/** 清理上一次闯关的本地缓存，避免退出后仍展示旧账号数据。 */
export function clearLearningState(): void {
  removeStorage(KEYS.lastSession)
  try {
    const info = Taro.getStorageInfoSync()
    info.keys
      .filter((key) => key.startsWith('aiq_quiz_'))
      .forEach((key) => removeStorage(key))
  } catch {
    // 本地存储不可用时忽略
  }
}

export function getLastSession(): LastSession | null {
  return getStorage<LastSession | null>(KEYS.lastSession, null)
}

export function setLastSession(session: LastSession): void {
  setStorage(KEYS.lastSession, session)
}

export function patchLastSession(patch: Partial<LastSession>): void {
  const current = getLastSession()
  if (!current) {
    return
  }
  setStorage(KEYS.lastSession, { ...current, ...patch, updatedAt: Date.now() })
}

export function getQuizState(sessionId: string): SavedQuizState | null {
  return getStorage<SavedQuizState | null>(KEYS.quizState(sessionId), null)
}

export function saveQuizState(sessionId: string, state: SavedQuizState): void {
  setStorage(KEYS.quizState(sessionId), state)
}

/** 读取用户自定义的示例题目；没有保存过时使用默认示例。 */
export function getExampleTopics(fallback: string[]): string[] {
  const stored = getStorage<string[] | null>(KEYS.exampleTopics, null)
  if (!Array.isArray(stored)) {
    return fallback
  }
  return stored
    .filter((item): item is string => typeof item === 'string')
    .map((item) => item.trim())
    .filter(Boolean)
    .slice(0, 12)
}

export function setExampleTopics(topics: string[]): void {
  setStorage(KEYS.exampleTopics, topics)
}

export interface RecommendationCache {
  date: string
  source: SourceMode
  items: TopicRecommendation[]
  notice: TopicRecommendationNotice
}

type TopicRecommendationNotice =
  | 'no_knowledge_documents'
  | 'no_more_topics'
  | null

function todayKey(): string {
  const now = new Date()
  return `${now.getFullYear()}-${now.getMonth() + 1}-${now.getDate()}`
}

/** 当天推荐缓存：进首页先展示缓存，再静默刷新，避免区域闪烁。 */
export function getRecommendationCache(
  source: SourceMode,
): RecommendationCache | null {
  const cached = getStorage<RecommendationCache | null>(
    KEYS.recommendations,
    null,
  )
  if (!cached || cached.date !== todayKey() || cached.source !== source) {
    return null
  }
  if (!Array.isArray(cached.items)) {
    return null
  }
  return cached
}

export function setRecommendationCache(
  source: SourceMode,
  items: TopicRecommendation[],
  notice: TopicRecommendationNotice,
): void {
  setStorage(KEYS.recommendations, {
    date: todayKey(),
    source,
    items,
    notice,
  })
}

/** 记住用户上次的出题设置，默认仍为 8 题 / 普通 / 单选 + 判断。 */
export function getQuizSettings(fallback: QuizSettings): QuizSettings {
  const stored = getStorage<Partial<QuizSettings> | null>(
    KEYS.quizSettings,
    null,
  )
  if (!stored || typeof stored !== 'object') {
    return fallback
  }
  const count = Number(stored.count)
  const difficulty =
    stored.difficulty === 'easy' ||
    stored.difficulty === 'normal' ||
    stored.difficulty === 'hard'
      ? stored.difficulty
      : fallback.difficulty
  const rawTypes = Array.isArray(stored.questionTypes)
    ? stored.questionTypes
    : []
  const questionTypes = QUESTION_TYPES.filter((type) =>
    rawTypes.includes(type),
  )
  const source =
    stored.source === 'web' || stored.source === 'kb'
      ? stored.source
      : fallback.source
  return {
    count:
      Number.isFinite(count) && count >= 3 && count <= 20
        ? Math.round(count)
        : fallback.count,
    difficulty,
    questionTypes: questionTypes.length ? questionTypes : fallback.questionTypes,
    source,
  }
}

export function setQuizSettings(settings: QuizSettings): void {
  setStorage(KEYS.quizSettings, settings)
}

/** 「换个说法」时把待改写主题带回首页，填入输入框后即取即用。 */
export function setPendingTopic(topic: string): void {
  setStorage(KEYS.pendingTopic, topic)
}

export function consumePendingTopic(): string {
  const value = getStorage<string>(KEYS.pendingTopic, '')
  if (value) {
    removeStorage(KEYS.pendingTopic)
  }
  return value
}
