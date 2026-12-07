import type { LocalStats, Report } from '@/types/api'

const DISCLAIMER = '本报告由 AI 生成，仅供参考，请以权威教材为准。'

export function localStatsToReport(stats: LocalStats): Report {
  const weakPoints = stats.knowledge_points
    .filter((point) => point.mastery < 1)
    .map((point) => ({
      name: point.name,
      reason: `该知识点正确率 ${Math.round(point.mastery * 100)}%，建议重点复习。`,
      question_seqs: stats.mistakes
        .filter((item) => item.knowledge_point === point.name)
        .map((item) => item.seq),
    }))

  const mistakeDiagnosis = stats.mistakes.map((item) => ({
    seq: item.seq,
    stem: item.stem,
    knowledge_point: item.knowledge_point,
    your_answer: item.your_answer,
    correct_answer: item.correct_answer,
    why_wrong: `正确答案是 ${item.correct_answer}，你选择了 ${item.your_answer}。`,
    tip: item.explanation,
  }))

  const weakNames = weakPoints.map((item) => item.name)
  const summary = weakNames.length
    ? `本次共 ${stats.total} 题，答对 ${stats.correct} 题，掌握度 ${stats.score} 分。薄弱点集中在：${weakNames.join('、')}。`
    : `本次共 ${stats.total} 题，全部答对，掌握度 ${stats.score} 分，表现稳定。`

  return {
    score: stats.score,
    accuracy: stats.accuracy,
    level: stats.level,
    summary,
    knowledge_points: stats.knowledge_points,
    weak_points: weakPoints,
    mistake_diagnosis: mistakeDiagnosis,
    next_steps: weakNames.length
      ? [
          `复习薄弱知识点：${weakNames.join('、')}`,
          '隔天再做一组同主题的题巩固',
          '把错题讲解用自己的话复述一遍',
        ]
      : ['隔天再测一次，巩固长期记忆', '尝试把核心概念讲给别人听'],
    disclaimer: DISCLAIMER,
    total_time_ms: stats.total_time_ms,
  }
}
