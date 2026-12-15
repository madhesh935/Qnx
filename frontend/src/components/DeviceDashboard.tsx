import { CircuitBoard, Cloud, Code2, Cpu, FolderTree, Gauge, Hammer, MonitorUp, Package, Power, PowerOff, RefreshCw, Rocket, SquareTerminal, Stethoscope, Unplug, Usb } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../services/api'
import { useApp, type PageId } from '../stores/app'
import { Badge, Banner, Btn, Card, Field, LoadState, Modal, Spinner, cx } from './ui'

const ACTIONS: Record<string, { label: string; icon: any; page?: PageId }> = {
  desktop: { label: 'Desktop', icon: MonitorUp, page: 'desktop' }, terminal: { label: 'Terminal', icon: SquareTerminal, page: 'terminal' }, files: { label: 'Files', icon: FolderTree, page: 'files' },
  workspace: { label: 'Code', icon: Code2, page: 'workspace' }, compile: { label: 'Compile', icon: Hammer, page: 'build' }, deploy: { label: 'Deploy', icon: Rocket, page: 'build' },
  monitor: { label: 'Monitor', icon: Gauge, page: 'monitor' }, gpio: { label: 'GPIO', icon: CircuitBoard, page: 'gpio' }, peripherals: { label: 'Peripherals', icon: Cpu, page: 'periph' },
  packages: { label: 'Packages', icon: Package, page: 'packages' }, serial: { label: 'Serial', icon: SquareTerminal, page: 'serial' }, pi_connect: { label: 'Pi Connect', icon: Cloud, page: 'piconnect' },
  usb_connect: { label: 'USB connect', icon: Usb, page: 'usb' }, identify: { label: 'Identify', icon: Usb, page: 'usb' },
  diagnostics: { label: 'Diagnostics', icon: Stethoscope }, disconnect: { label: 'Disconnect', icon: Unplug }, reboot: { label: 'Reboot', icon: Power }, shutdown: { label: 'Shut down', icon: PowerOff },
}

export function DeviceDashboard() {
  const { setPage, setActiveTarget, notify, usbTick, setConn, loadTargets } = useApp()
  const [data, setData] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [power, setPower] = useState<null | { card: any; action: string }>(null)
  const [ack, setAck] = useState(false)
  const [pw, setPw] = useState('')
  const [diag, setDiag] = useState<any>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const load = async () => { try { setData(await api.get('/dashboard')); setErr(null) } catch (e) { setErr((e as Error).message) } finally { setLoading(false) } }
  useEffect(() => { load(); const t = setInterval(load, 6000); return () => clearInterval(t) }, [])
  useEffect(() => { load() }, [usbTick])

  const act = async (card: any, a: string) => {
    const info = ACTIONS[a]
    if (card.target_id) setActiveTarget(card.target_id)
    if (info?.page) return setPage(info.page)
    if (a === 'disconnect') { await api.post(`/devices/${card.target_id}/disconnect`); setConn(card.target_id, { connected: false }); notify('info', `${card.name} disconnected`); return load() }
    if (a === 'reboot' || a === 'shutdown') { setAck(false); setPw(''); return setPower({ card, action: a }) }
    if (a === 'diagnostics') {
      setBusy(card.id)
      try { const r = await api.post(`/targets/${card.target_id}/test`, { accept_host_key: false }); setDiag({ card, r }); loadTargets() } catch (e) { notify('error', (e as Error).message) } finally { setBusy(null) }
    }
  }
  const doPower = async () => {
    if (!power) return
    try { const r = await api.post(`/devices/${power.card.target_id}/power`, { action: power.action, confirm: ack, sudo_password: pw || null }); notify('success', `${power.action} requested for ${power.card.name}. ${r.note}`); setPower(null); setPw(''); setTimeout(load, 1500) } catch (e) { notify('error', (e as Error).message) }
  }
  const caps = (c: any) => Object.entries<string>(c.capabilities ?? {}).map(([k, v]) => ({ k: k.replace(/_/g, ' '), v }))
  return (
    <Card title="Device dashboard" actions={<Btn onClick={load}><RefreshCw size={12} />Refresh</Btn>}>
      <LoadState loading={loading} error={err} onRetry={load} empty={!!data && data.devices.length === 0} emptyText="No devices yet. Plug a board in (USB Direct Connect) or register an SSH target below.">
        <div className="text-[11px] text-mute mb-2">{data?.counts.online} of {data?.counts.total} online · only the operations a device can really perform are offered</div>
        <div className="grid grid-cols-3 gap-3">
          {data?.devices.map((c: any) => (
            <div key={c.id} className={cx('border rounded-md p-3 bg-ink-900/60', c.online ? 'border-ink-500' : 'border-ink-600 opacity-80')}>
              <div className="flex items-center gap-2"><span className={cx('w-2 h-2 rounded-full shrink-0', c.connected ? 'bg-ok' : c.online ? 'bg-warn' : 'bg-ink-500')} /><span className="font-medium truncate">{c.name}</span><span className="ml-auto"><Badge status={c.connected ? 'success' : c.online ? 'warning' : 'unknown'} label={c.connected ? 'connected' : c.online ? 'online' : 'offline'} /></span></div>
              <div className="text-[11px] text-mute mt-1 space-y-0.5">
                <div>{c.board_name}{c.is_qnx ? ' · QNX identified' : ''}{c.identified_by_device ? ' · identified by device' : ''}</div>
                <div className="mono">{c.os ?? 'OS unknown'} · {c.arch ?? 'arch unknown'}</div>
                <div className="mono">{c.connection} · {c.address}</div>
                <div>last connected: {c.last_connected_at ? new Date(c.last_connected_at).toLocaleString() : 'never'}</div>
                {c.identification && <div className="text-warn">{c.identification}</div>}
              </div>
              <div className="flex flex-wrap gap-1 mt-2">{caps(c).filter((x) => x.v !== 'unsupported').slice(0, 5).map((x) => <span key={x.k} className="text-[9px] px-1 py-0.5 rounded bg-ink-700 text-mute" title={`${x.k}: ${x.v}`}>{x.k.replace('usb gadget ethernet', 'usb-eth').replace('vnc desktop', 'desktop')}{x.v === 'supported_with_setup' ? '*' : ''}</span>)}</div>
              <div className="flex flex-wrap gap-1 mt-2.5 pt-2 border-t border-ink-600">
                {c.actions.map((a: string) => { const i = ACTIONS[a]; if (!i) return null; const I = i.icon
                  return <button key={a} disabled={busy === c.id || (!c.online && a !== 'identify')} onClick={() => act(c, a)} title={i.label} className={cx('px-1.5 py-1 rounded border text-[10.5px] flex items-center gap-1 disabled:opacity-40', ['reboot', 'shutdown'].includes(a) ? 'border-red-900 text-bad hover:bg-red-950' : 'border-ink-500 hover:bg-ink-600')}><I size={11} />{i.label}</button> })}
                {c.actions.length === 0 && <span className="text-[10px] text-mute">No operations available while offline.</span>}
              </div>
            </div>))}
        </div>
      </LoadState>
      {power && <Modal title={`${power.action === 'reboot' ? 'Reboot' : 'Shut down'} ${power.card.name}?`} onClose={() => setPower(null)}>
        <Banner kind="warn">This interrupts everything running on the device{power.action === 'shutdown' ? ' and powers it off — you will need physical access to start it again' : ''}.</Banner>
        <label className="flex items-center gap-2 text-xs mt-3"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />I confirm</label>
        <div className="mt-3"><Field label="sudo password (leave empty for root or passwordless sudo)"><input className="inp" type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="off" /></Field></div>
        <div className="mt-4 flex justify-end gap-2"><Btn onClick={() => setPower(null)}>Cancel</Btn><Btn danger disabled={!ack} onClick={doPower}>{power.action === 'reboot' ? 'Reboot' : 'Shut down'}</Btn></div></Modal>}
      {diag && <Modal title={`Diagnostics — ${diag.card.name}`} onClose={() => setDiag(null)} wide>
        <div className="flex gap-2 mb-2"><Badge status={diag.r.reachable ? 'success' : 'failed'} label={diag.r.reachable ? 'TCP reachable' : 'unreachable'} /><Badge status={diag.r.authenticated ? 'success' : 'failed'} label={diag.r.authenticated ? 'SSH authenticated' : 'SSH failed'} />{diag.r.info?.is_qnx != null && diag.r.authenticated && <Badge status={diag.r.info.is_qnx ? 'success' : 'warning'} label={diag.r.info.is_qnx ? 'QNX' : 'not QNX'} />}</div>
        {diag.r.error && <Banner kind="error">{diag.r.error}{diag.r.hint && <div className="text-mute">{diag.r.hint}</div>}</Banner>}
        {diag.r.authenticated && <pre className="mono text-[11.5px] bg-ink-950 p-2 rounded whitespace-pre-wrap max-h-72 overflow-auto">{[`uname: ${diag.r.info.uname_a}`, `arch: ${diag.r.info.arch_raw}`, `host key: ${diag.r.host_key?.fingerprint}`, `/dev nodes: ${(diag.r.info.dev_nodes ?? []).slice(0, 40).join(' ')}`, ...(diag.r.info.unavailable ?? []).map((u: string) => `unavailable: ${u}`)].join('\n')}</pre>}</Modal>}
      {busy && <div className="mt-2"><Spinner label="Running diagnostics…" /></div>}
    </Card>
  )
}
