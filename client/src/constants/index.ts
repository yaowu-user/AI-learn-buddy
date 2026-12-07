import type {
  Difficulty,
  FeedbackType,
  QuestionType,
  SourceMode,
} from '@/types/api'

// 默认不再内置固定示例，首页由推荐接口提供；用户自定义题目作为“我的常用”置顶
export const DEFAULT_PINNED_TOPICS: string[] = []

// 推荐接口不可用时的本地兜底主题池（按天轮换）
export const FALLBACK_TOPIC_POOL = [
  'Python 列表与元组',
  'HTTP 与 HTTPS 的区别',
  'TCP 三次握手',
  '数据库索引原理',
  '进程与线程的区别',
  'Git 分支合并',
  '光合作用',
  '牛顿三大定律',
  '细胞的结构',
  '疫苗的作用原理',
  '黑洞的形成',
  '唐朝为什么灭亡',
  '丝绸之路的影响',
  '工业革命的影响',
  '高效会议方法',
  '结构化表达',
  '时间管理四象限',
  '英语时态体系',
  '写作逻辑连接词',
  '行测资料分析技巧',
  '申论文章结构',
  '膳食营养搭配',
  '睡眠与生物钟',
  '家庭理财基础',
]

export const COUNT_OPTIONS = [5, 6, 7, 8, 9, 10]

export const DIFFICULTY_OPTIONS: Array<{ label: string; value: Difficulty }> = [
  { label: '简单', value: 'easy' },
  { label: '普通', value: 'normal' },
  { label: '困难', value: 'hard' },
]

export const QUESTION_TYPE_OPTIONS: Array<{
  label: string
  value: QuestionType
  hint: string
}> = [
  { label: '单选', value: 'single', hint: '四选一' },
  { label: '多选', value: 'multiple', hint: '选出全部正确项' },
  { label: '判断', value: 'judge', hint: '对或错' },
]

export const DEFAULT_QUIZ_SETTINGS = {
  count: 8,
  difficulty: 'normal' as Difficulty,
  questionTypes: ['single', 'judge'] as QuestionType[],
  source: 'auto' as SourceMode,
}

export const DATA_SOURCE_OPTIONS: Array<{
  label: string
  value: SourceMode
  hint: string
}> = [
  { label: '智能选择', value: 'auto', hint: '知识库优先，不足再联网' },
  { label: '仅知识库', value: 'kb', hint: '只用我上传的私有资料' },
  { label: '仅联网', value: 'web', hint: '只用公开网络资料' },
]

export const FEEDBACK_OPTIONS: FeedbackType[] = [
  { label: '答案错误', value: 'wrong_answer' },
  { label: '讲解不清楚', value: 'bad_explanation' },
  { label: '题目有歧义', value: 'ambiguous' },
  { label: '其他问题', value: 'other' },
]

export const COLD_TIP = '听说第 7 题最容易翻车，要不要赌一把？'

export const AI_NOTE = 'AI 生成内容可能不准确 · 客观知识可放心闯关'
