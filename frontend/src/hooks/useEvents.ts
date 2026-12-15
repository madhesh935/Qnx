import { useEffect } from 'react'
import { wsUrl } from '../services/api'
import { useApp } from '../stores/app'

/** Subscribes to the backend /ws/events stream and reconnects with backoff. */
export function useEvents() {
  const onEvent = useApp((s) => s.onEvent)
  useEffect(() => {
    let ws: WebSocket | null = null
    let stop = false
    let delay = 500
    const connect = async () => {
      if (stop) return
      try {
        ws = new WebSocket(await wsUrl('/ws/events'))
        ws.onopen = () => { delay = 500 }
        ws.onmessage = (m) => { try { onEvent(JSON.parse(m.data)) } catch { /* ignore */ } }
        ws.onclose = () => { if (!stop) setTimeout(connect, (delay = Math.min(delay * 2, 8000))) }
      } catch { setTimeout(connect, 2000) }
    }
    connect()
    return () => { stop = true; ws?.close() }
  }, [onEvent])
}
