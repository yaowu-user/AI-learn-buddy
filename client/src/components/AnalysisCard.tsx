import { Text, View } from '@tarojs/components'
import Taro from '@tarojs/taro'

import { splitExplanation } from '@/utils/explanation'
import { IS_H5 } from '@/utils/env'
import { formatAnswer } from '@/utils/format'
import type { AnswerValue, Question } from '@/types/api'

interface AnalysisCardProps {
  question: Question
  selected: AnswerValue
  isCorrect: boolean
  onFeedback: () => void
}

export default function AnalysisCard({
  question,
  selected,
  isCorrect,
  onFeedback,
}: AnalysisCardProps) {
  const parts = splitExplanation(question.explanation)
  const correctAnswer = formatAnswer(question.type, question.answer)
  const yourAnswer = formatAnswer(question.type, selected)

  const openSource = (url: string) => {
    if (!url) {
      return
    }
    if (url.startsWith('kb://')) {
      void Taro.showToast({ title: '该来源为私有知识库片段', icon: 'none' })
      return
    }
    if (IS_H5) {
      window.open(url, '_blank', 'noopener,noreferrer')
      return
    }
    void Taro.setClipboardData({ data: url }).then(() =>
      Taro.showToast({ title: '链接已复制，可在浏览器打开', icon: 'none' }),
    )
  }

  return (
    <View className="analysis">
      <View className="analysis-head">
        <Text className="analysis-label">解析</Text>
        <Text className="analysis-answer">
          正确答案 <Text className="ans">{correctAnswer}</Text>
          {!isCorrect && <Text className="your">· 你选了 {yourAnswer}</Text>}
        </Text>
      </View>
      <Text className="analysis-p">
        <Text className="em">为什么：</Text>
        {parts.why}
      </Text>
      {parts.pitfall && (
        <Text className="analysis-p">
          <Text className="em">易错点：</Text>
          {parts.pitfall}
        </Text>
      )}
      {question.evidence_quote && (
        <Text className="analysis-p analysis-evidence">
          <Text className="em">依据：</Text>
          {question.evidence_quote}
        </Text>
      )}
      {question.sources && question.sources.length > 0 && (
        <View className="analysis-sources">
          <Text className="analysis-source-label">来源</Text>
          <View className="analysis-chips">
            {question.sources.map((source) => (
              <View
                className="source-chip"
                key={`${source.ref}-${source.url}`}
                onClick={() => openSource(source.url)}
              >
                <Text className="source-site">
                  {source.source_type === 'knowledge'
                    ? '知识库'
                    : source.site || '网页'}
                </Text>
                {source.source_type === 'extract' && (
                  <Text className="source-type">全文</Text>
                )}
                {source.source_type === 'knowledge' && (
                  <Text className="source-type">片段</Text>
                )}
                {source.date && (
                  <Text className="source-date">{source.date.slice(0, 10)}</Text>
                )}
              </View>
            ))}
          </View>
        </View>
      )}
      <View className="feedback" onClick={onFeedback}>
        这题有问题？点这里反馈 →
      </View>
    </View>
  )
}
