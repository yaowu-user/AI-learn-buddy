import { Text, View } from '@tarojs/components'

import type { Option } from '@/types/api'

export type OptionState = 'idle' | 'selected' | 'correct' | 'wrong' | 'muted'

interface OptionItemProps {
  option: Option
  state: OptionState
  onClick?: () => void
}

export default function OptionItem({
  option,
  state,
  onClick,
}: OptionItemProps) {
  const mark =
    state === 'correct'
      ? '✓'
      : state === 'wrong'
        ? '✗'
        : state === 'selected'
          ? '✓'
          : ''
  return (
    <View className={`option ${state}`} onClick={onClick}>
      <View className="key">{mark || option.key}</View>
      <Text className="opt-text">{option.text}</Text>
      {mark && <Text className="mk">{mark}</Text>}
    </View>
  )
}
