import { useEffect, useMemo, useRef, useState } from 'react'
import { Text, View } from '@tarojs/components'
import Taro, { useRouter } from '@tarojs/taro'

import Dots from '@/components/Dots'
import KnowledgeBar from '@/components/KnowledgeBar'
import Mascot from '@/components/Mascot'
import RenameModal from '@/components/RenameModal'
import ScoreStamp from '@/components/ScoreStamp'
import Tag from '@/components/Tag'
import { usePolling } from '@/hooks/usePolling'
import { api } from '@/services/api'
import {
  getReportComment,
  recordCompletedSession,
} from '@/services/companion'
import { patchLastSession } from '@/services/storage'
import { track } from '@/services/track'
import type { HistoryDetail, Report, ReportResponse } from '@/types/api'
import { formatDateTime, formatDuration } from '@/utils/format'
import { localStatsToReport } from '@/utils/localReport'

import './index.scss'

export default function ReportPage() {
  const router = useRouter()
  const sessionId = router.params.sessionId || ''
  const shareId = router.params.share || ''
  const recordId = router.params.recordId || ''
  const isShare = Boolean(shareId)
  const isRecord = Boolean(recordId)

  const [loading, setLoading] = useState(true)
  const [polling, setPolling] = useState(false)
  const [report, setReport] = useState<Report | null>(null)
  const [topic, setTopic] = useState('')
  const [degraded, setDegraded] = useState(false)
  const [errorMessage, setErrorMessage] = useState('')
  const [shareCode, setShareCode] = useState(shareId)
  const [record, setRecord] = useState<HistoryDetail | null>(null)
  const [renaming, setRenaming] = useState(false)
  const [renameSaving, setRenameSaving] = useState(false)
  const [recordBusy, setRecordBusy] = useState(false)
  const [asOf, setAsOf] = useState<string | null>(null)
  const recordedRef = useRef('')

  const recordCompanion = (
    id: string,
    topicValue: string,
    score: number,
    correct: number,
    total: number,
    weakPoint?: string,
  ) => {
    if (!id || recordedRef.current === id) {
      return
    }
    recordedRef.current = id
    const result = recordCompletedSession({
      id,
      topic: topicValue,
      score,
      correct,
      total,
      weakPoint,
    })
    if (result.newStickers.length > 0) {
      Taro.showToast({
        title: `解锁小夕贴纸：${result.newStickers[0].name}`,
        icon: 'none',
      })
    }
  }

  const applyResponse = (data: ReportResponse) => {
    if (data.topic) {
      setTopic(data.topic)
    }
    if (data.as_of !== undefined) {
      setAsOf(data.as_of ?? null)
    }
    if (data.status === 'ready' && data.report) {
      setReport(data.report)
      setDegraded(false)
      setPolling(false)
      if (data.share_id) {
        setShareCode(data.share_id)
      }
      const total = data.report.knowledge_points.reduce(
        (sum, item) => sum + item.total,
        0,
      )
      const correct = data.report.knowledge_points.reduce(
        (sum, item) => sum + item.correct,
        0,
      )
      const weakest = [...data.report.knowledge_points]
        .filter((point) => point.mastery < 1)
        .sort((a, b) => a.mastery - b.mastery)[0]?.name
      recordCompanion(
        sessionId,
        data.topic || topic,
        data.report.score,
        correct,
        total,
        weakest,
      )
      if (sessionId) {
        patchLastSession({
          status: 'done',
          score: data.report.score,
          level: data.report.level,
          correct,
          total,
          shareId: data.share_id || undefined,
        })
      }
      track('report_view', {
        session_id: sessionId,
        score: data.report.score,
      })
      return
    }
    if (data.status === 'failed' && data.local_stats) {
      const fallback = localStatsToReport(data.local_stats)
      setReport(fallback)
      setDegraded(true)
      setPolling(false)
      const weakest = [...fallback.knowledge_points]
        .filter((point) => point.mastery < 1)
        .sort((a, b) => a.mastery - b.mastery)[0]?.name
      recordCompanion(
        sessionId,
        data.topic || topic,
        fallback.score,
        data.local_stats.correct,
        data.local_stats.total,
        weakest,
      )
      if (sessionId) {
        patchLastSession({
          status: 'done',
          score: fallback.score,
          level: fallback.level,
          correct: data.local_stats.correct,
          total: data.local_stats.total,
        })
      }
      return
    }
    setPolling(true)
  }

  useEffect(() => {
    let cancelled = false

    const loadShare = async () => {
      try {
        const data = await api.getSharedReport(shareId)
        if (cancelled) {
          return
        }
        setTopic(data.topic)
        setReport(data.report)
        setShareCode(data.share_id)
        setLoading(false)
      } catch (error) {
        if (!cancelled) {
          setErrorMessage(
            error instanceof Error ? error.message : '报告不存在或已过期',
          )
          setLoading(false)
        }
      }
    }

    const loadMine = async () => {
      try {
        const data = await api.getReport(sessionId)
        if (cancelled) {
          return
        }
        applyResponse(data)
        setLoading(false)
      } catch (error) {
        if (!cancelled) {
          setErrorMessage(
            error instanceof Error ? error.message : '报告加载失败',
          )
          setLoading(false)
        }
      }
    }

    const loadRecord = async () => {
      try {
        const data = await api.historyDetail(recordId)
        if (cancelled) {
          return
        }
        setRecord(data)
        setTopic(data.topic)
        let reportValue: Report | null = data.report
        if (!reportValue && data.local_stats) {
          reportValue = localStatsToReport(data.local_stats)
          setReport(reportValue)
          setDegraded(true)
        } else if (reportValue) {
          setReport(reportValue)
        }
        if (reportValue) {
          const total = reportValue.knowledge_points.reduce(
            (sum, item) => sum + item.total,
            0,
          )
          const correct = reportValue.knowledge_points.reduce(
            (sum, item) => sum + item.correct,
            0,
          )
          const weakest = [...reportValue.knowledge_points]
            .filter((point) => point.mastery < 1)
            .sort((a, b) => a.mastery - b.mastery)[0]?.name
          recordCompanion(
            recordId,
            data.topic,
            reportValue.score,
            correct,
            total,
            weakest,
          )
        }
        if (data.share_id) {
          setShareCode(data.share_id)
        }
        setLoading(false)
      } catch (error) {
        if (!cancelled) {
          setErrorMessage(
            error instanceof Error ? error.message : '记录不存在或已删除',
          )
          setLoading(false)
        }
      }
    }

    if (isShare) {
      void loadShare()
    } else if (isRecord) {
      void loadRecord()
    } else if (sessionId) {
      void loadMine()
    } else {
      setErrorMessage('缺少会话信息')
      setLoading(false)
    }

    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isShare, sessionId, shareId, isRecord, recordId])

  usePolling<ReportResponse>({
    key: polling && sessionId ? sessionId : null,
    fetcher: () => api.getReport(sessionId),
    onData: (data) => applyResponse(data),
    shouldStop: (data) => data.status !== 'generating',
    interval: 1500,
    timeoutMs: 90_000,
    onTimeout: () => {
      setPolling(false)
      setErrorMessage('报告生成超时，请返回重试')
    },
  })

  const totals = useMemo(() => {
    if (!report) {
      return { total: 0, correct: 0 }
    }
    return {
      total: report.knowledge_points.reduce((sum, item) => sum + item.total, 0),
      correct: report.knowledge_points.reduce(
        (sum, item) => sum + item.correct,
        0,
      ),
    }
  }, [report])

  const weakestPoint = useMemo(() => {
    if (!report) {
      return undefined
    }
    return [...report.knowledge_points]
      .filter((point) => point.mastery < 1)
      .sort((a, b) => a.mastery - b.mastery)[0]?.name
  }, [report])

  const review = report ? getReportComment(report.score, weakestPoint) : null

  const backHome = () => {
    void Taro.reLaunch({ url: '/pages/index/index' })
  }

  const back = () => {
    void Taro.navigateBack({ fail: backHome })
  }

  const goPoster = () => {
    if (shareCode) {
      void Taro.navigateTo({ url: `/pages/poster/index?share=${shareCode}` })
      return
    }
    if (!isRecord && sessionId) {
      void Taro.navigateTo({ url: `/pages/poster/index?sessionId=${sessionId}` })
      return
    }
    Taro.showToast({ title: '该记录暂无可分享海报', icon: 'none' })
  }

  const goQuiz = () => {
    void Taro.redirectTo({
      url: `/pages/quiz/index?sessionId=${sessionId}`,
    })
  }

  const recordName = record ? record.title || record.topic : ''

  const submitRename = async (value: string) => {
    if (!record) {
      return
    }
    if (!value) {
      Taro.showToast({ title: '名称不能为空', icon: 'none' })
      return
    }
    if (value === recordName) {
      setRenaming(false)
      return
    }
    setRenameSaving(true)
    try {
      const updated = await api.renameHistory(record.id, value)
      setRecord({ ...record, title: updated.title })
      setRenaming(false)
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

  const deleteRecord = async () => {
    if (!record || recordBusy) {
      return
    }
    const result = await Taro.showModal({
      title: '删除这条记录？',
      content: `「${recordName}」的报告与关联错题会一起删除，无法恢复。`,
      confirmText: '删除',
      confirmColor: '#f2544b',
    })
    if (!result.confirm) {
      return
    }
    setRecordBusy(true)
    try {
      await api.deleteHistory(record.id)
      Taro.showToast({ title: '已删除', icon: 'none' })
      void Taro.navigateBack({ fail: backHome })
    } catch (error) {
      Taro.showToast({
        title: error instanceof Error ? error.message : '删除失败',
        icon: 'none',
      })
    } finally {
      setRecordBusy(false)
    }
  }

  const openManageMenu = async () => {
    if (!record || recordBusy) {
      return
    }
    try {
      const result = await Taro.showActionSheet({
        itemList: ['重命名记录', '删除这条记录'],
      })
      if (result.tapIndex === 0) {
        setRenaming(true)
      } else if (result.tapIndex === 1) {
        await deleteRecord()
      }
    } catch {
      // 用户取消选择
    }
  }

  return (
    <View className="page report">
      <View className="topbar">
        <View className="back" onClick={back}>
          ‹
        </View>
        <Text className="topbar-title">
          {isShare ? '好友的学习报告' : isRecord ? '历史学习报告' : '学习报告'}
        </Text>
        <View className="topbar-tag">
          <Tag variant="blue">AI 复盘</Tag>
        </View>
      </View>

      {isRecord && record && (
        <View className="card record-head">
          <View className="record-head-main">
            <Text className="record-head-title">{recordName}</Text>
            <Text className="record-head-meta mono">
              {formatDateTime(record.created_at)} · 对 {record.correct_count}/
              {record.question_count}
            </Text>
          </View>
          <View className="record-head-manage" onClick={openManageMenu}>
            管理
          </View>
        </View>
      )}

      {loading && (
        <View className="report-loading">
          <Mascot mood="pencil" size={100} float />
          <View className="rl-bubble">
            <Dots />
            <Text>正在整理报告…</Text>
          </View>
        </View>
      )}

      {!loading && errorMessage && (
        <View className="report-error">
          <Mascot mood="sweat" size={110} />
          <Text className="re-title hand">报告还没准备好</Text>
          <Text className="re-copy">{errorMessage}</Text>
          {!isShare && sessionId && (
            <View className="btn" onClick={goQuiz}>
              继续答题 →
            </View>
          )}
          <View className="btn ghost" onClick={backHome}>
            回到首页
          </View>
        </View>
      )}

      {!loading && !errorMessage && polling && (
        <View className="report-loading">
          <Mascot mood="pencil" size={104} float />
          <View className="rl-bubble">
            <Dots />
            <Text>AI 正在复盘你的作答</Text>
          </View>
          <View className="card rl-card">
            <Text className="rl-title">报告生成中，约 3–10 秒</Text>
            <Text className="rl-line">· 统计各知识点掌握度</Text>
            <Text className="rl-line">· 找出错题背后的原因</Text>
            <Text className="rl-line">· 生成下一步复习建议</Text>
          </View>
          <Text className="footnote">不用离开，生成完会自动刷新</Text>
        </View>
      )}

      {!loading && !errorMessage && !polling && report && (
        <View className="report-body">
          {degraded && (
            <View className="degraded">
              <Text className="degraded-star">✦</Text>
              <Text>AI 文案生成失败，已自动切换为本地统计报告</Text>
            </View>
          )}

          <View className="report-hero">
            <ScoreStamp score={report.score} level={report.level} />
            <View className="report-summary">
              <Text className="rs-text">{report.summary}</Text>
              <Text className="rs-meta mono">
                {totals.total} 题 · 对 {totals.correct} 题 · 用时{' '}
                {formatDuration(report.total_time_ms || 0)}
              </Text>
              <Text className="rs-meta mono">
                资料截止：{asOf || '时间未知'}
              </Text>
            </View>
          </View>

          {!isShare && review && (
            <View className="xiaoxi-review">
              <Mascot
                mood={review.mood}
                size={54}
                className="xr-mascot"
              />
              <View className="xr-body">
                <Text className="xr-title">小夕点评</Text>
                <Text className="xr-text">{review.text}</Text>
              </View>
            </View>
          )}

          <View className="section-label">
            <Text className="label">知识点掌握度</Text>
            <Text className="meta-count">
              {report.knowledge_points.length} 个
            </Text>
          </View>
          <View className="card report-section">
            {report.knowledge_points.length > 0 &&
              report.knowledge_points.every((point) => point.mastery >= 1) && (
                <View className="kp-all">
                  <Text className="kp-all-icon">✓</Text>
                  <Text className="kp-all-text">
                    本次 {report.knowledge_points.length} 个知识点全部答对，保持这个状态。
                  </Text>
                </View>
              )}
            {report.knowledge_points.map((point) => (
              <KnowledgeBar
                key={point.name}
                name={point.name}
                mastery={point.mastery}
                correct={point.correct}
                total={point.total}
              />
            ))}
          </View>

          <View className="section-label">
            <Text className="label">错题诊断</Text>
          </View>
          <View className="diag">
            {report.mistake_diagnosis.length === 0 && (
              <Text className="diag-empty">本次没有错题，保持这个状态。</Text>
            )}
            {report.mistake_diagnosis.map((item) => (
              <View className="diag-item" key={item.seq}>
                <Text className="diag-q">
                  Q{item.seq} · {item.stem || `第 ${item.seq} 题`}
                </Text>
                <View className="diag-answers">
                  <Tag variant="red">你选 {item.your_answer}</Tag>
                  <Tag variant="green">正确 {item.correct_answer}</Tag>
                </View>
                <Text className="diag-why">{item.why_wrong}</Text>
                <Text className="diag-tip">记住：{item.tip}</Text>
              </View>
            ))}
          </View>

          <View className="section-label">
            <Text className="label">下一步建议</Text>
          </View>
          <View className="next">
            {report.next_steps.map((step, index) => (
              <View className="next-item" key={`${index}-${step}`}>
                <Text className="next-num">{index + 1}</Text>
                <Text className="next-text">{step}</Text>
              </View>
            ))}
          </View>

          <View className="spacer" />

          {isShare ? (
            <View className="btn" onClick={backHome}>
              我也要闯一关 →
            </View>
          ) : isRecord ? (
            <View className="report-actions">
              {shareCode && (
                <View className="btn sm" onClick={goPoster}>
                  生成海报
                </View>
              )}
              <View className="btn white sm" onClick={backHome}>
                再闯一关
              </View>
            </View>
          ) : (
            <View className="report-actions">
              <View className="btn sm" onClick={goPoster}>
                生成海报
              </View>
              <View className="btn white sm" onClick={backHome}>
                再闯一关
              </View>
            </View>
          )}
          <Text className="footnote">{report.disclaimer}</Text>
        </View>
      )}

      <RenameModal
        visible={renaming}
        initialValue={recordName}
        submitting={renameSaving}
        onCancel={() => {
          if (!renameSaving) {
            setRenaming(false)
          }
        }}
        onSubmit={submitRename}
      />
    </View>
  )
}
