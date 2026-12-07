import { PropsWithChildren, useEffect } from 'react'
import Taro from '@tarojs/taro'

import { flushEvents } from '@/services/track'
import './app.scss'

function App({ children }: PropsWithChildren) {
  useEffect(() => {
    const handler = () => {
      void flushEvents()
    }
    Taro.onAppHide(handler)
    return () => {
      Taro.offAppHide(handler)
    }
  }, [])

  return children
}

export default App
