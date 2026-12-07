import { PropsWithChildren } from 'react'
import { View } from '@tarojs/components'

interface TagProps {
  variant?: '' | 'yellow' | 'green' | 'red' | 'blue' | 'ink'
  className?: string
}

export default function Tag({
  variant = '',
  className = '',
  children,
}: PropsWithChildren<TagProps>) {
  return <View className={`tag ${variant} ${className}`}>{children}</View>
}
