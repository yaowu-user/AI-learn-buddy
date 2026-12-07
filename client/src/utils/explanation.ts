const MARKERS = ['常见误区', '易错点', '注意：', '记住：', '小提示']

export interface ExplanationParts {
  why: string
  pitfall: string
}

/**
 * 后端只返回一段解析。为了贴近原型的「为什么 / 易错点」两段式，
 * 在解析文字里出现明确标记时拆分，否则完整放在「为什么」，不编造内容。
 */
export function splitExplanation(text: string): ExplanationParts {
  const content = (text || '').trim()
  for (const marker of MARKERS) {
    const index = content.indexOf(marker)
    if (index > 8) {
      return {
        why: content.slice(0, index).trim(),
        pitfall: content.slice(index).trim(),
      }
    }
  }
  // 没有显式标记时，按第一句切开：前半句讲原因，后半句多为易错提醒
  const stop = content.indexOf('。')
  if (stop > 0 && content.length - stop > 12) {
    return {
      why: content.slice(0, stop + 1).trim(),
      pitfall: content.slice(stop + 1).trim(),
    }
  }
  return { why: content, pitfall: '' }
}
