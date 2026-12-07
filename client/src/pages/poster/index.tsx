import { useEffect, useMemo, useState } from 'react'
import { Button, Canvas, Text, View } from '@tarojs/components'
import Taro, { useRouter, useShareAppMessage } from '@tarojs/taro'

import Dots from '@/components/Dots'
import Mascot from '@/components/Mascot'
import PosterCard, { PosterData } from '@/components/PosterCard'
import Tag from '@/components/Tag'
import { usePolling } from '@/hooks/usePolling'
import { api } from '@/services/api'
import { getPosterLine } from '@/services/companion'
import { savePosterImage } from '@/services/poster'
import { track } from '@/services/track'
import type { Report, ReportResponse } from '@/types/api'
import { formatDuration } from '@/utils/format'
import { IS_H5 } from '@/utils/env'
import { localStatsToReport } from '@/utils/localReport'
import cheer from '@/assets/xiaoxi-cheer.png'

import './index.scss'

export default function PosterPage() {
  const router = useRouter()
  const sessionId = router.params.sessionId || ''
  const shareParam = router.params.share || ''
  const isShare = Boolean(shareParam)

  const [loading, setLoading] = useState(true)
  const [polling, setPolling] = useState(false)
  const [report, setReport] = useState<Report | null>(null)
  const [topic, setTopic] = useState('')
  const [shareCode, setShareCode] = useState(shareParam)
  const [errorMessage, setErrorMessage] = useState('')
  const [saving, setSaving] = useState(false)

  const applyResponse = (data: ReportResponse) => {
    if (data.topic) {
      setTopic(data.topic)
    }
    if (data.status === 'ready' && data.report) {
      setReport(data.report)
      if (data.share_id) {
        setShareCode(data.share_id)
      }
      setPolling(false)
      return
    }
    if (data.status === 'failed' && data.local_stats) {
      setReport(localStatsToReport(data.local_stats))
      setPolling(false)
      return
    }
    setPolling(true)
  }

  useEffect(() => {
    let cancelled = false

    const load = async () => {
      try {
        if (isShare) {
          const data = await api.getSharedReport(shareParam)
          if (!cancelled) {
            setTopic(data.topic)
            setReport(data.report)
            setShareCode(data.share_id)
          }
        } else if (sessionId) {
          const data = await api.getReport(sessionId)
          if (!cancelled) {
            applyResponse(data)
          }
        } else {
          setErrorMessage('缺少报告信息')
        }
      } catch (error) {
        if (!cancelled) {
          setErrorMessage(
            error instanceof Error ? error.message : '报告加载失败',
          )
        }
      } finally {
        if (!cancelled) {
          setLoading(false)
        }
      }
    }

    void load()
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isShare, sessionId, shareParam])

  usePolling<ReportResponse>({
    key: polling && sessionId ? sessionId : null,
    fetcher: () => api.getReport(sessionId),
    onData: (data) => applyResponse(data),
    shouldStop: (data) => data.status !== 'generating',
    interval: 1500,
    timeoutMs: 90_000,
    onTimeout: () => {
      setPolling(false)
      setErrorMessage('报告生成超时，请稍后重试')
    },
  })

  useShareAppMessage(() => ({
    title: `我通关了「${topic || '这一关'}」`,
    path: `/pages/report/index?share=${shareCode}`,
    imageUrl: cheer,
  }))

  const data: PosterData | null = useMemo(() => {
    if (!report) {
      return null
    }
    return {
      topic: topic || '学习闯关',
      score: report.score,
      level: report.level,
      total: report.knowledge_points.reduce((sum, item) => sum + item.total, 0),
      correct: report.knowledge_points.reduce(
        (sum, item) => sum + item.correct,
        0,
      ),
      timeText: formatDuration(report.total_time_ms || 0),
      companionLine: getPosterLine(report.score),
      knowledgePoints: report.knowledge_points,
    }
  }, [report, topic])

  const back = () => {
    void Taro.navigateBack({
      fail: () => Taro.reLaunch({ url: '/pages/index/index' }),
    })
  }

  const save = async () => {
    if (!data || saving) {
      return
    }
    setSaving(true)
    try {
      await savePosterImage(data, `学习闯关-${data.topic}.png`)
      track('poster_save', { session_id: sessionId, share_id: shareCode })
      Taro.showToast({ title: '已保存到相册', icon: 'success' })
    } catch (error) {
      const message =
        (error as { errMsg?: string })?.errMsg ||
        (error instanceof Error ? error.message : '保存失败')
      if (message.includes('auth deny') || message.includes('authorize')) {
        const result = await Taro.showModal({
          title: '需要相册权限',
          content: '请在设置中允许保存图片到相册',
          confirmText: '去设置',
        })
        if (result.confirm) {
          void Taro.openSetting()
        }
      } else {
        Taro.showToast({ title: message, icon: 'none' })
      }
    } finally {
      setSaving(false)
    }
  }

  const share = async () => {
    if (!shareCode) {
      Taro.showToast({ title: '当前报告暂不可分享', icon: 'none' })
      return
    }
    const base =
      IS_H5 ? window.location.href.split('#')[0] : ''
    const url = `${base}#/pages/report/index?share=${shareCode}`
    try {
      await Taro.setClipboardData({ data: url })
      track('report_share', {
        session_id: sessionId,
        share_id: shareCode,
      })
      Taro.showToast({ title: '分享链接已复制', icon: 'success' })
    } catch {
      Taro.showToast({ title: '复制失败，请长按海报保存', icon: 'none' })
    }
  }

  return (
    <View className="page poster-page">
      <View className="topbar">
        <View className="back" onClick={back}>
          ‹
        </View>
        <Text className="topbar-title">分享海报</Text>
        <View className="topbar-tag">
          <Tag variant="yellow">预览</Tag>
        </View>
      </View>

      {loading && (
        <View className="poster-loading">
          <Mascot mood="pencil" size={96} float />
          <View className="pl-bubble">
            <Dots />
            <Text>正在排版海报…</Text>
          </View>
        </View>
      )}

      {!loading && errorMessage && (
        <View className="poster-loading">
          <Mascot mood="sweat" size={100} />
          <Text className="pl-title hand">海报还没准备好</Text>
          <Text className="pl-copy">{errorMessage}</Text>
          <View className="btn" onClick={back}>
            返回报告
          </View>
        </View>
      )}

      {!loading && !errorMessage && polling && (
        <View className="poster-loading">
          <Mascot mood="pencil" size={100} float />
          <View className="pl-bubble">
            <Dots />
            <Text>报告生成后就能出海报</Text>
          </View>
        </View>
      )}

      {!loading && !errorMessage && !polling && data && (
        <>
          <View className="poster-wrap">
            <PosterCard data={data} />
          </View>

          <View className="poster-actions">
            <View className="btn-row">
              <View className="btn sm" onClick={save}>
                {saving ? '保存中…' : '保存到相册'}
              </View>
              {IS_H5 ? (
                <View className="btn white sm" onClick={share}>
                  分享给朋友
                </View>
              ) : (
                <Button
                  className="btn white sm share-btn"
                  openType="share"
                  onClick={() =>
                    track('report_share', {
                      session_id: sessionId,
                      share_id: shareCode,
                    })
                  }
                >
                  分享给朋友
                </Button>
              )}
            </View>
            <Text className="footnote">
              保存后可发朋友圈 · 好友扫码也能来闯关
            </Text>
          </View>
        </>
      )}

      {!IS_H5 && (
        <Canvas
          id="posterCanvas"
          canvasId="posterCanvas"
          type="2d"
          className="poster-canvas"
        />
      )}
    </View>
  )
}
