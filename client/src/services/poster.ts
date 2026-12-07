import Taro from '@tarojs/taro'

import type { PosterData } from '@/components/PosterCard'
import { IS_H5 } from '@/utils/env'
import cheer from '@/assets/xiaoxi-cheer.png'
import qrDemo from '@/assets/qr-demo.png'

function roundRect(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  width: number,
  height: number,
  radius: number,
): void {
  ctx.beginPath()
  ctx.moveTo(x + radius, y)
  ctx.lineTo(x + width - radius, y)
  ctx.quadraticCurveTo(x + width, y, x + width, y + radius)
  ctx.lineTo(x + width, y + height - radius)
  ctx.quadraticCurveTo(x + width, y + height, x + width - radius, y + height)
  ctx.lineTo(x + radius, y + height)
  ctx.quadraticCurveTo(x, y + height, x, y + height - radius)
  ctx.lineTo(x, y + radius)
  ctx.quadraticCurveTo(x, y, x + radius, y)
  ctx.closePath()
}

async function saveOnH5(data: PosterData, fileName: string): Promise<void> {
  const element = document.getElementById('poster-card')
  if (!element) {
    throw new Error('海报还没准备好')
  }
  const { default: html2canvas } = await import('html2canvas')
  const canvas = await html2canvas(element, {
    backgroundColor: '#FFF8E7',
    scale: 2,
    useCORS: true,
    logging: false,
  })
  const dataUrl = canvas.toDataURL('image/png')
  const link = document.createElement('a')
  link.href = dataUrl
  link.download = fileName
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
}

function loadImage(canvas: any, src: string): Promise<any> {
  return new Promise((resolve) => {
    const image = canvas.createImage()
    image.onload = () => resolve(image)
    image.onerror = () => resolve(null)
    image.src = src
  })
}

function drawWeappPoster(data: PosterData): Promise<string> {
  return new Promise((resolve, reject) => {
    Taro.createSelectorQuery()
      .select('#posterCanvas')
      .fields({ node: true, size: true })
      .exec((result) => {
        const canvas = result?.[0]?.node
        if (!canvas) {
          reject(new Error('画布未就绪'))
          return
        }
        const width = 375
        const height = 600
        canvas.width = width * 2
        canvas.height = height * 2
        const ctx = canvas.getContext('2d') as CanvasRenderingContext2D
        ctx.scale(2, 2)

        // 底色
        ctx.fillStyle = '#FFF8E7'
        ctx.fillRect(0, 0, width, height)

        // 黄色海报卡
        const px = 42
        const py = 30
        const pw = 291
        const ph = 536
        const gradient = ctx.createLinearGradient(px, py, px + pw, py + ph)
        gradient.addColorStop(0, '#FFD23F')
        gradient.addColorStop(0.55, '#FFC107')
        gradient.addColorStop(1, '#FFD23F')
        ctx.fillStyle = gradient
        ctx.strokeStyle = '#1F1B16'
        ctx.lineWidth = 3
        roundRect(ctx, px, py, pw, ph, 12)
        ctx.fill()
        ctx.stroke()

        // 内层虚线
        ctx.setLineDash([5, 4])
        ctx.strokeStyle = 'rgba(31,27,22,0.35)'
        ctx.lineWidth = 1.5
        roundRect(ctx, px + 6, py + 6, pw - 12, ph - 12, 8)
        ctx.stroke()
        ctx.setLineDash([])

        const centerX = px + pw / 2
        ctx.textAlign = 'center'
        ctx.textBaseline = 'middle'

        // 标签
        ctx.fillStyle = 'rgba(255,255,255,0.9)'
        ctx.strokeStyle = '#1F1B16'
        ctx.lineWidth = 1.5
        roundRect(ctx, centerX - 33, py + 12, 66, 17, 999)
        ctx.fill()
        ctx.stroke()
        ctx.fillStyle = '#1F1B16'
        ctx.font = 'bold 8px sans-serif'
        ctx.fillText('学习闯关', centerX, py + 21)

        // 标题
        ctx.fillStyle = '#1F1B16'
        ctx.font = 'bold 17px sans-serif'
        ctx.fillText('我通关了', centerX, py + 52)
        ctx.font = 'bold 16px sans-serif'
        const topic = data.topic.length > 12 ? `${data.topic.slice(0, 12)}…` : data.topic
        ctx.fillText(`「${topic}」`, centerX, py + 76)

        // 分数
        ctx.font = 'bold 40px sans-serif'
        const numText = String(data.score)
        const numWidth = ctx.measureText(numText).width
        const unitWidth = 14
        const startX = centerX - (numWidth + unitWidth) / 2
        ctx.textAlign = 'left'
        ctx.fillText(numText, startX, py + 120)
        ctx.font = 'bold 14px sans-serif'
        ctx.fillText('分', startX + numWidth + 2, py + 128)

        // 元信息
        ctx.textAlign = 'center'
        ctx.font = 'bold 9px sans-serif'
        ctx.fillStyle = 'rgba(31,27,22,0.72)'
        ctx.fillText(
          `${data.level} · ${data.total} 题对 ${data.correct} 题 · 用时 ${data.timeText}`,
          centerX,
          py + 152,
        )

        // 知识点胶囊
        ctx.font = 'bold 8px sans-serif'
        const chips = data.knowledgePoints.slice(0, 3).map((point) => {
          const label = `${point.name.slice(0, 6)} ${Math.round(point.mastery * 100)}%`
          return { label, width: ctx.measureText(label).width + 12 }
        })
        const gap = 4
        const totalWidth =
          chips.reduce((sum, chip) => sum + chip.width, 0) +
          gap * Math.max(0, chips.length - 1)
        let chipX = centerX - totalWidth / 2
        chips.forEach((chip) => {
          ctx.fillStyle = 'rgba(255,255,255,0.78)'
          ctx.strokeStyle = '#1F1B16'
          ctx.lineWidth = 1.5
          roundRect(ctx, chipX, py + 166, chip.width, 15, 999)
          ctx.fill()
          ctx.stroke()
          ctx.fillStyle = '#1F1B16'
          ctx.fillText(chip.label, chipX + chip.width / 2, py + 174)
          chipX += chip.width + gap
        })

        // 吉祥物 + 小夕台词 + 二维码
        const mascotPromise = loadImage(canvas, cheer)
        const qrPromise = loadImage(canvas, qrDemo)
        Promise.all([mascotPromise, qrPromise])
          .then(([mascotImage, qrImage]) => {
            if (mascotImage) {
              ctx.drawImage(mascotImage, centerX - 36, py + 196, 72, 76)
            }
            ctx.fillStyle = 'rgba(31,27,22,0.82)'
            ctx.font = 'bold 9px sans-serif'
            ctx.textAlign = 'center'
            ctx.fillText(`「${data.companionLine}」`, centerX, py + 282)
            if (qrImage) {
              ctx.drawImage(qrImage, centerX - 22, py + 292, 44, 44)
            }
            ctx.fillStyle = 'rgba(31,27,22,0.7)'
            ctx.font = 'bold 7px sans-serif'
            ctx.textAlign = 'center'
            ctx.fillText('长按识别 · 你也来闯一关', centerX, py + 352)

            ctx.fillStyle = 'rgba(31,27,22,0.55)'
            ctx.font = '8px sans-serif'
            ctx.fillText('AI 生成内容仅供参考', centerX, py + ph - 16)

            Taro.canvasToTempFilePath({
              canvas,
              x: 0,
              y: 0,
              width: width * 2,
              height: height * 2,
              destWidth: width * 2,
              destHeight: height * 2,
              success: (file: { tempFilePath: string }) =>
                resolve(file.tempFilePath),
              fail: (error: { errMsg?: string }) =>
                reject(new Error(error.errMsg || '导出失败')),
            } as any)
          })
          .catch(() => reject(new Error('海报绘制失败')))
      })
  })
}

export async function savePosterImage(
  data: PosterData,
  fileName = '学习闯关-学习报告.png',
): Promise<void> {
  if (IS_H5) {
    await saveOnH5(data, fileName)
    return
  }
  const filePath = await drawWeappPoster(data)
  await Taro.saveImageToPhotosAlbum({ filePath })
}
