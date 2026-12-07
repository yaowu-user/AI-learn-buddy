import type { AnswerValue, MistakeItem } from '@/types/api'

export function formatDuration(ms: number): string {
  const totalSeconds = Math.max(0, Math.round(ms / 1000))
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60
  return `${minutes}'${String(seconds).padStart(2, '0')}"`
}

export function formatEta(remaining: number): string {
  const seconds = Math.max(1, Math.ceil(remaining * 1.5))
  return `约 ${seconds} 秒`
}

export function percent(value: number): string {
  return `${Math.round(value * 100)}%`
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) {
    return ''
  }
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) {
    return ''
  }
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${date.getMonth() + 1}月${date.getDate()}日 ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

function answerText(value: AnswerValue | null | undefined): string {
  if (value === null || value === undefined || value === '') {
    return '—'
  }
  if (typeof value === 'boolean') {
    return value ? '正确' : '错误'
  }
  if (Array.isArray(value)) {
    return value.length
      ? [...value].map((item) => String(item).toUpperCase()).sort().join('、')
      : '—'
  }
  return String(value).toUpperCase()
}

export function formatMistakeForCopy(item: MistakeItem): string {
  const lines: string[] = [
    `【知识点】${item.knowledge_point || '—'}`,
    `【题目】${item.stem}`,
  ]

  if (item.options && item.options.length > 0) {
    lines.push('【选项】')
    item.options.forEach((option) => {
      lines.push(`${option.key}. ${option.text}`)
    })
  }

  lines.push(`【你的答案】${item.your_answer || '—'}`)
  lines.push(`【正确答案】${answerText(item.answer)}`)

  if (item.explanation) {
    lines.push(`【解析】${item.explanation}`)
  }

  return lines.join('\n')
}

export function formatAnswer(
  type: string,
  value: string | boolean | string[] | null | undefined,
): string {
  if (value === null || value === undefined || value === '') {
    return '未作答'
  }
  if (type === 'judge') {
    return value === true || value === 'true' || value === '正确' ? '正确' : '错误'
  }
  if (Array.isArray(value)) {
    return value.length
      ? [...value].map((item) => String(item).toUpperCase()).sort().join('、')
      : '未作答'
  }
  return String(value).toUpperCase()
}
