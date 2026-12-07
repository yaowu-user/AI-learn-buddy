export default defineAppConfig({
  pages: [
    'pages/index/index',
    'pages/quiz/index',
    'pages/report/index',
    'pages/poster/index',
    'pages/me/index',
    'pages/history/index',
    'pages/mistakes/index',
    'pages/knowledge/index',
    'pages/privacy/index',
  ],
  window: {
    backgroundTextStyle: 'dark',
    backgroundColor: '#FFF8E7',
    navigationStyle: 'custom',
    navigationBarTitleText: 'AI 闯关学习',
    navigationBarBackgroundColor: '#FFF8E7',
    navigationBarTextStyle: 'black',
  },
  tabBar: {
    color: '#9B958A',
    selectedColor: '#F08A2C',
    backgroundColor: '#FFFFFF',
    borderStyle: 'black',
    list: [
      {
        pagePath: 'pages/index/index',
        text: '首页',
        iconPath: 'assets/tabbar/home.png',
        selectedIconPath: 'assets/tabbar/home-active.png',
      },
      {
        pagePath: 'pages/me/index',
        text: '我的',
        iconPath: 'assets/tabbar/me.png',
        selectedIconPath: 'assets/tabbar/me-active.png',
      },
    ],
  },
})
