import { Plug, Plus, RefreshCw, Trash2, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { Badge, Banner, Btn, Card, Field, Kv, LoadState, Modal, Page } from '../components/ui'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { DeviceDashboard } from '../components/DeviceDashboard'
import { useApp } from '../stores/app'
import type { Target } from '../types'

const BOARDS = [['esp32', 'ESP32'], ['arduino_uno', 'Arduino Uno'], ['arduino_mega', 'Arduino Mega'], ['esp8266', 'ESP8266'], ['rp2040', 'Raspberry Pi Pico'], ['generic_serial', 'Generic serial adapter'], ['other', 'Other / unknown']]
const blank = { name: '', host: '127.0.0.1', port: 22, username: 'root', auth_method: 'password', key_path: '', secret: '', expected_arch: 'x86_64', target_type: 'qnx_qemu', profile_id: null as string | null, remote_dir: '/tmp/pocketlink' }

function TargetForm({ initial, onClose, onSaved }: { initial?: Target; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState<any>(initial ? { ...initial, secret: '' } : blank)
  const [err, setErr] = useState<string | null>(null)
  const set = (k: string, v: any) => setF({ ...f, [k]: v })
  const save = async () => {
    setErr(null)
    try {
      const body = { name: f.name, host: f.host, port: Number(f.port), username: f.username, auth_method: f.auth_method, key_path: f.auth_method === 'key' ? f.key_path || null : null, secret: f.secret || null, expected_arch: f.expected_arch, target_type: f.target_type, profile_id: f.profile_id, remote_dir: f.remote_dir }
      if (initial) await api.put('/targets/' + initial.id, body); else await api.post('/targets', body)
      onSaved(); onClose()
    } catch (e) { setErr((e as Error).message) }
  }
  const pickKey = async () => { const p = await window.pocketlink?.selectFile(); if (p) set('key_path', p) }
  return (
    <Modal title={initial ? `Edit target — ${initial.name}` : 'Register remote target'} onClose={onClose}>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Target name"><input className="inp" value={f.name} onChange={(e) => set('name', e.target.value)} placeholder="qnx-qemu" /></Field>
        <Field label="Target type"><select className="inp" value={f.target_type} onChange={(e) => { const t = e.target.value; setF({ ...f, target_type: t, expected_arch: t === 'qnx_rpi5' ? 'aarch64le' : f.expected_arch, profile_id: t === 'qnx_rpi5' ? 'qnx_raspberry_pi5' : t === 'qnx_qemu' ? 'qnx_x86_64' : f.profile_id }) }}>
          <option value="qnx_qemu">QNX 8.0 x86-64 (QEMU)</option><option value="qnx_rpi5">QNX 8.0 ARM64 (Raspberry Pi 5)</option><option value="qnx_other">QNX (other board)</option><option value="linux">Linux / other SSH host</option></select></Field>
        <Field label="Host / IP"><input className="inp mono" value={f.host} onChange={(e) => set('host', e.target.value)} /></Field>
        <Field label="SSH port"><input className="inp mono" type="number" value={f.port} onChange={(e) => set('port', e.target.value)} /></Field>
        <Field label="Username"><input className="inp mono" value={f.username} onChange={(e) => set('username', e.target.value)} /></Field>
        <Field label="Expected architecture"><select className="inp" value={f.expected_arch} onChange={(e) => set('expected_arch', e.target.value)}><option value="x86_64">x86-64 (gcc_ntox86_64)</option><option value="aarch64le">ARM64 LE (gcc_ntoaarch64le)</option></select></Field>
        <Field label="Authentication"><select className="inp" value={f.auth_method} onChange={(e) => set('auth_method', e.target.value)}><option value="password">Password</option><option value="key">Private key file</option><option value="agent">SSH agent</option></select></Field>
        {f.auth_method === 'key' && <Field label="Private key path"><div className="flex gap-2"><input className="inp mono" value={f.key_path ?? ''} onChange={(e) => set('key_path', e.target.value)} />{window.pocketlink && <Btn onClick={pickKey}>…</Btn>}</div></Field>}
        {f.auth_method !== 'agent' && <Field label={f.auth_method === 'key' ? 'Key passphrase (optional)' : 'Password'} hint={initial?.has_secret ? 'A secret is stored (encrypted). Leave empty to keep it.' : 'Stored encrypted; never displayed again.'}><input className="inp" type="password" value={f.secret} onChange={(e) => set('secret', e.target.value)} autoComplete="off" /></Field>}
        <Field label="Remote working directory" hint="Must be writable on the target."><input className="inp mono" value={f.remote_dir} onChange={(e) => set('remote_dir', e.target.value)} /></Field>
      </div>
      {err && <div className="mt-3"><Banner kind="error">{err}</Banner></div>}
      <div className="mt-4 flex justify-end gap-2"><Btn onClick={onClose}>Cancel</Btn><Btn primary onClick={save}>Save target</Btn></div>
    </Modal>
  )
}

function TestResult({ r }: { r: any }) {
  const i = r.info ?? {}
  return (
    <div className="space-y-2 text-xs">
      <div className="flex gap-2 items-center"><Badge status={r.reachable ? 'success' : 'failed'} label={r.reachable ? 'TCP reachable' : 'unreachable'} /><Badge status={r.authenticated ? 'success' : 'failed'} label={r.authenticated ? 'authenticated' : 'not authenticated'} />
        {r.authenticated && <Badge status={i.is_qnx ? 'success' : 'warning'} label={i.is_qnx ? 'QNX identified' : 'NOT QNX'} />}<span className="text-mute ml-auto">{r.tested_at}</span></div>
      {r.error && <Banner kind="error" title="Connection test failed">{r.error}{r.hint && <div className="mt-1 text-mute">{r.hint}</div>}</Banner>}
      {r.warning && <Banner kind="warn">{r.warning}</Banner>}
      {r.host_key && <Kv k="Host key" v={`${r.host_key.type ?? ''} ${r.host_key.fingerprint ?? ''}${r.host_key.expected ? ' (expected ' + r.host_key.expected + ', got ' + r.host_key.received + ')' : ''}`} />}
      {r.authenticated && <>
        <Kv k="OS (uname -s)" v={i.os_name} /><Kv k="Release (uname -r)" v={i.os_release} /><Kv k="QNX version" v={i.qnx_version} /><Kv k="Machine (uname -m)" v={i.arch_raw} />
        <Kv k="Mapped architecture" v={i.arch_mapped ? `${i.arch_mapped}${i.arch_matches_expected === false ? '  ⚠ differs from expected' : i.arch_matches_expected ? '  ✓ matches expected' : ''}` : null} />
        {i.arch_note && <div className="text-mute ml-[172px]">{i.arch_note}</div>}
        <Kv k="uname -a" v={i.uname_a} />
        <Kv k="pidin info" v={i.pidin_info ? <pre className="whitespace-pre-wrap">{i.pidin_info.split('\n').slice(0, 6).join('\n')}</pre> : null} />
        <Kv k="/dev nodes" v={i.dev_nodes?.length ? i.dev_nodes.slice(0, 30).join(' ') : null} />
        {i.unavailable?.length > 0 && <div className="text-mute">Unavailable: {i.unavailable.join(' · ')}</div>}
      </>}
    </div>
  )
}

export default function DeviceManager() {
  const { loadTargets, notify, targets, setActiveTarget } = useApp()
  const ports = useAsync(() => api.get<any>('/devices/serial'), [])
  const [form, setForm] = useState<{ edit?: Target } | null>(null)
  const [busy, setBusy] = useState<number | null>(null)
  const [hk, setHk] = useState<{ t: Target; r: any } | null>(null)
  const [sel, setSel] = useState<number | null>(null)
  const selT = targets.find((t) => t.id === sel)

  const test = async (t: Target, accept = false) => {
    setBusy(t.id); setActiveTarget(t.id); setSel(t.id)
    try {
      const r = await api.post('/targets/' + t.id + '/test', { accept_host_key: accept })
      if (r.host_key_status === 'unknown_needs_confirmation') setHk({ t, r })
      else if (r.authenticated) notify(r.info?.is_qnx ? 'success' : 'warn', `${t.name}: authenticated — ${r.info?.is_qnx ? 'QNX identified' : 'remote OS is NOT QNX'}`)
      else notify('error', `${t.name}: ${r.error}`)
      await loadTargets()
    } catch (e) { notify('error', (e as Error).message) } finally { setBusy(null) }
  }
  const del = async (t: Target) => { if (confirm(`Delete target "${t.name}"?`)) { await api.del('/targets/' + t.id); loadTargets() } }
  const confirmBoard = async (p: any, board: string) => { if (!board) return; await api.post('/devices/serial/confirm', { port: p.port, board_id: board, serial_number: p.serial_number, vid_pid: p.vid ? `${p.vid}:${p.pid}` : null }); notify('success', `${p.port} confirmed as ${board}`); ports.reload() }

  return (
    <Page title="Device Manager" subtitle="All registered and connected devices — Raspberry Pi, Linux boards, QNX targets, ESP32/Arduino and other serial devices. Nothing is assumed: values that cannot be retrieved are shown as unavailable."
      actions={<Btn primary onClick={() => setForm({})}><Plus size={12} />Register target</Btn>}>
      <DeviceDashboard />
      <Card title="Remote targets (SSH)">
        <LoadState loading={false} error={null} empty={targets.length === 0} emptyText="No targets registered. Register a QNX target (QEMU or Raspberry Pi 5). SSH is not enabled in every QNX image — if yours has no sshd use manual deployment in Build & Deploy.">
          <table className="w-full text-xs"><thead><tr><th className="th">Name</th><th className="th">Address</th><th className="th">Type</th><th className="th">Arch</th><th className="th">Host key</th><th className="th">Last test</th><th className="th" /></tr></thead><tbody>
            {targets.map((t) => (
              <tr key={t.id} className={sel === t.id ? 'bg-ink-700/50' : ''} onClick={() => setSel(t.id)}>
                <td className="td font-medium">{t.name}</td><td className="td mono">{t.username}@{t.host}:{t.port}</td><td className="td">{t.target_type}</td><td className="td mono">{t.expected_arch}</td>
                <td className="td mono text-mute">{t.host_key_fingerprint ? <span title={t.host_key_fingerprint}><ShieldCheck size={12} className="inline text-ok mr-1" />pinned</span> : 'not pinned'}</td>
                <td className="td">{t.last_test ? <Badge status={t.last_test.authenticated ? (t.last_test.info?.is_qnx ? 'success' : 'warning') : 'failed'} label={t.last_test.authenticated ? (t.last_test.info?.is_qnx ? 'QNX ok' : 'not QNX') : 'failed'} /> : <span className="text-mute">untested</span>}</td>
                <td className="td whitespace-nowrap text-right space-x-1">
                  <Btn primary disabled={busy === t.id} onClick={() => test(t)}><Plug size={12} />{busy === t.id ? 'Testing…' : 'Test connection'}</Btn>
                  <Btn onClick={() => setForm({ edit: t })}>Edit</Btn><Btn danger onClick={() => del(t)}><Trash2 size={12} /></Btn></td></tr>))}
          </tbody></table>
        </LoadState>
        {selT?.last_test && <div className="mt-3 border-t border-ink-600 pt-3"><div className="text-[11px] uppercase text-mute mb-2">Last test — {selT.name}</div><TestResult r={selT.last_test} />
          {selT.host_key_fingerprint && <Btn className="mt-2" onClick={async () => { await api.post(`/targets/${selT.id}/forget-host-key`); loadTargets() }}>Forget pinned host key</Btn>}</div>}
      </Card>

      <Card title="USB serial devices" actions={<Btn onClick={ports.reload}><RefreshCw size={12} />Rescan</Btn>}>
        <Banner kind="info">Board family is only a <b>probable</b> match from USB VID/PID — many boards share the same USB-serial bridge chip. Confirm the real board manually; confirmation is stored.</Banner>
        <div className="mt-3"><LoadState loading={ports.loading} error={ports.error} onRetry={ports.reload} empty={!ports.data?.ports.length} emptyText="No serial ports detected on this machine. Connect a board by USB and rescan (on Linux your user may need to be in the 'dialout' group).">
          <table className="w-full text-xs"><thead><tr><th className="th">Port</th><th className="th">Description</th><th className="th">Manufacturer</th><th className="th">VID:PID</th><th className="th">Serial #</th><th className="th">Status</th><th className="th">Probable board</th><th className="th">Confirm board</th></tr></thead><tbody>
            {ports.data?.ports.map((p: any) => (
              <tr key={p.port}><td className="td mono">{p.port}</td><td className="td">{p.description ?? <span className="text-mute">unavailable</span>}</td><td className="td">{p.manufacturer ?? <span className="text-mute">unavailable</span>}</td>
                <td className="td mono">{p.vid ? `${p.vid}:${p.pid}` : <span className="text-mute">n/a (not USB)</span>}</td><td className="td mono">{p.serial_number ?? <span className="text-mute">unavailable</span>}</td>
                <td className="td"><Badge status={p.status === 'available' ? 'success' : p.status === 'busy' ? 'warning' : 'failed'} label={p.status.replace('_', ' ')} /></td>
                <td className="td">{p.probable_boards.length ? p.probable_boards.map((b: any) => <div key={b.board_id}>{b.label} <span className="text-mute">(low confidence)</span></div>) : <span className="text-mute">unknown</span>}</td>
                <td className="td"><select className="inp" value={p.confirmed_board ?? ''} onChange={(e) => confirmBoard(p, e.target.value)}><option value="">— select —</option>{BOARDS.map(([id, l]) => <option key={id} value={id}>{l}</option>)}</select></td></tr>))}
          </tbody></table></LoadState></div>
      </Card>

      {form && <TargetForm initial={form.edit} onClose={() => setForm(null)} onSaved={loadTargets} />}
      {hk && <Modal title="Trust this host key?" onClose={() => setHk(null)}>
        <p className="text-xs mb-2">First connection to <span className="mono">{hk.t.host}:{hk.t.port}</span>. Verify the fingerprint matches the target (e.g. from its console: <span className="mono">ssh-keygen -lf /etc/ssh/ssh_host_*_key.pub</span>) before trusting.</p>
        <div className="mono text-xs card p-2 mb-3 break-all">{hk.r.host_key.type} {hk.r.host_key.fingerprint}</div>
        <div className="flex justify-end gap-2"><Btn onClick={() => setHk(null)}>Cancel</Btn><Btn primary onClick={() => { const t = hk.t; setHk(null); test(t, true) }}>Trust and connect</Btn></div></Modal>}
    </Page>
  )
}
