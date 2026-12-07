import { useState } from 'react'
import { Button, Image, Input, Text, View } from '@tarojs/components'
import Taro, { useDidShow } from '@tarojs/taro'

import Mascot from '@/components/Mascot'
import { api } from '@/services/api'
import {
  evaluateStreakStickers,
  getCompanionState,
  getFamiliarity,
  getFamiliarityMood,
  getModeLabel,
  pickCompanionMode,
  STICKERS,
  syncSessions,
  type CompanionState,
} from '@/services/companion'
import {
  clearAuth,
  clearLearningState,
  getUser,
  resetClientId,
  setLoggedOut,
  setUser,
} from '@/services/storage'
import type { HistoryItem, SigninStatus, User, UserStats } from '@/types/api'
import { IS_H5 } from '@/utils/env'
import { getSigninQuote } from '@/utils/quotes'

import './index.scss'

type BusyAction = '' | 'logout' | 'delete'

export default function MePage() {
  const [user, setUserState] = useState<User | null>(getUser())
  const [stats, setStats] = useState<UserStats | null>(null)
  const [recent, setRecent] = useState<HistoryItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const [saving, setSaving] = useState(false)
  const [busy, setBusy] = useState<BusyAction>('')
  const [avatarBroken, setAvatarBroken] = useState(false)
  const [avatarSyncing, setAvatarSyncing] = useState(false)
  const [signin, setSignin] = useState<SigninStatus | null>(null)
  const [signing, setSigning] = useState(false)
  const [rewardInfo, setRewardInfo] = useState<{
    coins: number
    quote: string
  } | null>(null)
  const [companion, setCompanion] = useState<CompanionState>(() =>
    getCompanionState(),
  )

  const load = async () => {
    setError('')
    try {
      const data = await api.me()
      setUserState(data.user)
      setStats(data.stats)
      setUser(data.user)
      setAvatarBroken(false)
      syncSessions(data.stats.quiz_count)
      evaluateStreakStickers(data.user.sign_streak)
      setCompanion(getCompanionState())
    } catch (err) {
      setError(err instanceof Error ? err.message : '学习数据加载失败')
    } finally {
      setLoading(false)
    }

    try {
      const history = await api.history(1, 3)
      setRecent(history.items)
    } catch {
      setRecent([])
    }

    try {
      setSignin(await api.signinStatus())
    } catch {
      setSignin(null)
    }
  }

  const doSignin = async () => {
    if (!signin || signing) {
      return
    }
    if (signin.signed_today) {
      Taro.showToast({
        title: `明天再来，可领 ${signin.next_reward} 金币`,
        icon: 'none',
      })
      return
    }
    setSigning(true)
    try {
      const data = await api.signin()
      setSignin(data)
      setUserState(data.user)
      setUser(data.user)
      evaluateStreakStickers(data.streak)
      setCompanion(getCompanionState())
      setRewardInfo({
        coins: data.reward || data.today_reward,
        quote: getSigninQuote(data.streak, data.reward || data.today_reward),
      })
    } catch (err) {
      Taro.showToast({
        title: err instanceof Error ? err.message : '签到失败，请重试',
        icon: 'none',
      })
    } finally {
      setSigning(false)
    }
  }

  useDidShow(() => {
    setLoading(true)
    void load()
  })

  const startEdit = () => {
    setDraft(user?.nickname || '')
    setEditing(true)
    void Taro.pageScrollTo({ scrollTop: 0, duration: 200 })
  }

  const saveNickname = async () => {
    const nickname = draft.trim()
    if (!nickname) {
      Taro.showToast({ title: '昵称不能为空', icon: 'none' })
      return
    }
    setSaving(true)
    try {
      const data = await api.updateMe({ nickname })
      setUserState(data.user)
      setUser(data.user)
      setEditing(false)
      Taro.showToast({ title: '已保存', icon: 'none' })
    } catch (err) {
      Taro.showToast({
        title: err instanceof Error ? err.message : '保存失败',
        icon: 'none',
      })
    } finally {
      setSaving(false)
    }
  }

  const loginWechat = async () => {
    try {
      const updated = await api.loginWechat()
      if (updated) {
        setUserState(updated)
        Taro.showToast({ title: '微信已绑定', icon: 'none' })
        void load()
      }
    } catch (err) {
      Taro.showToast({
        title: err instanceof Error ? err.message : '微信登录失败',
        icon: 'none',
      })
    }
  }

  const chooseAvatar = async (event: { detail?: { avatarUrl?: string } }) => {
    const filePath = event.detail?.avatarUrl
    if (!filePath || avatarSyncing || !user?.openid_bound) {
      return
    }
    setAvatarSyncing(true)
    try {
      const data = await api.uploadAvatar(filePath)
      setUserState(data.user)
      setUser(data.user)
      setAvatarBroken(false)
      Taro.showToast({ title: '头像已更新', icon: 'none' })
    } catch (err) {
      Taro.showToast({
        title: err instanceof Error ? err.message : '头像上传失败',
        icon: 'none',
      })
    } finally {
      setAvatarSyncing(false)
    }
  }

  const goIndex = () => {
    void Taro.switchTab({ url: '/pages/index/index' })
  }

  const goHistory = () => {
    void Taro.navigateTo({ url: '/pages/history/index' })
  }

  const goMistakes = () => {
    void Taro.navigateTo({ url: '/pages/mistakes/index' })
  }

  const goKnowledge = () => {
    void Taro.navigateTo({ url: '/pages/knowledge/index' })
  }

  const goPrivacy = () => {
    void Taro.navigateTo({ url: '/pages/privacy/index' })
  }

  const openRecord = (item: HistoryItem) => {
    void Taro.navigateTo({
      url: `/pages/report/index?recordId=${item.id}`,
    })
  }

  const changeCompanionMode = async () => {
    const mode = await pickCompanionMode()
    if (!mode) {
      return
    }
    setCompanion(getCompanionState())
    Taro.showToast({
      title: `小夕切换为「${getModeLabel(mode)}」模式`,
      icon: 'none',
    })
  }

  const resetToHome = () => {
    clearAuth()
    clearLearningState()
    resetClientId()
    void Taro.switchTab({
      url: '/pages/index/index',
      fail: () => Taro.reLaunch({ url: '/pages/index/index' }),
    })
  }

  const logout = async () => {
    if (busy) {
      return
    }
    const result = await Taro.showModal({
      title: '退出登录',
      content: '退出后回到游客模式，已同步的学习数据仍保留在账号中。',
      confirmText: '退出',
    })
    if (!result.confirm) {
      return
    }
    setBusy('logout')
    try {
      await api.logout()
    } catch {
      // 退出以本地清理为准
    } finally {
      setBusy('')
      setUserState(null)
      setStats(null)
      setRecent([])
      setLoggedOut(true)
      resetToHome()
    }
  }

  const deleteAccount = async () => {
    if (busy) {
      return
    }
    const result = await Taro.showModal({
      title: '注销账号',
      content: '注销后账号与全部闯关记录、错题将被永久删除，无法恢复。',
      confirmText: '确认注销',
      confirmColor: '#f2544b',
    })
    if (!result.confirm) {
      return
    }
    setBusy('delete')
    try {
      await api.deleteAccount()
      Taro.showToast({ title: '账号已注销', icon: 'none' })
      setLoggedOut(true)
      resetToHome()
    } catch (err) {
      Taro.showToast({
        title: err instanceof Error ? err.message : '注销失败，请重试',
        icon: 'none',
      })
    } finally {
      setBusy('')
    }
  }

  const nickname = user?.nickname || '学习者'
  const avatarChar = Array.from(nickname.trim())[0] || '学'
  const accuracy =
    stats && stats.total_questions
      ? Math.round((stats.total_correct / stats.total_questions) * 100)
      : 0
  const xp = stats?.xp || 0
  const nextXp = stats?.next_level_xp || 100
  const xpRatio = Math.min(1, nextXp ? xp / nextXp : 0)
  const familiarity = getFamiliarity(companion.sessions)
  const diary = companion.diary.slice(0, 3)
  const unlockedStickers = STICKERS.filter(
    (item) => companion.stickers[item.id],
  ).length

  return (
    <View className="page me">
      <View className="profile-hero">
        {!IS_H5 && user?.openid_bound ? (
          <Button
            className="avatar avatar-btn"
            openType="chooseAvatar"
            disabled={avatarSyncing}
            onChooseAvatar={chooseAvatar}
          >
            {user?.avatar_url && !avatarBroken ? (
              <Image
                className="avatar-img"
                src={user.avatar_url}
                mode="aspectFill"
                onError={() => setAvatarBroken(true)}
              />
            ) : (
              <Text className="avatar-char">{avatarChar}</Text>
            )}
          </Button>
        ) : (
          <View className="avatar">
            {user?.avatar_url && !avatarBroken ? (
              <Image
                className="avatar-img"
                src={user.avatar_url}
                mode="aspectFill"
                onError={() => setAvatarBroken(true)}
              />
            ) : (
              <Text className="avatar-char">{avatarChar}</Text>
            )}
          </View>
        )}

        {editing ? (
          <View className="edit-box">
            <Input
              className="nickname-input"
              value={draft}
              focus
              maxlength={32}
              onInput={(event) => setDraft(event.detail.value)}
              onConfirm={saveNickname}
            />
            <View className="edit-actions">
              <View className="mini-btn" onClick={() => setEditing(false)}>
                取消
              </View>
              <View className="mini-btn ok" onClick={saveNickname}>
                {saving ? '保存中…' : '保存'}
              </View>
            </View>
          </View>
        ) : (
          <Text className="nickname">{nickname}</Text>
        )}

        <Text className="tagline">每天闯关一点点，进步看得见</Text>

        {!IS_H5 && user?.openid_bound && !user?.avatar_url && (
          <Text className="avatar-hint">
            {avatarSyncing ? '头像上传中…' : '点击头像选择微信头像'}
          </Text>
        )}

        {!IS_H5 && !user?.openid_bound && (
          <View className="login-pill" onClick={loginWechat}>
            微信一键登录
          </View>
        )}
      </View>

      {!loading && error && (
        <View className="card error-card">
          <Text className="error-title">学习数据暂时加载失败</Text>
          <Text className="error-copy">{error}</Text>
          <View className="mini-btn ok" onClick={() => void load()}>
            重试
          </View>
        </View>
      )}

      <View className="stats-card">
        <View className="stat-col">
          <Text className="stat-num">{stats?.quiz_count ?? 0}</Text>
          <Text className="stat-label">闯关次数</Text>
        </View>
        <View className="stat-col">
          <Text className="stat-num">{stats?.total_correct ?? 0}</Text>
          <Text className="stat-label">答对题数</Text>
        </View>
        <View className="stat-col">
          <Text className="stat-num">{accuracy}%</Text>
          <Text className="stat-label">平均正确率</Text>
        </View>
      </View>

      <View className="xp-card">
        <View className="xp-row">
          <View className="xp-copy">
            <Text className="xp-label">经验值</Text>
            <Text className="xp-meta">
              Lv.{stats?.level ?? 1} {stats?.level_name ?? '新手'} · 连续学习{' '}
              {stats?.streak_days ?? 0} 天
            </Text>
          </View>
          <View className="xp-pill">
            <Text>{xp}</Text>
            <Text className="xp-star">★</Text>
          </View>
        </View>
        <View className="xp-track">
          <View className="xp-fill" style={{ width: `${xpRatio * 100}%` }} />
        </View>
        <Text className="xp-tip">
          {xp >= nextXp
            ? '已达到当前最高等级'
            : `再获得 ${nextXp - xp} 经验升级`}
        </Text>
      </View>

      <View className="section-head">
        <Text className="section-title">小夕陪伴</Text>
        <Text className="section-more" onClick={changeCompanionMode}>
          {getModeLabel(companion.mode)} · 切换 ›
        </Text>
      </View>
      <View className="companion-card">
        <View className="cc-top">
          <Mascot mood={getFamiliarityMood(familiarity.level)} size={56} />
          <View className="cc-info">
            <View className="cc-title-row">
              <Text className="cc-name hand">小夕</Text>
              <Text className="cc-level">
                Lv.{familiarity.level} · {familiarity.label}
              </Text>
            </View>
            <Text className="cc-copy">{familiarity.copy}</Text>
          </View>
        </View>
        <View className="cc-track">
          <View
            className="cc-fill"
            style={{ width: `${familiarity.progress * 100}%` }}
          />
        </View>
        <Text className="cc-hint">
          {familiarity.level >= familiarity.maxLevel
            ? '已经是最高默契，她会一直在书桌旁。'
            : `再一起闯 ${familiarity.remaining} 关，她会更熟悉你。`}
        </Text>
      </View>

      {signin && (
        <View className="signin-card">
          <View className="signin-head">
            <View className="signin-copy">
              <Text className="signin-title">每日签到</Text>
              <Text className="signin-sub">
                连续 {signin.streak} 天 · 明天 +{signin.next_reward} 金币
              </Text>
            </View>
            <View className="coin-pill">
              <Text>{signin.coins}</Text>
              <Text className="coin-dot">●</Text>
            </View>
          </View>

          <View className="signin-days">
            {signin.rewards.map((item) => {
              const done = item.day <= signin.streak
              const isToday =
                !signin.signed_today && item.day === signin.streak + 1
              return (
                <View
                  className={`signin-day ${done ? 'done' : ''} ${
                    isToday ? 'today' : ''
                  }`}
                  key={item.day}
                >
                  <Text className="sd-label">第{item.day}天</Text>
                  <Text className="sd-value">
                    {done ? '✓' : `+${item.coins}`}
                  </Text>
                </View>
              )
            })}
          </View>

          <View
            className={`signin-btn ${signin.signed_today ? 'done' : ''}`}
            onClick={doSignin}
          >
            {signing
              ? '签到中…'
              : signin.signed_today
                ? `今天已签到 · 明天 +${signin.next_reward}`
                : `签到领 ${signin.today_reward} 金币`}
          </View>
          <Text className="signin-rule">
            第4/7天 30 币 · 第8/30天 50 币 · 连续 31 天后每天 100 币
          </Text>
        </View>
      )}

      <View className="section-head">
        <Text className="section-title">闯关记录</Text>
        <Text className="section-more" onClick={goHistory}>
          全部 ›
        </Text>
      </View>

      {recent.length > 0 ? (
        <View className="record-list">
          {recent.map((item) => (
            <View
              className="record-card"
              key={item.id}
              onClick={() => openRecord(item)}
            >
              <View className="record-body">
                <Text className="record-title">{item.title || item.topic}</Text>
                <Text className="record-meta">
                  {item.question_count} 题 · 正确率{' '}
                  {item.accuracy !== null
                    ? Math.round(item.accuracy * 100)
                    : item.score ?? 0}
                  %
                </Text>
              </View>
              <Text className="record-arrow">›</Text>
            </View>
          ))}
        </View>
      ) : (
        <View className="record-card empty" onClick={goIndex}>
          <View className="record-body">
            <Text className="record-title">还没有闯关记录</Text>
            <Text className="record-meta">去首页开始第一关吧</Text>
          </View>
          <Text className="record-arrow">›</Text>
        </View>
      )}

      <View className="section-head">
        <Text className="section-title">错题本</Text>
        <Text className="section-more" onClick={goMistakes}>
          去复习 ›
        </Text>
      </View>
      <View className="record-card" onClick={goMistakes}>
        <View className="record-body">
          <Text className="record-title">待复习错题</Text>
          <Text className="record-meta">
            {stats?.mistake_total ?? 0} 道错题 · 已掌握{' '}
            {stats?.mistake_mastered ?? 0} 道
          </Text>
        </View>
        <Text className="record-arrow">›</Text>
      </View>

      {!!stats?.weak_points.length && (
        <>
          <View className="section-head">
            <Text className="section-title">薄弱知识点</Text>
          </View>
          <View className="weak-card">
            {stats.weak_points.map((item) => (
              <View className="weak-chip" key={item.name}>
                <Text>{item.name}</Text>
                <Text className="weak-count">{item.count}</Text>
              </View>
            ))}
          </View>
        </>
      )}

      <View className="section-head">
        <Text className="section-title">小夕日记</Text>
        <Text className="section-more">{companion.diary.length} 篇</Text>
      </View>
      {diary.length > 0 ? (
        <View className="diary-card">
          {diary.map((entry) => (
            <View className="diary-item" key={entry.id}>
              <View className="diary-head">
                <Text className="diary-topic">{entry.topic}</Text>
                <Text className="diary-score mono">{entry.score} 分</Text>
              </View>
              <Text className="diary-line">{entry.line}</Text>
              <Text className="diary-date mono">{entry.date}</Text>
            </View>
          ))}
        </View>
      ) : (
        <View className="record-card empty">
          <View className="record-body">
            <Text className="record-title">小夕还没开始写日记</Text>
            <Text className="record-meta">完成一次闯关，她就会记下这一天</Text>
          </View>
        </View>
      )}

      <View className="section-head">
        <Text className="section-title">小夕贴纸册</Text>
        <Text className="section-more">
          {unlockedStickers}/{STICKERS.length} 枚
        </Text>
      </View>
      <View className="sticker-grid">
        {STICKERS.map((sticker) => {
          const owned = Boolean(companion.stickers[sticker.id])
          return (
            <View className={`sticker ${owned ? 'on' : ''}`} key={sticker.id}>
              <Mascot
                mood={sticker.mood}
                size={40}
                className="sticker-mascot"
              />
              <Text className="sticker-name">{sticker.name}</Text>
              <Text className="sticker-desc">{sticker.desc}</Text>
            </View>
          )
        })}
      </View>

      <View className="section-head">
        <Text className="section-title">设置</Text>
      </View>
      <View className="settings-card">
        <View className="setting-row" onClick={startEdit}>
          <Text className="setting-text">修改昵称</Text>
          <Text className="setting-value">
            {nickname} <Text className="setting-arrow">›</Text>
          </Text>
        </View>
        <View className="setting-row" onClick={changeCompanionMode}>
          <Text className="setting-text">小夕说话频率</Text>
          <Text className="setting-value">
            {getModeLabel(companion.mode)} <Text className="setting-arrow">›</Text>
          </Text>
        </View>
        <View className="setting-row" onClick={goKnowledge}>
          <Text className="setting-text">我的知识库</Text>
          <Text className="setting-value">
            上传私有资料 <Text className="setting-arrow">›</Text>
          </Text>
        </View>
        <View className="setting-row" onClick={goPrivacy}>
          <Text className="setting-text">隐私说明</Text>
          <Text className="setting-arrow">›</Text>
        </View>
        {user?.openid_bound && (
          <View className="setting-row" onClick={logout}>
            <Text className="setting-text">退出登录</Text>
            <Text className="setting-value">
              {busy === 'logout' ? '正在退出…' : ''}
              <Text className="setting-arrow">›</Text>
            </Text>
          </View>
        )}
        <View className="setting-row danger" onClick={deleteAccount}>
          <Text className="setting-text">注销账号</Text>
          <Text className="setting-value">
            {busy === 'delete' ? '正在注销…' : ''}
            <Text className="setting-arrow">›</Text>
          </Text>
        </View>
      </View>

      <View className="spacer" />
      {loading && <Text className="footnote">正在同步学习数据…</Text>}
      <Text className="footnote">学习数据仅用于为你生成报告与复盘</Text>

      {rewardInfo && (
        <View className="reward-mask" onClick={() => setRewardInfo(null)}>
          <View
            className="reward-modal"
            onClick={(event) => event.stopPropagation()}
          >
            <Text className="reward-kicker">DAILY CHECK-IN</Text>
            <Text className="reward-title hand">签到成功！</Text>
            <View className="reward-coins">
              <Text className="rc-num">+{rewardInfo.coins}</Text>
              <Text className="rc-unit">金币</Text>
            </View>
            <Text className="reward-quote">{rewardInfo.quote}</Text>
            <View className="reward-btn" onClick={() => setRewardInfo(null)}>
              收下啦
            </View>
          </View>
        </View>
      )}
    </View>
  )
}
