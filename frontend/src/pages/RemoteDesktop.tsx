import RFB from '@novnc/novnc'
import { Camera, Clipboard, Maximize, Monitor, Plug, Plus, RefreshCw, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { DeviceBar, useActiveDevice } from '../components/DeviceBar'
import { Badge, Banner, Btn, Card, LoadState, Modal, Page, cx } from '../components/ui'
import { api, wsUrl } from '../services/api'
import { useApp } from '../stores/app'

interface Sess { id: number; name: string; targetId: number; port: number; nonce: number }
let seq = 1

function Screen({ s, active, onState, api: ctrlRef }: { s: Sess; active: boolean; onState: (st: string, d?: any) => void; api: React.MutableRefObject<Record<number, any>> }) {
  const div = useRef<HTMLDivElement>(null)
  const [needPw, setNeedPw] = useState(false)
  const [pw, setPw] = useState('')
  const rfbRef = useRef<RFB | null>(null)
  useEffect(() => {
    let rfb: RFB | null = null; let dead = false
    ;(async () => {
      try {
        onState('connecting')
        const sess = await api.post('/sessions/vnc', { target_id: s.targetId, port: s.port })
        if (dead) return
        rfb = new RFB(div.current!, await wsUrl('/ws/vnc/' + sess.session_id), { wsProtocols: ['binary'] })
        rfbRef.current = rfb; rfb.scaleViewport = true; rfb.resizeSession = false; rfb.qualityLevel = 6; rfb.compressionLevel = 2; rfb.background = '#070d19'
        rfb.addEventListener('connect', () => onState('connected'))
        rfb.addEventListener('disconnect', (e: any) => onState(e.detail?.clean ? 'closed' : 'error', { reason: e.detail?.reason }))
        rfb.addEventListener('credentialsrequired', () => setNeedPw(true))
        rfb.addEventListener('securityfailure', (e: any) => onState('error', { reason: e.detail?.reason ?? 'VNC authentication failed' }))
        rfb.addEventListener('clipboard', (e: any) => { ctrlRef.current[s.id].clipboardIn = e.detail.text; onState('clipboard') })
        ctrlRef.current[s.id] = { rfb, clipboardIn: '' }
      } catch (e) { onState('error', { reason: (e as Error).message }) }
    })()
    return () => { dead = true; try { rfb?.disconnect() } catch { /* */ } delete ctrlRef.current[s.id] }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s.nonce])
  return (
    <div className={cx('absolute inset-0', !active && 'invisible')}>
      <div ref={div} className="w-full h-full bg-ink-950" />
      {needPw && <Modal title="VNC password" onClose={() => setNeedPw(false)}>
        <p className="text-xs mb-2">The VNC server asks for a password (this is the VNC server's own authentication; it is sent only through the SSH tunnel and not stored).</p>
        <form onSubmit={(e) => { e.preventDefault(); rfbRef.current?.sendCredentials({ password: pw }); setPw(''); setNeedPw(false) }}>
          <input autoFocus type="password" className="inp" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="off" /><div className="mt-3 flex justify-end"><Btn primary type="submit">Authenticate</Btn></div></form></Modal>}
    </div>
  )
}

export default function RemoteDesktop() {
  const { target, connected } = useActiveDevice()
  const { notify } = useApp()
  const [det, setDet] = useState<any>(null)
  const [detErr, setDetErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [sessions, setSessions] = useState<Sess[]>([])
  const [active, setActive] = useState<number | null>(null)
  const [st, setSt] = useState<Record<number, { s: string; reason?: string }>>({})
  const [scale, setScale] = useState(true)
  const [quality, setQuality] = useState(6)
  const [resize, setResize] = useState(false)
  const [clip, setClip] = useState('')
  const ctrl = useRef<Record<number, any>>({})
  const wrap = useRef<HTMLDivElement>(null)
  const [, force] = useState(0)

  const detect = async () => {
    if (!target) return
    setBusy(true); setDetErr(null)
    try { setDet(await api.get(`/vnc/${target.id}/detect`)) } catch (e) { setDetErr((e as Error).message) } finally { setBusy(false) }
  }
  useEffect(() => { setDet(null); if (target && connected) detect() }, [target?.id, connected])
  const open = (port: number) => { if (!target) return; const id = seq++; setSessions((x) => [...x, { id, name: `${target.name}:${port}`, targetId: target.id, port, nonce: 0 }]); setActive(id) }
  const closeSess = (id: number) => { setSessions((x) => x.filter((s) => s.id !== id)); if (active === id) setActive(sessions.find((s) => s.id !== id)?.id ?? null) }
  const cur = active ? ctrl.current[active]?.rfb : null
  useEffect(() => { if (cur) { cur.scaleViewport = scale; cur.qualityLevel = quality; cur.resizeSession = resize } }, [scale, quality, resize, active, st])
  const shot = () => { if (!cur) return; const a = document.createElement('a'); a.href = cur.toDataURL('image/png'); a.download = `pocketlink-desktop-${Date.now()}.png`; a.click() }
  const state = active ? st[active] : undefined

  return (
    <Page title="Remote Desktop" subtitle="noVNC in PocketLink, tunnelled through SSH (the VNC port is never exposed). Works over USB network, Wi-Fi or Ethernet — wherever SSH reaches the device.">
      <DeviceBar />
      {!connected && <Banner kind="info">Connect to a device first. QNX targets and microcontrollers have no desktop by default; use Remote Terminal.</Banner>}
      {connected && <Card title="Remote desktop availability" actions={<Btn onClick={detect} disabled={busy}><RefreshCw size={12} />Re-detect</Btn>}>
        <LoadState loading={busy && !det} error={detErr} onRetry={detect}>{det && <div className="space-y-2 text-xs">
          <div className="flex items-center gap-3"><Badge status={det.state === 'ready' ? 'success' : 'warning'} label={det.state.replace(/_/g, ' ')} />
            <span className="text-mute">graphical session: {det.graphical_session ? `yes (${det.graphical_processes.join(', ') || 'session detected'})` : 'not detected'} · VNC server: {det.server ?? 'none'} · listening: {det.listening_ports.join(', ') || 'none'}</span></div>
          {det.instructions.length > 0 && <Banner kind="warn" title={det.state === 'no_graphical_session' ? 'No graphical desktop on this device' : 'No VNC server is running'}><ul className="list-disc ml-4 space-y-1">{det.instructions.map((i: string, k: number) => <li key={k}>{i}</li>)}</ul></Banner>}
          <div className="flex gap-2">{det.listening_ports.map((p: number) => <Btn key={p} primary onClick={() => open(p)}><Monitor size={12} />Open desktop on :{p}</Btn>)}{det.state === 'ready' && <Btn onClick={() => open(5900)}><Plus size={12} />Another session</Btn>}</div>
        </div>}</LoadState></Card>}
      {sessions.length > 0 && <Card className="flex-1" bodyClass="!p-0 flex flex-col" title={
        <div className="flex items-end gap-1 -mb-2 normal-case tracking-normal">{sessions.map((s) => <div key={s.id} onClick={() => setActive(s.id)} className={cx('flex items-center gap-2 px-3 py-1.5 text-xs cursor-pointer border-b-2', active === s.id ? 'border-accent text-accent' : 'border-transparent text-mute')}>
          <span className={cx('w-1.5 h-1.5 rounded-full', st[s.id]?.s === 'connected' ? 'bg-ok' : st[s.id]?.s === 'error' ? 'bg-bad' : 'bg-warn')} />{s.name}<X size={11} onClick={(e) => { e.stopPropagation(); closeSess(s.id) }} /></div>)}</div>}
        actions={<span className="text-[10px] normal-case">{state?.s}{state?.reason ? ` — ${state.reason}` : ''}</span>}>
        <div className="flex flex-wrap items-center gap-2 px-3 py-2 border-b border-ink-600 text-xs">
          <label className="flex items-center gap-1"><input type="checkbox" checked={scale} onChange={(e) => setScale(e.target.checked)} />scale to window</label>
          <label className="flex items-center gap-1" title="Ask the server to match the window size (only servers supporting ExtendedDesktopSize, e.g. TigerVNC)"><input type="checkbox" checked={resize} onChange={(e) => setResize(e.target.checked)} />resize remote screen</label>
          <label className="flex items-center gap-1">quality<input type="range" min={0} max={9} value={quality} onChange={(e) => setQuality(+e.target.value)} /><span className="mono">{quality}</span></label>
          <Btn onClick={() => wrap.current?.requestFullscreen()}><Maximize size={12} />Fullscreen</Btn><Btn onClick={shot} disabled={state?.s !== 'connected'}><Camera size={12} />Screenshot</Btn>
          <Btn onClick={() => cur?.sendCtrlAltDel()} disabled={state?.s !== 'connected'}>Ctrl+Alt+Del</Btn>
          <Btn onClick={() => active && setSessions((x) => x.map((s) => (s.id === active ? { ...s, nonce: s.nonce + 1 } : s)))}><Plug size={12} />Reconnect</Btn>
          <Btn danger onClick={() => active && closeSess(active)}>End session</Btn>
          <div className="flex items-center gap-1 ml-auto"><Clipboard size={12} className="text-mute" /><input className="inp !w-40" placeholder="clipboard text → device" value={clip} onChange={(e) => setClip(e.target.value)} /><Btn disabled={!clip || state?.s !== 'connected'} onClick={() => { cur?.clipboardPasteFrom(clip); notify('info', 'Sent to remote clipboard') }}>Send</Btn>
            <Btn disabled={!active || !ctrl.current[active]?.clipboardIn} onClick={() => { navigator.clipboard.writeText(ctrl.current[active!].clipboardIn); notify('info', 'Remote clipboard copied') }}>Get</Btn></div>
        </div>
        <div ref={wrap} className="relative flex-1 min-h-[420px] bg-ink-950">
          {sessions.map((s) => <Screen key={s.id} s={s} active={active === s.id} api={ctrl} onState={(x, d) => { setSt((m) => ({ ...m, [s.id]: { s: x, reason: d?.reason } })); force((n) => n + 1) }} />)}
        </div>
      </Card>}
    </Page>
  )
}
