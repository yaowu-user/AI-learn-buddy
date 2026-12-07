import { api } from '@/services/api'

interface QueuedEvent {
  event: string
  props?: Record<string, unknown>
  ts: number
}

let queue: QueuedEvent[] = []
let timer: ReturnType<typeof setTimeout> | null = null
let flushing = false

function schedule(): void {
  if (timer) {
    return
  }
  timer = setTimeout(() => {
    timer = null
    void flushEvents()
  }, 1500)
}

export function track(event: string, props?: Record<string, unknown>): void {
  queue.push({ event, props, ts: Date.now() })
  if (queue.length >= 5) {
    void flushEvents()
  } else {
    schedule()
  }
}

export async function flushEvents(): Promise<void> {
  if (flushing || queue.length === 0) {
    return
  }
  flushing = true
  const batch = queue.splice(0, 10)
  try {
    await api.events(
      batch.map((item) => ({
        event: item.event,
        props: item.props,
        ts: item.ts,
      })),
    )
  } catch {
    queue = [...batch, ...queue].slice(0, 50)
  } finally {
    flushing = false
    if (queue.length > 0) {
      schedule()
    }
  }
}
