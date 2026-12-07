import { useState } from 'react'
import { Text, View } from '@tarojs/components'
import Taro, { useDidShow } from '@tarojs/taro'

import Mascot from '@/components/Mascot'
import RenameModal from '@/components/RenameModal'
import Tag from '@/components/Tag'
import { api } from '@/services/api'
import { getHistoryMood } from '@/services/companion'
import type { HistoryItem } from '@/types/api'
import { formatDateTime } from '@/utils/format'

import './index.scss'

const PAGE_SIZE = 20

function recordName(item: HistoryItem) {
  return item.title || item.topic
}

export default function HistoryPage() {
  const [items, setItems] = useState<HistoryItem[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [managing, setManaging] = useState(false)
  const [selected, setSelected] = useState<string[]>([])
  const [renaming, setRenaming] = useState<HistoryItem | null>(null)
  const [renameSaving, setRenameSaving] = useState(false)
  const [busy, setBusy] = useState(false)

  const load = async (reset = true) => {
    if (reset) {
      setLoading(true)
    } else {
      setLoadingMore(true)
    }
    const nextPage = reset ? 1 : page + 1
    try {
      const data = await api.history(nextPage, PAGE_SIZE)
      setItems((current) => (reset ? data.items : [...current, ...data.items]))
      setTotal(data.total)
      setPage(nextPage)
      if (reset) {
        setSelected((current) =>
          current.filter((id) => data.items.some((item) => item.id === id)),
        )
      }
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

  const back = () => {
    void Taro.navigateBack({
      fail: () => Taro.reLaunch({ url: '/pages/index/index' }),
    })
  }

  const openReport = (item: HistoryItem) => {
    void Taro.navigateTo({
      url: `/pages/report/index?recordId=${item.id}`,
    })
  }

  const toggleManage = () => {
    if (busy) {
      return
    }
    setManaging((current) => !current)
    setSelected([])
  }

  const toggleSelect = (recordId: string) => {
    setSelected((current) =>
      current.includes(recordId)
        ? current.filter((id) => id !== recordId)
        : [...current, recordId],
    )
  }

  const toggleSelectAll = () => {
    setSelected((current) =>
      current.length === items.length ? [] : items.map((item) => item.id),
    )
  }

  const startRename = (item: HistoryItem) => {
    if (busy) {
      return
    }
    setRenaming(item)
  }

  const submitRename = async (value: string) => {
    if (!renaming) {
      return
    }
    if (!value) {
      Taro.showToast({ title: '名称不能为空', icon: 'none' })
      return
    }
    if (value === recordName(renaming)) {
      setRenaming(null)
      return
    }
    setRenameSaving(true)
    try {
      const updated = await api.renameHistory(renaming.id, value)
      setItems((current) =>
        current.map((item) =>
          item.id === updated.id ? { ...item, title: updated.title } : item,
        ),
      )
      setRenaming(null)
      Taro.showToast({ title: '已重命名', icon: 'none' })
    } catch (error) {
      Taro.showToast({
        title: error instanceof Error ? error.message : '重命名失败',
        icon: 'none',
      })
    } finally {
      setRenameSaving(false)
    }
  }

  const removeOne = async (item: HistoryItem) => {
    if (busy) {
      return
    }
    const result = await Taro.showModal({
      title: '删除这条记录？',
      content: `「${recordName(item)}」的报告与关联错题会一起删除，无法恢复。`,
      confirmText: '删除',
      confirmColor: '#f2544b',
    })
    if (!result.confirm) {
      return
    }
    setBusy(true)
    try {
      await api.deleteHistory(item.id)
      setSelected((current) => current.filter((id) => id !== item.id))
      Taro.showToast({ title: '已删除', icon: 'none' })
      await load(true)
    } catch (error) {
      Taro.showToast({
        title: error instanceof Error ? error.message : '删除失败',
        icon: 'none',
      })
    } finally {
      setBusy(false)
    }
  }

  const removeSelected = async () => {
    if (busy) {
      return
    }
    if (selected.length === 0) {
      Taro.showToast({ title: '请先选择要删除的记录', icon: 'none' })
      return
    }
    const result = await Taro.showModal({
      title: `删除选中的 ${selected.length} 条记录？`,
      content: '报告与关联错题会一起删除，无法恢复。',
      confirmText: '删除',
      confirmColor: '#f2544b',
    })
    if (!result.confirm) {
      return
    }
    setBusy(true)
    try {
      await Promise.all(selected.map((id) => api.deleteHistory(id)))
      Taro.showToast({ title: `已删除 ${selected.length} 条`, icon: 'none' })
      setSelected([])
      await load(true)
    } catch (error) {
      Taro.showToast({
        title: error instanceof Error ? error.message : '部分记录删除失败',
        icon: 'none',
      })
      await load(true)
    } finally {
      setBusy(false)
    }
  }

  const clearAll = async () => {
    if (busy) {
      return
    }
    const first = await Taro.showModal({
      title: '清空全部闯关记录？',
      content: `共 ${total} 条记录，报告与关联错题都会被删除。`,
      confirmText: '继续',
      confirmColor: '#f2544b',
    })
    if (!first.confirm) {
      return
    }
    const second = await Taro.showModal({
      title: '再次确认',
      content: '清空后无法恢复，确定要删除全部记录吗？',
      confirmText: '确认清空',
      confirmColor: '#f2544b',
    })
    if (!second.confirm) {
      return
    }
    setBusy(true)
    try {
      const data = await api.clearHistory()
      setManaging(false)
      setSelected([])
      Taro.showToast({
        title: data.deleted > 0 ? `已清空 ${data.deleted} 条` : '暂无记录',
        icon: 'none',
      })
      await load(true)
    } catch (error) {
      Taro.showToast({
        title: error instanceof Error ? error.message : '清空失败',
        icon: 'none',
      })
    } finally {
      setBusy(false)
    }
  }

  return (
    <View className={`page history ${managing ? 'managing' : ''}`}>
      <View className="topbar">
        <View className="back" onClick={back}>
          ‹
        </View>
        <Text className="topbar-title">历史记录</Text>
        <View className="topbar-tag">
          {items.length > 0 ? (
            <Text
              className={`manage-toggle ${managing ? 'active' : ''}`}
              onClick={toggleManage}
            >
              {managing ? '完成' : '管理'}
            </Text>
          ) : (
            <Tag variant="blue">{total} 次</Tag>
          )}
        </View>
      </View>

      {managing && items.length > 0 && (
        <View className="manage-bar">
          <Text className="manage-hint">
            已选 {selected.length} / {total} 条
          </Text>
          <Text className="manage-link" onClick={toggleSelectAll}>
            {selected.length === items.length ? '取消全选' : '全选本页'}
          </Text>
        </View>
      )}

      {!loading && items.length > 0 && !managing && (
        <View className="history-buddy">
          <Mascot mood="wave" size={52} />
          <View className="hb-body">
            <Text className="hb-title hand">你和小夕一起闯过 {total} 关</Text>
            <Text className="hb-text">
              每一条记录她都记得，点开哪一关都能接着聊。
            </Text>
          </View>
        </View>
      )}

      {loading && (
        <View className="history-loading">
          <Mascot mood="pencil" size={90} float />
          <Text className="mono">正在加载闯关记录…</Text>
        </View>
      )}

      {!loading && items.length === 0 && (
        <View className="history-empty">
          <Mascot mood="sweat" size={108} />
          <Text className="empty-title hand">还没有闯关记录</Text>
          <Text className="empty-copy">完成一次闯关后，报告会自动保存在这里。</Text>
          <View
            className="btn"
            onClick={() => Taro.reLaunch({ url: '/pages/index/index' })}
          >
            去闯一关 →
          </View>
        </View>
      )}

      {!loading && items.length > 0 && (
        <View className="history-list">
          {items.map((item) => {
            const checked = selected.includes(item.id)
            return (
              <View
                className={`card history-item ${managing ? 'managing' : ''} ${
                  checked ? 'selected' : ''
                }`}
                key={item.id}
                onClick={() => (managing ? toggleSelect(item.id) : openReport(item))}
              >
                {managing && (
                  <View className={`check-dot ${checked ? 'on' : ''}`}>
                    {checked ? '✓' : ''}
                  </View>
                )}
                <View className="score-stamp">
                  <Text className="score-num">{item.score ?? '·'}</Text>
                  <Text className="score-level">{item.level || '未评分'}</Text>
                </View>
                <View className="item-body">
                  <Text className="item-topic">{recordName(item)}</Text>
                  <Text className="item-meta mono">
                    {formatDateTime(item.created_at)} · 对 {item.correct_count}/
                    {item.question_count}
                  </Text>
                  <View className="item-tags">
                    <Tag variant="yellow">{item.level || '已提交'}</Tag>
                    {item.share_id && <Tag variant="blue">可分享</Tag>}
                  </View>
                  {managing && (
                    <View className="item-actions">
                      <Text
                        className="mini-action"
                        onClick={(event) => {
                          event.stopPropagation()
                          startRename(item)
                        }}
                      >
                        重命名
                      </Text>
                      <Text
                        className="mini-action danger"
                        onClick={(event) => {
                          event.stopPropagation()
                          void removeOne(item)
                        }}
                      >
                        删除
                      </Text>
                    </View>
                  )}
                </View>
                {!managing && (
                  <Mascot
                    mood={getHistoryMood(item.score)}
                    size={26}
                    className="history-mood"
                  />
                )}
                {!managing && <Text className="item-arrow">›</Text>}
              </View>
            )
          })}

          {items.length < total && (
            <View className="btn ghost load-more" onClick={() => load(false)}>
              {loadingMore ? '加载中…' : '加载更多'}
            </View>
          )}
        </View>
      )}

      {managing && items.length > 0 && (
        <View className="manage-foot">
          <View
            className={`btn ghost foot-btn ${selected.length === 0 ? 'off' : ''}`}
            onClick={removeSelected}
          >
            删除所选{selected.length > 0 ? `（${selected.length}）` : ''}
          </View>
          <View className="btn foot-btn danger" onClick={clearAll}>
            清空全部
          </View>
        </View>
      )}

      <RenameModal
        visible={Boolean(renaming)}
        initialValue={renaming ? recordName(renaming) : ''}
        submitting={renameSaving}
        onCancel={() => {
          if (!renameSaving) {
            setRenaming(null)
          }
        }}
        onSubmit={submitRename}
      />
    </View>
  )
}
