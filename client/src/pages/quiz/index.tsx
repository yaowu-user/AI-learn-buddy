import { useEffect, useMemo, useRef, useState } from 'react'
import { Image, Input, Text, View } from '@tarojs/components'
import Taro, { useRouter } from '@tarojs/taro'

import AnalysisCard from '@/components/AnalysisCard'
import Dots from '@/components/Dots'
import Mascot from '@/components/Mascot'
import OptionItem, { OptionState } from '@/components/OptionItem'
import ProgressBar from '@/components/ProgressBar'
import ResultBanner from '@/components/ResultBanner'
import StageList from '@/components/StageList'
import Tag from '@/components/Tag'
import {
  COLD_TIP,
  DEFAULT_QUIZ_SETTINGS,
  FEEDBACK_OPTIONS,
} from '@/constants'
import { usePolling } from '@/hooks/usePolling'
import { api } from '@/services/api'
import {
  consumeQuizReturn,
  getCompanionBarMood,
  getCompanionState,
  getCornerLine,
  getCornerMood,
  getFamiliarity,
  getModeLabel,
  getQuizCompanionLine,
  markQuizInterrupted,
  pickCompanionMode,
  type CompanionMode,
} from '@/services/companion'
import {
  getLastSession,
  getQuizSettings,
  getQuizState,
  patchLastSession,
  saveQuizState,
  setLastSession,
  setPendingTopic,
} from '@/services/storage'
import { track } from '@/services/track'
import type {
  AnswerValue,
  Option,
  Question,
  SavedAnswer,
  SessionView,
} from '@/types/api'
import { formatDuration, formatEta } from '@/utils/format'
import { getDailyQuote } from '@/utils/quotes'
import burst from '@/assets/burst.png'

import './index.scss'

type Stage =
  | 'loading'
  | 'generating'
  | 'need_confirm'
  | 'unverifiable'
  | 'answering'
  | 'win'
  | 'failed'

function normalizeKeys(value: AnswerValue): string[] {
  if (Array.isArray(value)) {
    return value.map((item) => String(item).toUpperCase()).sort()
  }
  return [String(value).toUpperCase()]
}

function isCorrectChoice(question: Question, selected: AnswerValue): boolean {
  if (question.type === 'judge') {
    return selected === question.answer
  }
  if (question.type === 'multiple') {
    const chosen = normalizeKeys(selected)
    const expected = normalizeKeys(question.answer)
    return (
      chosen.length === expected.length &&
      chosen.every((key, index) => key === expected[index])
    )
  }
  return String(selected).toUpperCase() === String(question.answer).toUpperCase()
}

export default function Quiz() {
  const router = useRouter()
  const sessionId = router.params.sessionId || ''

  const [stage, setStage] = useState<Stage>('loading')
  const [session, setSession] = useState<SessionView | null>(null)
  const [answers, setAnswers] = useState<Record<string, SavedAnswer>>({})
  const [draft, setDraft] = useState<string[]>([])
  const [index, setIndex] = useState(0)
  const [submitting, setSubmitting] = useState(false)
  const [errorMessage, setErrorMessage] = useState('')
  const [companionMode, setCompanionModeState] = useState<CompanionMode>(
    () => getCompanionState().mode,
  )
  const [returning, setReturning] = useState(false)
  const [buddyOpen, setBuddyOpen] = useState(true)
  const [customTopic, setCustomTopic] = useState('')
  const [confirming, setConfirming] = useState(false)

  const questionShownAt = useRef(Date.now())
  const questions = useMemo(() => session?.questions || [], [session])
  const dailyQuote = getDailyQuote()

  const restore = (data: SessionView) => {
    setReturning(consumeQuizReturn(sessionId))
    const saved = getQuizState(sessionId)
    const valid = new Set((data.questions || []).map((item) => item.id))
    if (saved) {
      const restored: Record<string, SavedAnswer> = {}
      Object.keys(saved.answers).forEach((id) => {
        if (valid.has(id)) {
          restored[id] = saved.answers[id]
        }
      })
      setAnswers(restored)
      const maxIndex = Math.max(0, (data.questions?.length || 1) - 1)
      setIndex(Math.min(saved.index, maxIndex))
    }
    setSession(data)
    setStage('answering')
  }

  useEffect(() => {
    let cancelled = false
    if (!sessionId) {
      void Taro.reLaunch({ url: '/pages/index/index' })
      return
    }

    const load = async () => {
      try {
        const data = await api.getSession(sessionId)
        if (cancelled) {
          return
        }
        if (data.status === 'ready' || data.status === 'answering') {
          restore(data)
          track('quiz_start', { session_id: sessionId })
          return
        }
        if (
          ['submitted', 'reporting', 'done', 'report_failed'].includes(
            data.status,
          )
        ) {
          setSession(data)
          void Taro.redirectTo({
            url: `/pages/report/index?sessionId=${sessionId}`,
          })
          return
        }
        if (data.status === 'need_confirm') {
          setSession(data)
          setCustomTopic(data.topic)
          setStage('need_confirm')
          return
        }
        if (data.status === 'unverifiable') {
          setSession(data)
          setStage('unverifiable')
          return
        }
        if (data.status === 'failed') {
          setSession(data)
          setErrorMessage(data.error_message || '出题失败，请重试')
          setStage('failed')
          return
        }
        setSession(data)
        setStage('generating')
      } catch (error) {
        if (!cancelled) {
          setErrorMessage(error instanceof Error ? error.message : '加载失败')
          setStage('failed')
        }
      }
    }

    void load()
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId])

  usePolling<SessionView>({
    key: stage === 'generating' ? sessionId : null,
    fetcher: () => api.getSession(sessionId),
    onData: (data) => {
      if (data.status === 'ready') {
        restore(data)
        track('quiz_start', { session_id: sessionId, resumed: true })
      } else if (data.status === 'failed') {
        setSession(data)
        setErrorMessage(data.error_message || '出题失败，请重试')
        setStage('failed')
      } else if (data.status === 'need_confirm') {
        setSession(data)
        setCustomTopic(data.topic)
        setStage('need_confirm')
      } else if (data.status === 'unverifiable') {
        setSession(data)
        setStage('unverifiable')
      } else {
        setSession(data)
      }
    },
    shouldStop: (data) =>
      ['ready', 'failed', 'need_confirm', 'unverifiable'].includes(data.status),
    interval: 1200,
    timeoutMs: 90_000,
    onTimeout: () => {
      setErrorMessage('等待时间过长，请重试')
      setStage('failed')
    },
  })

  useEffect(() => {
    questionShownAt.current = Date.now()
    setDraft([])
  }, [index])

  useEffect(() => {
    if (stage === 'answering' && sessionId && questions.length > 0) {
      saveQuizState(sessionId, { answers, index })
    }
  }, [answers, index, stage, sessionId, questions.length])

  const currentQuestion = questions[index]
  const currentAnswer = currentQuestion ? answers[currentQuestion.id] : undefined
  const isLast = index === questions.length - 1
  const doneCount = Object.keys(answers).length
  const familiarity = getFamiliarity(getCompanionState().sessions)
  const companionLine = getQuizCompanionLine({
    mode: companionMode,
    index,
    total: questions.length || 1,
    type: currentQuestion?.type || 'single',
    answered: Boolean(currentAnswer),
    correct: currentAnswer?.isCorrect,
    returning,
  })
  const cornerMood = getCornerMood({
    mode: companionMode,
    answered: Boolean(currentAnswer),
    correct: currentAnswer?.isCorrect,
    isLast,
  })
  const companionMood = getCompanionBarMood({
    mode: companionMode,
    answered: Boolean(currentAnswer),
    correct: currentAnswer?.isCorrect,
    isLast,
    returning,
  })
  const cornerLine = getCornerLine({
    mode: companionMode,
    answered: Boolean(currentAnswer),
    correct: currentAnswer?.isCorrect,
    isLast,
    index,
    open: buddyOpen,
  })

  const commitAnswer = (selected: AnswerValue) => {
    if (!currentQuestion || currentAnswer) {
      return
    }
    const correct = isCorrectChoice(currentQuestion, selected)
    const timeSpentMs = Math.max(500, Date.now() - questionShownAt.current)
    const next = {
      ...answers,
      [currentQuestion.id]: {
        selected,
        isCorrect: correct,
        timeSpentMs,
      },
    }
    setAnswers(next)
    saveQuizState(sessionId, { answers: next, index })
    track('answer_submit', {
      session_id: sessionId,
      seq: currentQuestion.seq,
      correct,
      time_spent_ms: timeSpentMs,
    })
    void api
      .saveAnswers(sessionId, [
        {
          question_id: currentQuestion.id,
          selected,
          time_spent_ms: timeSpentMs,
        },
      ])
      .catch(() => undefined)
  }

  const selectOption = (option: Option) => {
    if (!currentQuestion || currentAnswer) {
      return
    }
    if (currentQuestion.type === 'multiple') {
      setDraft((prev) =>
        prev.includes(option.key)
          ? prev.filter((key) => key !== option.key)
          : [...prev, option.key],
      )
      return
    }
    commitAnswer(currentQuestion.type === 'judge' ? option.key === 'A' : option.key)
  }

  const confirmMultiple = () => {
    if (draft.length < 2) {
      Taro.showToast({ title: '多选题至少选择 2 项', icon: 'none' })
      return
    }
    commitAnswer([...draft].sort())
  }

  const optionState = (option: Option): OptionState => {
    if (!currentQuestion) {
      return 'idle'
    }
    if (!currentAnswer) {
      return draft.includes(option.key) ? 'selected' : 'idle'
    }
    if (currentQuestion.type === 'judge') {
      const optionValue = option.key === 'A'
      if (optionValue === currentQuestion.answer) {
        return 'correct'
      }
      if (optionValue === currentAnswer.selected) {
        return 'wrong'
      }
      return 'muted'
    }
    if (currentQuestion.type === 'multiple') {
      const expected = normalizeKeys(currentQuestion.answer)
      const chosen = normalizeKeys(currentAnswer.selected)
      if (expected.includes(option.key)) {
        return 'correct'
      }
      if (chosen.includes(option.key)) {
        return 'wrong'
      }
      return 'muted'
    }
    if (option.key === currentQuestion.answer) {
      return 'correct'
    }
    if (option.key === currentAnswer.selected) {
      return 'wrong'
    }
    return 'muted'
  }

  const stats = useMemo(() => {
    const correct = questions.filter(
      (question) => answers[question.id]?.isCorrect,
    ).length
    const total = questions.length
    const time = questions.reduce(
      (sum, question) => sum + (answers[question.id]?.timeSpentMs || 0),
      0,
    )
    const score = total ? Math.round((correct / total) * 100) : 0
    const level =
      score >= 90 ? '优秀' : score >= 70 ? '良好' : score >= 60 ? '及格' : '待加强'
    return { correct, total, time, score, level }
  }, [answers, questions])

  const finish = async () => {
    if (!sessionId || submitting) {
      return
    }
    if (doneCount < questions.length) {
      Taro.showToast({ title: '还有题目没答完', icon: 'none' })
      return
    }
    setSubmitting(true)
    try {
      await api.saveAnswers(
        sessionId,
        questions.map((question) => ({
          question_id: question.id,
          selected: answers[question.id].selected,
          time_spent_ms: answers[question.id].timeSpentMs,
        })),
      )
      await api.submit(sessionId)
      setReturning(false)
      setStage('win')
      track('quiz_finish', {
        session_id: sessionId,
        score: stats.score,
        correct: stats.correct,
        total: stats.total,
      })
      const last = getLastSession()
      if (last?.sessionId === sessionId) {
        patchLastSession({
          status: 'done',
          score: stats.score,
          level: stats.level,
          correct: stats.correct,
          total: stats.total,
        })
      }
    } catch (error) {
      Taro.showToast({
        title: error instanceof Error ? error.message : '提交失败，请重试',
        icon: 'none',
      })
    } finally {
      setSubmitting(false)
    }
  }

  const next = () => {
    if (!currentAnswer) {
      return
    }
    if (!isLast) {
      setIndex(index + 1)
    } else {
      void finish()
    }
  }

  const prev = () => {
    if (index > 0) {
      setIndex(index - 1)
    }
  }

  const feedback = async () => {
    if (!currentQuestion) {
      return
    }
    try {
      const result = await Taro.showActionSheet({
        itemList: FEEDBACK_OPTIONS.map((item) => item.label),
      })
      await api.feedback(
        currentQuestion.id,
        FEEDBACK_OPTIONS[result.tapIndex].value,
      )
      track('feedback_submit', {
        session_id: sessionId,
        type: FEEDBACK_OPTIONS[result.tapIndex].value,
      })
      Taro.showToast({ title: '已收到反馈，谢谢你', icon: 'none' })
    } catch {
      // 用户取消
    }
  }

  const backHome = () => {
    void Taro.reLaunch({ url: '/pages/index/index' })
  }

  const changeCompanionMode = async () => {
    const mode = await pickCompanionMode()
    if (mode) {
      setCompanionModeState(mode)
      Taro.showToast({
        title: `小夕已切换为${getModeLabel(mode)}陪伴`,
        icon: 'none',
      })
    }
  }

  const leave = () => {
    if (stage === 'answering') {
      saveQuizState(sessionId, { answers, index })
      if (doneCount < questions.length) {
        markQuizInterrupted(sessionId)
      }
    }
    void Taro.navigateBack({ fail: backHome })
  }

  const retry = async () => {
    const topic = session?.topic || getLastSession()?.topic || ''
    if (!topic) {
      backHome()
      return
    }
    setStage('loading')
    try {
      const settings = getQuizSettings({
        ...DEFAULT_QUIZ_SETTINGS,
        count: session?.progress.total || DEFAULT_QUIZ_SETTINGS.count,
      })
      const data = await api.createSession({
        topic,
        question_count: settings.count,
        difficulty: settings.difficulty,
        question_types: settings.questionTypes,
        source: settings.source,
      })
      setLastSession({
        sessionId: data.session_id,
        topic,
        status: data.status,
        total: settings.count,
        updatedAt: Date.now(),
      })
      void Taro.redirectTo({
        url: `/pages/quiz/index?sessionId=${data.session_id}`,
      })
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : '重试失败')
      setStage('failed')
    }
  }

  const goReport = () => {
    void Taro.navigateTo({
      url: `/pages/report/index?sessionId=${sessionId}`,
    })
  }

  const confirmTopic = async (
    choice: 'confirm' | 'custom',
    topicOverride?: string,
  ) => {
    if (!sessionId || confirming) {
      return
    }
    const topic = (topicOverride ?? customTopic ?? session?.topic ?? '').trim()
    if (choice === 'custom' && topic.length < 2) {
      Taro.showToast({ title: '请输入更具体的主题', icon: 'none' })
      return
    }
    setConfirming(true)
    try {
      await api.confirmSession(
        sessionId,
        choice === 'custom' ? { choice, topic } : { choice },
      )
      setStage('generating')
    } catch (error) {
      Taro.showToast({
        title: error instanceof Error ? error.message : '确认失败，请重试',
        icon: 'none',
      })
    } finally {
      setConfirming(false)
    }
  }

  const changeTopic = () => {
    setPendingTopic(session?.topic || '')
    void Taro.reLaunch({ url: '/pages/index/index' })
  }

  if (stage === 'loading') {
    return (
      <View className="page quiz">
        <View className="loading">
          <Mascot mood="pencil" size={80} float />
          <Text className="mono">正在加载闯关…</Text>
        </View>
      </View>
    )
  }

  if (stage === 'generating') {
    const done = session?.progress.done || 0
    const total = session?.progress.total || 8
    return (
      <View className="page quiz">
        <View className="topbar">
          <View className="back" onClick={leave}>
            ‹
          </View>
          <Text className="topbar-title">AI 正在出题</Text>
          <View className="topbar-tag">
            <Tag variant="blue">
              {(session?.topic || '主题').slice(0, 8)}
            </Tag>
          </View>
        </View>

        <View className="gen-hero">
          <Mascot mood="pencil" size={108} float />
          <View className="gen-bubble">
            <Text>别急，我在憋题</Text>
            <Dots />
          </View>
        </View>

        <View className="card gen-card">
          <View className="gen-head">
            <Text className="gen-count">
              已出 <Text className="big">{done}</Text> / {total} 题
            </Text>
            <Text className="gen-eta mono">{formatEta(total - done)}</Text>
          </View>
          <ProgressBar value={total ? done / total : 0} />
          <StageList done={done} total={total} stages={session?.stages} />
        </View>

        <View className="cold-tip">
          <Text className="cold-star">✦</Text>
          <Text>{COLD_TIP}</Text>
        </View>

        <View className="spacer" />
        <View className="btn ghost" onClick={backHome}>
          取消，换个主题
        </View>
        <Text className="footnote">AI 生成内容可能不准确，请以权威教材为准</Text>
      </View>
    )
  }

  if (stage === 'need_confirm') {
    const resolution = session?.topic_resolution
    const candidates = resolution?.candidates || []
    return (
      <View className="page quiz">
        <View className="topbar">
          <View className="back" onClick={backHome}>
            ‹
          </View>
          <Text className="topbar-title">确认学习主题</Text>
        </View>

        <View className="card confirm-card">
          <Text className="confirm-kicker">我理解你要学的是</Text>
          <Text className="confirm-topic">
            {resolution?.canonical_topic || session?.topic || '这个主题'}
          </Text>
          <Text className="confirm-domain">
            领域：{resolution?.domain || '暂不确定'}
          </Text>
          {resolution?.reason && (
            <Text className="confirm-reason">{resolution.reason}</Text>
          )}

          {candidates.length > 0 && (
            <View className="confirm-candidates">
              <Text className="confirm-label">可能是这些方向：</Text>
              {candidates.map((candidate) => (
                <View
                  className="confirm-candidate"
                  key={`${candidate.topic}-${candidate.domain}`}
                  onClick={() => void confirmTopic('custom', candidate.topic)}
                >
                  <Text className="cc-topic">{candidate.topic}</Text>
                  <Text className="cc-domain">{candidate.domain}</Text>
                  {candidate.reason && (
                    <Text className="cc-reason">{candidate.reason}</Text>
                  )}
                </View>
              ))}
            </View>
          )}

          <Text className="confirm-label">都不是？换个更具体的说法：</Text>
          <Input
            className="confirm-input"
            value={customTopic}
            placeholder="例如：Harness Engineering 在 AI Agent 中的含义"
            maxlength={200}
            onInput={(event) => setCustomTopic(event.detail.value)}
          />

          <View
            className={`btn ${confirming ? 'off' : ''}`}
            onClick={() => void confirmTopic('confirm')}
          >
            {confirming ? '正在确认…' : '就是它，开始出题 →'}
          </View>
          <View
            className="btn ghost"
            onClick={() => void confirmTopic('custom')}
          >
            用上面输入的主题出题
          </View>
        </View>
      </View>
    )
  }

  if (stage === 'unverifiable') {
    const error = session?.error
    return (
      <View className="page quiz">
        <View className="topbar">
          <View className="back" onClick={backHome}>
            ‹
          </View>
        </View>

        <View className="fail">
          <Mascot mood="sweat" size={132} className="fail-mascot" />
          <Text className="fail-title hand">这个主题还没法核实</Text>
          <Text className="fail-copy">
            {error?.message || '没有找到能支撑可靠出题的资料，先不出题了。'}
          </Text>
          {error?.suggestions && error.suggestions.length > 0 && (
            <View className="suggest-list">
              {error.suggestions.map((item, index) => (
                <Text className="suggest-item" key={`${index}-${item}`}>
                  · {item}
                </Text>
              ))}
            </View>
          )}
          <View className="fail-btns">
            <View className="btn sm" onClick={changeTopic}>
              换个说法
            </View>
            <View className="btn white sm" onClick={retry}>
              重试一次
            </View>
          </View>
        </View>
      </View>
    )
  }

  if (stage === 'failed') {
    const hasAnswers = Object.keys(answers).length > 0
    return (
      <View className="page quiz">
        <View className="topbar">
          <View className="back" onClick={backHome}>
            ‹
          </View>
        </View>

        <View className="fail">
          <Mascot mood="sweat" size={132} className="fail-mascot" />
          <Text className="fail-title hand">AI 卡壳了</Text>
          <Text className="fail-copy">
            这个主题有点难住它。换个说法，或者减少两道题试试？
          </Text>
          {errorMessage && <Text className="fail-detail">{errorMessage}</Text>}
          <View className="fail-btns">
            <View className="btn sm" onClick={retry}>
              重试一次
            </View>
            <View className="btn white sm" onClick={backHome}>
              换个主题
            </View>
          </View>
          {hasAnswers && (
            <Text className="footnote">已为你保留本次作答记录</Text>
          )}
        </View>
      </View>
    )
  }

  if (stage === 'win') {
    return (
      <View className="page quiz">
        <View className="win">
          <View className="confetti">
            <View className="confetti-bit" style={{ left: '18px', top: '40px', background: '#FFD23F', transform: 'rotate(18deg)' }} />
            <View className="confetti-bit" style={{ left: '70px', top: '8px', background: '#FF9FBE', transform: 'rotate(-20deg)' }} />
            <View className="confetti-bit" style={{ right: '26px', top: '30px', background: '#7EC8FF', transform: 'rotate(32deg)' }} />
            <View className="confetti-bit" style={{ right: '70px', top: '4px', background: '#2FBF71', transform: 'rotate(-12deg)' }} />
            <View className="confetti-bit" style={{ left: '30px', top: '120px', background: '#7C5CFF', transform: 'rotate(50deg)' }} />
            <View className="confetti-bit" style={{ right: '18px', top: '118px', background: '#F2544B', transform: 'rotate(-40deg)' }} />
          </View>
          <View className="win-tag">
            <Tag variant="blue">第 1 关 · {(session?.topic || '').slice(0, 10)}</Tag>
          </View>
          <View className="win-title-wrap">
            <Image className="burst" src={burst} mode="aspectFit" />
            <Text className="win-title hand">通关！</Text>
          </View>
          <Mascot mood="cheer" size={150} float className="win-mascot" />
          <View className="win-stats">
            <Text className="wstat b">
              对 {stats.correct} / {stats.total}
            </Text>
            <Text className="wstat">用时 {formatDuration(stats.time)}</Text>
            <Text className="wstat p">+{stats.correct * 10} 经验</Text>
          </View>
          <Text className="win-copy">
            这一关的星星已经收进口袋，看看这次暴露了哪些盲区？
          </Text>
          <View className="btn win-btn" onClick={goReport}>
            查看我的学习报告 →
          </View>
          <View className="btn ghost" onClick={backHome}>
            再来一关
          </View>
          <Text className="footnote">AI 生成内容可能不准确 · 客观知识可放心闯关</Text>
        </View>
      </View>
    )
  }

  if (!currentQuestion) {
    return (
      <View className="page quiz">
        <View className="loading">
          <Mascot mood="sweat" size={90} />
          <Text className="mono">没有拿到题目</Text>
          <View className="btn" onClick={backHome}>
            回到首页
          </View>
        </View>
      </View>
    )
  }

  return (
    <View className="page quiz">
      <View className="topbar">
        <View className="back" onClick={leave}>
          ‹
        </View>
        <Text className="topbar-title">
          第 {index + 1} / {questions.length} 题
        </Text>
        <View className="topbar-tag">
          <Tag
            variant={
              currentQuestion.type === 'judge'
                ? 'yellow'
                : currentQuestion.type === 'multiple'
                  ? 'green'
                  : 'blue'
            }
          >
            {currentQuestion.type === 'judge'
              ? '判断'
              : currentQuestion.type === 'multiple'
                ? '多选'
                : '单选'}
          </Tag>
        </View>
      </View>

      {session?.ungrounded && (
        <View className="ungrounded-banner">
          <Text>未联网核实，内容可能过时，请以权威资料为准</Text>
        </View>
      )}

      <View className="progress-row">
        <View className="progress-main">
          <ProgressBar
            value={(index + 1) / questions.length}
            variant={currentAnswer?.isCorrect ? 'green' : 'yellow'}
          />
        </View>
        <Mascot mood="star" size={28} className="progress-buddy" />
      </View>

      <View className="companion-bar">
        <Mascot mood={companionMood} size={38} className="cb-avatar" />
        <View className="cb-body">
          <View className="cb-head">
            <Text className="cb-name">小夕</Text>
            <Text className="cb-level mono">
              Lv.{familiarity.level} {familiarity.label}
            </Text>
            <Text className="cb-mode" onClick={changeCompanionMode}>
              {getModeLabel(companionMode)} ›
            </Text>
          </View>
          <Text className="cb-text">{companionLine}</Text>
        </View>
      </View>

      <View className="daily-cheer">
        <Text className="dc-tag">学习小贴士</Text>
        <Text className="dc-text">{dailyQuote.text}</Text>
      </View>

      <View className="card qcard">
        <Text
          className={`qnum ${
            currentAnswer ? (currentAnswer.isCorrect ? 'ok' : 'no') : ''
          }`}
        >
          Q{currentQuestion.seq}
        </Text>
        <Text className="stem">{currentQuestion.stem}</Text>
        <View className="qkp">
          <Tag variant="blue">{currentQuestion.knowledge_point}</Tag>
        </View>
      </View>

      <View className="opts">
        {currentQuestion.options.map((option) => (
          <OptionItem
            key={option.key}
            option={option}
            state={optionState(option)}
            onClick={() => selectOption(option)}
          />
        ))}
      </View>

      {currentQuestion.type === 'multiple' && !currentAnswer && (
        <View className="multi-confirm">
          <View className="multi-info">
            <Text className="multi-tip">
              已选 {draft.length} 项 · 需要选出全部正确项
            </Text>
            {draft.length > 0 && (
              <Text className="multi-clear" onClick={() => setDraft([])}>
                清空
              </Text>
            )}
          </View>
          <View
            className={`multi-btn ${draft.length >= 2 ? '' : 'off'}`}
            onClick={confirmMultiple}
          >
            确认答案
          </View>
        </View>
      )}

      {currentAnswer && (
        <>
          <ResultBanner correct={currentAnswer.isCorrect} />
          <AnalysisCard
            question={currentQuestion}
            selected={currentAnswer.selected}
            isCorrect={currentAnswer.isCorrect}
            onFeedback={feedback}
          />
        </>
      )}

      <View className="spacer" />

      <View className="quiz-foot">
        {!currentAnswer && (
          <Text className="hint mono">
            {currentQuestion.type === 'multiple'
              ? `可多选 · 已选 ${draft.length} 项，选好后点「确认答案」`
              : '选中后立刻出解析，不用等'}
          </Text>
        )}
        <View className="foot-btns">
          <View
            className={`btn ghost ${index === 0 ? 'off' : ''}`}
            onClick={prev}
          >
            上一题
          </View>
          <View
            className={`btn grow ${currentAnswer ? '' : 'off'}`}
            onClick={next}
          >
            {isLast
              ? submitting
                ? '提交中…'
                : '生成我的学习报告 →'
              : '下一题 →'}
          </View>
        </View>
      </View>

      {!currentAnswer && (
        <View className="quiz-buddy">
          {cornerLine && (
            <View className="qb-bubble">
              <Text className="qb-text">{cornerLine}</Text>
            </View>
          )}
          <View
            className="qb-avatar"
            onClick={() => setBuddyOpen((open) => !open)}
          >
            <Mascot mood={cornerMood} size={56} float />
          </View>
        </View>
      )}
    </View>
  )
}
