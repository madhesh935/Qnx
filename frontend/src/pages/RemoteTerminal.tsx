import { FitAddon } from '@xterm/addon-fit'
import { Terminal } from '@xterm/xterm'
import '@xterm/xterm/css/xterm.css'
import { History, Plus, RotateCw, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { DeviceBar, useActiveDevice } from '../components/DeviceBar'
import { Banner, Btn, Card, Page, cx } from '../components/ui'
import { api, wsUrl } from '../services/api'
import { useApp } from '../stores/app'

interface Tab { id: number; title: string; kind: 'ssh' | 'serial'; targetId?: number; port?: string; baud?: number; shell?: string; nonce: number }
let tabSeq = 1

function TermTab({ tab, active, onStatus, record }: { tab: Tab; active: boolean; onStatus: (s: string, info?: any) => void; record: (line: string) => void }) {
  const box = useRef<HTMLDivElement>(null)
  const term = useRef<Terminal | null>(null)
  const fit = useRef<FitAddon | null>(null)
  const ws = useRef<WebSocket | null>(null)
  useEffect(() => {
    const t = new Terminal({ fontFamily: "'JetBrains Mono', Consolas, monospace", fontSize: 13, cursorBlink: true, scrollback: 10000, theme: { background: '#070d19', foreground: '#d6deeb', cursor: '#22d3ee', selectionBackground: '#1d4b63' }, allowProposedApi: true })
    const f = new FitAddon(); t.loadAddon(f); t.open(box.current!); f.fit(); term.current = t; fit.current = f
    let line = '', lastOut = '', closedByUs = false
    t.attachCustomKeyEventHandler((e) => {
      if (e.type === 'keydown' && e.ctrlKey && e.shiftKey && e.code === 'KeyC') { navigator.clipboard.writeText(t.getSelection()); return false }
      if (e.type === 'keydown' && e.ctrlKey && e.shiftKey && e.code === 'KeyV') { navigator.clipboard.readText().then((x) => ws.current?.send(JSON.stringify({ type: 'input', data: x }))); return false }
      return true
    })
    ;(async () => {
      try {
        onStatus('connecting')
        const s = await api.post('/sessions/terminal', { kind: tab.kind, target_id: tab.targetId, port: tab.port, baud: tab.baud ?? 115200, shell: tab.shell || null, cols: t.cols, rows: t.rows })
        const sock = new WebSocket(await wsUrl('/ws/terminal/' + s.session_id)); sock.binaryType = 'arraybuffer'; ws.current = sock
        sock.onmessage = (m) => {
          if (typeof m.data === 'string') { const j = JSON.parse(m.data); if (j.type === 'ready') onStatus('open', { log: j.log_file }); else if (j.type === 'closed') { onStatus('closed'); t.write('\r\n\x1b[33m[session closed]\x1b[0m\r\n') } else if (j.type === 'error') { onStatus('error', { message: j.message }); t.write(`\r\n\x1b[31m[${j.message}]\x1b[0m\r\n`) } }
          else { const u = new Uint8Array(m.data); t.write(u); lastOut = (lastOut + new TextDecoder().decode(u)).slice(-120) }
        }
        sock.onclose = () => { if (!closedByUs) onStatus('closed') }
        t.onData((d) => {
          sock.readyState === 1 && sock.send(JSON.stringify({ type: 'input', data: d }))
          for (const ch of d) { // command history (skipped while a password prompt is showing)
            if (ch === '\r') { if (line.trim() && !/(password|passphrase)[^\n]*:\s*$/i.test(lastOut)) record(line.trim()); line = '' }
            else if (ch === '\x7f') line = line.slice(0, -1)
            else if (ch >= ' ') line += ch
          }
        })
        t.onResize(({ cols, rows }) => sock.readyState === 1 && sock.send(JSON.stringify({ type: 'resize', cols, rows })))
      } catch (e) { onStatus('error', { message: (e as Error).message }); t.write(`\x1b[31m${(e as Error).message}\x1b[0m\r\n`) }
    })()
    const ro = new ResizeObserver(() => { try { f.fit() } catch { /* hidden */ } }); ro.observe(box.current!)
    return () => { closedByUs = true; ro.disconnect(); ws.current?.close(); t.dispose() }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab.nonce])
  useEffect(() => { if (active) { setTimeout(() => { try { fit.current?.fit() } catch { /* */ } term.current?.focus() }, 30) } }, [active])
  return <div ref={box} className={cx('absolute inset-0 p-1', !active && 'invisible')} />
}

export default function RemoteTerminal() {
  const { target, connected } = useActiveDevice()
  const { notify } = useApp()
  const [tabs, setTabs] = useState<Tab[]>([])
  const [active, setActive] = useState<number | null>(null)
  const [status, setStatus] = useState<Record<number, { s: string; log?: string; message?: string }>>({})
  const [shells, setShells] = useState<string[]>([])
  const [shell, setShell] = useState('')
  const [mode, setMode] = useState<'ssh' | 'serial'>('ssh')
  const [port, setPort] = useState('')
  const [baud, setBaud] = useState(115200)
  const [ports, setPorts] = useState<string[]>([])
  const [history, setHistory] = useState<string[]>([])
  const [showHist, setShowHist] = useState(true)
  const [autoRe, setAutoRe] = useState(true)
  const retries = useRef<Record<number, number>>({})
  useEffect(() => { if (target && connected) api.get(`/terminal/shells/${target.id}`).then((r) => setShells(r.shells)).catch(() => setShells([])) }, [target?.id, connected])
  useEffect(() => { api.get('/devices/serial?probe=false').then((r) => setPorts(r.ports.map((p: any) => p.port))).catch(() => {}) }, [])
  const add = () => {
    const id = tabSeq++
    const t: Tab = mode === 'ssh' ? { id, title: `${target?.name ?? 'ssh'}${shell ? ' · ' + shell.split('/').pop() : ''}`, kind: 'ssh', targetId: target?.id, shell, nonce: 0 } : { id, title: port.split('/').pop() ?? 'serial', kind: 'serial', port, baud, nonce: 0 }
    setTabs((x) => [...x, t]); setActive(id)
  }
  const close = async (id: number) => { setTabs((x) => x.filter((t) => t.id !== id)); if (active === id) setActive(tabs.find((t) => t.id !== id)?.id ?? null) }
  const reconnect = (id: number) => setTabs((x) => x.map((t) => (t.id === id ? { ...t, nonce: t.nonce + 1 } : t)))
  const onStatus = (id: number) => (s: string, info?: any) => {
    setStatus((m) => ({ ...m, [id]: { s, log: info?.log ?? m[id]?.log, message: info?.message } }))
    if (s === 'open') retries.current[id] = 0
    if (s === 'closed' && autoRe && (retries.current[id] ?? 0) < 3) { retries.current[id] = (retries.current[id] ?? 0) + 1; setTimeout(() => reconnect(id), 2500) }
  }
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.ctrlKey && e.shiftKey && e.code === 'KeyT') { e.preventDefault(); add() } if (e.ctrlKey && e.shiftKey && e.code === 'KeyW' && active) { e.preventDefault(); close(active) } }
    window.addEventListener('keydown', h); return () => window.removeEventListener('keydown', h)
  })
  const cur = active ? status[active] : undefined
  const canSsh = !!target && connected
  return (
    <Page title="Remote Terminal" subtitle="Interactive PTY over SSH (Paramiko → WebSocket → xterm.js) for Linux and QNX targets, plus serial consoles. Each tab is its own authorised session." >
      <DeviceBar>
        <div className="flex items-center gap-2"><label className="text-xs text-mute">Type</label>
          <select className="inp !w-24" value={mode} onChange={(e) => setMode(e.target.value as any)}><option value="ssh">SSH</option><option value="serial">Serial</option></select>
          {mode === 'ssh' ? <><select className="inp !w-44" value={shell} onChange={(e) => setShell(e.target.value)}><option value="">default login shell</option>{shells.map((s) => <option key={s}>{s}</option>)}</select></> :
            <><input className="inp mono !w-44" list="ports" value={port} onChange={(e) => setPort(e.target.value)} placeholder="/dev/ttyUSB0" /><datalist id="ports">{ports.map((p) => <option key={p} value={p} />)}</datalist>
              <select className="inp !w-24" value={baud} onChange={(e) => setBaud(+e.target.value)}>{[9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600].map((b) => <option key={b}>{b}</option>)}</select></>}
          <Btn primary onClick={add} disabled={mode === 'ssh' ? !canSsh : !port}><Plus size={12} />New tab</Btn></div>
      </DeviceBar>
      {mode === 'ssh' && !canSsh && <Banner kind="info">Press <b>Connect</b> above to open an SSH session. For QNX targets the image must run sshd; otherwise use a serial console tab.</Banner>}
      <div className="flex gap-3 h-[calc(100vh-390px)] min-h-[360px]">
        <Card className="flex-1 min-w-0" bodyClass="!p-0 flex flex-col" title={
          <div className="flex items-end gap-1 -mb-2 overflow-x-auto normal-case tracking-normal">
            {tabs.map((t) => <div key={t.id} onClick={() => setActive(t.id)} className={cx('flex items-center gap-2 px-3 py-1.5 text-xs cursor-pointer border-b-2 whitespace-nowrap', active === t.id ? 'border-accent text-accent' : 'border-transparent text-mute hover:text-slate-200')}>
              <span className={cx('w-1.5 h-1.5 rounded-full', status[t.id]?.s === 'open' ? 'bg-ok' : status[t.id]?.s === 'error' ? 'bg-bad' : 'bg-warn')} />{t.title}<X size={11} onClick={(e) => { e.stopPropagation(); close(t.id) }} className="hover:text-white" /></div>)}
            {tabs.length === 0 && <span className="text-mute py-1.5">No sessions</span>}</div>}
          actions={<>{active && <Btn onClick={() => reconnect(active)}><RotateCw size={12} />Reconnect</Btn>}<label className="text-[10px] normal-case flex items-center gap-1"><input type="checkbox" checked={autoRe} onChange={(e) => setAutoRe(e.target.checked)} />auto-reconnect</label><Btn onClick={() => setShowHist(!showHist)}><History size={12} /></Btn></>}>
          <div className="relative flex-1 bg-ink-950 min-h-0">
            {tabs.length === 0 && <div className="absolute inset-0 flex items-center justify-center text-mute text-xs">Connect to a device, then press “New tab” (Ctrl+Shift+T). Copy/paste: Ctrl+Shift+C / Ctrl+Shift+V.</div>}
            {tabs.map((t) => <TermTab key={t.id} tab={t} active={active === t.id} onStatus={onStatus(t.id)} record={(l) => setHistory((h) => [l, ...h.filter((x) => x !== l)].slice(0, 200))} />)}
          </div>
          {cur && <div className="px-3 py-1 border-t border-ink-600 text-[11px] text-mute flex gap-4"><span>status: {cur.s}{cur.message ? ' — ' + cur.message : ''}</span>{cur.log && <span className="mono truncate">log: {cur.log}</span>}</div>}
        </Card>
        {showHist && <Card title="Command history" className="w-60 shrink-0" bodyClass="overflow-auto !p-1">
          {history.length === 0 ? <div className="text-xs text-mute p-2">Commands you run appear here (not recorded at password prompts). Click to copy.</div> :
            history.map((h) => <button key={h} className="block w-full text-left mono text-[11px] px-2 py-1 hover:bg-ink-700 truncate" title={h} onClick={() => { navigator.clipboard.writeText(h); notify('info', 'Copied — paste with Ctrl+Shift+V') }}>{h}</button>)}</Card>}
      </div>
    </Page>
  )
}
