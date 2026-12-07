import { mkdir } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import path from 'node:path'
import sharp from 'sharp'

const root = path.dirname(fileURLToPath(import.meta.url))
const outDir = path.resolve(root, '../src/assets')
await mkdir(outDir, { recursive: true })

const happy = `
<path d="M40 150c0-18 14-30 30-30s30 12 30 30" fill="#3D6BFF" stroke="#1F1B16" stroke-width="4"/>
<path d="M47 132h46M45 141h50" stroke="#FFFCF2" stroke-width="4" stroke-linecap="round"/>
<path d="M52 120c-4 8-4 18-2 24M88 120c4 8 4 18 2 24" stroke="#1F1B16" stroke-width="4" fill="none" stroke-linecap="round"/>
<ellipse cx="70" cy="70" rx="40" ry="38" fill="#FFE2C6" stroke="#1F1B16" stroke-width="4"/>
<path d="M31 58c0-20 17-32 39-32s39 12 39 32c-8-7-14-5-20-11-6 7-12 5-19 11-6-6-12-4-19-11-6 6-12 4-20 11z" fill="#1F1B16"/>
<circle cx="56" cy="72" r="8" fill="#fff" stroke="#1F1B16" stroke-width="3"/>
<circle cx="84" cy="72" r="8" fill="#fff" stroke="#1F1B16" stroke-width="3"/>
<circle cx="57" cy="73" r="3.4" fill="#1F1B16"/>
<circle cx="83" cy="73" r="3.4" fill="#1F1B16"/>
<path d="M58 88q12 13 25 0" stroke="#1F1B16" stroke-width="4" fill="none" stroke-linecap="round"/>
<circle cx="41" cy="82" r="4.2" fill="#FFB3A7" opacity=".85"/>
<circle cx="99" cy="82" r="4.2" fill="#FFB3A7" opacity=".85"/>`

const pencil = `
<path d="M40 150c0-18 14-30 30-30s30 12 30 30" fill="#FF9FBE" stroke="#1F1B16" stroke-width="4"/>
<ellipse cx="70" cy="70" rx="40" ry="38" fill="#FFE2C6" stroke="#1F1B16" stroke-width="4"/>
<path d="M31 58c0-20 17-32 39-32s39 12 39 32c-8-7-14-5-20-11-6 7-12 5-19 11-6-6-12-4-19-11-6 6-12 4-20 11z" fill="#1F1B16"/>
<circle cx="56" cy="72" r="8" fill="#fff" stroke="#1F1B16" stroke-width="3"/>
<circle cx="84" cy="72" r="8" fill="#fff" stroke="#1F1B16" stroke-width="3"/>
<circle cx="57" cy="73" r="3.4" fill="#1F1B16"/>
<circle cx="83" cy="73" r="3.4" fill="#1F1B16"/>
<path d="M58 88q12 12 24 0" stroke="#1F1B16" stroke-width="4" fill="none" stroke-linecap="round"/>
<g transform="rotate(-34 112 96)">
  <rect x="104" y="64" width="14" height="54" fill="#FFD23F" stroke="#1F1B16" stroke-width="3.5" rx="2"/>
  <path d="M104 118h14l-7 12z" fill="#FFE2C6" stroke="#1F1B16" stroke-width="3.5"/>
  <path d="M111 130l3.5-6 3.5 6z" fill="#1F1B16"/>
  <rect x="104" y="64" width="14" height="7" fill="#F2544B" stroke="#1F1B16" stroke-width="3.5" rx="2"/>
</g>`

const sweat = `
<path d="M40 150c0-18 14-30 30-30s30 12 30 30" fill="#FFD23F" stroke="#1F1B16" stroke-width="4"/>
<ellipse cx="70" cy="70" rx="40" ry="38" fill="#FFE2C6" stroke="#1F1B16" stroke-width="4"/>
<path d="M31 58c0-20 17-32 39-32s39 12 39 32c-8-7-14-5-20-11-6 7-12 5-19 11-6-6-12-4-19-11-6 6-12 4-20 11z" fill="#1F1B16"/>
<circle cx="56" cy="72" r="8" fill="#fff" stroke="#1F1B16" stroke-width="3"/>
<circle cx="84" cy="72" r="8" fill="#fff" stroke="#1F1B16" stroke-width="3"/>
<circle cx="57" cy="74" r="3.2" fill="#1F1B16"/>
<circle cx="83" cy="74" r="3.2" fill="#1F1B16"/>
<path d="M45 55l12 5M95 55l-12 5" stroke="#1F1B16" stroke-width="3.5" stroke-linecap="round"/>
<path d="M58 90q6-6 12 0t12 0" stroke="#1F1B16" stroke-width="4" fill="none" stroke-linecap="round"/>
<path d="M110 52c4 8 7 12 7 16a7 7 0 1 1-14 0c0-4 3-8 7-16z" fill="#7EC8FF" stroke="#1F1B16" stroke-width="3"/>`

const cheer = `
<path d="M40 150c0-18 14-30 30-30s30 12 30 30" fill="#2FBF71" stroke="#1F1B16" stroke-width="4"/>
<path d="M45 124q-16-10-18-28M95 124q16-10 18-28" stroke="#1F1B16" stroke-width="5" fill="none" stroke-linecap="round"/>
<ellipse cx="70" cy="70" rx="40" ry="38" fill="#FFE2C6" stroke="#1F1B16" stroke-width="4"/>
<path d="M31 58c0-20 17-32 39-32s39 12 39 32c-8-7-14-5-20-11-6 7-12 5-19 11-6-6-12-4-19-11-6 6-12 4-20 11z" fill="#1F1B16"/>
<path d="M49 70q7-9 14 0M77 70q7-9 14 0" stroke="#1F1B16" stroke-width="4" fill="none" stroke-linecap="round"/>
<ellipse cx="70" cy="90" rx="9" ry="7" fill="#D84037" stroke="#1F1B16" stroke-width="3"/>
<circle cx="40" cy="82" r="4.2" fill="#FFB3A7" opacity=".85"/>
<circle cx="100" cy="82" r="4.2" fill="#FFB3A7" opacity=".85"/>`

const arrow = `
<path d="M4 6c10 22 26 30 46 28" fill="none" stroke="#1F1B16" stroke-width="3" stroke-linecap="round"/>
<path d="M40 26l11 8-13 5" fill="none" stroke="#1F1B16" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>`

const burst = `
<polygon points="100,4 119,57 171,31 153,85 198,100 153,116 171,169 119,143 100,196 81,143 29,169 47,116 2,100 47,85 29,31 81,57"
  fill="#FFD23F" stroke="#1F1B16" stroke-width="3" stroke-linejoin="round"/>`

// 装饰性二维码占位图（非真实小程序码；上线接入 wxacode.getUnlimited 后替换）
let seed = 20261129
const rand = () => {
  seed = (seed * 1103515245 + 12345) % 2147483648
  return seed / 2147483648
}
const size = 21
const cell = 6
const finder = (ox, oy) => {
  let out = ''
  for (let y = 0; y < 7; y += 1) {
    for (let x = 0; x < 7; x += 1) {
      const edge = x === 0 || y === 0 || x === 6 || y === 6
      const core = x >= 2 && x <= 4 && y >= 2 && y <= 4
      if (edge || core) {
        out += `<rect x="${(ox + x) * cell}" y="${(oy + y) * cell}" width="${cell}" height="${cell}" fill="#1F1B16"/>`
      }
    }
  }
  return out
}
let modules = ''
for (let y = 0; y < size; y += 1) {
  for (let x = 0; x < size; x += 1) {
    const inFinder =
      (x < 8 && y < 8) || (x > size - 9 && y < 8) || (x < 8 && y > size - 9)
    if (!inFinder && rand() > 0.52) {
      modules += `<rect x="${x * cell}" y="${y * cell}" width="${cell}" height="${cell}" fill="#1F1B16"/>`
    }
  }
}
const qr = `<rect width="${size * cell}" height="${size * cell}" fill="#FFFFFF"/>${modules}${finder(0, 0)}${finder(size - 7, 0)}${finder(0, size - 7)}`

const wrap = (inner, viewBox = '0 0 140 150') =>
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${viewBox}">${inner}</svg>`

const jobs = [
  ['mascot-happy.png', wrap(happy), 420],
  ['mascot-pencil.png', wrap(pencil), 420],
  ['mascot-sweat.png', wrap(sweat), 420],
  ['mascot-cheer.png', wrap(cheer), 420],
  ['arrow-doodle.png', wrap(arrow, '0 0 60 50'), 180],
  ['burst.png', wrap(burst, '0 0 200 200'), 400],
  ['qr-demo.png', wrap(qr, `0 0 ${size * cell} ${size * cell}`), 276],
]

for (const [name, svg, width] of jobs) {
  const target = path.join(outDir, name)
  await sharp(Buffer.from(svg)).resize({ width }).png().toFile(target)
  console.log('generated', name)
}
