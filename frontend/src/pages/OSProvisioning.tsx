import { useState } from 'react'
import { Badge, Banner, Btn, Card, Field, LoadState, Page, Tabs } from '../components/ui'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { useApp } from '../stores/app'

const human = (n: number | null) => (n == null ? '—' : n > 1e9 ? (n / 1e9).toFixed(1) + ' GB' : (n / 1e6).toFixed(0) + ' MB')

export default function OSProvisioning() {
  const { notify } = useApp()
  const matrix = useAsync(() => api.get<any>('/matrix'), [])
  const imager = useAsync(() => api.get<any>('/provision/imager'), [])
  const disks = useAsync(() => api.get<any>('/provision/disks'), [])
  const [tab, setTab] = useState<'config' | 'image'>('config')
  const [f, setF] = useState({ board_id: 'rpi4', hostname: 'pocketpi', username: 'dev', password: '', timezone: 'Europe/London', locale: 'en_GB', keyboard: 'gb', wifi_ssid: '', wifi_password: '', wifi_country: 'GB', usb_gadget: true, boot_dir: '' })
  const [pv, setPv] = useState<any>(null)
  const [res, setRes] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const [ack, setAck] = useState(false)
  const [img, setImg] = useState({ path: '', sha256: '' })
  const [imgRes, setImgRes] = useState<any>(null)
  const set = (k: string, v: any) => setF({ ...f, [k]: v })
  const body = () => ({ ...f, wifi_ssid: f.wifi_ssid || null, wifi_password: f.wifi_password || null, wifi_country: f.wifi_ssid ? f.wifi_country : null, boot_dir: f.boot_dir || null })
  const preview = async () => { setErr(null); setRes(null); try { setPv(await api.post('/provision/preview', body())) } catch (e) { setErr((e as Error).message); setPv(null) } }
  const apply = async () => { setErr(null); try { setRes(await api.post('/provision/apply', { ...body(), confirm: ack })); setF({ ...f, password: '', wifi_password: '' }); notify('success', 'Boot partition configured') } catch (e) { setErr((e as Error).message) } }
  const validate = async () => { try { setImgRes(await api.post('/provision/validate-image', { path: img.path, sha256: img.sha256 || null })) } catch (e) { notify('error', (e as Error).message) } }
  const launch = async () => { const r = await api.post('/provision/imager/launch'); notify(r.launched ? 'success' : 'warn', r.launched ? 'Raspberry Pi Imager started' : (r.install_hint ?? 'Imager not installed')) }
  return (
    <Page title="OS Provisioning" subtitle="Prepare a Raspberry Pi SD card for headless use: hostname, user, SSH, locale, Wi-Fi and (where the board supports it) USB gadget mode. Flashing itself is delegated to the official Raspberry Pi Imager.">
      <Tabs tabs={[{ id: 'config', label: '1 · Headless configuration' }, { id: 'image', label: '2 · Image & flashing' }]} value={tab} onChange={setTab} />
      {tab === 'config' && <div className="grid grid-cols-2 gap-4">
        <Card title="Settings">
          <div className="grid grid-cols-2 gap-3">
            <Field label="Board"><select className="inp" value={f.board_id} onChange={(e) => set('board_id', e.target.value)}>{matrix.data?.devices.filter((d: any) => d.id.startsWith('rpi') && d.id !== 'rpi_pico').map((d: any) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></Field>
            <Field label="Hostname"><input className="inp mono" value={f.hostname} onChange={(e) => set('hostname', e.target.value)} /></Field>
            <Field label="Username"><input className="inp mono" value={f.username} onChange={(e) => set('username', e.target.value)} /></Field>
            <Field label="Password (min 8)" hint="Only a salted SHA-512 hash is written to the card; the password is never stored or logged."><input className="inp" type="password" value={f.password} onChange={(e) => set('password', e.target.value)} autoComplete="new-password" /></Field>
            <Field label="Timezone"><input className="inp mono" value={f.timezone} onChange={(e) => set('timezone', e.target.value)} /></Field><Field label="Locale"><input className="inp mono" value={f.locale} onChange={(e) => set('locale', e.target.value)} /></Field>
            <Field label="Keyboard layout"><input className="inp mono" value={f.keyboard} onChange={(e) => set('keyboard', e.target.value)} /></Field>
            <label className="flex items-center gap-2 text-xs pt-5"><input type="checkbox" checked={f.usb_gadget} onChange={(e) => set('usb_gadget', e.target.checked)} />Enable USB gadget (Ethernet) mode</label>
          </div>
          <div className="mt-3 border-t border-ink-600 pt-3"><div className="text-xs text-mute mb-2">Wi-Fi (optional)</div>
            <div className="grid grid-cols-3 gap-3"><Field label="SSID"><input className="inp" value={f.wifi_ssid} onChange={(e) => set('wifi_ssid', e.target.value)} /></Field><Field label="Passphrase"><input className="inp" type="password" value={f.wifi_password} onChange={(e) => set('wifi_password', e.target.value)} autoComplete="off" /></Field><Field label="Country"><input className="inp mono" value={f.wifi_country} onChange={(e) => set('wifi_country', e.target.value.toUpperCase())} maxLength={2} /></Field></div></div>
          <div className="mt-3 flex gap-2"><Btn onClick={preview}>Preview changes</Btn></div>
          {err && <div className="mt-3"><Banner kind="error">{err}</Banner></div>}
        </Card>
        <div className="space-y-4">
          {pv && <Card title="What will be written">
            <div className="space-y-2 text-xs"><div><span className="text-mute">Files:</span> <span className="mono">{Object.keys(pv.files).join(', ')}</span></div>
              {pv.config_txt_additions.length > 0 && <div><span className="text-mute">config.txt +</span> <span className="mono">{pv.config_txt_additions.join('  ')}</span></div>}<div><span className="text-mute">cmdline.txt +</span> <span className="mono break-all">{pv.cmdline_additions.join(' ')}</span></div>
              {pv.warnings.map((w: string) => <Banner key={w} kind="warn">{w}</Banner>)}
              <details><summary className="cursor-pointer text-mute">first-boot script</summary><pre className="mono text-[11px] bg-ink-950 p-2 rounded mt-1 overflow-auto max-h-48">{pv.files['pocketlink-firstboot.sh']}</pre></details>
              <div className="text-mute">Remote desktop:</div><ul className="list-disc ml-5">{pv.remote_desktop_guidance.map((g: string) => <li key={g}>{g}</li>)}</ul></div></Card>}
          <Card title="Write to an SD card's boot partition">
            <div className="space-y-3 text-xs"><Banner kind="info">Flash the OS first (step 2), keep the card in this computer, then select its <b>boot</b> partition (“bootfs”). PocketLink verifies it contains cmdline.txt and config.txt, backs up what it changes, and refuses anything else.</Banner>
              <Field label="Boot partition folder"><input className="inp mono" placeholder="/media/you/bootfs   or   E:\" value={f.boot_dir} onChange={(e) => set('boot_dir', e.target.value)} /></Field>
              <label className="flex items-center gap-2"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />I confirm: write these settings to <span className="mono">{f.boot_dir || '…'}</span></label>
              <Btn primary onClick={apply} disabled={!f.boot_dir || !ack || !f.password}>Write settings</Btn>
              {res && <Banner kind="ok" title="Done">Written: {res.written.join(', ')}. Backups: {res.backups.join(', ')}.<ol className="list-decimal ml-4 mt-1">{res.next_steps.map((s: string) => <li key={s}>{s}</li>)}</ol></Banner>}</div></Card>
        </div>
      </div>}
      {tab === 'image' && <div className="grid grid-cols-2 gap-4">
        <Card title="Validate an OS image"><div className="space-y-3 text-xs"><Field label="Image file (.img, .img.xz, .img.gz, .zip)"><input className="inp mono" value={img.path} onChange={(e) => setImg({ ...img, path: e.target.value })} /></Field><Field label="Expected SHA-256 (optional)"><input className="inp mono" value={img.sha256} onChange={(e) => setImg({ ...img, sha256: e.target.value })} /></Field>
          <Btn primary onClick={validate} disabled={!img.path}>Validate</Btn>
          {imgRes && <Banner kind={imgRes.ok ? 'ok' : 'error'} title={imgRes.ok ? 'Image looks valid' : 'Problem with image'}><div className="mono break-all">format: {imgRes.format ?? '—'} · size: {human(imgRes.size_bytes)} · sha256: {imgRes.sha256}</div>{imgRes.checksum_match != null && <div>checksum {imgRes.checksum_match ? 'matches' : 'DOES NOT match'}</div>}{imgRes.error && <div>{imgRes.error}</div>}{imgRes.note && <div className="text-mute">{imgRes.note}</div>}</Banner>}
          <div className="text-[10px] text-mute">QNX images and SDKs are proprietary and are not provided or redistributed by PocketLink — bring your own authorised image.</div></div></Card>
        <Card title="Flash with the official Raspberry Pi Imager"><div className="space-y-3 text-xs">
          <Banner kind="info" title="Why PocketLink does not write disks itself">A raw disk writer that picks the wrong drive destroys data, and it cannot be tested safely without sacrificial hardware. The official Imager does this reliably, so PocketLink hands off to it and helps you pick the right drive below.</Banner>
          <LoadState loading={imager.loading} error={imager.error}>{imager.data && <div className="flex items-center gap-2"><Badge status={imager.data.installed ? 'success' : 'failed'} label={imager.data.installed ? 'Imager installed' : 'Imager not installed'} />{imager.data.installed ? <Btn primary onClick={launch}>Launch Raspberry Pi Imager</Btn> : <span className="text-mute">{imager.data.install_hint}</span>}</div>}</LoadState></div></Card>
        <Card title="Storage devices on this computer" className="col-span-2" actions={<Btn onClick={disks.reload}>Rescan</Btn>}><LoadState loading={disks.loading} error={disks.error} empty={!disks.data?.disks.length} emptyText="No disks enumerated.">
          <table className="w-full text-xs"><thead><tr><th className="th">Device</th><th className="th">Model</th><th className="th">Size</th><th className="th">Bus</th><th className="th">Mounted</th><th className="th">Status</th></tr></thead><tbody>
            {disks.data?.disks.map((d: any) => <tr key={d.path}><td className="td mono">{d.path}</td><td className="td">{d.model ?? '—'}</td><td className="td">{human(d.size_bytes)}</td><td className="td">{d.transport ?? '—'}</td><td className="td mono text-mute">{d.mountpoints.join(' ') || '—'}</td><td className="td">{d.system_disk ? <Badge status="failed" label="system disk — excluded" /> : d.candidate ? <Badge status="success" label="removable candidate" /> : <Badge status="unknown" label="not a candidate" />}</td></tr>)}</tbody></table>
          <div className="text-[10px] text-mute mt-2">{disks.data?.note} Enumeration verified on: {disks.data?.verified_on}.</div></LoadState></Card>
      </div>}
    </Page>
  )
}
