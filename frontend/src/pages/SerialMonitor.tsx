import { Download, Plug, PlugZap, Send, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Banner, Btn, Card, Page } from '../components/ui'
import { useAsync } from '../hooks/useAsync'
import { api, wsUrl } from '../services/api'
import { useApp } from '../stores/app'

const BAUDS = [9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600]
export default function SerialMonitor() {
  const ports = useAsync(() => api.get<any>('/devices/serial?probe=false'), [])
  const [port, setPort] = useState('')
  const [baud, setBaud] = useState(115200)
  const [connected, setConnected] = useState(false)
  const [lines, setLines] = useState<{ t: number; text: string; dir: 'rx' | 'tx' | 'sys' }[]>([])
  const [input, setInput] = useState('')
  const [eol, setEol] = useState('\\r\\n')
  const [ts, setTs] = useState(true)
  const [bytes, setBytes] = useState(0)
  const ws = useRef<WebSocket | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const partial = useRef('')
  const notify = useApp((s) => s.notify)
  useEffect(() => { box.current?.scrollTo({ top: box.current.scrollHeight }) }, [lines])
  useEffect(() => () => ws.current?.close(), [])
  const add = (text: string, dir: 'rx' | 'tx' | 'sys') => setLines((l) => [...l.slice(-4000), { t: Date.now(), text, dir }])
  const connect = async () => {
    if (!port) return
    const s = new WebSocket(await wsUrl(`/ws/serial?port=${encodeURIComponent(port)}&baud=${baud}`))
    ws.current = s
    s.onmessage = (m) => {
      const d = JSON.parse(m.data)
      if (d.type === 'open') { setConnected(true); add(`— opened ${d.port} @ ${d.baud} baud —`, 'sys') }
      else if (d.type === 'error') { add(`— ${d.message} —`, 'sys'); notify('error', d.message); setConnected(false) }
      else if (d.type === 'data') {
        setBytes((b) => b + d.bytes)
        const parts = (partial.current + d.text).split(/\r?\n/); partial.current = parts.pop() ?? ''
        parts.forEach((p) => add(p, 'rx'))
        if (partial.current) setTimeout(() => { if (partial.current) { add(partial.current, 'rx'); partial.current = '' } }, 250)
      }
    }
    s.onclose = () => { setConnected(false); add('— closed —', 'sys') }
  }
  const send = () => { if (!connected) return; const e = eol.replace('\\r', '\r').replace('\\n', '\n'); ws.current?.send(JSON.stringify({ type: 'write', text: input + (eol === 'none' ? '' : e) })); add(input, 'tx'); setInput('') }
  const save = () => { const blob = new Blob([lines.map((l) => `${new Date(l.t).toISOString()} ${l.dir} ${l.text}`).join('\n')], { type: 'text/plain' }); const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'serial-log.txt'; a.click() }
  return (
    <Page title="Serial Monitor" subtitle="Live bridge to a real serial port (PySerial). Only data actually received from the device is shown.">
      <Card title="Connection" className="">
        <div className="flex flex-wrap items-end gap-3">
          <label className="block"><span className="lbl">Port</span><select className="inp !w-64" value={port} onChange={(e) => setPort(e.target.value)} disabled={connected}><option value="">— select —</option>{ports.data?.ports.map((p: any) => <option key={p.port} value={p.port}>{p.port}{p.description ? ` — ${p.description}` : ''}</option>)}</select></label>
          <label className="block"><span className="lbl">…or type a path</span><input className="inp mono !w-56" value={port} onChange={(e) => setPort(e.target.value)} disabled={connected} placeholder="/dev/ttyUSB0 or COM3" /></label>
          <label className="block"><span className="lbl">Baud</span><select className="inp !w-28" value={baud} onChange={(e) => setBaud(+e.target.value)} disabled={connected}>{BAUDS.map((b) => <option key={b}>{b}</option>)}</select></label>
          {!connected ? <Btn primary onClick={connect} disabled={!port}><Plug size={12} />Connect</Btn> : <Btn danger onClick={() => ws.current?.close()}><PlugZap size={12} />Disconnect</Btn>}
          <Btn onClick={ports.reload}>Rescan ports</Btn>
          <span className="text-xs text-mute ml-auto">{connected ? <span className="text-ok">● connected</span> : '○ disconnected'} · {bytes} bytes received</span>
        </div>
        {!ports.loading && !ports.data?.ports.length && <div className="mt-3"><Banner kind="info">No serial ports detected. You can still type a device path (e.g. a pty or /dev/ttyS0).</Banner></div>}
      </Card>
      <Card title="Console" actions={<><label className="text-[10px] normal-case flex items-center gap-1"><input type="checkbox" checked={ts} onChange={(e) => setTs(e.target.checked)} />timestamps</label><Btn onClick={save} disabled={!lines.length}><Download size={12} /></Btn><Btn onClick={() => setLines([])}><Trash2 size={12} /></Btn></>} className="h-[420px]" bodyClass="!p-0 flex flex-col">
        <div ref={box} className="flex-1 overflow-auto p-2 mono text-[12px] bg-ink-950">
          {lines.length === 0 && <div className="text-mute">No data yet.</div>}
          {lines.map((l, i) => <div key={i} className={l.dir === 'tx' ? 'text-accent' : l.dir === 'sys' ? 'text-mute' : 'text-slate-200'}>{ts && <span className="text-mute mr-2">{new Date(l.t).toLocaleTimeString()}</span>}{l.dir === 'tx' ? '→ ' : ''}{l.text}</div>)}
        </div>
        <div className="flex gap-2 p-2 border-t border-ink-600">
          <input className="inp mono" value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && send()} placeholder={connected ? 'Type and press Enter to send' : 'Connect first'} disabled={!connected} />
          <select className="inp !w-28" value={eol} onChange={(e) => setEol(e.target.value)}><option value="\r\n">CR+LF</option><option value="\n">LF</option><option value="\r">CR</option><option value="none">none</option></select>
          <Btn primary onClick={send} disabled={!connected}><Send size={12} />Send</Btn>
        </div>
      </Card>
    </Page>
  )
}
