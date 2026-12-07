import { Text, View } from '@tarojs/components'

interface ScoreStampProps {
  score: number
  level: string
}

export default function ScoreStamp({ score, level }: ScoreStampProps) {
  return (
    <View className="stamp">
      <Text className="stamp-num">{score}</Text>
      <Text className="stamp-label">{level} · 通关</Text>
    </View>
  )
}
