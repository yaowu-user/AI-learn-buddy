import { Text, View } from '@tarojs/components'

import { percent } from '@/utils/format'

interface KnowledgeBarProps {
  name: string
  mastery: number
  correct?: number
  total?: number
}

export default function KnowledgeBar({
  name,
  mastery,
  correct,
  total,
}: KnowledgeBarProps) {
  const done = mastery >= 1
  const tone = mastery >= 0.8 ? 'good' : mastery >= 0.5 ? 'mid' : 'bad'
  const color = mastery >= 0.8 ? '#2FBF71' : mastery >= 0.5 ? '#FFD23F' : '#F2544B'

  return (
    <View className={`kp ${done ? 'done' : ''}`}>
      <View className={`kp-mark ${tone}`}>
        {done ? '✓' : mastery < 0.5 ? '!' : '·'}
      </View>
      <View className="kp-main">
        <View className="kp-head">
          <Text className="kp-name">{name || '未分类知识点'}</Text>
          {typeof correct === 'number' && typeof total === 'number' && (
            <Text className="kp-count mono">
              {correct}/{total}
            </Text>
          )}
          <Text className={`kp-val ${tone}`}>{percent(mastery)}</Text>
        </View>
        <View className="bar">
          <View
            className="bar-in"
            style={{
              width: `${Math.max(0, Math.min(1, mastery)) * 100}%`,
              background: color,
            }}
          />
        </View>
      </View>
    </View>
  )
}
