import { useState } from 'react'
import { Text, View } from '@tarojs/components'
import Taro, { useDidShow } from '@tarojs/taro'

import Mascot from '@/components/Mascot'
import Tag from '@/components/Tag'
import { api } from '@/services/api'
import { setLastSession } from '@/services/storage'
import type { MistakeItem } from '@/types/api'
import { formatMistakeForCopy } from '@/utils/format'

import './index.scss'

const PAGE_SIZE = 20

type MasteredFilter = 'all' | 'false' | 'true'

function correctAnswerText(item: MistakeItem): string {
  if (typeof item.answer === 'boolean') {
    return item.answer ? '正确' : '错误'
  }
  return item.answer ? String(item.answer) : '—'
}

export default function MistakesPage() {
  const [items, setItems] = useState<MistakeItem[]>([])
  const [points, setPoints] = useState<Array<{ name: string; count: number }>>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [point, setPoint] = useState('')
  const [masteredFilter, setMasteredFilter] = useState<MasteredFilter>('all')
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [practicing, setPracticing] = useState(false)

  const load = async (reset = true) => {
    if (reset) {
      setLoading(true)
    } else {
      setLoadingMore(true)
    }
    const nextPage = reset ? 1 : page + 1
    try {
      const data = await api.mistakes({
        page: nextPage,
        size: PAGE_SIZE,
        knowledge_point: point || undefined,
        mastered:
          masteredFilter === 'all' ? undefined : masteredFilter === 'true',
      })
      setItems((current) => (reset ? data.items : [...current, ...data.items]))
      setPoints(data.knowledge_points)
      setTotal(data.total)
      setPage(nextPage)
    } catch (error) {
      Taro.showToast({
        title: error instanceof Error ? error.message : '加载失败',
        icon: 'none',
      })
    } finally {
      setLoading(false)
      setLoadingMore(false)
    }
  }

  useDidShow(() => {
    void load(true)
  })

  const pickPoint = (name: string) => {
    setPoint(name)
    setPage(1)
    void loadWith(name, masteredFilter)
  }

  const pickMastered = (value: MasteredFilter) => {
    setMasteredFilter(value)
    setPage(1)
    void loadWith(point, value)
  }

  const loadWith = async (nextPoint: string, nextMastered: MasteredFilter) => {
    setLoading(true)
    try {
      const data = await api.mistakes({
        page: 1,
        size: PAGE_SIZE,
        knowledge_point: nextPoint || undefined,
        mastered:
          nextMastered === 'all' ? undefined : nextMastered === 'true',
      })
      setItems(data.items)
      setPoints(data.knowledge_points)
      setTotal(data.total)
      setPage(1)
    } catch (error) {
      Taro.showToast({
        title: error instanceof Error ? error.message : '加载失败',
        icon: 'none',
      })
    } finally {
      setLoading(false)
    }
  }

  const toggleMastered = async (item: MistakeItem) => {
    try {
      const data = await api.masterMistake(item.id, !item.mastered)
      setItems((current) =>
        current.map((row) => (row.id === item.id ? data.item : row)),
      )
      Taro.showToast({
        title: data.item.mastered ? '已标记掌握' : '已移回未掌握',
        icon: 'none',
      })
    } catch (error) {
      Taro.showToast({
        title: error instanceof Error ? error.message : '操作失败',
        icon: 'none',
      })
    }
  }

  const copyItem = async (item: MistakeItem) => {
    try {
      await Taro.setClipboardData({ data: formatMistakeForCopy(item) })
      Taro.showToast({ title: '已复制题目和解析', icon: 'none' })
    } catch {
      Taro.showToast({ title: '复制失败，请重试', icon: 'none' })
    }
  }

  const practice = async () => {
    if (practicing) {
      return
    }
    setPracticing(true)
    try {
      const data = await api.practiceMistakes({
        knowledge_points: point ? [point] : undefined,
        limit: 8,
      })
      setLastSession({
        sessionId: data.session_id,
        topic: data.topic,
        status: data.status,
        total: 8,
        updatedAt: Date.now(),
      })
      await Taro.navigateTo({
        url: `/pages/quiz/index?sessionId=${data.session_id}`,
      })
    } catch (error) {
      Taro.showToast({
        title: error instanceof Error ? error.message : '重练创建失败',
        icon: 'none',
      })
    } finally {
      setPracticing(false)
    }
  }

  const back = () => {
    void Taro.navigateBack({
      fail: () => Taro.reLaunch({ url: '/pages/index/index' }),
    })
  }

  return (
    <View className="page mistakes">
      <View className="topbar">
        <View className="back" onClick={back}>
          ‹
        </View>
        <Text className="topbar-title">错题本</Text>
        <View className="topbar-tag">
          <Tag variant="red">{total} 道</Tag>
        </View>
      </View>

      <View className="mistake-buddy">
        <Mascot
          mood={total > 0 ? 'read' : 'cheer'}
          size={56}
          className="mb-mascot"
        />
        <View className="mb-body">
          <Text className="mb-title">小夕陪你复习</Text>
          <Text className="mb-text">
            {total > 0
              ? `错题本里躺着 ${total} 位老朋友，今天挑一道讲讲？`
              : '这里暂时没有错题，保持住这个状态。'}
          </Text>
        </View>
      </View>

      <View className="filter-row">
        <View
          className={`filter-chip ${point === '' ? 'on' : ''}`}
          onClick={() => pickPoint('')}
        >
          全部
        </View>
        {points.map((item) => (
          <View
            className={`filter-chip ${point === item.name ? 'on' : ''}`}
            key={item.name}
            onClick={() => pickPoint(item.name)}
          >
            {item.name}
            <Text className="chip-count">{item.count}</Text>
          </View>
        ))}
      </View>

      <View className="mastered-row">
        {(
          [
            ['all', '全部'],
            ['false', '未掌握'],
            ['true', '已掌握'],
          ] as Array<[MasteredFilter, string]>
        ).map(([value, label]) => (
          <View
            className={`mastered-chip ${masteredFilter === value ? 'on' : ''}`}
            key={value}
            onClick={() => pickMastered(value)}
          >
            {label}
          </View>
        ))}
      </View>

      {loading && (
        <View className="mistakes-loading">
          <Mascot mood="pencil" size={90} float />
          <Text className="mono">正在整理错题…</Text>
        </View>
      )}

      {!loading && items.length === 0 && (
        <View className="mistakes-empty">
          <Mascot mood="cheer" size={108} />
          <Text className="empty-title hand">这里暂时空空的</Text>
          <Text className="empty-copy">
            {point || masteredFilter !== 'all'
              ? '当前筛选下没有错题，换个条件看看。'
              : '答错的题会自动收进这里，方便你复盘重练。'}
          </Text>
        </View>
      )}

      {!loading && items.length > 0 && (
        <View className="mistake-list">
          {items.map((item) => (
            <View className="card mistake-item" key={item.id}>
              <View className="mi-head">
                <Tag variant="blue">{item.knowledge_point}</Tag>
                <Text className="mi-seq mono">Q{item.seq}</Text>
              </View>
              <Text className="mi-stem">{item.stem}</Text>
              <View className="mi-answers">
                <Tag variant="red">你选 {item.your_answer || '—'}</Tag>
                <Tag variant="green">正确 {correctAnswerText(item)}</Tag>
              </View>
              {item.explanation && (
                <Text className="mi-explanation">{item.explanation}</Text>
              )}
              <View className="mi-foot">
                <View
                  className="mi-copy"
                  onClick={(event) => {
                    event.stopPropagation()
                    void copyItem(item)
                  }}
                >
                  复制
                </View>
                <View
                  className={`mi-master ${item.mastered ? 'on' : ''}`}
                  onClick={() => toggleMastered(item)}
                >
                  {item.mastered ? '✓ 已掌握' : '标记掌握'}
                </View>
              </View>
            </View>
          ))}

          {items.length < total && (
            <View className="btn ghost load-more" onClick={() => load(false)}>
              {loadingMore ? '加载中…' : '加载更多'}
            </View>
          )}
        </View>
      )}

      {!loading && total > 0 && (
        <>
          <View className="spacer" />
          <View className={`btn practice-btn ${practicing ? 'off' : ''}`} onClick={practice}>
            {practicing ? '正在准备…' : '让小夕陪我重练 →'}
          </View>
          <Text className="footnote">重练会针对薄弱知识点生成一组新题</Text>
        </>
      )}
    </View>
  )
}
