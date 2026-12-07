import { Text, View } from '@tarojs/components'

import type { SessionStage } from '@/types/api'

const FALLBACK_STAGES = ['拆解知识点', '正在命题', '校对答案与讲解']

interface StageListProps {
  done: number
  total: number
  stages?: SessionStage[]
}

export default function StageList({ done, total, stages }: StageListProps) {
  if (stages && stages.length > 0) {
    return (
      <View className="stages">
        {stages.map((stage, index) => {
          const label =
            stage.key === 'generating' && total > 0
              ? `${stage.label}（${done}/${total}）`
              : stage.label
          return (
            <View className={`stage ${stage.state}`} key={stage.key}>
              <View className="stage-dot">
                {stage.state === 'done' ? '✓' : index + 1}
              </View>
              <Text>{label}</Text>
              {stage.state === 'now' && (
                <Text className="stage-now">进行中</Text>
              )}
            </View>
          )
        })}
      </View>
    )
  }

  const ratio = total > 0 ? done / total : 0

  const stateOf = (index: number): 'done' | 'now' | 'pending' => {
    if (ratio >= 1) {
      return 'done'
    }
    if (ratio <= 0) {
      return index === 0 ? 'now' : 'pending'
    }
    if (ratio < 0.5) {
      if (index === 0) return 'done'
      return index === 1 ? 'now' : 'pending'
    }
    if (index < 2) return 'done'
    return 'now'
  }

  return (
    <View className="stages">
      {FALLBACK_STAGES.map((stage, index) => {
        const state = stateOf(index)
        return (
          <View className={`stage ${state}`} key={stage}>
            <View className="stage-dot">
              {state === 'done' ? '✓' : index + 1}
            </View>
            <Text>
              {index === 1 ? `正在命题（${done}/${total}）` : stage}
            </Text>
            {state === 'now' && <Text className="stage-now">进行中</Text>}
          </View>
        )
      })}
    </View>
  )
}
