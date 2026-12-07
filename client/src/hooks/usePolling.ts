import { useEffect, useRef } from 'react'

interface PollingOptions<T> {
  /** 传 null 表示不启动；值变化会重启轮询 */
  key: string | null
  fetcher: () => Promise<T>
  onData: (data: T) => void
  shouldStop: (data: T) => boolean
  interval?: number
  maxInterval?: number
  timeoutMs?: number
  onTimeout?: () => void
}

export function usePolling<T>(options: PollingOptions<T>): void {
  const latest = useRef(options)
  latest.current = options

  useEffect(() => {
    if (!options.key) {
      return
    }

    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | null = null
    let interval = options.interval ?? 1500
    const startedAt = Date.now()

    const tick = async () => {
      try {
        const data = await latest.current.fetcher()
        if (cancelled) {
          return
        }
        latest.current.onData(data)
        if (latest.current.shouldStop(data)) {
          return
        }
        interval = Math.min(
          Math.round(interval * 1.15),
          latest.current.maxInterval ?? 5000,
        )
      } catch {
        if (cancelled) {
          return
        }
        interval = Math.min(
          Math.round(interval * 1.5),
          latest.current.maxInterval ?? 5000,
        )
      }

      if (Date.now() - startedAt > (latest.current.timeoutMs ?? 90_000)) {
        latest.current.onTimeout?.()
        return
      }

      if (!cancelled) {
        timer = setTimeout(tick, interval)
      }
    }

    timer = setTimeout(tick, 250)

    return () => {
      cancelled = true
      if (timer) {
        clearTimeout(timer)
      }
    }
  }, [options.key])
}
