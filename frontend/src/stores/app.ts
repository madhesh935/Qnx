import { create } from 'zustand'
import { api } from '../services/api'
import type { Notice, PLEvent, Project, Target } from '../types'

export type PageId = 'overview' | 'devices' | 'usb' | 'desktop' | 'terminal' | 'files' | 'piconnect' | 'monitor' | 'gpio' | 'periph' | 'provision' | 'packages' | 'workspace' | 'hardware' | 'scanner' | 'migration' | 'build' | 'realtime' | 'ipc' | 'vlab' | 'serial' | 'reports' | 'settings'

interface BuildState { id: number | null; running: boolean; project?: string; stage?: string }
interface OpenRequest { path: string; line?: number; ts: number }
interface S {
  page: PageId; setPage: (p: PageId) => void
  collapsed: boolean; toggleSidebar: () => void
  backendOk: boolean | null; env: any | null; refreshEnv: () => Promise<void>
  projects: Project[]; activeProjectId: number | null; setActiveProject: (id: number | null) => void; loadProjects: () => Promise<void>
  targets: Target[]; activeTargetId: number | null; setActiveTarget: (id: number | null) => void; loadTargets: () => Promise<void>
  notices: Notice[]; notify: (level: Notice['level'], text: string) => void; dismissNotice: (id: number) => void; clearNotices: () => void
  termLines: { ts: number; text: string; kind: string }[]; pushTerm: (text: string, kind?: string) => void; clearTerm: () => void
  termOpen: boolean; termHeight: number; setTerm: (o: boolean, h?: number) => void
  build: BuildState; lastDiagnostics: any[]; setBuild: (b: Partial<BuildState>) => void
  openReq: OpenRequest | null; openFile: (path: string, line?: number) => void
  lastEvent: PLEvent | null; onEvent: (e: PLEvent) => void
  usbTick: number
  conn: Record<number, { connected: boolean; facts?: any }>; setConn: (id: number, c: { connected: boolean; facts?: any }) => void
}
let nid = 1
export const useApp = create<S>((set, get) => ({
  page: (location.hash.replace('#/', '') as PageId) || 'overview', setPage: (p) => { location.hash = '/' + p; set({ page: p }) },
  collapsed: false, toggleSidebar: () => set((s) => ({ collapsed: !s.collapsed })),
  backendOk: null, env: null,
  refreshEnv: async () => { try { const env = await api.get('/environment'); set({ env, backendOk: true }) } catch { set({ backendOk: false }) } },
  projects: [], activeProjectId: Number(localStorage.getItem('pl.project')) || null,
  setActiveProject: (id) => { if (id) localStorage.setItem('pl.project', String(id)); set({ activeProjectId: id }) },
  loadProjects: async () => {
    const projects: Project[] = await api.get('/projects')
    const cur = get().activeProjectId
    set({ projects, activeProjectId: projects.some((p) => p.id === cur) ? cur : projects[0]?.id ?? null })
  },
  targets: [], activeTargetId: Number(localStorage.getItem('pl.target')) || null,
  setActiveTarget: (id) => { if (id) localStorage.setItem('pl.target', String(id)); set({ activeTargetId: id }) },
  loadTargets: async () => {
    const targets: Target[] = await api.get('/targets')
    const cur = get().activeTargetId
    set({ targets, activeTargetId: targets.some((t) => t.id === cur) ? cur : targets[0]?.id ?? null })
  },
  notices: [], notify: (level, text) => set((s) => ({ notices: [{ id: nid++, level, text, ts: Date.now() }, ...s.notices].slice(0, 50) })),
  dismissNotice: (id) => set((s) => ({ notices: s.notices.filter((n) => n.id !== id) })), clearNotices: () => set({ notices: [] }),
  termLines: [], pushTerm: (text, kind = 'out') => set((s) => ({ termLines: [...s.termLines.slice(-3000), { ts: Date.now(), text, kind }] })), clearTerm: () => set({ termLines: [] }),
  termOpen: true, termHeight: 190, setTerm: (o, h) => set((s) => ({ termOpen: o, termHeight: h ?? s.termHeight })),
  build: { id: null, running: false }, lastDiagnostics: [], setBuild: (b) => set((s) => ({ build: { ...s.build, ...b } })),
  openReq: null, openFile: (path, line) => { set({ openReq: { path, line, ts: Date.now() } }); get().setPage('workspace') },
  lastEvent: null, usbTick: 0, conn: {}, setConn: (id, c) => set((st) => ({ conn: { ...st.conn, [id]: { ...st.conn[id], ...c } } })),
  onEvent: (e) => {
    const s = get()
    set({ lastEvent: e })
    if (e.kind === 'build.start') { set({ build: { id: e.build_id, running: true, project: e.project, stage: 'compiling' } }); s.pushTerm(`── build #${e.build_id} started (${e.toolchain}) ──`, 'sys') }
    else if (e.kind === 'build.line') s.pushTerm(e.line, /error/i.test(e.line) ? 'err' : /warning/i.test(e.line) ? 'warn' : 'out')
    else if (e.kind === 'build.done') {
      set({ build: { id: e.build_id, running: false, project: e.project }, lastDiagnostics: e.diagnostics ?? [] })
      s.pushTerm(`── build #${e.build_id} ${e.status} (${e.duration_s ?? '—'} s) ──`, e.status === 'success' ? 'ok' : 'err')
      s.notify(e.status === 'success' ? 'success' : 'error', `Build #${e.build_id} ${e.status}${e.errors?.[0] ? ': ' + e.errors[0] : ''}`)
    }
    else if (e.kind === 'deploy.step' || e.kind === 'bench.step') s.pushTerm(`[${e.step.status}] ${e.step.name}: ${e.step.detail}`, e.step.status === 'failed' ? 'err' : 'sys')
    else if (e.kind === 'deploy.done') s.notify(e.status === 'success' ? 'success' : 'error', `Execution #${e.id} ${e.status} (${e.provenance})`)
    else if (e.kind === 'bench.done') s.notify(e.status === 'success' ? 'success' : 'error', `Benchmark #${e.id} ${e.status} (${e.provenance})`)
    else if (e.kind === 'vlab.line') s.pushTerm(e.line, 'vlab')
    else if (e.kind === 'device.connected') { set({ usbTick: s.usbTick + 1 }); s.notify('info', `USB device connected: ${e.device?.name ?? 'unknown'}`) }
    else if (e.kind === 'device.disconnected') { set({ usbTick: s.usbTick + 1 }); s.notify('warn', `USB device disconnected: ${e.device?.name ?? 'unknown'}`) }
    else if (e.kind === 'netif.changed') { set({ usbTick: s.usbTick + 1 }); s.notify('info', `Network interface ${e.interface} ${e.is_up ? 'up' : 'down'} ${(e.ipv4 ?? []).join(', ')}`) }
    else if (e.kind === 'exec.line') s.pushTerm(e.line, 'out')
    else if (e.kind === 'exec.done') s.notify(e.status === 'success' ? 'success' : e.status === 'stopped' ? 'warn' : 'error', `Remote run ${e.status} (exit ${e.exit_code ?? '—'})`)
    else if (e.kind === 'transfer.done') s.notify(e.status === 'done' ? 'success' : 'error', `Transfer ${e.status}${e.error ? ': ' + e.error : ''}`)
  },
}))
