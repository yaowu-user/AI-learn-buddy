import { useEffect, useState } from 'react'
import { Text, View } from '@tarojs/components'
import Taro, { useDidShow } from '@tarojs/taro'

import { DEFAULT_QUIZ_SETTINGS } from '@/constants'
import { api } from '@/services/api'
import { getQuizSettings, setQuizSettings } from '@/services/storage'
import type { KnowledgeDocument, KnowledgeList } from '@/types/api'
import { IS_H5 } from '@/utils/env'

import './index.scss'

function formatSize(bytes: number) {
  if (bytes >= 1024 * 1024) {
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
  }
  return `${Math.max(1, Math.round(bytes / 1024))} KB`
}

export default function KnowledgePage() {
  const [data, setData] = useState<KnowledgeList | null>(null)
  const [loading, setLoading] = useState(true)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState('')

  const load = async (silent = false) => {
    if (!silent) {
      setLoading(true)
    }
    try {
      const result = await api.knowledgeList()
      setData(result)
      setError('')
    } catch (err) {
      setError(err instanceof Error ? err.message : '知识库加载失败')
    } finally {
      if (!silent) {
        setLoading(false)
      }
    }
  }

  useDidShow(() => {
    void load()
  })

  const processing = Boolean(
    data?.items.some((item) => item.status === 'processing'),
  )

  useEffect(() => {
    if (!processing) {
      return
    }
    const timer = setInterval(() => {
      void load(true)
    }, 1500)
    return () => clearInterval(timer)
  }, [processing])

  const runUpload = async (task: () => Promise<KnowledgeDocument>) => {
    setUploading(true)
    try {
      await task()
      Taro.showToast({ title: '已上传，正在解析', icon: 'none' })
      await load(true)
    } catch (err) {
      Taro.showToast({
        title: err instanceof Error ? err.message : '上传失败，请重试',
        icon: 'none',
      })
    } finally {
      setUploading(false)
    }
  }

  const pickH5File = () => {
    const input = document.createElement('input')
    input.type = 'file'
    input.accept = '.pdf,.docx,.md,.txt'
    input.style.display = 'none'
    input.onchange = () => {
      const file = input.files?.[0]
      input.remove()
      if (file) {
        void runUpload(() => api.uploadKnowledgeFile(file))
      }
    }
    document.body.appendChild(input)
    input.click()
  }

  const pickFile = async () => {
    if (uploading) {
      return
    }
    if (IS_H5) {
      pickH5File()
      return
    }
    try {
      const result = await Taro.chooseMessageFile({
        count: 1,
        type: 'file',
        extension: ['pdf', 'docx', 'md', 'txt'],
      })
      const file = result.tempFiles?.[0]
      if (file) {
        await runUpload(() => api.uploadKnowledge(file.path, file.name))
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err)
      if (!message.toLowerCase().includes('cancel')) {
        Taro.showToast({ title: '选择文件失败', icon: 'none' })
      }
    }
  }

  const remove = async (doc: KnowledgeDocument) => {
    const result = await Taro.showModal({
      title: '删除文档',
      content: `确定删除「${doc.filename}」吗？对应知识片段会一并清理。`,
      confirmText: '删除',
      confirmColor: '#f2544b',
    })
    if (!result.confirm) {
      return
    }
    try {
      await api.deleteKnowledge(doc.id)
      await load(true)
    } catch (err) {
      Taro.showToast({
        title: err instanceof Error ? err.message : '删除失败',
        icon: 'none',
      })
    }
  }

  const retry = async (doc: KnowledgeDocument) => {
    try {
      await api.retryKnowledge(doc.id)
      await load(true)
    } catch (err) {
      Taro.showToast({
        title: err instanceof Error ? err.message : '重试失败',
        icon: 'none',
      })
    }
  }

  const startKbQuiz = () => {
    const settings = getQuizSettings(DEFAULT_QUIZ_SETTINGS)
    setQuizSettings({ ...settings, source: 'kb' })
    void Taro.switchTab({ url: '/pages/index/index' })
  }

  const embeddingLabel = data
    ? data.embedding.mode === 'hash'
      ? '本地哈希向量（未配置百炼 Key）'
      : `百炼 ${data.embedding.model} · ${data.embedding.dim} 维`
    : ''

  return (
    <View className="page knowledge">
      <View className="kb-hero">
        <Text className="kb-kicker mono">PRIVATE KNOWLEDGE</Text>
        <Text className="kb-title hand">我的知识库</Text>
        <Text className="kb-sub">上传私有资料，AI 只基于你的内容命题</Text>
      </View>

      <View className="kb-upload-card">
        <View className="kb-quota-row">
          <Text className="kb-quota">
            {data?.quota.used ?? 0}/{data?.quota.limit ?? 20} 篇
          </Text>
          <Text className="kb-quota-hint">
            单文件 ≤ {data?.quota.max_file_mb ?? 10} MB
          </Text>
        </View>
        <View
          className={`kb-upload-btn ${uploading ? 'off' : ''}`}
          onClick={() => void pickFile()}
        >
          {uploading ? '正在上传…' : '＋ 上传文档'}
        </View>
        <Text className="kb-formats">
          支持{' '}
          {(data?.supported_extensions ?? ['pdf', 'docx', 'md', 'txt'])
            .map((item) => item.toUpperCase())
            .join(' / ')}
          ，上传后自动解析并建立索引
        </Text>
        {embeddingLabel && (
          <Text className="kb-embedding">向量模型：{embeddingLabel}</Text>
        )}
      </View>

      <View className="kb-section">
        <Text className="kb-section-title">已上传文档</Text>
        <Text className="kb-section-count">{data?.total ?? 0} 篇</Text>
      </View>

      {loading && !data && <Text className="kb-empty">正在加载…</Text>}

      {error && (
        <View className="kb-error" onClick={() => void load()}>
          <Text>{error}</Text>
          <Text className="kb-error-retry">重试</Text>
        </View>
      )}

      {!loading && data && data.items.length === 0 && (
        <View className="kb-empty-card">
          <Text className="kb-empty-title">还没有文档</Text>
          <Text className="kb-empty-copy">
            上传员工培训资料、客服知识库、内部题库或任意笔记，
            就能基于私有内容出题。
          </Text>
        </View>
      )}

      {data?.items.map((doc) => (
        <View className={`kb-doc ${doc.status}`} key={doc.id}>
          <View className="kb-doc-head">
            <View className="kb-doc-icon">
              {(doc.file_type || 'txt').toUpperCase().slice(0, 3)}
            </View>
            <View className="kb-doc-main">
              <Text className="kb-doc-name">{doc.filename}</Text>
              <Text className="kb-doc-meta">
                {formatSize(doc.size_bytes)} ·{' '}
                {doc.status === 'ready'
                  ? `${doc.chunk_count} 个知识片段`
                  : doc.status === 'processing'
                    ? '解析中…'
                    : '解析失败'}
              </Text>
            </View>
            <Text className={`kb-status ${doc.status}`}>
              {doc.status === 'ready'
                ? '就绪'
                : doc.status === 'processing'
                  ? '解析中'
                  : '失败'}
            </Text>
          </View>

          {doc.status === 'failed' && (
            <Text className="kb-doc-error">
              {doc.error_message || '文档解析失败，请重试'}
            </Text>
          )}

          <View className="kb-doc-actions">
            {doc.status === 'failed' && (
              <Text className="kb-action" onClick={() => void retry(doc)}>
                重试
              </Text>
            )}
            <Text
              className="kb-action danger"
              onClick={() => void remove(doc)}
            >
              删除
            </Text>
          </View>
        </View>
      ))}

      <View className="kb-cta" onClick={startKbQuiz}>
        用知识库出题 →
      </View>
      <Text className="kb-note">
        知识库仅当前账号可见；删除文档会同时清理对应向量。
      </Text>
      <View className="spacer" />
    </View>
  )
}
