import { RefreshCw } from 'lucide-react'
import { Badge, Banner, Btn, Card, LoadState, Page, Prov } from '../components/ui'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { useApp } from '../stores/app'

export default function Overview() {
  const { env, refreshEnv, projects, targets, setPage, notify } = useApp()
  const builds = useAsync(() => api.get<any[]>('/builds'), [])
  const rts = useAsync(() => api.get<any[]>('/realtime/runs'), [])
  const execs = useAsync(() => api.get<any[]>('/executions'), [])
  const qnx = env?.toolchains?.qnx
  const refresh = async () => { await refreshEnv(); builds.reload(); rts.reload(); execs.reload(); notify('info', 'Environment diagnostics refreshed') }
  return (
    <Page title="Overview" subtitle="Live state of this machine, toolchains and recorded evidence. Every value here comes from the backend; nothing is demo data."
      actions={<Btn onClick={refresh}><RefreshCw size={12} />Re-detect</Btn>}>
      {env?.blockers?.map((b: any) => (
        <Banner key={b.id} kind={b.severity === 'high' ? 'error' : 'warn'} title={b.message}>
          <ul className="list-disc ml-4">{b.hints.map((h: string) => <li key={h}>{h}</li>)}</ul>
        </Banner>
      ))}
      <div className="grid grid-cols-3 gap-4">
        <Card title="Toolchains" className="col-span-2">
          <LoadState loading={!env} error={null}>
            <table className="w-full text-xs"><thead><tr><th className="th">Toolchain</th><th className="th">Status</th><th className="th">Version / detail</th></tr></thead><tbody>
              {env && Object.values<any>(env.toolchains).map((t) => (
                <tr key={t.id}><td className="td">{t.name}</td><td className="td"><Badge status={t.found ? 'success' : 'failed'} label={t.found ? 'detected' : 'missing'} /></td>
                  <td className="td mono text-mute">{t.found ? (t.version ?? t.path ?? 'detected') : (t.issues?.[0] ?? '')}
                    {t.id === 'qnx' && t.found && <div>{Object.entries<any>(t.arches).map(([k, a]) => <span key={k} className="mr-2">{a.variant}: {a.installed ? '✓' : '✗'}</span>)}</div>}</td></tr>))}
              {env?.tools.filter((t: any) => t.id.startsWith('qemu') || t.id === 'mkqnximage').map((t: any) => (
                <tr key={t.id}><td className="td">{t.name}</td><td className="td"><Badge status={t.found ? 'success' : 'failed'} label={t.found ? 'detected' : 'missing'} /></td><td className="td mono text-mute">{t.version ?? t.install_hint ?? ''}</td></tr>))}
            </tbody></table>
          </LoadState>
        </Card>
        <Card title="This machine">
          {env && <div className="text-xs space-y-1">
            <div><span className="text-mute">OS</span> <span className="mono">{env.os.platform}</span></div>
            <div><span className="text-mute">Python</span> <span className="mono">{env.python.version}</span></div>
            <div><span className="text-mute">Source parser</span> <span className="mono">{env.parser}</span></div>
            <div><span className="text-mute">Serial ports</span> <span className="mono">{env.serial_ports.length ? env.serial_ports.join(', ') : 'none detected'}</span></div>
            <div><span className="text-mute">QNX_HOST</span> <span className="mono">{env.qnx_env.QNX_HOST ?? 'unset'}</span></div>
            <div><span className="text-mute">QNX_TARGET</span> <span className="mono">{env.qnx_env.QNX_TARGET ?? 'unset'}</span></div>
            <div><span className="text-mute">Data dir</span> <span className="mono break-all">{env.data_dir}</span></div>
          </div>}
        </Card>
      </div>
      <div className="grid grid-cols-4 gap-4 text-center">
        {[['Projects', projects.length, 'workspace'], ['Targets', targets.length, 'devices'], ['Builds', builds.data?.length ?? '…', 'build'], ['Real-time runs', rts.data?.length ?? '…', 'realtime']].map(([l, v, p]) => (
          <button key={l as string} onClick={() => setPage(p as any)} className="card py-3 hover:border-accent-dim"><div className="mono text-2xl text-accent">{v}</div><div className="text-[10px] uppercase tracking-wider text-mute">{l}</div></button>))}
      </div>
      <div className="grid grid-cols-2 gap-4">
        <Card title="Recent builds">
          <LoadState loading={builds.loading} error={builds.error} onRetry={builds.reload} empty={!builds.data?.length} emptyText="No builds yet. Open Code Workspace, create a project and press Build.">
            <table className="w-full text-xs"><tbody>{builds.data?.slice(0, 6).map((b) => (
              <tr key={b.id}><td className="td mono">#{b.id}</td><td className="td">{b.toolchain}/{b.arch}</td><td className="td"><Badge status={b.status} /></td><td className="td text-mute">{b.duration_s ?? '—'} s</td><td className="td text-mute truncate max-w-[220px]">{b.errors?.[0] ?? ''}</td></tr>))}</tbody></table>
          </LoadState>
        </Card>
        <Card title="Recorded evidence">
          <LoadState loading={execs.loading || rts.loading} error={execs.error ?? rts.error} empty={!execs.data?.length && !rts.data?.length} emptyText="No target executions or measurements recorded. PocketLink makes no claim of QNX execution until a genuine QNX target runs something.">
            <table className="w-full text-xs"><tbody>
              {execs.data?.slice(0, 4).map((e) => <tr key={'e' + e.id}><td className="td">execution #{e.id}</td><td className="td"><Badge status={e.status} /></td><td className="td"><Prov p={e.provenance} /></td></tr>)}
              {rts.data?.slice(0, 4).map((e) => <tr key={'r' + e.id}><td className="td">real-time #{e.id}</td><td className="td"><Badge status={e.status} /></td><td className="td"><Prov p={e.provenance} /></td></tr>)}
            </tbody></table>
          </LoadState>
        </Card>
      </div>
      {qnx && !qnx.found && <Banner kind="info" title="What works without the QNX SDP">Target registration + SSH diagnostics, hardware capability analysis, compatibility scanning, deterministic migration, workspace editing, serial monitor, report generation, and host-side pipeline tests (clearly labelled). QNX compilation and deployment of QNX binaries require the SDP.</Banner>}
    </Page>
  )
}
