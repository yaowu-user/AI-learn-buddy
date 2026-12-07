import { Image } from '@tarojs/components'

import happy from '@/assets/xiaoxi-happy.png'
import pencil from '@/assets/xiaoxi-pencil.png'
import sweat from '@/assets/xiaoxi-sweat.png'
import cheer from '@/assets/xiaoxi-cheer.png'
import correct from '@/assets/xiaoxi-correct.png'
import wrong from '@/assets/xiaoxi-wrong.png'
import comfort from '@/assets/xiaoxi-comfort.png'
import read from '@/assets/xiaoxi-read.png'
import wave from '@/assets/xiaoxi-wave.png'
import think from '@/assets/xiaoxi-think.png'
import point from '@/assets/xiaoxi-point.png'
import tea from '@/assets/xiaoxi-tea.png'
import star from '@/assets/xiaoxi-star.png'

export type MascotMood =
  | 'happy'
  | 'pencil'
  | 'sweat'
  | 'cheer'
  | 'correct'
  | 'wrong'
  | 'comfort'
  | 'read'
  | 'wave'
  | 'think'
  | 'point'
  | 'tea'
  | 'star'

const SOURCES: Record<MascotMood, string> = {
  happy,
  pencil,
  sweat,
  cheer,
  correct,
  wrong,
  comfort,
  read,
  wave,
  think,
  point,
  tea,
  star,
}

interface MascotProps {
  mood?: MascotMood
  size?: number
  float?: boolean
  className?: string
}

export default function Mascot({
  mood = 'happy',
  size = 86,
  float = false,
  className = '',
}: MascotProps) {
  return (
    <Image
      className={`mascot ${float ? 'float' : ''} ${className}`}
      src={SOURCES[mood]}
      style={{ width: `${size}px`, height: `${Math.round(size * (150 / 140))}px` }}
      mode="aspectFit"
    />
  )
}
