import { Text, View } from '@tarojs/components'

import Mascot from '@/components/Mascot'

interface ResultBannerProps {
  correct: boolean
}

export default function ResultBanner({ correct }: ResultBannerProps) {
  return (
    <View className={`result ${correct ? 'ok' : 'bad'}`}>
      <View className="result-copy">
        <View className="result-line">
          <Text className="result-icon">{correct ? '叮！' : '啪！'}</Text>
          <Text className="result-title">{correct ? '答对了' : '踩了个坑'}</Text>
        </View>
        <Text className="result-note">
          {correct ? '+10 经验，手感来了' : '盲区被看见了，解析在下面'}
        </Text>
      </View>
      <Mascot
        mood={correct ? 'correct' : 'wrong'}
        size={56}
        className="result-mascot"
      />
    </View>
  )
}
