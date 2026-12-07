import { mkdir } from 'node:fs/promises'
import { chromium } from 'playwright'

const outDir = 'd:/Trae/coder_study/.tmp/shots'
await mkdir(outDir, { recursive: true })

const browser = await chromium.launch({ headless: true })
const page = await browser.newPage({
  viewport: { width: 375, height: 812 },
  deviceScaleFactor: 2,
})

const errors = []
page.on('console', (message) => {
  if (message.type() === 'error') errors.push(message.text())
})
page.on('pageerror', (error) => errors.push(String(error)))

const shot = async (name, fullPage = false) => {
  await page.screenshot({ path: `${outDir}/${name}.png`, fullPage })
  console.log('shot', name)
}

await page.addInitScript(() => {
  const removeOverlay = () => {
    document
      .querySelectorAll('#webpack-dev-server-client-overlay, #react-refresh-overlay')
      .forEach((node) => node.remove())
  }
  new MutationObserver(removeOverlay).observe(document, {
    childList: true,
    subtree: true,
  })
  document.addEventListener('DOMContentLoaded', removeOverlay)
})

await page.goto('http://localhost:10086/', { waitUntil: 'networkidle' })
await page.waitForTimeout(800)
await page.evaluate(() => {
  document.getElementById('webpack-dev-server-client-overlay')?.remove()
})
await shot('01-home')

await page.getByText('TCP 三次握手', { exact: true }).first().click()
await page.waitForTimeout(300)
await shot('01b-home-filled')

await page.getByText('开始闯关 →').click()
await page.waitForTimeout(1500)
await shot('02-generating')

await page.getByText('第 1 / 8 题').waitFor({ timeout: 20000 })
await page.waitForTimeout(300)
await shot('03-question')

// 第 1 题选正确项 B（SYN），截答对态
await page.locator('.option', { hasText: 'SYN' }).first().click()
await page.waitForTimeout(500)
await shot('04-answer-correct')

// 第 2 题选错误项 A，截答错态
await page.getByText('下一题 →').last().click()
await page.getByText('第 2 / 8 题').waitFor({ timeout: 10000 })
await page.locator('.option').first().click()
await page.waitForTimeout(500)
await shot('05-answer-wrong')

for (let index = 3; index <= 8; index += 1) {
  await page.getByText('下一题 →').last().click()
  await page.getByText(`第 ${index} / 8 题`).waitFor({ timeout: 10000 })
  await page.waitForTimeout(250)
  await page.locator('.option').first().click()
  await page.waitForTimeout(300)
}
await shot('06-last-answered')

await page.getByText('生成我的学习报告 →').click()
await page.getByText('通关！').waitFor({ timeout: 20000 })
await page.waitForTimeout(400)
await shot('07-win')

await page.getByText('查看我的学习报告 →').click()
await page.getByText('知识点掌握度').waitFor({ timeout: 20000 })
await page.waitForTimeout(600)
await shot('08-report', true)

const scrollToBottom = async () => {
  await page.evaluate(() => {
    const nodes = [
      document.scrollingElement,
      document.body,
      ...document.querySelectorAll('.taro_page, #app, .page'),
    ]
    nodes.forEach((node) => {
      if (node && node.scrollHeight > node.clientHeight) {
        node.scrollTop = node.scrollHeight
      }
    })
    window.scrollTo(0, document.body.scrollHeight)
  })
  await page.waitForTimeout(400)
}

await scrollToBottom()
await shot('08b-report-bottom')
await page.evaluate(() => window.scrollTo(0, 0))

await page.getByText('生成海报', { exact: true }).click()
await page.waitForTimeout(1200)
await shot('09-poster', true)

// 分享报告：从本地最近会话记录拿到 share_id 后直接打开只读页
const storageInfo = await page.evaluate(() => ({
  last: localStorage.getItem('aiq_last_session'),
}))
console.log('STORAGE', storageInfo.last)
const shareId = await page.evaluate(() => {
  const raw = localStorage.getItem('aiq_last_session') || ''
  try {
    const parsed = JSON.parse(raw)
    return parsed?.shareId || parsed?.data?.shareId || ''
  } catch {
    return ''
  }
})

if (shareId) {
  await page.goto(`http://localhost:10086/#/pages/report/index?share=${shareId}`, {
    waitUntil: 'networkidle',
  })
  await page.reload({ waitUntil: 'networkidle' })
  await page.getByText('知识点掌握度').waitFor({ timeout: 20000 })
  await page.waitForTimeout(400)
  await shot('10-share-report')
} else {
  console.log('no shareId, skip share screenshot')
}

// 失败态：新建页面并拦截 GET 会话接口，伪造出题失败
const failedPage = await browser.newPage({
  viewport: { width: 375, height: 812 },
  deviceScaleFactor: 2,
})
await failedPage.route('**/api/v1/sessions/failed-demo', async (route) => {
  await route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify({
      code: 0,
      message: 'ok',
      data: {
        session_id: 'failed-demo',
        status: 'failed',
        topic: 'TCP 三次握手',
        title: '',
        progress: { done: 0, total: 8 },
        questions: null,
        error_message: '模型响应超时，请重试',
      },
    }),
  })
})
await failedPage.goto(
  'http://localhost:10086/#/pages/quiz/index?sessionId=failed-demo',
  { waitUntil: 'networkidle' },
)
await failedPage.getByText('AI 卡壳了').first().waitFor({ timeout: 20000 })
await failedPage.waitForTimeout(400)
await failedPage.screenshot({ path: `${outDir}/11-failed.png` })
console.log('shot 11-failed')

console.log('ERRORS', JSON.stringify(errors, null, 2))
await browser.close()
