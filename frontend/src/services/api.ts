// Backend client. In Electron the main process supplies the backend URL and an auth token; in a browser (dev) defaults are used.
let base = (import.meta.env.VITE_BACKEND_URL as string | undefined) ?? 'http://127.0.0.1:8765'
let token = ''
let ready: Promise<void> | null = null

export function initBackend(): Promise<void> {
  if (!ready) {
    ready = (async () => {
      if (window.pocketlink) {
        const c = await window.pocketlink.getConfig()
        base = c.backendUrl; token = c.token
      }
    })()
  }
  return ready
}
export const backendUrl = () => base

export class ApiError extends Error {
  status: number
  code?: string
  data?: any
  constructor(status: number, msg: string, code?: string, data?: any) { super(msg); this.status = status; this.code = code; this.data = data }
}

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  await initBackend()
  let res: Response
  try {
    res = await fetch(base + '/api' + path, {
      method, headers: { 'content-type': 'application/json', ...(token ? { 'x-pocketlink-token': token } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, `Cannot reach the PocketLink backend at ${base}. Is it running?`)
  }
  const text = await res.text()
  let data: any = null
  try { data = text ? JSON.parse(text) : null } catch { data = text }
  if (!res.ok) {
    const d = data?.detail
    if (d && typeof d === 'object' && !Array.isArray(d)) throw new ApiError(res.status, d.message ?? JSON.stringify(d), d.code, d)
    throw new ApiError(res.status, typeof d === 'string' ? d : d ? JSON.stringify(d) : `HTTP ${res.status}`)
  }
  return data as T
}

export const api = {
  get: <T = any>(p: string) => req<T>('GET', p),
  post: <T = any>(p: string, b?: unknown) => req<T>('POST', p, b ?? {}),
  put: <T = any>(p: string, b: unknown) => req<T>('PUT', p, b),
  del: <T = any>(p: string) => req<T>('DELETE', p),
}

export async function wsUrl(path: string): Promise<string> {
  await initBackend()
  const u = base.replace(/^http/, 'ws') + path
  return token ? u + (u.includes('?') ? '&' : '?') + 'token=' + token : u
}
export async function downloadUrl(path: string): Promise<string> {
  await initBackend()
  return base + '/api' + path + (token ? (path.includes('?') ? '&' : '?') + 'token=' + token : '')
}
