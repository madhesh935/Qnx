import { Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import { DeviceBar, useActiveDevice } from '../components/DeviceBar'
import { Badge, Banner, Btn, Card, Field, LoadState, Modal, Page, Tabs } from '../components/ui'
import { api } from '../services/api'
import { useApp } from '../stores/app'

export default function PackageManager() {
  const { target, connected } = useActiveDevice()
  const { notify } = useApp()
  const [tab, setTab] = useState<'pkgs' | 'svc'>('pkgs')
  const [inst, setInst] = useState<any>(null)
  const [filter, setFilter] = useState('')
  const [q, setQ] = useState('')
  const [results, setResults] = useState<any>(null)
  const [svc, setSvc] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [op, setOp] = useState<null | { kind: 'pkg' | 'svc'; op: string; names: string[] }>(null)
  const [ack, setAck] = useState(false)
  const [pw, setPw] = useState('')
  const [out, setOut] = useState<any>(null)
  const [logs, setLogs] = useState<any>(null)
  const tid = target?.id
  const isRoot = target?.username === 'root'

  const load = async () => {
    if (!tid) return
    setErr(null); setBusy(true)
    try { if (tab === 'pkgs') setInst(await api.get(`/packages/${tid}/installed`)); else setSvc(await api.get(`/services/${tid}`)) } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  useEffect(() => { setInst(null); setSvc(null); setResults(null); setOut(null); if (connected) load() }, [tid, connected, tab])
  const search = async () => { try { setResults(await api.get(`/packages/${tid}/search?q=${encodeURIComponent(q)}`)) } catch (e) { notify('error', (e as Error).message) } }
  const run = async () => {
    if (!op || !tid) return
    setBusy(true); setOut(null)
    try {
      const r = op.kind === 'pkg' ? await api.post(`/packages/${tid}/op`, { op: op.op, packages: op.names, confirm: ack, sudo_password: pw || null }) : await api.post(`/services/${tid}/action`, { name: op.names[0], action: op.op, confirm: ack, sudo_password: pw || null })
      setOut(r); setPw(''); notify(r.success ? 'success' : 'error', `${op.op} ${op.names.join(', ')}: ${r.success ? 'ok' : 'failed (exit ' + r.exit_code + ')'}`); setOp(null); setAck(false); load()
    } catch (e) { notify('error', (e as Error).message) } finally { setBusy(false) }
  }
  const showLogs = async (u: string) => { try { setLogs(await api.get(`/services/${tid}/logs?name=${encodeURIComponent(u)}&lines=200`)) } catch (e) { notify('error', (e as Error).message) } }
  const rows = (inst?.packages ?? []).filter((p: any) => p.name.includes(filter)).slice(0, 400)
  const installedNames = new Set((inst?.packages ?? []).map((p: any) => p.name))
  return (
    <Page title="Package & Service Manager" subtitle="Uses the device's own package manager and systemd. Nothing is installed or changed without your explicit approval; privileged operations show the full command output.">
      <DeviceBar />
      {!connected && <Banner kind="info">Connect to a Linux device. QNX targets and microcontrollers are not managed here.</Banner>}
      {connected && <Tabs tabs={[{ id: 'pkgs', label: 'Packages' }, { id: 'svc', label: 'Services' }]} value={tab} onChange={setTab} />}
      {err && <Banner kind="error">{err}</Banner>}
      {connected && tab === 'pkgs' && <div className="grid grid-cols-2 gap-4">
        <Card title={`Installed packages${inst ? ` — ${inst.manager} (${inst.count})` : ''}`} actions={<input className="inp !w-40" placeholder="filter" value={filter} onChange={(e) => setFilter(e.target.value)} />} bodyClass="!p-0 max-h-[460px] overflow-auto">
          <LoadState loading={busy && !inst} error={null} empty={!!inst && rows.length === 0} emptyText="No matching packages.">
            <table className="w-full text-xs"><tbody>{rows.map((p: any) => <tr key={p.name}><td className="td mono">{p.name}</td><td className="td mono text-mute">{p.version}</td><td className="td text-right"><Btn danger onClick={() => { setAck(false); setOp({ kind: 'pkg', op: 'remove', names: [p.name] }) }}>Remove</Btn></td></tr>)}</tbody></table></LoadState></Card>
        <Card title="Search available packages" actions={<Btn onClick={search} disabled={q.length < 2}><Search size={12} />Search</Btn>} bodyClass="max-h-[460px] overflow-auto">
          <input className="inp mb-2" placeholder="package name or keyword" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && q.length > 1 && search()} />
          {results && (results.results.length === 0 ? <div className="text-xs text-mute">No results.{results.stderr && ` ${results.stderr}`}</div> :
            <table className="w-full text-xs"><tbody>{results.results.map((l: string) => { const name = l.split(/\s+-\s+|\s+/)[0]; return <tr key={l}><td className="td mono break-all">{l}</td><td className="td text-right">{installedNames.has(name) ? <Badge status="success" label="installed" /> : <Btn primary onClick={() => { setAck(false); setOp({ kind: 'pkg', op: 'install', names: [name] }) }}>Install</Btn>}</td></tr> })}</tbody></table>)}</Card>
      </div>}
      {connected && tab === 'svc' && <Card title={`Services${svc?.services ? ` (${svc.services.length})` : ''}`} actions={<Btn onClick={load}>Refresh</Btn>} bodyClass="!p-0 max-h-[520px] overflow-auto">
        <LoadState loading={busy && !svc} error={null}>{svc && (!svc.systemd ? <div className="p-4"><Banner kind="warn" title="systemd is not available on this device">{svc.detail}</Banner></div> :
          <table className="w-full text-xs"><thead><tr><th className="th">Unit</th><th className="th">State</th><th className="th">Description</th><th className="th" /></tr></thead><tbody>
            {svc.services.map((s: any) => <tr key={s.unit}><td className="td mono">{s.unit}</td><td className="td"><Badge status={s.active === 'active' ? 'success' : s.active === 'failed' ? 'failed' : 'unknown'} label={`${s.active}/${s.sub}`} /></td><td className="td text-mute">{s.description}</td>
              <td className="td text-right whitespace-nowrap space-x-1">{(['start', 'stop', 'restart'] as const).map((a) => <Btn key={a} onClick={() => { setAck(false); setOp({ kind: 'svc', op: a, names: [s.unit] }) }}>{a}</Btn>)}<Btn onClick={() => showLogs(s.unit)}>logs</Btn></td></tr>)}</tbody></table>)}</LoadState></Card>}
      {out && <Card title={`Result — ${out.success ? 'success' : 'FAILED'} (exit ${out.exit_code})`}>{out.command && <div className="mono text-[11px] text-mute mb-1">$ {out.command}</div>}<pre className="mono text-[11.5px] bg-ink-950 p-2 rounded max-h-72 overflow-auto whitespace-pre-wrap">{out.output || '(no output)'}</pre></Card>}
      {op && <Modal title={`Approve: ${op.op} ${op.names.join(', ')}`} onClose={() => setOp(null)}>
        <Banner kind="warn" title="This changes the device">{op.kind === 'pkg' ? `${op.op === 'install' ? 'Installs' : 'Removes'} ${op.names.join(', ')} with the device's package manager as a privileged operation.` : `Runs systemctl ${op.op} ${op.names[0]} as a privileged operation.`}</Banner>
        <label className="flex items-center gap-2 text-xs mt-3"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />I approve this operation</label>
        {!isRoot && <div className="mt-3"><Field label={`sudo password for ${target?.username}`} hint="Used once, sent only over SSH, never stored or logged. Leave empty if the account has passwordless sudo."><input className="inp" type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="off" /></Field></div>}
        <div className="mt-4 flex justify-end gap-2"><Btn onClick={() => setOp(null)}>Cancel</Btn><Btn primary disabled={!ack || busy} onClick={run}>{busy ? 'Running…' : 'Run'}</Btn></div></Modal>}
      {logs && <Modal title={`Journal — ${logs.unit}`} onClose={() => setLogs(null)} wide><pre className="mono text-[11px] bg-ink-950 p-2 rounded max-h-[60vh] overflow-auto whitespace-pre-wrap">{logs.log}</pre>{logs.note && <div className="text-xs text-warn mt-2">{logs.note}</div>}</Modal>}
    </Page>
  )
}
