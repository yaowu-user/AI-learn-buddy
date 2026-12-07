import { useEffect, useState } from 'react'
import { Image, Input, Text, View } from '@tarojs/components'
import Taro, { useDidShow } from '@tarojs/taro'

import Mascot from '@/components/Mascot'
import Tag from '@/components/Tag'
import {
  AI_NOTE,
  COUNT_OPTIONS,
  DATA_SOURCE_OPTIONS,
  DEFAULT_PINNED_TOPICS,
  DEFAULT_QUIZ_SETTINGS,
  DIFFICULTY_OPTIONS,
  FALLBACK_TOPIC_POOL,
  QUESTION_TYPE_OPTIONS,
} from '@/constants'
import { api } from '@/services/api'
import {
  consumePendingTopic,
  getExampleTopics,
  getLastSession,
  getQuizSettings,
  getRecommendationCache,
  setExampleTopics,
  setLastSession,
  setQuizSettings,
  setRecommendationCache,
} from '@/services/storage'
import { track } from '@/services/track'
import type {
  Difficulty,
  LastSession,
  QuestionType,
  RecommendationKind,
  SourceMode,
  TopicRecommendation,
  UserStats,
} from '@/types/api'
import { getDailyQuote } from '@/utils/quotes'
import arrowDoodle from '@/assets/arrow-doodle.png'
import accuracyIcon from '@/assets/home/accuracy.png'
import dailyIcon from '@/assets/home/daily.png'
import mistakesIcon from '@/assets/home/mistakes.png'
import streakIcon from '@/assets/home/streak.png'
import tipBulb from '@/assets/home/tip-bulb.png'

import './index.scss'

const DAILY_TOPICS = [
  { topic: 'TCP 三次握手', minutes: 3 },
  { topic: '光合作用', minutes: 3 },
  { topic: '唐朝为什么灭亡', minutes: 4 },
  { topic: '费曼学习法', minutes: 3 },
  { topic: '数据库索引', minutes: 4 },
]

export default function Home() {
  const [topic, setTopic] = useState('')
  const [count, setCount] = useState(DEFAULT_QUIZ_SETTINGS.count)
  const [difficulty, setDifficulty] = useState<Difficulty>(
    DEFAULT_QUIZ_SETTINGS.difficulty,
  )
  const [questionTypes, setQuestionTypes] = useState<QuestionType[]>(
    DEFAULT_QUIZ_SETTINGS.questionTypes,
  )
  const [source, setSource] = useState<SourceMode>(
    DEFAULT_QUIZ_SETTINGS.source,
  )
  const [settingsOpen, setSettingsOpen] = useState(true)
  const [starting, setStarting] = useState(false)
  const [focused, setFocused] = useState(false)
  const [last, setLast] = useState<LastSession | null>(null)
  const [stats, setStats] = useState<UserStats | null>(null)
  const [examples, setExamples] = useState<string[]>(DEFAULT_PINNED_TOPICS)
  const [recommendations, setRecommendations] = useState<TopicRecommendation[]>(
    [],
  )
  const [recommendNotice, setRecommendNotice] = useState<string | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const [xiaoxiIndex, setXiaoxiIndex] = useState(0)
  const [editingChips, setEditingChips] = useState(false)
  const [editorOpen, setEditorOpen] = useState(false)
  const [editorIndex, setEditorIndex] = useState<number | null>(null)
  const [editorDraft, setEditorDraft] = useState('')

  const buildFallbackRecommendations = (
    mode: SourceMode,
    exclude: string[] = [],
  ): TopicRecommendation[] => {
    if (mode === 'kb') {
      return []
    }
    const day = Math.floor(Date.now() / 86400000)
    const items: TopicRecommendation[] = []
    for (
      let step = 0;
      step < FALLBACK_TOPIC_POOL.length && items.length < 4;
      step += 1
    ) {
      const topic =
        FALLBACK_TOPIC_POOL[
          (day * 3 + step) % FALLBACK_TOPIC_POOL.length
        ]
      if (
        exclude.includes(topic) ||
        items.some((item) => item.topic === topic)
      ) {
        continue
      }
      items.push({
        topic,
        reason: '今日精选',
        kind: 'daily',
        source: 'web',
      })
    }
    return items
  }

  const loadTopicRecommendations = async (
    mode: SourceMode,
    exclude?: string[],
  ) => {
    setRefreshing(true)
    try {
      const result = await api.topicRecommendations({
        source: mode,
        limit: 4,
        exclude,
      })
      setRecommendations(result.items)
      setRecommendNotice(result.notice)
      setRecommendationCache(mode, result.items, result.notice)
    } catch {
      const cached = getRecommendationCache(mode)
      if (cached) {
        setRecommendations(cached.items)
        setRecommendNotice(cached.notice)
      } else if (mode === 'kb') {
        setRecommendations([])
        setRecommendNotice('load_failed')
      } else {
        setRecommendations(buildFallbackRecommendations(mode, exclude))
        setRecommendNotice(null)
      }
    } finally {
      setRefreshing(false)
    }
  }

  const hydrateRecommendations = (mode: SourceMode) => {
    const cached = getRecommendationCache(mode)
    if (cached) {
      setRecommendations(cached.items)
      setRecommendNotice(cached.notice)
    } else {
      setRecommendations(buildFallbackRecommendations(mode))
      setRecommendNotice(null)
    }
    void loadTopicRecommendations(mode)
  }

  useEffect(() => {
    const saved = getQuizSettings(DEFAULT_QUIZ_SETTINGS)
    setCount(saved.count)
    setDifficulty(saved.difficulty)
    setQuestionTypes(saved.questionTypes)
    setSource(saved.source)
  }, [])

  useDidShow(() => {
    setLast(getLastSession())
    setExamples(getExampleTopics(DEFAULT_PINNED_TOPICS))
    const savedSource = getQuizSettings(DEFAULT_QUIZ_SETTINGS).source
    setSource(savedSource)
    hydrateRecommendations(savedSource)
    const pending = consumePendingTopic()
    if (pending) {
      setTopic(pending)
    }
    void api
      .me()
      .then((data) => setStats(data.stats))
      .catch(() => setStats(null))
  })

  const difficultyLabel =
    DIFFICULTY_OPTIONS.find((item) => item.value === difficulty)?.label || '普通'
  const allTypes = questionTypes.length === QUESTION_TYPE_OPTIONS.length
  const typeSummary =
    (allTypes
      ? '混合'
      : QUESTION_TYPE_OPTIONS.filter((item) =>
          questionTypes.includes(item.value),
        )
          .map((item) => item.label)
          .join(' + ')) || '未选择'
  const isUrlInput = /^https?:\/\//i.test(topic.trim())
  const knowledgeBlocked =
    source === 'kb' && recommendNotice === 'no_knowledge_documents'
  const canStart =
    topic.trim().length >= 2 && !starting && !knowledgeBlocked

  type HomeChip = {
    topic: string
    reason: string
    kind: RecommendationKind | 'pinned'
  }
  const inProgress = Boolean(
    last &&
      ['queued', 'resolving', 'retrieving', 'generating', 'need_confirm'].includes(
        last.status,
      ),
  )
  const resumeChip: HomeChip | null =
    last &&
    last.topic &&
    Date.now() - (last.updatedAt || 0) < 7 * 86400000
      ? {
          topic: last.topic,
          reason: inProgress ? '继续上次' : '再来一次',
          kind: 'resume',
        }
      : null
  const pinnedChips: HomeChip[] = examples.slice(0, 2).map((item) => ({
    topic: item,
    reason: '我的常用',
    kind: 'pinned',
  }))
  const chipCandidates: Array<HomeChip | null> = [
    ...pinnedChips,
    resumeChip,
    ...recommendations.map((item) => ({
      topic: item.topic,
      reason: item.reason,
      kind: item.kind,
    })),
  ]
  const chipItems: HomeChip[] = []
  for (const item of chipCandidates) {
    if (!item) {
      continue
    }
    if (chipItems.some((chip) => chip.topic === item.topic)) {
      continue
    }
    chipItems.push(item)
    if (chipItems.length >= 4) {
      break
    }
  }

  const placeholder = chipItems.length
    ? `比如：${chipItems[0].topic}`
    : '比如：输入你想学的知识点'

  const sourceLabel =
    DATA_SOURCE_OPTIONS.find((item) => item.value === source)?.label ??
    '智能选择'

  const xiaoxiVariants: string[] = []
  if (last?.topic) {
    if (inProgress) {
      xiaoxiVariants.push(
        `上次的「${last.topic}」还没闯完，今天继续拿下它？`,
      )
    } else if (typeof last.score === 'number' && last.score < 80) {
      xiaoxiVariants.push(
        `上次「${last.topic}」拿了 ${last.score} 分，再来一次会更好。`,
      )
    }
  }
  const knowledgeRecommendation = recommendations.find(
    (item) => item.kind === 'knowledge',
  )
  if (knowledgeRecommendation) {
    xiaoxiVariants.push(
      `你的知识库里还有资料没练过，要不要试试「${knowledgeRecommendation.topic}」？`,
    )
  }
  if (stats?.streak_days && stats.streak_days >= 2) {
    xiaoxiVariants.push(
      `已经连续学习 ${stats.streak_days} 天，今天也保持住！`,
    )
  }
  const hour = new Date().getHours()
  xiaoxiVariants.push(
    hour < 12
      ? '早上好，我是小夕。先来一局唤醒大脑吧！'
      : hour < 18
        ? '下午好，我是小夕。用一关检验今天的学习吧！'
        : '晚上好，我是小夕。用几分钟巩固一个知识点吧！',
  )
  xiaoxiVariants.push(
    '我是你的学习搭子小夕，选个主题，我们一起开始吧！',
  )
  xiaoxiVariants.push(
    '不知道学什么？点下面的推荐，或者直接告诉我一个主题。',
  )
  const xiaoxiLine =
    xiaoxiVariants[xiaoxiIndex % xiaoxiVariants.length]
  const daily = DAILY_TOPICS[Math.floor(Date.now() / 86400000) % DAILY_TOPICS.length]
  const dailyQuote = getDailyQuote()
  const accuracy =
    stats && stats.total_questions > 0
      ? Math.round((stats.total_correct / stats.total_questions) * 100)
      : 0

  const start = async (overrideTopic?: string) => {
    const finalTopic = (overrideTopic ?? topic).trim()
    if (finalTopic.length < 2) {
      if (!starting) {
        Taro.showToast({ title: '先输入想学的知识点', icon: 'none' })
      }
      return
    }
    if (starting) {
      return
    }
    setStarting(true)
    try {
      const data = await api.createSession({
        topic: finalTopic,
        question_count: count,
        difficulty,
        question_types: questionTypes,
        source,
      })
      setLastSession({
        sessionId: data.session_id,
        topic: finalTopic,
        status: data.status,
        total: count,
        updatedAt: Date.now(),
      })
      track('quiz_create', {
        topic: finalTopic,
        count,
        difficulty,
        question_types: questionTypes,
        source,
      })
      await Taro.navigateTo({
        url: `/pages/quiz/index?sessionId=${data.session_id}`,
      })
    } catch (error) {
      const message = error instanceof Error ? error.message : '出题失败，请重试'
      Taro.showToast({ title: message, icon: 'none' })
    } finally {
      setStarting(false)
    }
  }

  const applySettings = (next: {
    count?: number
    difficulty?: Difficulty
    questionTypes?: QuestionType[]
    source?: SourceMode
  }) => {
    const merged = {
      count: next.count ?? count,
      difficulty: next.difficulty ?? difficulty,
      questionTypes: next.questionTypes ?? questionTypes,
      source: next.source ?? source,
    }
    setCount(merged.count)
    setDifficulty(merged.difficulty)
    setQuestionTypes(merged.questionTypes)
    setSource(merged.source)
    setQuizSettings(merged)
  }

  const toggleQuestionType = (type: QuestionType) => {
    if (questionTypes.includes(type)) {
      if (questionTypes.length === 1) {
        Taro.showToast({ title: '至少保留一种题型', icon: 'none' })
        return
      }
      applySettings({
        questionTypes: questionTypes.filter((item) => item !== type),
      })
      return
    }
    applySettings({ questionTypes: [...questionTypes, type] })
  }

  const selectAllQuestionTypes = () => {
    if (allTypes) {
      return
    }
    applySettings({
      questionTypes: QUESTION_TYPE_OPTIONS.map((item) => item.value),
    })
  }

  const goMe = () => {
    void Taro.switchTab({ url: '/pages/me/index' })
  }

  const goMistakes = () => {
    void Taro.navigateTo({ url: '/pages/mistakes/index' })
  }

  const goKnowledge = () => {
    void Taro.navigateTo({ url: '/pages/knowledge/index' })
  }

  const chooseSource = (mode: SourceMode) => {
    applySettings({ source: mode })
    hydrateRecommendations(mode)
  }

  const refreshRecommendations = () => {
    if (refreshing) {
      return
    }
    track('recommendation_refresh', { source })
    void loadTopicRecommendations(
      source,
      recommendations.map((item) => item.topic),
    )
  }

  const persistExamples = (next: string[]) => {
    setExamples(next)
    setExampleTopics(next)
  }

  const openAddExample = () => {
    setEditorIndex(null)
    setEditorDraft('')
    setEditorOpen(true)
  }

  const openEditExample = (index: number) => {
    setEditorIndex(index)
    setEditorDraft(examples[index])
    setEditorOpen(true)
  }

  const saveExample = () => {
    const value = editorDraft.trim()
    if (!value) {
      Taro.showToast({ title: '示例题目不能为空', icon: 'none' })
      return
    }
    if (editorIndex === null && examples.length >= 12) {
      Taro.showToast({ title: '最多添加 12 个示例', icon: 'none' })
      return
    }
    const duplicated = examples.some(
      (item, index) => item === value && index !== editorIndex,
    )
    if (duplicated) {
      Taro.showToast({ title: '这个示例已经存在', icon: 'none' })
      return
    }
    const next =
      editorIndex === null
        ? [...examples, value]
        : examples.map((item, index) =>
            index === editorIndex ? value : item,
          )
    persistExamples(next)
    setEditorOpen(false)
  }

  const deleteExample = async (index: number) => {
    const target = examples[index]
    const result = await Taro.showModal({
      title: '删除示例',
      content: `确定删除「${target}」吗？`,
      confirmText: '删除',
      confirmColor: '#f2544b',
    })
    if (!result.confirm) {
      return
    }
    persistExamples(examples.filter((_, itemIndex) => itemIndex !== index))
  }

  const openRecent = () => {
    if (!last) {
      return
    }
    const target =
      last.score !== undefined || last.status === 'done'
        ? `/pages/report/index?sessionId=${last.sessionId}`
        : `/pages/quiz/index?sessionId=${last.sessionId}`
    Taro.navigateTo({ url: target })
  }

  return (
    <View className="page home">
      <View className="home-hero">
        <View className="hero-copy">
          <View className="tag-row">
            <Tag variant="yellow">学习闯关</Tag>
            <Text className="beta">BETA</Text>
          </View>
          <View className="hero-title hand">
            <Text>今天，闯哪一关？</Text>
          </View>
        </View>
        <View className="hero-mascot">
          <Mascot mood="happy" size={100} float />
          <Image className="arrow-doodle" src={arrowDoodle} mode="aspectFit" />
        </View>
      </View>

      <View
        className="xiaoxi-bubble"
        onClick={() => setXiaoxiIndex((index) => index + 1)}
      >
        <View className="xiaoxi-tail" />
        <Text className="xiaoxi-name">小夕</Text>
        <Text className="xiaoxi-line" key={xiaoxiLine}>
          {xiaoxiLine}
        </Text>
        <Text className="xiaoxi-swap">↻</Text>
      </View>

      <View className="search-card">
        <Text className="pen">✎</Text>
        <Input
          className={`search-input ${topic ? '' : 'empty'}`}
          value={topic}
          onInput={(event) => setTopic(event.detail.value)}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          onConfirm={() => void start()}
          confirmType="done"
          maxlength={500}
          placeholder={placeholder}
          placeholderClass="ph"
        />
        {!topic && !focused && <Text className="caret" />}
      </View>

      {isUrlInput && (
        <View className="url-hint">
          <Text className="url-hint-dot">🔗</Text>
          <Text>检测到网页链接 · 将读取整页内容并基于全文出题</Text>
        </View>
      )}

      <View
        className={`btn start ${canStart ? '' : 'off'}`}
        onClick={() => {
          if (knowledgeBlocked) {
            goKnowledge()
            return
          }
          void start()
        }}
      >
        {starting
          ? '正在准备…'
          : knowledgeBlocked
            ? '先上传知识库文档'
            : '开始闯关 →'}
      </View>
      <Text
        className={`start-meta ${knowledgeBlocked ? 'warn' : ''}`}
        onClick={knowledgeBlocked ? goKnowledge : undefined}
      >
        {knowledgeBlocked
          ? '知识库还没有可用文档，点击去上传 →'
          : `${count} 题 · ${difficultyLabel} · ${typeSummary} · ${sourceLabel}`}
      </Text>

      <View className="source-card">
        <View className="source-head">
          <Text className="source-title">数据源</Text>
        </View>
        <View className="source-pills">
          {DATA_SOURCE_OPTIONS.map((item) => (
            <View
              key={item.value}
              className={`source-pill ${
                source === item.value ? 'on' : ''
              }`}
              onClick={() => chooseSource(item.value)}
            >
              <Text className="source-pill-label">{item.label}</Text>
              <Text className="source-pill-hint">{item.hint}</Text>
            </View>
          ))}
        </View>
        {source === 'kb' && (
          <Text className="source-tip">
            仅使用你上传的私有资料出题；知识库为空时无法开始
          </Text>
        )}
        <View className="source-foot">
          <Text className="source-foot-note">私有资料仅自己可见</Text>
          <Text className="source-manage" onClick={goKnowledge}>
            我的知识库 ›
          </Text>
        </View>
      </View>

      {editingChips ? (
        <View className="example-editor">
          <View className="example-editor-head">
            <Text className="example-editor-title">我的常用题目</Text>
            <Text className="example-editor-count">
              {examples.length}/12
            </Text>
          </View>
          <Text className="example-editor-tip">
            首页固定展示前 2 个，其余作为备用；不添加时全部展示智能推荐。
          </Text>

          {examples.map((item, index) => (
            <View
              className="example-row"
              key={`${item}-${index}`}
              onClick={() => openEditExample(index)}
            >
              <Text className="example-row-text">{item}</Text>
              <View className="example-row-actions">
                <Text className="example-row-edit">✎</Text>
                <View
                  className="example-row-del"
                  onClick={(event) => {
                    event.stopPropagation()
                    void deleteExample(index)
                  }}
                >
                  ×
                </View>
              </View>
            </View>
          ))}

          {examples.length === 0 && (
            <Text className="example-empty">
              还没有常用题目，添加一个吧
            </Text>
          )}

          <View className="example-add-row" onClick={openAddExample}>
            ＋ 添加常用题目
          </View>
          <View
            className="example-done-btn"
            onClick={() => setEditingChips(false)}
          >
            ✓ 完成
          </View>
        </View>
      ) : (
        <View className="recommend-block">
          <View className="recommend-head">
            <Text className="recommend-title">
              {source === 'kb' ? '知识库推荐' : '为你推荐'}
            </Text>
            <View className="recommend-links">
              <Text
                className={`recommend-refresh ${
                  refreshing ? 'off' : ''
                }`}
                onClick={refreshRecommendations}
              >
                {refreshing ? '换一批中…' : '换一批 ↻'}
              </Text>
              <Text
                className="recommend-edit"
                onClick={() => setEditingChips(true)}
              >
                ✎
              </Text>
            </View>
          </View>

          {recommendNotice === 'no_knowledge_documents' ? (
            <View className="recommend-empty" onClick={goKnowledge}>
              <Text className="recommend-empty-title">
                知识库还没有可用文档
              </Text>
              <Text className="recommend-empty-cta">
                先上传资料，再基于私有内容出题 →
              </Text>
            </View>
          ) : recommendNotice === 'no_more_topics' ? (
            <View className="recommend-empty" onClick={goKnowledge}>
              <Text className="recommend-empty-title">
                当前资料都已推荐过
              </Text>
              <Text className="recommend-empty-cta">
                上传更多资料，解锁新的主题 →
              </Text>
            </View>
          ) : recommendNotice === 'load_failed' ? (
            <View className="recommend-empty" onClick={refreshRecommendations}>
              <Text className="recommend-empty-title">推荐加载失败</Text>
              <Text className="recommend-empty-cta">点击重试 →</Text>
            </View>
          ) : (
            <View className="recommend-grid">
              {chipItems.map((item) => (
                <View
                  className={`recommend-chip ${
                    topic === item.topic ? 'active' : ''
                  }`}
                  key={`${item.kind}-${item.topic}`}
                  onClick={() => {
                    setTopic(item.topic)
                    track('recommendation_click', {
                      kind: item.kind,
                      reason: item.reason,
                      topic: item.topic,
                      source,
                    })
                  }}
                >
                  <Text className="recommend-reason">{item.reason}</Text>
                  <Text className="recommend-topic">{item.topic}</Text>
                </View>
              ))}
              {refreshing && chipItems.length === 0 && (
                <Text className="recommend-loading">正在为你挑选…</Text>
              )}
            </View>
          )}
        </View>
      )}

      <View className={`quiz-settings ${settingsOpen ? 'open' : 'closed'}`}>
        <View
          className="qs-head"
          onClick={() => setSettingsOpen(!settingsOpen)}
        >
          <View className="qs-head-main">
            <Text className="qs-title">出题设置</Text>
            <Text className="qs-summary">
              {count} 题 · {difficultyLabel} · {typeSummary}
            </Text>
          </View>
          <View className="qs-toggle">
            <Text>{settingsOpen ? '收起' : '展开'}</Text>
            <Text className={`qs-arrow ${settingsOpen ? 'up' : ''}`}>⌄</Text>
          </View>
        </View>

        {settingsOpen && (
          <View className="qs-body">
            <View className="qs-group">
              <Text className="qs-label">题量</Text>
              <View className="qs-pills">
                {COUNT_OPTIONS.map((item) => (
                  <View
                    key={item}
                    className={`qs-num ${count === item ? 'on' : ''}`}
                    onClick={() => applySettings({ count: item })}
                  >
                    {item}
                  </View>
                ))}
              </View>
            </View>

            <View className="qs-line" />

            <View className="qs-group">
              <Text className="qs-label">难度</Text>
              <View className="qs-pills">
                {DIFFICULTY_OPTIONS.map((item) => (
                  <View
                    key={item.value}
                    className={`qs-pill ${
                      difficulty === item.value ? 'on' : ''
                    }`}
                    onClick={() => applySettings({ difficulty: item.value })}
                  >
                    {item.label}
                  </View>
                ))}
              </View>
            </View>

            <View className="qs-line" />

            <View className="qs-group">
              <View className="qs-label-row">
                <Text className="qs-label">题型</Text>
                <Text className="qs-label-tip">可多选 · 至少 1 种</Text>
              </View>
              <View className="qs-pills">
                {QUESTION_TYPE_OPTIONS.map((item) => {
                  const active = questionTypes.includes(item.value)
                  return (
                    <View
                      key={item.value}
                      className={`qs-pill type ${active ? 'on' : ''}`}
                      onClick={() => toggleQuestionType(item.value)}
                    >
                      <Text className="qs-check">{active ? '✓' : '＋'}</Text>
                      <Text>{item.label}</Text>
                    </View>
                  )
                })}
                <View
                  className={`qs-pill mixed ${allTypes ? 'on' : ''}`}
                  onClick={selectAllQuestionTypes}
                >
                  混合
                </View>
              </View>
              <Text className="qs-tip">
                多选会给出 3–4 个选项，需要选出全部正确项；混合会同时出单选、多选和判断。
              </Text>
            </View>

            <View className="qs-foot">
              <Text className="qs-note">
                题目由 AI 即时生成 · 设置会自动记住，下次进入继续沿用
              </Text>
            </View>
          </View>
        )}
      </View>

      <View className="home-extra">
        <View className="study-tips">
          <View className="tips-head">
            <Image className="tips-bulb" src={tipBulb} mode="aspectFit" />
            <Text className="tips-title hand">学习小贴士</Text>
            <Text className="tips-meta mono">每日更新</Text>
          </View>
          <View className="tips-card">
            <View className="tip-row main">
              <Image className="tip-icon" src={dailyIcon} mode="aspectFit" />
              <View className="tip-copy">
                <Text className="tip-today">今日激励</Text>
                <Text className="tip-text">{dailyQuote.text}</Text>
              </View>
            </View>
            <View className="tip-row">
              <Image className="tip-icon" src={accuracyIcon} mode="aspectFit" />
              <Text className="tip-text">
                完成闯关后看看报告，重点复习薄弱知识点
              </Text>
            </View>
            <View className="tip-row">
              <Image className="tip-icon" src={streakIcon} mode="aspectFit" />
              <Text className="tip-text">
                答对越多，经验涨得越快；连续签到还有金币
              </Text>
            </View>
          </View>
        </View>

        <View className="section-label">
          <Text className="label">每日一练</Text>
          <Text className="meta">TODAY</Text>
        </View>
        <View className="daily-card" onClick={() => void start(daily.topic)}>
          <Image className="daily-icon" src={dailyIcon} mode="aspectFit" />
          <View className="daily-body">
            <Text className="daily-title">{daily.topic}</Text>
            <Text className="daily-meta">
              {count} 题 · {difficultyLabel} · 约 {daily.minutes} 分钟
            </Text>
          </View>
          <View className="daily-go">开始</View>
        </View>

        <View className="section-label">
          <Text className="label">学习概览</Text>
          <Text className="meta" onClick={goMe}>
            详情 ›
          </Text>
        </View>
        <View className="overview-row">
          <View className="overview-card" onClick={goMe}>
            <Image
              className="overview-icon"
              src={streakIcon}
              mode="aspectFit"
            />
            <Text className="overview-num">
              {stats?.streak_days ?? 0}
              <Text className="overview-unit">天</Text>
            </Text>
            <Text className="overview-label">连续学习</Text>
          </View>
          <View className="overview-card" onClick={goMe}>
            <Image
              className="overview-icon"
              src={accuracyIcon}
              mode="aspectFit"
            />
            <Text className="overview-num">
              {accuracy}
              <Text className="overview-unit">%</Text>
            </Text>
            <Text className="overview-label">平均正确率</Text>
          </View>
          <View className="overview-card" onClick={goMistakes}>
            <Image
              className="overview-icon"
              src={mistakesIcon}
              mode="aspectFit"
            />
            <Text className="overview-num">
              {stats?.mistake_total ?? 0}
              <Text className="overview-unit">道</Text>
            </Text>
            <Text className="overview-label">待复习错题</Text>
          </View>
        </View>
      </View>

      <View className="spacer" />

      {last && (
        <View className="recent" onClick={openRecent}>
          <View className="mini-stamp">
            <Text className="mini-num">{last.score ?? '·'}</Text>
            <Text className="mini-label">{last.level ?? '未完成'}</Text>
          </View>
          <View className="recent-body">
            <Text className="recent-title">{last.topic}</Text>
            <Text className="recent-meta mono">
              {last.score !== undefined
                ? `${last.total ?? 0} 题 对 ${last.correct ?? 0} 题 · ${last.level}`
                : '上次还没通关 · 继续吧'}
            </Text>
          </View>
          <Tag variant="yellow">继续</Tag>
        </View>
      )}

      <Text className={`footnote ${last ? '' : 'footnote-gap'}`}>
        {AI_NOTE}
      </Text>

      {editorOpen && (
        <View className="example-mask" onClick={() => setEditorOpen(false)}>
          <View
            className="example-modal"
            onClick={(event) => event.stopPropagation()}
          >
            <Text className="example-modal-title">
              {editorIndex === null ? '添加示例题目' : '修改示例题目'}
            </Text>
            <Text className="example-modal-tip">
              保存后，输入框里的示例提示会同步更新
            </Text>
            <Input
              className="example-modal-input"
              value={editorDraft}
              focus
              maxlength={30}
              placeholder="例如：TCP 三次握手"
              onInput={(event) => {
                const native = event as unknown as {
                  detail?: { value?: string }
                  target?: { value?: string }
                }
                setEditorDraft(
                  native.detail?.value ?? native.target?.value ?? '',
                )
              }}
              onConfirm={saveExample}
            />
            <View className="example-modal-actions">
              <View
                className="example-modal-btn"
                onClick={() => setEditorOpen(false)}
              >
                取消
              </View>
              <View
                className="example-modal-btn primary"
                onClick={saveExample}
              >
                保存
              </View>
            </View>
          </View>
        </View>
      )}
    </View>
  )
}
