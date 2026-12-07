import { Image, Text, View } from '@tarojs/components'

import Mascot from '@/components/Mascot'
import Tag from '@/components/Tag'
import type { KnowledgePointStat } from '@/types/api'
import { percent } from '@/utils/format'
import qrDemo from '@/assets/qr-demo.png'

export interface PosterData {
  topic: string
  score: number
  level: string
  total: number
  correct: number
  timeText: string
  companionLine: string
  knowledgePoints: KnowledgePointStat[]
}

interface PosterCardProps {
  data: PosterData
}

export default function PosterCard({ data }: PosterCardProps) {
  const topic = data.topic.length > 12 ? `${data.topic.slice(0, 12)}…` : data.topic

  return (
    <View className="poster-card" id="poster-card">
      <Tag>学习闯关</Tag>

      <Text className="p-title hand">
        我通关了{'\n'}「{topic}」
      </Text>

      <View className="p-score">
        <Text className="p-num">{data.score}</Text>
        <Text className="p-unit">分</Text>
      </View>

      <Text className="p-meta">
        {data.level} · {data.total} 题对 {data.correct} 题 · 用时{' '}
        {data.timeText}
      </Text>

      <View className="p-kps">
        {data.knowledgePoints.slice(0, 3).map((point) => (
          <View className="p-kp" key={point.name}>
            {point.name.slice(0, 6)} {percent(point.mastery)}
          </View>
        ))}
      </View>

      <Mascot mood="cheer" size={72} className="p-mascot" />
      <Text className="p-companion">「{data.companionLine}」</Text>

      <View className="p-qr">
        <Image className="p-qr-img" src={qrDemo} mode="aspectFit" />
      </View>
      <Text className="p-note">长按识别 · 你也来闯一关</Text>
    </View>
  )
}
