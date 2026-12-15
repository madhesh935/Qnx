import { Cpu, FlaskConical, FolderPlus, Hammer, MonitorSmartphone, RefreshCw, Timer, Usb } from 'lucide-react'
import { useMemo } from 'react'
import { Badge, Btn, Card, LoadState, Page, Prov, cx } from '../components/ui'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { useApp, type PageId } from '../stores/app'

function Tile({ label, ok, value, sub, onClick }: { label: string; ok: boolean | null; value: string; sub?: string; onClick?: () => void }) {
  return (
    <button onClick={onClick} className="card px-4 py-3 text-left hover:border-accent-dim transition-colors min-w-0">
      <div className="flex items-center gap-2 text-[11px] uppercase tracking-wider text-mute">
        <span className={cx('w-2 h-2 rounded-full', ok === null ? 'bg-ink-500' : ok ? 'bg-ok' : 'bg-bad')} />{label}
      </div>
      <div className="mt-1.5 text-sm text-slate-100 truncate">{value}</div>
      {sub && <div className="text-[11px] text-mute truncate">{sub}</div>}
    </button>
  )
}

function Action({ icon: Icon, label, page }: { icon: any; label: string; page: PageId }) {
  const setPage = useApp((s) => s.setPage)
  return <Btn onClick={() => setPage(page)}><Icon size={13} />{label}</Btn>
}

type Item = { key: string; when: string; what: string; status: string; prov?: string; page: PageId }

export default function Overview() {
  const { env, refreshEnv, projects, targets, activeTargetId, setPage, notify } = useApp()
  const builds = useAsync(() => api.get<any[]>('/builds'), [])
  const execs = useAsync(() => api.get<any[]>('/executions'), [])
  const rts = useAsync(() => api.get<any[]>('/realtime/runs'), [])
  const flashes = useAsync(() => api.get<any[]>('/flashes'), [])
  const ports = useAsync(() => api.get<any>('/devices/serial?probe=false'), [])
  const vlab = useAsync(() => api.get<any>('/vlab/status'), [])

  const refresh = async () => {
    await refreshEnv(); builds.reload(); execs.reload(); rts.reload(); flashes.reload(); ports.reload(); vlab.reload()
    notify('info', 'Status refreshed')
  }

  const qnx = env?.toolchains?.qnx
  const target = targets.find((t) => t.id === activeTargetId)
  const lt = target?.last_test
  const targetOk = lt?.authenticated === true && lt?.info?.is_qnx === true
  const usb = (ports.data?.ports ?? []).filter((p: any) => p.is_usb)
  const qemuOk = !!(vlab.data?.qemu?.x86_64 || vlab.data?.qemu?.aarch64le)

  // Things that actually need the user's attention (nothing is listed when everything is fine).
  const attention: { text: string; page: PageId }[] = []
  if (env && !qnx?.found) attention.push({ text: 'QNX SDP 8.0 was not found. QNX builds will fail until it is installed and its folder is set in Settings.', page: 'settings' })
  if (env && qnx?.found && !Object.values<any>(qnx.arches).some((a) => a.installed)) attention.push({ text: 'The SDP is installed but no supported compiler variant (x86_64 / aarch64le) was found.', page: 'settings' })
  if (vlab.data && !qemuOk) attention.push({ text: 'QEMU was not found, so the Virtual Lab cannot start a virtual QNX target.', page: 'vlab' })
  if (target && lt && !lt.authenticated) attention.push({ text: `Target "${target.name}" could not be reached: ${lt.error ?? 'connection test failed'}.`, page: 'devices' })
  if (!targets.length) attention.push({ text: 'No target is registered yet. Add a QNX target in Device Manager to deploy and run programs.', page: 'devices' })

  const recent: Item[] = useMemo(() => {
    const out: Item[] = []
    builds.data?.forEach((b) => out.push({ key: 'b' + b.id, when: b.created_at, what: `Build #${b.id} · ${b.toolchain}${b.arch ? '/' + b.arch : ''}`, status: b.status, prov: b.toolchain === 'qnx' ? 'toolchain' : undefined, page: 'build' }))
    execs.data?.forEach((e) => out.push({ key: 'e' + e.id, when: e.created_at, what: `Run on ${e.data?.target ?? 'target'} #${e.id}`, status: e.status, prov: e.provenance, page: 'build' }))
    flashes.data?.forEach((f) => out.push({ key: 'f' + f.id, when: f.created_at, what: `Flash ${f.data?.port ?? ''} #${f.id}`, status: f.status, prov: f.provenance, page: 'build' }))
    rts.data?.forEach((r) => out.push({ key: 'r' + r.id, when: r.created_at, what: `Latency run #${r.id}`, status: r.status, prov: r.provenance, page: 'realtime' }))
    return out.sort((a, b) => (a.when < b.when ? 1 : -1)).slice(0, 8)
  }, [builds.data, execs.data, flashes.data, rts.data])

  const loading = builds.loading || execs.loading || rts.loading
  return (
    <Page title="Overview" subtitle="Where things stand right now. Everything shown is read from this machine and your devices."
      actions={<Btn onClick={refresh}><RefreshCw size={12} />Refresh</Btn>}>

      <div className="grid grid-cols-4 gap-3">
        <Tile label="QNX SDP" ok={env ? !!qnx?.found : null}
          value={!env ? 'Checking…' : qnx?.found ? `Version ${qnx.sdp_version ?? '8.x'}` : 'Not installed'}
          sub={!env ? 'Checking…' : qnx?.found ? Object.values<any>(qnx.arches).filter((a) => a.installed).map((a) => a.label).join(' · ') || 'no compiler variants' : 'Set the folder in Settings'}
          onClick={() => setPage('settings')} />
        <Tile label="QNX target" ok={target ? targetOk : null}
          value={target ? target.name : 'None registered'}
          sub={target ? (targetOk ? `connected · QNX ${lt.info.qnx_version ?? ''}`.trim() : lt ? 'not connected' : 'not tested yet') : 'Add one in Device Manager'}
          onClick={() => setPage('devices')} />
        <Tile label="USB boards" ok={ports.data ? usb.length > 0 : null}
          value={usb.length ? `${usb.length} connected` : ports.data ? 'None connected' : '…'}
          sub={usb.map((p: any) => (p.description ?? p.port).replace(/\s*\(COM\d+\)/, '')).join(' · ') || 'Plug in an Arduino or ESP32'}
          onClick={() => setPage('usb')} />
        <Tile label="Virtual Lab" ok={vlab.data ? qemuOk : null}
          value={vlab.data ? (vlab.data.running ? 'VM running' : qemuOk ? 'QEMU ready' : 'QEMU missing') : '…'}
          sub={vlab.data?.running ? `SSH on host port ${vlab.data.ssh_host_port}` : qemuOk ? 'No VM started from here' : 'Install QEMU'}
          onClick={() => setPage('vlab')} />
      </div>

      {attention.length > 0 && (
        <Card title="Needs attention" bodyClass="!p-0">
          <ul>{attention.map((a, i) => (
            <li key={i} className="flex items-center gap-3 px-3 py-2 border-b border-ink-700 last:border-0 text-xs">
              <span className="w-1.5 h-1.5 rounded-full bg-warn shrink-0" /><span className="flex-1 text-slate-300">{a.text}</span>
              <Btn onClick={() => setPage(a.page)}>Open</Btn>
            </li>))}
          </ul>
        </Card>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[11px] uppercase tracking-wider text-mute mr-1">Quick actions</span>
        <Action icon={FolderPlus} label={projects.length ? 'Code Workspace' : 'New project'} page="workspace" />
        <Action icon={Hammer} label="Build & Deploy" page="build" />
        <Action icon={Timer} label="Real-Time Analyzer" page="realtime" />
        <Action icon={MonitorSmartphone} label="Devices" page="devices" />
        <Action icon={Usb} label="USB Connect" page="usb" />
        <Action icon={FlaskConical} label="Virtual Lab" page="vlab" />
        <Action icon={Cpu} label="Hardware Monitor" page="monitor" />
      </div>

      <Card title="Recent activity" bodyClass="!p-0">
        <LoadState loading={loading} error={builds.error ?? execs.error} onRetry={refresh} empty={!recent.length}
          emptyText="Nothing has run yet. Open Code Workspace, create a project and press Build.">
          <table className="w-full text-xs"><tbody>
            {recent.map((r) => (
              <tr key={r.key} onClick={() => setPage(r.page)} className="cursor-pointer hover:bg-ink-700/60">
                <td className="td w-44 text-mute">{new Date(r.when).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })}</td>
                <td className="td">{r.what}</td>
                <td className="td w-28"><Badge status={r.status} /></td>
                <td className="td w-44 text-right"><Prov p={r.prov} /></td>
              </tr>))}
          </tbody></table>
        </LoadState>
      </Card>

      <details className="card">
        <summary className="card-h cursor-pointer select-none">Environment details</summary>
        <div className="p-3 grid grid-cols-2 gap-6 text-xs">
          <div>
            <div className="text-mute mb-1">Tools</div>
            <table className="w-full"><tbody>
              {env && [...Object.values<any>(env.toolchains), ...env.tools.filter((t: any) => /qemu|mkqnx|arduino|esptool/.test(t.id))].map((t: any) => (
                <tr key={t.id}><td className="py-0.5 pr-3">{t.name}</td><td className="pr-3"><Badge status={t.found ? 'success' : 'failed'} label={t.found ? 'found' : 'missing'} /></td>
                  <td className="mono text-mute truncate max-w-[260px]" title={t.path ?? ''}>{t.found ? (t.version ?? t.path ?? '').toString().replace(/\s+/g, ' ').slice(0, 60) : ''}</td></tr>))}
            </tbody></table>
          </div>
          <div className="space-y-1">
            <div className="text-mute mb-1">This computer</div>
            {env && <>
              <div><span className="text-mute">OS</span> <span className="mono">{env.os.platform}</span></div>
              <div><span className="text-mute">Python</span> <span className="mono">{env.python.version}</span> <span className="text-mute">· parser</span> <span className="mono">{env.parser}</span></div>
              <div><span className="text-mute">SDP folder</span> <span className="mono break-all">{qnx?.sdp_root ?? 'not set'}</span></div>
              <div><span className="text-mute">qcc</span> <span className="mono">{(qnx?.version ?? 'n/a').replace(/\s+/g, ' ')}</span></div>
              <div><span className="text-mute">Data folder</span> <span className="mono break-all">{env.data_dir}</span></div>
            </>}
          </div>
        </div>
      </details>
    </Page>
  )
}
