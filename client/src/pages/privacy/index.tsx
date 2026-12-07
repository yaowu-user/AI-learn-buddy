import { Text, View } from '@tarojs/components'
import Taro from '@tarojs/taro'

import Tag from '@/components/Tag'

import './index.scss'

const SECTIONS: Array<{ title: string; lines: string[] }> = [
  {
    title: '我们收集哪些信息',
    lines: [
      '设备标识：用于在不登录时保存你的闯关记录，登录后归属到你的账号。',
      '微信身份：登录后保存 openid，用于跨设备找回学习数据；不会获取你的手机号。',
      '学习数据：你输入的闯关主题、作答记录、报告与错题。',
      '基础资料：你主动设置的昵称与头像。',
    ],
  },
  {
    title: '这些信息用来做什么',
    lines: [
      '生成题目、判分、复盘报告与错题本。',
      '展示个人中心的历史记录、学习统计与成长等级。',
      '保障账号安全、排查故障与改进产品体验。',
    ],
  },
  {
    title: '如何保存与保护',
    lines: [
      '学习数据保存在我们的业务数据库中，按账号隔离，只有你本人可以查看。',
      '登录凭证仅保存在你的设备本地，服务端不记录明文 token。',
      '我们不会把你的学习数据出售给第三方。',
    ],
  },
  {
    title: '你的权利',
    lines: [
      '你可以随时修改昵称，或在「我的」中退出登录。',
      '你可以在「我的 → 注销账号」中永久删除账号及全部学习数据。',
      '注销不可恢复，请在操作前确认不再需要相关记录。',
    ],
  },
  {
    title: 'AI 生成内容说明',
    lines: [
      '题目、讲解与报告由 AI 生成，可能存在不准确之处，请以权威教材为准。',
      '每道题都提供反馈入口，欢迎你指出错误，帮助我们改进题目质量。',
    ],
  },
]

export default function PrivacyPage() {
  const back = () => {
    void Taro.navigateBack({
      fail: () => Taro.reLaunch({ url: '/pages/index/index' }),
    })
  }

  return (
    <View className="page privacy">
      <View className="topbar">
        <View className="back" onClick={back}>
          ‹
        </View>
        <Text className="topbar-title">隐私说明</Text>
        <View className="topbar-tag">
          <Tag variant="blue">合规</Tag>
        </View>
      </View>

      <View className="card privacy-hero">
        <Text className="ph-title hand">你的数据，只为你服务</Text>
        <Text className="ph-copy">
          我们遵循最小必要原则收集信息，只用于生成学习报告与复盘。你可以随时退出或注销。
        </Text>
      </View>

      {SECTIONS.map((section) => (
        <View className="card privacy-section" key={section.title}>
          <Text className="ps-title">{section.title}</Text>
          {section.lines.map((line) => (
            <View className="ps-line" key={line}>
              <Text className="ps-dot">·</Text>
              <Text className="ps-text">{line}</Text>
            </View>
          ))}
        </View>
      ))}

      <Text className="footnote">
        如对隐私处理有疑问，可通过小程序反馈入口联系我们
      </Text>
    </View>
  )
}
