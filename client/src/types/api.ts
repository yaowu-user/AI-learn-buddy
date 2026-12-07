export type Difficulty = 'easy' | 'normal' | 'hard'
export type QuestionType = 'single' | 'multiple' | 'judge'
/** auto=智能选择，web=仅联网，kb=仅私有知识库 */
export type SourceMode = 'auto' | 'web' | 'kb'

/** 单选/判断为字符串或布尔值，多选为选项 key 数组 */
export type AnswerValue = string | boolean | string[]

export interface QuizSettings {
  count: number
  difficulty: Difficulty
  questionTypes: QuestionType[]
  source: SourceMode
}

export interface Option {
  key: string
  text: string
}

/** 服务端根据证据编号映射出的真实来源；模型不得提供 URL */
export type SourceType = 'search' | 'extract' | 'knowledge'

/** 首页推荐类型 */
export type RecommendationKind = 'knowledge' | 'weak_point' | 'daily' | 'resume'

export interface TopicRecommendation {
  topic: string
  reason: string
  kind: RecommendationKind
  source: 'kb' | 'web'
}

export interface RecommendationResponse {
  items: TopicRecommendation[]
  notice: 'no_knowledge_documents' | 'no_more_topics' | null
  generated_at: string
}

export interface SourceRef {
  ref: string
  title: string
  site?: string
  url: string
  date?: string | null
  /** search=搜索摘要，extract=网页全文 */
  source_type?: SourceType
}

export interface ToolTraceItem {
  tool: string
  arguments?: Record<string, unknown>
  elapsed_ms?: number
  result_count?: number
  error?: string | null
}

export interface RetrievalPlan {
  input_type?: 'keyword' | 'url'
  locale?: string
  goal?: string
  source_url?: string | null
  preferred_tools?: string[]
  search_depth?: string
  country?: string | null
  language?: string
  complex_topic?: boolean
}

export type InputType = 'keyword' | 'url'

export interface TopicCandidate {
  topic: string
  domain: string
  reason?: string
}

export interface TopicResolution {
  canonical_topic: string
  domain: string
  aliases?: string[]
  confidence: number
  candidates: TopicCandidate[]
  needs_confirm: boolean
  reason?: string
}

export type SessionStageState = 'done' | 'now' | 'pending'

export interface SessionStage {
  key: string
  label: string
  state: SessionStageState
}

export interface SessionError {
  code: string
  message: string
  suggestions: string[]
}

export interface Question {
  id: string
  seq: number
  type: QuestionType
  stem: string
  options: Option[]
  answer: AnswerValue
  explanation: string
  knowledge_point: string
  source_refs?: string[]
  sources?: SourceRef[]
  evidence_quote?: string
  confidence?: 'high' | 'medium'
}

export interface SessionView {
  session_id: string
  status: string
  topic: string
  title: string
  progress: { done: number; total: number }
  questions: Question[] | null
  error_message?: string | null
  stage?: string | null
  stages?: SessionStage[]
  topic_resolution?: TopicResolution | null
  as_of?: string | null
  freshness?: 'fresh' | 'recent' | 'stale' | 'unknown' | null
  dropped_count?: number
  error?: SessionError | null
  ungrounded?: boolean
  input_type?: InputType
  source_url?: string | null
  source_mode?: SourceMode
  knowledge_used?: boolean
  locale?: string
  retrieval_plan?: RetrievalPlan | null
  tool_trace?: ToolTraceItem[]
}

export interface KnowledgePointStat {
  name: string
  total: number
  correct: number
  mastery: number
}

export interface WeakPoint {
  name: string
  reason: string
  question_seqs?: number[]
}

export interface MistakeDiagnosis {
  seq: number
  stem?: string
  knowledge_point?: string
  your_answer: string
  correct_answer: string
  why_wrong: string
  tip: string
}

export interface Report {
  score: number
  accuracy: number
  level: string
  summary: string
  knowledge_points: KnowledgePointStat[]
  weak_points: WeakPoint[]
  mistake_diagnosis: MistakeDiagnosis[]
  next_steps: string[]
  disclaimer: string
  total_time_ms?: number
}

export interface MistakeStat {
  seq: number
  question_id: string
  stem: string
  your_answer: string
  correct_answer: string
  explanation: string
  knowledge_point: string
  time_spent_ms: number
}

export interface LocalStats {
  score: number
  accuracy: number
  level: string
  correct: number
  total: number
  answered: number
  knowledge_points: KnowledgePointStat[]
  mistakes: MistakeStat[]
  total_time_ms: number
  avg_time_ms: number
}

export interface ReportResponse {
  status: 'generating' | 'ready' | 'failed'
  report?: Report
  local_stats?: LocalStats
  share_id?: string | null
  topic?: string
  as_of?: string | null
  freshness?: 'fresh' | 'recent' | 'stale' | 'unknown' | null
}

export interface SharedReport {
  share_id: string
  topic: string
  title: string
  report: Report
}

export interface LastSession {
  sessionId: string
  topic: string
  status: string
  score?: number
  correct?: number
  total?: number
  level?: string
  shareId?: string
  updatedAt: number
}

export interface SavedAnswer {
  selected: AnswerValue
  isCorrect: boolean
  timeSpentMs: number
}

export interface SavedQuizState {
  answers: Record<string, SavedAnswer>
  index: number
}

export interface FeedbackType {
  label: string
  value: 'wrong_answer' | 'bad_explanation' | 'ambiguous' | 'other'
}

// ===== 用户系统 =====

export interface User {
  id: string
  nickname: string
  avatar_url: string | null
  openid_bound: boolean
  coins: number
  sign_streak: number
  last_sign_date: string | null
  created_at: string | null
  last_login_at: string | null
}

export interface SigninRewardDay {
  day: number
  coins: number
}

export interface SigninStatus {
  signed_today: boolean
  streak: number
  next_day: number
  coins: number
  today_reward: number
  next_reward: number
  rewards: SigninRewardDay[]
}

export interface SigninResult extends SigninStatus {
  reward: number
  already_signed: boolean
  user: User
}

export interface WeakPointStat {
  name: string
  count: number
}

export interface UserStats {
  quiz_count: number
  total_questions: number
  total_correct: number
  avg_score: number
  xp: number
  level: number
  level_name: string
  next_level_xp: number
  streak_days: number
  weak_points: WeakPointStat[]
  mistake_total: number
  mistake_mastered: number
}

export interface MeResponse {
  user: User
  stats: UserStats
}

export interface AuthResponse {
  token: string
  /** 兼容旧后端字段 */
  anon_token: string
  expires_in: number
  user: User | null
}

export interface HistoryItem {
  id: string
  topic: string
  title: string
  score: number | null
  level: string | null
  accuracy: number | null
  correct_count: number
  question_count: number
  status: string
  share_id: string | null
  created_at: string | null
}

export interface HistoryList {
  items: HistoryItem[]
  total: number
  page: number
  size: number
}

export interface HistoryDetail extends HistoryItem {
  report: Report | null
  local_stats: LocalStats | null
  questions: Question[] | null
  answers: Record<string, SavedAnswer> | null
}

export interface MistakeItem {
  id: string
  record_id: string
  question_id: string
  seq: number
  stem: string
  options: Option[] | null
  answer: AnswerValue | null
  explanation: string
  knowledge_point: string
  your_answer: string
  mastered: boolean
  review_count: number
  mastered_at: string | null
  created_at: string | null
}

export interface MistakeList {
  items: MistakeItem[]
  total: number
  page: number
  size: number
  knowledge_points: Array<{ name: string; count: number }>
}

// ===== 私有知识库 =====

export type KnowledgeStatus = 'processing' | 'ready' | 'failed'

export interface KnowledgeDocument {
  id: string
  filename: string
  file_type: string
  size_bytes: number
  status: KnowledgeStatus
  chunk_count: number
  char_count: number
  embedding_mode: 'dashscope' | 'hash' | ''
  embedding_model: string
  error_message: string
  created_at: string | null
  updated_at: string | null
}

export interface KnowledgeQuota {
  used: number
  limit: number
  max_file_mb: number
}

export interface KnowledgeEmbedding {
  mode: 'dashscope' | 'hash'
  model: string
  dim: number
}

export interface KnowledgeList {
  items: KnowledgeDocument[]
  total: number
  quota: KnowledgeQuota
  embedding: KnowledgeEmbedding
  supported_extensions: string[]
}
