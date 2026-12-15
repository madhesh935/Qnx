import { Cable, CircuitBoard, Cloud, FolderTree, Gauge, HardDriveDownload, MonitorUp, Package, SquareTerminal, Usb, Activity, BarChart3, Boxes, Check, ChevronsLeft, ChevronsRight, Code2, Cpu, FileText, FlaskConical, GitCompare, Hammer, Layers, MonitorSmartphone, Network, ScanSearch, Settings as Cog, Terminal, Trash2, Bell, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { cx } from '../components/ui'
import { useApp, type PageId } from '../stores/app'

const GROUPS: { title: string | null; items: { id: PageId; label: string; icon: any }[] }[] = [
  { title: null, items: [{ id: 'overview', label: 'Overview', icon: Activity }] },
  { title: 'Device Access', items: [
    { id: 'devices', label: 'Device Manager', icon: MonitorSmartphone }, { id: 'usb', label: 'USB Direct Connect', icon: Usb }, { id: 'desktop', label: 'Remote Desktop', icon: MonitorUp },
    { id: 'terminal', label: 'Remote Terminal', icon: SquareTerminal }, { id: 'files', label: 'File Explorer', icon: FolderTree }, { id: 'piconnect', label: 'Raspberry Pi Connect', icon: Cloud }] },
  { title: 'Hardware Engineering', items: [
    { id: 'monitor', label: 'Hardware Monitor', icon: Gauge }, { id: 'gpio', label: 'GPIO Controller', icon: CircuitBoard }, { id: 'periph', label: 'Peripheral Manager', icon: Cable }, { id: 'serial', label: 'Serial Monitor', icon: Terminal }] },
  { title: 'Software Development', items: [
    { id: 'workspace', label: 'Code Workspace', icon: Code2 }, { id: 'hardware', label: 'Hardware Intelligence', icon: Cpu }, { id: 'scanner', label: 'Compatibility Scanner', icon: ScanSearch },
    { id: 'migration', label: 'Migration Studio', icon: GitCompare }, { id: 'build', label: 'Build & Deploy', icon: Hammer }] },
  { title: 'QNX Engineering', items: [
    { id: 'realtime', label: 'Real-Time Analyzer', icon: BarChart3 }, { id: 'ipc', label: 'IPC Inspector', icon: Network }, { id: 'vlab', label: 'Virtual Lab', icon: FlaskConical }] },
  { title: 'System Management', items: [
    { id: 'provision', label: 'OS Provisioning', icon: HardDriveDownload }, { id: 'packages', label: 'Package Manager', icon: Package }, { id: 'reports', label: 'Engineering Reports', icon: FileText }, { id: 'settings', label: 'Settings', icon: Cog }] },
]

function Sidebar() {
  const { page, setPage, collapsed, toggleSidebar } = useApp()
  return (
    <aside className={cx('shrink-0 bg-ink-950 border-r border-ink-700 flex flex-col transition-all', collapsed ? 'w-12' : 'w-56')}>
      <div className="h-12 flex items-center gap-2 px-3 border-b border-ink-700">
        <Layers size={18} className="text-accent shrink-0" />
        {!collapsed && <div className="leading-tight"><div className="font-semibold tracking-wide text-slate-100">PocketLink</div><div className="text-[9px] uppercase tracking-widest text-mute">QNX engineering studio</div></div>}
      </div>
      <nav className="flex-1 py-1 overflow-auto">
        {GROUPS.map((g, gi) => (
          <div key={gi}>
            {g.title && (collapsed ? <div className="mx-3 my-1.5 border-t border-ink-700" /> : <div className="px-3 pt-3 pb-1 text-[9px] uppercase tracking-[0.14em] text-mute/70">{g.title}</div>)}
            {g.items.map((n) => (
              <button key={n.id} title={n.label} onClick={() => setPage(n.id)}
                className={cx('w-full flex items-center gap-2.5 px-3 py-[7px] text-left text-[12.5px] border-l-2', page === n.id ? 'border-accent bg-ink-800 text-accent' : 'border-transparent text-slate-400 hover:bg-ink-800/60 hover:text-slate-200')}>
                <n.icon size={15} className="shrink-0" />{!collapsed && <span className="truncate">{n.label}</span>}
              </button>
            ))}
          </div>
        ))}
      </nav>
      <button onClick={toggleSidebar} className="h-9 border-t border-ink-700 text-mute hover:text-white flex items-center justify-center" title="Collapse sidebar">
        {collapsed ? <ChevronsRight size={14} /> : <ChevronsLeft size={14} />}
      </button>
    </aside>
  )
}

function Topbar() {
  const { projects, activeProjectId, setActiveProject, targets, activeTargetId, setActiveTarget, env, build, notices, dismissNotice, clearNotices, backendOk } = useApp()
  const [open, setOpen] = useState(false)
  const t = targets.find((x) => x.id === activeTargetId)
  const lt = t?.last_test
  const connected = lt?.authenticated === true
  const isQnx = lt?.info?.is_qnx === true
  const qnx = env?.toolchains?.qnx
  return (
    <header className="h-12 shrink-0 border-b border-ink-700 bg-ink-900 flex items-center gap-3 px-4 relative">
      <label className="flex items-center gap-2 text-xs text-mute">Project
        <select className="inp !w-48" value={activeProjectId ?? ''} onChange={(e) => setActiveProject(Number(e.target.value))}>
          {projects.length === 0 && <option value="">(none)</option>}{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
      </label>
      <label className="flex items-center gap-2 text-xs text-mute">Target
        <select className="inp !w-44" value={activeTargetId ?? ''} onChange={(e) => setActiveTarget(Number(e.target.value))}>
          {targets.length === 0 && <option value="">(none registered)</option>}{targets.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </select>
      </label>
      <div className="flex items-center gap-1.5 text-[11px]" title={lt ? `last test ${lt.tested_at}` : 'no connection test run yet'}>
        <span className={cx('w-2 h-2 rounded-full', !t ? 'bg-ink-500' : connected ? (isQnx ? 'bg-ok' : 'bg-warn') : 'bg-ink-500')} />
        <span className="text-mute">{!t ? 'no target' : connected ? (isQnx ? 'QNX target connected' : 'connected — NOT QNX') : lt ? 'not connected' : 'untested'}</span>
      </div>
      <div className="flex-1" />
      <div className="flex items-center gap-1.5 text-[11px]" title={qnx?.found ? `${qnx.sdp_root}  ·  qcc: ${(qnx.version ?? '').replace(/\s+/g, ' ')}` : 'QNX SDP not detected'}>
        <span className={cx('w-2 h-2 rounded-full', !env ? 'bg-ink-500' : qnx?.found ? 'bg-ok' : 'bg-bad')} />
        <span className="text-mute">{qnx?.found ? `QNX SDP ${qnx.sdp_version ?? qnx.sdp_version_hint?.split(' ')[0] ?? ''}` : env ? 'QNX SDP not found' : 'checking…'}</span>
      </div>
      <div className="flex items-center gap-1.5 text-[11px]"><span className={cx('w-2 h-2 rounded-full', backendOk ? 'bg-ok' : backendOk === false ? 'bg-bad' : 'bg-ink-500')} /><span className="text-mute">backend</span></div>
      <button className="relative text-mute hover:text-white" onClick={() => setOpen(!open)} title="Notifications">
        <Bell size={15} />{notices.length > 0 && <span className="absolute -top-1.5 -right-2 bg-accent text-ink-900 text-[9px] rounded-full px-1">{notices.length}</span>}
      </button>
      {open && (
        <div className="absolute right-3 top-11 w-96 card z-40 shadow-2xl max-h-96 overflow-auto">
          <div className="card-h">Notifications <button className="ml-auto text-mute hover:text-white" onClick={clearNotices}><Trash2 size={12} /></button></div>
          {notices.length === 0 ? <div className="p-4 text-xs text-mute">No notifications.</div> : notices.map((n) => (
            <div key={n.id} className="px-3 py-2 border-b border-ink-700 text-xs flex gap-2">
              <span className={cx('mt-1 w-1.5 h-1.5 rounded-full shrink-0', { info: 'bg-info', success: 'bg-ok', warn: 'bg-warn', error: 'bg-bad' }[n.level])} />
              <div className="flex-1">{n.text}<div className="text-[10px] text-mute">{new Date(n.ts).toLocaleTimeString()}</div></div>
              <button onClick={() => dismissNotice(n.id)} className="text-mute hover:text-white"><X size={11} /></button>
            </div>))}
        </div>
      )}
      {build.running && <div className="absolute left-0 right-0 bottom-0 h-0.5 bg-ink-700 overflow-hidden"><div className="h-full w-1/3 bg-accent animate-[slide_1.2s_linear_infinite]" /></div>}
    </header>
  )
}

function TerminalPanel() {
  const { termOpen, termHeight, setTerm, termLines, clearTerm, build } = useApp()
  const ref = useRef<HTMLDivElement>(null)
  const drag = useRef<{ y: number; h: number } | null>(null)
  useEffect(() => { ref.current?.scrollTo({ top: ref.current.scrollHeight }) }, [termLines.length, termOpen])
  useEffect(() => {
    const move = (e: MouseEvent) => { if (drag.current) setTerm(true, Math.max(80, Math.min(600, drag.current.h + (drag.current.y - e.clientY)))) }
    const up = () => { drag.current = null }
    window.addEventListener('mousemove', move); window.addEventListener('mouseup', up)
    return () => { window.removeEventListener('mousemove', move); window.removeEventListener('mouseup', up) }
  }, [setTerm])
  return (
    <div className="shrink-0 border-t border-ink-600 bg-ink-950 flex flex-col" style={{ height: termOpen ? termHeight : 28 }}>
      <div className="h-7 shrink-0 flex items-center gap-2 px-3 text-[11px] text-mute border-b border-ink-700 cursor-row-resize select-none"
        onMouseDown={(e) => { drag.current = { y: e.clientY, h: termHeight } }}>
        <Terminal size={12} /><span className="uppercase tracking-wider">Output</span>
        {build.running && <span className="text-accent">● building…</span>}
        <span className="flex-1" />
        <button className="hover:text-white" onMouseDown={(e) => e.stopPropagation()} onClick={clearTerm}>clear</button>
        <button className="hover:text-white" onMouseDown={(e) => e.stopPropagation()} onClick={() => setTerm(!termOpen)}>{termOpen ? 'hide' : 'show'}</button>
      </div>
      {termOpen && (
        <div ref={ref} className="flex-1 overflow-auto px-3 py-1 mono text-[11.5px] leading-[1.5]">
          {termLines.length === 0 && <div className="text-mute">Build output, deployment steps and virtual-target console appear here.</div>}
          {termLines.map((l, i) => <div key={i} className={cx('whitespace-pre-wrap break-all', { err: 'text-bad', warn: 'text-warn', ok: 'text-ok', sys: 'text-accent', vlab: 'text-violet-300', out: 'text-slate-300' }[l.kind])}>{l.text}</div>)}
        </div>
      )}
    </div>
  )
}

export function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="h-full flex">
      <Sidebar />
      <div className="flex-1 min-w-0 flex flex-col">
        <Topbar />
        <main className="flex-1 min-h-0 bg-ink-900">{children}</main>
        <TerminalPanel />
      </div>
    </div>
  )
}
export { Check, Boxes }
