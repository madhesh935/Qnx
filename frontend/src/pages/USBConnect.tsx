import { Cable, RefreshCw, Search, Usb } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Badge, Banner, Btn, Card, Field, Kv, LoadState, Modal, Page, Tabs, cx } from '../components/ui'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { useApp } from '../stores/app'

const STATUS_MAP: Record<string, string> = { supported: 'supported', supported_with_setup: 'supported_with_adapter', unsupported: 'unsupported', unknown: 'unknown' }

function RegisterModal({ host, onClose }: { host: string; onClose: () => void }) {
  const { loadTargets, setActiveTarget, notify, setPage } = useApp()
  const [f, setF] = useState({ name: `usb-${host}`, username: 'pi', auth_method: 'password', secret: '', key_path: '', board_id: '' })
  const [err, setErr] = useState<string | null>(null)
  const matrix = useAsync(() => api.get<any>('/matrix'), [])
  const save = async () => {
    try {
      const t = await api.post('/targets', { name: f.name, host, port: 22, username: f.username, auth_method: f.auth_method, secret: f.secret || null, key_path: f.auth_method === 'key' ? f.key_path : null,
        expected_arch: 'aarch64le', target_type: 'linux', remote_dir: '/tmp/pocketlink', board_id: f.board_id || null, connection_type: 'usb-ethernet' })
      await loadTargets(); setActiveTarget(t.id); notify('success', 'Device registered. Press Connect to verify SSH and trust its host key.'); onClose(); setPage('terminal')
    } catch (e) { setErr((e as Error).message) }
  }
  return (
    <Modal title={`Register device at ${host}`} onClose={onClose}>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Name"><input className="inp" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Board (optional — the device is identified after connecting)"><select className="inp" value={f.board_id} onChange={(e) => setF({ ...f, board_id: e.target.value })}><option value="">auto-identify</option>{matrix.data?.devices.filter((d: any) => d.category === 'sbc').map((d: any) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
        <Field label="SSH username"><input className="inp mono" value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} /></Field>
        <Field label="Authentication"><select className="inp" value={f.auth_method} onChange={(e) => setF({ ...f, auth_method: e.target.value })}><option value="password">Password</option><option value="key">Private key</option><option value="agent">SSH agent</option></select></Field>
        {f.auth_method === 'key' && <Field label="Key path"><input className="inp mono" value={f.key_path} onChange={(e) => setF({ ...f, key_path: e.target.value })} /></Field>}
        {f.auth_method !== 'agent' && <Field label={f.auth_method === 'key' ? 'Passphrase (optional)' : 'Password'} hint="Stored encrypted; never displayed."><input className="inp" type="password" value={f.secret} onChange={(e) => setF({ ...f, secret: e.target.value })} autoComplete="off" /></Field>}
      </div>
      {err && <div className="mt-3"><Banner kind="error">{err}</Banner></div>}
      <div className="mt-4 flex justify-end gap-2"><Btn onClick={onClose}>Cancel</Btn><Btn primary onClick={save}>Register</Btn></div>
    </Modal>
  )
}

export default function USBConnect() {
  const snap = useAsync(() => api.get<any>('/usb/devices'), [])
  const matrix = useAsync(() => api.get<any>('/matrix'), [])
  const usbTick = useApp((s) => s.usbTick)
  const { notify, setPage } = useApp()
  const [tab, setTab] = useState<'devices' | 'wizard' | 'sharing' | 'matrix'>('devices')
  const [finding, setFinding] = useState<string | null>(null)
  const [found, setFound] = useState<Record<string, any>>({})
  const [reg, setReg] = useState<string | null>(null)
  const [manual, setManual] = useState('')
  const [board, setBoard] = useState('rpi4')
  const wiz = useAsync(() => api.get<any>('/usb/setup/' + board), [board])
  const share = useAsync(() => api.get<any>('/sharing/status'), [])
  const [conn, setConn] = useState('')
  const [confirmShare, setConfirmShare] = useState(false)
  useEffect(() => { if (usbTick) snap.reload() }, [usbTick])

  const find = async (iface?: string) => {
    setFinding(iface ?? '*')
    try { const r = await api.post('/usb/find-targets', { interface: iface ?? null, extra_hosts: manual ? [manual] : [] }); const m: Record<string, any> = {}; r.interfaces.forEach((i: any) => (m[i.interface.name] = i)); setFound({ ...found, ...m }); if (!r.interfaces.length) notify('warn', 'No USB network interface is present on this computer.') }
    catch (e) { notify('error', (e as Error).message) } finally { setFinding(null) }
  }
  const probe = async () => { try { const p = await api.get<any>('/usb/probe?host=' + encodeURIComponent(manual)); notify(p.ssh ? 'success' : 'warn', p.ssh ? `${manual}: SSH server found (${p.banner})` : `${manual}: no SSH server (${p.error ?? 'port open but not SSH'})`); if (p.ssh) setReg(manual) } catch (e) { notify('error', (e as Error).message) } }
  const confirmBoard = async (port: string, b: string, d: any) => { await api.post('/devices/serial/confirm', { port, board_id: b, serial_number: d.serial_number, vid_pid: d.vid ? `${d.vid}:${d.pid}` : null }); notify('success', `${port} confirmed as ${b}`) }
  const devs: any[] = snap.data?.devices ?? []
  const nets = devs.flatMap((d) => d.net_interfaces)
  return (
    <Page title="USB Direct Connect" subtitle="Plug a board in with a USB data cable. PocketLink detects it live, identifies likely boards (never from VID/PID alone) and recommends a way to talk to it — no monitor, Wi-Fi or internet needed once the board is set up."
      actions={<Btn onClick={snap.reload}><RefreshCw size={12} />Rescan</Btn>}>
      <Tabs tabs={[{ id: 'devices', label: `Detected devices (${devs.length})` }, { id: 'wizard', label: 'Gadget-mode setup wizard' }, { id: 'sharing', label: 'Internet sharing (optional)' }, { id: 'matrix', label: 'Capability matrix' }]} value={tab} onChange={setTab} />
      {tab === 'devices' && <>
        <Banner kind="info">Live detection: connecting or disconnecting a device updates this list and raises a notification. Sources: <span className="mono">{snap.data?.sources.usb}</span>{snap.data?.platform === 'Linux' ? ' (sysfs)' : ''}, PySerial, network interfaces.</Banner>
        <LoadState loading={snap.loading && !snap.data} error={snap.error} onRetry={snap.reload} empty={!devs.length} emptyText="No USB or serial devices detected. Connect a board with a data-capable cable (many cables are charge-only) and it will appear here automatically.">
          <div className="grid grid-cols-2 gap-4">
            {devs.map((d) => (
              <Card key={d.key} title={<span className="flex items-center gap-2"><Usb size={13} />{d.name}</span>} actions={<Badge status="success" label="connected" />}>
                <div className="space-y-1 text-xs">
                  <Kv k="Manufacturer" v={d.manufacturer} /><Kv k="USB ID" v={d.vid ? `${d.vid}:${d.pid}` : 'n/a (not USB)'} /><Kv k="Serial number" v={d.serial_number} />
                  <Kv k="Serial ports" v={d.ports.join(', ') || 'none'} /><Kv k="Interfaces" v={d.interface_classes.join(', ') || 'unknown'} />
                  <Kv k="Identification" v={<span className="text-warn">{d.identification}</span>} />
                  {d.probable_boards.length > 0 && <div className="mt-1">{d.probable_boards.map((b: any, i: number) => <div key={i} className="text-mute">• {b.label} <span className="text-[10px]">({b.confidence} confidence — {b.basis})</span></div>)}</div>}
                  {d.ports.length > 0 && <div className="flex items-center gap-2 mt-2"><span className="text-mute">Confirm board:</span>
                    <select className="inp !w-48" defaultValue="" onChange={(e) => confirmBoard(d.ports[0], e.target.value, d)}><option value="">— select —</option>{matrix.data?.devices.filter((x: any) => x.category === 'mcu' || x.id === 'linux_sbc').map((x: any) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></div>}
                  <div className="mt-2 border-t border-ink-600 pt-2"><div className="text-mute mb-1">Connection options</div>
                    {d.connection_options.length === 0 && <div className="text-mute">No usable interface was exposed by this device.</div>}
                    {d.connection_options.map((o: any, i: number) => <div key={i} className={cx('flex gap-2', d.recommended === o.method && o.available ? 'text-accent' : '')}><Badge status={o.available ? 'success' : 'warning'} label={o.available ? 'available' : 'problem'} /><span>{o.label}{d.recommended === o.method && o.available ? '  ← recommended' : ''}<div className="text-mute text-[11px]">{o.detail}</div></span></div>)}</div>
                  <div className="flex gap-2 pt-2">
                    {d.recommended === 'serial' && <Btn primary onClick={() => setPage('serial')}>Open Serial Monitor</Btn>}
                    {d.net_interfaces.map((n: any) => <Btn key={n.name} primary onClick={() => find(n.name)} disabled={finding !== null}><Search size={12} />{finding === n.name ? 'Probing…' : `Find device on ${n.name}`}</Btn>)}
                  </div>
                </div>
              </Card>))}
          </div>
        </LoadState>
        {nets.length > 0 && <Card title="USB network interfaces (host side)">
          <table className="w-full text-xs"><thead><tr><th className="th">Interface</th><th className="th">Protocol</th><th className="th">Link</th><th className="th">Host IPv4</th><th className="th">MAC</th><th className="th">Diagnostics</th></tr></thead><tbody>
            {nets.map((n: any) => { const r = found[n.name]; return (
              <tr key={n.name}><td className="td mono">{n.name}</td><td className="td">{n.protocol ?? 'unknown'}</td><td className="td"><Badge status={n.is_up ? 'success' : 'failed'} label={n.is_up ? 'up' : 'down'} /></td>
                <td className="td mono">{n.ipv4?.map((a: any) => a.address).join(', ') || '—'}</td><td className="td mono text-mute">{n.mac ?? '—'}</td>
                <td className="td">{(r?.diagnostics ?? []).map((x: any, i: number) => <div key={i} className={x.severity === 'error' ? 'text-bad' : x.severity === 'warn' ? 'text-warn' : 'text-mute'}>{x.text}</div>)}</td></tr>) })}
          </tbody></table>
          {Object.values(found).map((r: any) => <div key={r.interface.name} className="mt-3 border-t border-ink-600 pt-3"><div className="text-xs mb-1">Probe of <span className="mono">{r.interface.name}</span>: checked {r.candidates_checked} addresses.</div>
            {r.ssh_hosts.length === 0 ? <Banner kind="warn">No SSH server answered. The device may still be booting, SSH may be disabled, or it uses another address — try the manual field below.</Banner> :
              r.ssh_hosts.map((h: any) => <div key={h.host} className="flex items-center gap-3 text-xs py-1"><Badge status="success" label="SSH found" /><span className="mono">{h.host}</span><span className="text-mute">{h.banner} — {h.reason}</span><Btn primary onClick={() => setReg(h.host)}><Cable size={12} />Register &amp; connect</Btn></div>)}</div>)}
        </Card>}
        <Card title="Connect to a known address"><div className="flex gap-2 items-end max-w-xl"><Field label="IP address or hostname (e.g. raspberrypi.local)"><input className="inp mono" value={manual} onChange={(e) => setManual(e.target.value)} /></Field><Btn onClick={probe} disabled={!manual}>Probe SSH</Btn></div></Card>
      </>}
      {tab === 'wizard' && <Card title="Does my board support USB gadget (virtual Ethernet) mode?">
        <div className="flex gap-3 items-end mb-3"><Field label="Board"><select className="inp !w-72" value={board} onChange={(e) => setBoard(e.target.value)}>{matrix.data?.devices.filter((d: any) => d.category === 'sbc').map((d: any) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
          <Btn onClick={() => setPage('provision')}>Write settings to an SD card →</Btn></div>
        <LoadState loading={wiz.loading} error={wiz.error}>{wiz.data && <>
          <div className="flex items-center gap-2 mb-2"><Badge status={STATUS_MAP[wiz.data.status]} label={wiz.data.status.replace(/_/g, ' ')} /><span className="text-xs text-mute">{wiz.data.board}</span></div>
          <Banner kind={wiz.data.status === 'unsupported' ? 'warn' : 'info'}>{wiz.data.note}</Banner>
          <ol className="list-decimal ml-5 mt-3 space-y-1.5 text-xs">{wiz.data.steps.map((s: string, i: number) => <li key={i}>{s}</li>)}</ol>
          <div className="text-[10px] text-mute mt-3">{wiz.data.basis}. PocketLink cannot configure a device it cannot reach; use the OS Provisioning page to prepare an SD card before first boot.</div></>}</LoadState></Card>}
      {tab === 'sharing' && <Card title="Share this computer's internet with the device (optional)" actions={<Btn onClick={share.reload}><RefreshCw size={12} /></Btn>}>
        <Banner kind="info">Offline USB access never depends on this. Sharing changes this computer's network configuration, needs administrator rights and asks for confirmation.</Banner>
        <LoadState loading={share.loading} error={share.error}>{share.data && <div className="mt-3 space-y-2 text-xs">
          <Kv k="Host internet reachable" v={share.data.host_internet_reachable ? 'yes' : 'no'} /><Kv k="Host DNS working" v={share.data.host_dns_ok ? 'yes' : 'no'} /><Kv k="Default interface" v={share.data.host_default_interface} />
          <Kv k="USB interfaces" v={share.data.usb_interfaces.map((u: any) => `${u.name} (${u.is_up ? 'up' : 'down'})`).join(', ') || 'none present'} /><Kv k="NetworkManager (nmcli)" v={share.data.nmcli_available ? 'available' : 'not installed'} />
          <div className="text-mute mt-2">How to share on {share.data.platform}:</div><ol className="list-decimal ml-5">{share.data.instructions.map((i: string) => <li key={i}>{i}</li>)}</ol>
          {share.data.platform === 'Linux' && <div className="flex gap-2 items-end pt-2"><Field label="NetworkManager connection name of the USB interface"><input className="inp mono" value={conn} onChange={(e) => setConn(e.target.value)} placeholder="Wired connection 2" /></Field>
            <label className="text-xs flex items-center gap-1"><input type="checkbox" checked={confirmShare} onChange={(e) => setConfirmShare(e.target.checked)} />I authorise changing this connection to “shared”</label>
            <Btn disabled={!conn} onClick={async () => { const r = await api.post('/sharing/apply', { connection: conn, confirm: confirmShare }); notify(r.ok ? 'success' : 'error', r.ok ? 'Internet sharing enabled' : (r.error ?? 'failed: ' + JSON.stringify(r.steps?.slice(-1)))) }}>Apply</Btn></div>}
        </div>}</LoadState></Card>}
      {tab === 'matrix' && <Card title="Capability matrix (static reference — not verified on hardware)">
        <LoadState loading={matrix.loading} error={matrix.error}><div className="overflow-auto"><table className="w-full text-xs"><thead><tr><th className="th">Board</th><th className="th">Type</th><th className="th">USB Ethernet gadget</th><th className="th">USB serial</th><th className="th">SSH</th><th className="th">Desktop (VNC)</th><th className="th">GPIO</th></tr></thead><tbody>
          {matrix.data?.devices.map((d: any) => <tr key={d.id}><td className="td font-medium">{d.name}</td><td className="td">{d.category}</td>
            {(['usb_gadget_ethernet', 'usb_serial', 'ssh', 'vnc_desktop'] as const).map((k) => <td key={k} className="td" title={d.connections[k].note}><Badge status={STATUS_MAP[d.connections[k].status]} label={d.connections[k].status.replace(/_/g, ' ')} /></td>)}
            <td className="td" title={d.features.gpio_control.note}><Badge status={STATUS_MAP[d.features.gpio_control.status]} label={d.features.gpio_control.status.replace(/_/g, ' ')} /></td></tr>)}
        </tbody></table></div><div className="text-[10px] text-mute mt-2">Hover a badge for the reason. “supported with setup” means the hardware can do it but the OS must be configured.</div></LoadState></Card>}
      {reg && <RegisterModal host={reg} onClose={() => setReg(null)} />}
    </Page>
  )
}
