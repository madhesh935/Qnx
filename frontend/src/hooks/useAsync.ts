import { useCallback, useEffect, useRef, useState } from 'react'

export interface AsyncState<T> { data: T | null; loading: boolean; error: string | null; reload: () => Promise<void> }
/** Loads data once (and on deps change) and exposes loading / error / reload. */
export function useAsync<T>(fn: () => Promise<T>, deps: unknown[] = []): AsyncState<T> {
  const [data, setData] = useState<T | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const alive = useRef(true)
  const run = useCallback(async () => {
    setLoading(true); setError(null)
    try { const d = await fn(); if (alive.current) setData(d) } catch (e) { if (alive.current) setError((e as Error).message) } finally { if (alive.current) setLoading(false) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  useEffect(() => { alive.current = true; run(); return () => { alive.current = false } }, [run])
  return { data, loading, error, reload: run }
}

/** Polls `fn` until `done(result)` is true. */
export function usePoll<T>(id: number | null, fn: (id: number) => Promise<T>, done: (r: T) => boolean, ms = 1000): T | null {
  const [r, setR] = useState<T | null>(null)
  useEffect(() => {
    if (id == null) { setR(null); return }
    let stop = false
    const tick = async () => {
      try { const v = await fn(id); if (stop) return; setR(v); if (!done(v)) setTimeout(tick, ms) } catch { if (!stop) setTimeout(tick, ms * 2) }
    }
    tick()
    return () => { stop = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id])
  return r
}
