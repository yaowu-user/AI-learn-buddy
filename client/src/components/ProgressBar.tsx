import { View } from '@tarojs/components'

interface ProgressBarProps {
  value: number
  variant?: '' | 'yellow' | 'green'
}

export default function ProgressBar({
  value,
  variant = '',
}: ProgressBarProps) {
  const safe = Math.max(0, Math.min(1, value))
  return (
    <View className="progress-track">
      <View
        className={`progress-inner ${variant}`}
        style={{ width: `${safe * 100}%` }}
      />
    </View>
  )
}
