import { useEffect, useState } from 'react'
import { Input, Text, View } from '@tarojs/components'

interface RenameModalProps {
  visible: boolean
  initialValue?: string
  title?: string
  placeholder?: string
  submitting?: boolean
  onCancel: () => void
  onSubmit: (value: string) => void
}

export default function RenameModal({
  visible,
  initialValue = '',
  title = '重命名记录',
  placeholder = '输入记录名称',
  submitting = false,
  onCancel,
  onSubmit,
}: RenameModalProps) {
  const [draft, setDraft] = useState(initialValue)

  useEffect(() => {
    if (visible) {
      setDraft(initialValue)
    }
  }, [visible, initialValue])

  if (!visible) {
    return null
  }

  const submit = () => {
    if (submitting) {
      return
    }
    onSubmit(draft.trim())
  }

  return (
    <View className="modal-mask" onClick={onCancel}>
      <View className="rename-modal" onClick={(event) => event.stopPropagation()}>
        <Text className="rename-title hand">{title}</Text>
        <Text className="rename-tip">给这次闯关起一个更好记的名字</Text>
        <Input
          className="rename-input"
          value={draft}
          focus
          maxlength={120}
          placeholder={placeholder}
          onInput={(event) => setDraft(event.detail.value)}
          onConfirm={submit}
        />
        <View className="rename-actions">
          <View className="rename-btn" onClick={onCancel}>
            取消
          </View>
          <View className={`rename-btn ok ${submitting ? 'busy' : ''}`} onClick={submit}>
            {submitting ? '保存中…' : '保存'}
          </View>
        </View>
      </View>
    </View>
  )
}
