import Taro from '@tarojs/taro'

import { getStorage, setStorage } from '@/services/storage'

export type CompanionMode = 'quiet' | 'standard' | 'lively'

export type CompanionMood =
  | 'happy'
  | 'pencil'
  | 'sweat'
  | 'cheer'
  | 'correct'
  | 'wrong'
  | 'comfort'
  | 'read'
  | 'wave'
  | 'think'
  | 'point'
  | 'tea'
  | 'star'

export interface DiaryEntry {
  id: string
  topic: string
  score: number
  correct: number
  total: number
  date: string
  line: string
}

export interface StickerDef {
  id: string
  name: string
  desc: string
  mood: CompanionMood
}

export interface CompanionState {
  mode: CompanionMode
  sessions: number
  stickers: Record<string, number>
  diary: DiaryEntry[]
  seenSessions: string[]
  interruptedSessionId: string
  updatedAt: number
}

export interface RecordSessionInput {
  id: string
  topic: string
  score: number
  correct: number
  total: number
  weakPoint?: string
}

const KEY = 'aiq_companion_state'

const DEFAULT_STATE: CompanionState = {
  mode: 'standard',
  sessions: 0,
  stickers: {},
  diary: [],
  seenSessions: [],
  interruptedSessionId: '',
  updatedAt: 0,
}

export const COMPANION_MODES: Array<{
  value: CompanionMode
  label: string
  desc: string
}> = [
  { value: 'quiet', label: '安静', desc: '只在小夕旁边待着，不主动说话' },
  { value: 'standard', label: '标准', desc: '关键节点提醒，答题时不打扰' },
  { value: 'lively', label: '热闹', desc: '每道题都会陪你说一句' },
]

const LEVELS = [
  { min: 0, label: '初见', copy: '还在互相熟悉' },
  { min: 3, label: '脸熟', copy: '已经开始记住你的习惯' },
  { min: 7, label: '同桌', copy: '你写题，她在旁边看着' },
  { min: 30, label: '老搭档', copy: '一个眼神就知道你要卡住' },
  { min: 100, label: '传说搭档', copy: '书桌角落的固定座位' },
]

export const STICKERS: StickerDef[] = [
  { id: 'first', name: '初次开闯', desc: '完成第一次闯关', mood: 'happy' },
  { id: 'perfect', name: '满分星星', desc: '一次闯关全部答对', mood: 'star' },
  { id: 'streak7', name: '七日同桌', desc: '连续签到 7 天', mood: 'correct' },
  { id: 'streak30', name: '月度搭子', desc: '连续签到 30 天', mood: 'cheer' },
  { id: 'ten', name: '十关老友', desc: '累计完成 10 次闯关', mood: 'tea' },
  { id: 'fifty', name: '五十关传说', desc: '累计完成 50 次闯关', mood: 'point' },
]

function normalize(raw: Partial<CompanionState> | null): CompanionState {
  if (!raw || typeof raw !== 'object') {
    return { ...DEFAULT_STATE }
  }
  const mode: CompanionMode =
    raw.mode === 'quiet' || raw.mode === 'lively' ? raw.mode : 'standard'
  const stickers =
    raw.stickers && typeof raw.stickers === 'object' ? raw.stickers : {}
  return {
    mode,
    sessions: Number.isFinite(raw.sessions) ? Number(raw.sessions) : 0,
    stickers,
    diary: Array.isArray(raw.diary) ? raw.diary.slice(0, 20) : [],
    seenSessions: Array.isArray(raw.seenSessions)
      ? raw.seenSessions.filter((item) => typeof item === 'string').slice(-300)
      : [],
    interruptedSessionId:
      typeof raw.interruptedSessionId === 'string'
        ? raw.interruptedSessionId
        : '',
    updatedAt: Number.isFinite(raw.updatedAt) ? Number(raw.updatedAt) : 0,
  }
}

export function getCompanionState(): CompanionState {
  return normalize(getStorage<Partial<CompanionState> | null>(KEY, null))
}

function save(state: CompanionState): CompanionState {
  const next = { ...state, updatedAt: Date.now() }
  setStorage(KEY, next)
  return next
}

export function getModeLabel(mode: CompanionMode): string {
  return COMPANION_MODES.find((item) => item.value === mode)?.label || '标准'
}

export function getModeDesc(mode: CompanionMode): string {
  return COMPANION_MODES.find((item) => item.value === mode)?.desc || ''
}

export function setCompanionMode(mode: CompanionMode): CompanionState {
  const state = getCompanionState()
  state.mode = mode
  return save(state)
}

export function syncSessions(count: number): CompanionState {
  const state = getCompanionState()
  if (Number.isFinite(count) && count > state.sessions) {
    state.sessions = Math.max(0, Math.round(count))
    unlockStickers(state, [
      ...(state.sessions >= 1 ? ['first'] : []),
      ...(state.sessions >= 10 ? ['ten'] : []),
      ...(state.sessions >= 50 ? ['fifty'] : []),
    ])
    return save(state)
  }
  return state
}

export function getFamiliarity(sessions: number) {
  const safeSessions = Math.max(0, Math.round(sessions || 0))
  let index = 0
  LEVELS.forEach((level, levelIndex) => {
    if (safeSessions >= level.min) {
      index = levelIndex
    }
  })
  const current = LEVELS[index]
  const next = LEVELS[index + 1]
  const span = next ? next.min - current.min : 1
  const done = Math.min(span, safeSessions - current.min)
  return {
    level: index + 1,
    label: current.label,
    copy: current.copy,
    sessions: safeSessions,
    nextMin: next?.min ?? 0,
    remaining: next ? Math.max(0, next.min - safeSessions) : 0,
    progress: next ? Math.min(1, done / span) : 1,
    maxLevel: LEVELS.length,
  }
}

function unlockStickers(state: CompanionState, ids: string[]): StickerDef[] {
  const unlocked: StickerDef[] = []
  ids.forEach((id) => {
    const sticker = STICKERS.find((item) => item.id === id)
    if (sticker && !state.stickers[id]) {
      state.stickers[id] = Date.now()
      unlocked.push(sticker)
    }
  })
  return unlocked
}

export function evaluateStreakStickers(streak: number): StickerDef[] {
  const state = getCompanionState()
  const ids = [
    ...(streak >= 7 ? ['streak7'] : []),
    ...(streak >= 30 ? ['streak30'] : []),
  ]
  const unlocked = unlockStickers(state, ids)
  if (unlocked.length) {
    save(state)
  }
  return unlocked
}

export function markQuizInterrupted(sessionId: string): void {
  if (!sessionId) {
    return
  }
  const state = getCompanionState()
  state.interruptedSessionId = sessionId
  save(state)
}

export function consumeQuizReturn(sessionId: string): boolean {
  const state = getCompanionState()
  if (sessionId && state.interruptedSessionId === sessionId) {
    state.interruptedSessionId = ''
    save(state)
    return true
  }
  return false
}

function hashString(value: string): number {
  let hash = 0
  for (let index = 0; index < value.length; index += 1) {
    hash = (hash * 31 + value.charCodeAt(index)) >>> 0
  }
  return hash
}

function pick<T>(items: T[], seed: number): T {
  return items[seed % items.length]
}

function diaryLine(score: number, weakPoint?: string): string {
  const base =
    score >= 90
      ? [
          '今天同桌一路开挂，我差点把星星摇断。',
          '这波打得漂亮，错题连门都没摸到。',
          '状态在线，连笔都在替你鼓掌。',
        ]
      : score >= 70
        ? [
            '稳中有进，顺手把两只错题拎了出来。',
            '不算完美，但每一步都踩在点上。',
            '这一关有点小磕碰，整体还是漂亮的。',
          ]
        : score >= 60
          ? [
              '磕磕绊绊过关，但你没停，这很重要。',
              '今天题有点凶，你居然扛到了最后。',
              '分数一般，态度满分，我记下了。',
            ]
          : [
              '今天题有点凶，不过你把它们记下来了，下次报仇。',
              '这一关摔了几跤，但摔过的坑会变成路。',
              '先别皱眉，错题已经被我收进小本本了。',
            ]
  const seed = Math.round(score) + (weakPoint?.length || 0)
  const line = pick(base, seed)
  if (!weakPoint) {
    return line
  }
  return `${line} 薄弱点「${weakPoint}」，我替你圈出来了。`
}

export function recordCompletedSession(input: RecordSessionInput): {
  entry: DiaryEntry | null
  newStickers: StickerDef[]
} {
  const state = getCompanionState()
  if (!input.id || state.seenSessions.includes(input.id)) {
    const entry = state.diary.find((item) => item.id === input.id) || null
    return { entry, newStickers: [] }
  }

  state.sessions += 1
  state.seenSessions = [...state.seenSessions, input.id].slice(-300)
  const now = new Date()
  const date = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(
    2,
    '0',
  )}-${String(now.getDate()).padStart(2, '0')}`
  const entry: DiaryEntry = {
    id: input.id,
    topic: input.topic || '一次闯关',
    score: input.score,
    correct: input.correct,
    total: input.total,
    date,
    line: diaryLine(input.score, input.weakPoint),
  }
  state.diary = [entry, ...state.diary].slice(0, 20)

  const newStickers = unlockStickers(state, [
    'first',
    ...(input.total > 0 && input.correct >= input.total ? ['perfect'] : []),
    ...(state.sessions >= 10 ? ['ten'] : []),
    ...(state.sessions >= 50 ? ['fifty'] : []),
  ])
  save(state)
  return { entry, newStickers }
}

export function getHistoryMood(score: number | null | undefined): CompanionMood {
  if (score === null || score === undefined) {
    return 'happy'
  }
  if (score >= 90) {
    return 'cheer'
  }
  if (score >= 60) {
    return 'happy'
  }
  return 'comfort'
}

export function getQuizCompanionLine(params: {
  mode: CompanionMode
  index: number
  total: number
  type: 'single' | 'multiple' | 'judge'
  answered: boolean
  correct?: boolean
  returning?: boolean
}): string {
  const { mode, index, total, type, answered, correct, returning } = params
  if (mode === 'quiet') {
    return '我在旁边安静看书，你专心答。'
  }
  if (returning && !answered) {
    return '你回来了，刚才那题还在等你。'
  }
  if (answered) {
    return correct
      ? '漂亮，这题拿下。下一题继续趁热。'
      : '错了不亏，解析才是隐藏奖励。'
  }
  if (index === 0) {
    return '开闯。第一题我陪你，先把关键词圈出来。'
  }
  if (index === total - 1) {
    return '最后一题，稳住，别让手感跑了。'
  }
  if (index + 1 === Math.ceil(total / 2)) {
    return '过半了，状态还在，继续。'
  }
  if (type === 'multiple') {
    return '多选题，别漏选项，我帮你数着。'
  }
  if (type === 'judge') {
    return '判断题，先找绝对词，别被它骗了。'
  }
  if (mode === 'lively') {
    return pick(
      [
        '这题不急，我陪你读第二遍。',
        '先圈关键词，再看选项。',
        '卡住就停三秒，我们重来。',
        '你负责想，我负责在旁边不添乱。',
      ],
      index,
    )
  }
  return '先圈关键词，再选。'
}

export function getCornerLine(params: {
  mode: CompanionMode
  answered: boolean
  correct?: boolean
  isLast: boolean
  index: number
  open: boolean
}): string {
  const { mode, answered, correct, isLast, index, open } = params
  if (mode === 'quiet' || !open) {
    return ''
  }
  if (answered) {
    return correct
      ? pick(['漂亮！', '这题有戏。', '稳稳拿下。'], index)
      : pick(
          ['没事，看解析。', '错了不亏。', '我陪你把这坑填了。'],
          index,
        )
  }
  if (isLast) {
    return '最后一题，我在。'
  }
  if (mode === 'lively') {
    return pick(
      ['别急，我在。', '这题有戏。', '慢慢读，我等你。', '稳住，能赢。'],
      index,
    )
  }
  return ''
}

export function getCornerMood(params: {
  mode: CompanionMode
  answered: boolean
  correct?: boolean
  isLast: boolean
}): CompanionMood {
  if (params.answered) {
    return params.correct ? 'correct' : 'wrong'
  }
  if (params.mode === 'quiet') {
    return 'read'
  }
  return params.isLast ? 'point' : 'think'
}

export function getCompanionBarMood(params: {
  mode: CompanionMode
  answered: boolean
  correct?: boolean
  isLast: boolean
  returning: boolean
}): CompanionMood {
  if (params.returning && !params.answered) {
    return 'wave'
  }
  if (params.answered) {
    return params.correct ? 'correct' : 'wrong'
  }
  if (params.mode === 'quiet') {
    return 'tea'
  }
  if (params.mode === 'lively') {
    return params.isLast ? 'cheer' : 'point'
  }
  return params.isLast ? 'cheer' : 'read'
}

export function getFamiliarityMood(level: number): CompanionMood {
  if (level >= 5) {
    return 'star'
  }
  if (level >= 4) {
    return 'tea'
  }
  if (level >= 3) {
    return 'read'
  }
  if (level >= 2) {
    return 'happy'
  }
  return 'wave'
}

export function getReportComment(
  score: number,
  weakPoint?: string,
): { mood: CompanionMood; text: string } {
  const suffix = weakPoint ? ` 今天最该补的是「${weakPoint}」。` : ''
  if (score >= 90) {
    return {
      mood: 'cheer',
      text: `这一仗打得漂亮。别只顾着高兴，挑一个最熟的知识点讲给我听？${suffix}`,
    }
  }
  if (score >= 70) {
    return {
      mood: 'correct',
      text: `稳住了。错的那几处不是运气问题，是下次的加分口。${suffix}`,
    }
  }
  if (score >= 60) {
    return {
      mood: 'happy',
      text: `过关了，但别装没事。把最虚的那个知识点再看一遍。${suffix}`,
    }
  }
  return {
    mood: 'comfort',
    text: `今天题有点凶。先别否定自己，挑一道错题重新讲一遍就算赢。${suffix}`,
  }
}

export function getPosterLine(score: number): string {
  if (score >= 90) {
    return '这一关，她差点把星星摇断。'
  }
  if (score >= 70) {
    return '不算完美，但每一步都算数。'
  }
  if (score >= 60) {
    return '磕磕绊绊，也算往前走了一步。'
  }
  return '摔过的坑，下次就是路。'
}

export async function pickCompanionMode(): Promise<CompanionMode | null> {
  try {
    const result = await Taro.showActionSheet({
      itemList: COMPANION_MODES.map((item) => `${item.label} · ${item.desc}`),
    })
    const mode = COMPANION_MODES[result.tapIndex]?.value
    if (!mode) {
      return null
    }
    setCompanionMode(mode)
    return mode
  } catch {
    return null
  }
}
