import { Cpu, Hammer, Send, Square, Zap } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Badge, Banner, Btn, Card, Field, Kv, LoadState, Page, Prov, latestSteps } from '../components/ui'
import { useAsync, usePoll } from '../hooks/useAsync'
import { api } from '../services/api'
import { useApp } from '../stores/app'

export default function BuildDeploy() {
  const { activeProjectId, projects, targets, activeTargetId, setActiveTarget, build, notify, env, lastEvent, openFile, loadTargets } = useApp()
  const project = projects.find((p) => p.id === activeProjectId)
  const builds = useAsync(() => api.get<any[]>('/builds' + (activeProjectId ? `?project_id=${activeProjectId}` : '')), [activeProjectId])
  const execs = useAsync(() => api.get<any[]>('/executions' + (activeProjectId ? `?project_id=${activeProjectId}` : '')), [activeProjectId])
  const [tc, setTc] = useState('')
  const [arch, setArch] = useState('')
  const [cfg, setCfg] = useState('')
  const [sel, setSel] = useState<number | null>(null)
  const [remoteDir, setRemoteDir] = useState('')
  const [args, setArgs] = useState('')
  const [timeout, setTimeoutS] = useState(30)
  const [execId, setExecId] = useState<number | null>(null)
  const [hk, setHk] = useState(false)
  const [manual, setManual] = useState<string[] | null>(null)
  const [manOut, setManOut] = useState('')
  const [port, setPort] = useState('')
  const [baud, setBaud] = useState(9600)
  const [readS, setReadS] = useState(8)
  const [flashId, setFlashId] = useState<number | null>(null)
  const ports = useAsync(() => api.get<any>('/devices/serial?probe=false'), [])
  useEffect(() => { if (lastEvent?.kind === 'build.done' || lastEvent?.kind === 'deploy.done') { builds.reload(); execs.reload() } }, [lastEvent?.seq])
  const detail = usePoll(sel, (id) => api.get<any>('/builds/' + id), (r) => r.status !== 'running', 800)
  const exec = usePoll(execId, (id) => api.get<any>('/executions/' + id), (r) => r.status !== 'running', 800)
  const flash = usePoll(flashId, (id) => api.get<any>('/flash/' + id), (r) => r.status !== 'running', 700)
  const selBuild = builds.data?.find((b) => b.id === sel)
  const flashable = selBuild && ['arduino', 'esp32'].includes(selBuild.toolchain)
  useEffect(() => { if (!port && ports.data?.ports?.length) setPort((ports.data.ports.find((p: any) => p.is_usb) ?? ports.data.ports[0]).port) }, [ports.data])
  const target = targets.find((t) => t.id === activeTargetId)
  const qnx = env?.toolchains?.qnx

  const startBuild = async () => {
    if (!activeProjectId) return
    try { const b = await api.post('/build', { project_id: activeProjectId, toolchain: tc || null, arch: arch || null, build_config: cfg || null }); setSel(b.id); builds.reload() } catch (e) { notify('error', (e as Error).message) }
  }
  const cancel = async () => { if (build.id) try { await api.post(`/builds/${build.id}/cancel`) } catch (e) { notify('error', (e as Error).message) } }
  const deploy = async (accept = false) => {
    if (!sel || !activeTargetId) return
    try { const e = await api.post('/deploy', { build_id: sel, target_id: activeTargetId, remote_dir: remoteDir || null, args: args.split(/\s+/).filter(Boolean), timeout_s: timeout, accept_host_key: accept }); setExecId(e.id) } catch (e) { notify('error', (e as Error).message) }
  }
  const doFlash = async () => {
    if (!sel || !port) return
    const brd = ports.data?.ports?.find((p: any) => p.port === port)
    if (!confirm(`Flash build #${sel} to ${port}${brd?.description ? ' (' + brd.description + ')' : ''}?\n\nThis OVERWRITES the program currently on the board.`)) return
    try { const f = await api.post('/flash', { build_id: sel, port, baud, read_s: readS, confirm: true }); setFlashId(f.id); notify('info', `Flashing build #${sel} to ${port}…`) } catch (e) { notify('error', (e as Error).message) }
  }
  const showManual = async () => { if (sel) setManual((await api.get<any>(`/deploy/manual?build_id=${sel}${activeTargetId ? '&target_id=' + activeTargetId : ''}`)).instructions) }
  const saveManual = async () => { await api.post('/executions/manual', { stdout: manOut, project_id: activeProjectId, build_id: sel, target: target?.name }); notify('info', 'Recorded as manually supplied, unverified evidence'); setManOut(''); execs.reload() }
  const d = detail
  const trusted = !!exec?.data?.steps?.find((s: any) => /host key not trusted/.test(s.detail))
  return (
    <Page title="Build & Deploy" subtitle="Real compiler invocations and SSH/SFTP deployment. A build is only “success” if the compiler exits 0 and the artifact exists with the right architecture."
      actions={<>{build.running && <Btn danger onClick={cancel}><Square size={12} />Cancel</Btn>}<Btn primary onClick={startBuild} disabled={build.running || !project}><Hammer size={12} />{build.running ? 'Building…' : 'Build'}</Btn></>}>
      {qnx && !qnx.found && (project?.manifest?.platform === 'qnx' || !project) && <Banner kind="error" title="QNX SDP not found — QNX builds will fail honestly">Install QNX SDP 8.0 and set its directory in Settings. You can still select the “Host GCC” toolchain for a non-QNX pipeline test (those artifacts can never be deployed to a QNX target).</Banner>}
      <div className="grid grid-cols-[360px_1fr] gap-4">
        <div className="space-y-4">
          <Card title="Build configuration">
            <div className="space-y-3 text-xs">
              <Kv k="Project" v={project?.name} /><Kv k="Manifest platform" v={project?.manifest?.platform} />
              <Field label="Toolchain"><select className="inp" value={tc} onChange={(e) => setTc(e.target.value)}><option value="">From manifest ({project?.manifest?.platform})</option><option value="qnx">QNX SDP (qcc / q++)</option><option value="gcc">Host GCC (NOT QNX)</option><option value="esp32">ESP-IDF</option><option value="arduino">Arduino CLI</option></select></Field>
              <Field label="QNX architecture"><select className="inp" value={arch} onChange={(e) => setArch(e.target.value)}><option value="">From manifest ({project?.manifest?.arch})</option><option value="x86_64">x86-64 — qcc -Vgcc_ntox86_64</option><option value="aarch64le">ARM64 LE — qcc -Vgcc_ntoaarch64le</option></select></Field>
              <Field label="Configuration"><select className="inp" value={cfg} onChange={(e) => setCfg(e.target.value)}><option value="">From manifest ({project?.manifest?.build_config})</option><option value="debug">Debug (-g -O0)</option><option value="release">Release (-O2)</option></select></Field>
            </div>
          </Card>
          {flashable ? (
          <Card title="Flash to USB board" actions={<Btn onClick={ports.reload}>Rescan</Btn>}>
            <div className="space-y-3 text-xs">
              <Banner kind="warn">Flashing <b>overwrites the program on the board</b>. You will be asked to confirm.</Banner>
              <Field label="Build to flash"><select className="inp" value={sel ?? ''} onChange={(e) => setSel(+e.target.value)}><option value="">— select a build —</option>{builds.data?.filter((b) => b.status === 'success').map((b) => <option key={b.id} value={b.id}>#{b.id} {b.toolchain} {b.artifact_path?.split(/[\\/]/).pop()}</option>)}</select></Field>
              <Field label="Serial port of the board" hint="Detected by the system. Close the Serial Monitor first if it holds the port."><select className="inp" value={port} onChange={(e) => setPort(e.target.value)}>{!ports.data?.ports?.length && <option value="">(no serial ports found — connect the board and Rescan)</option>}{ports.data?.ports?.map((p: any) => <option key={p.port} value={p.port}>{p.port}{p.description ? ` — ${p.description}` : ''}{p.confirmed_board ? ` [${p.confirmed_board}]` : ''}</option>)}</select></Field>
              <div className="grid grid-cols-2 gap-2">
                <Field label="Serial baud (to read output)"><input className="inp mono" type="number" value={baud} onChange={(e) => setBaud(+e.target.value)} /></Field>
                <Field label="Read serial for (s)" hint="0 = skip"><input className="inp mono" type="number" value={readS} onChange={(e) => setReadS(+e.target.value)} /></Field>
              </div>
              <Btn primary disabled={!sel || !port || flash?.status === 'running'} onClick={doFlash}><Zap size={12} />{flash?.status === 'running' ? 'Flashing…' : 'Flash & read serial'}</Btn>
            </div>
          </Card>
          ) : (
          <Card title="Deploy to target">
            <div className="space-y-3 text-xs">
              <Field label="Target"><select className="inp" value={activeTargetId ?? ''} onChange={(e) => setActiveTarget(+e.target.value)}>{targets.length === 0 && <option>(register a target first)</option>}{targets.map((t) => <option key={t.id} value={t.id}>{t.name} — {t.host}:{t.port}</option>)}</select></Field>
              <Field label="Build to deploy"><select className="inp" value={sel ?? ''} onChange={(e) => setSel(+e.target.value)}><option value="">— select a build —</option>{builds.data?.filter((b) => b.status === 'success').map((b) => <option key={b.id} value={b.id}>#{b.id} {b.toolchain}/{b.arch} {b.artifact_path?.split(/[\\/]/).pop()}</option>)}</select></Field>
              <Field label="Remote directory" hint="Must be writable on the target"><input className="inp mono" value={remoteDir} onChange={(e) => setRemoteDir(e.target.value)} placeholder={target?.remote_dir ?? '/tmp/pocketlink'} /></Field>
              <Field label="Arguments"><input className="inp mono" value={args} onChange={(e) => setArgs(e.target.value)} /></Field>
              <Field label="Timeout (s)"><input className="inp mono" type="number" value={timeout} onChange={(e) => setTimeoutS(+e.target.value)} /></Field>
              <div className="flex gap-2"><Btn primary disabled={!sel || !activeTargetId} onClick={() => deploy()}><Send size={12} />Deploy &amp; run</Btn><Btn onClick={showManual} disabled={!sel}>Manual instructions</Btn></div>
              {!target?.last_test?.authenticated && target && <div className="text-warn">Target not yet verified — run “Test connection” in Device Manager first.</div>}
            </div>
          </Card>
          )}
        </div>
        <div className="space-y-4 min-w-0">
          <Card title={d ? `Build #${d.id}` : 'Build result'} actions={d && <Badge status={d.status} />}>
            <LoadState loading={false} error={null} empty={!d} emptyText="Select or run a build to see its result.">
              {d && <div className="space-y-2">
                <div className="grid grid-cols-2 gap-x-6"><Kv k="Toolchain" v={d.data.toolchain} /><Kv k="Architecture" v={d.data.arch} /><Kv k="Exit code" v={d.data.exit_code} /><Kv k="Duration" v={d.data.duration_s != null ? d.data.duration_s + ' s' : null} />
                  <Kv k="Compiler" v={d.data.compiler_version} /><Kv k="Variant" v={d.data.variant} /><Kv k="Artifact" v={d.data.artifact_path} /><Kv k="Artifact SHA-256" v={d.data.artifact_sha256} /></div>
                {d.data.command && <div className="mono text-[11px] text-mute break-all">$ {d.data.command.join(' ')}</div>}
                {d.data.errors?.length > 0 && typeof d.data.errors[0] === 'string' && <Banner kind="error" title={`Stage: ${d.data.stage}`}>{d.data.errors.join('; ')}</Banner>}
                {d.data.warnings?.map((w: string) => <Banner key={w} kind="warn">{w}</Banner>)}
                {d.data.verification && <Kv k="ELF check" v={`${d.data.verification.elf?.machine_name ?? '?'} ${d.data.verification.elf?.class ?? ''}-bit · arch match: ${d.data.verification.arch_match} · QNX_info present: ${d.data.verification.qnx_note_present ?? 'n/a'}`} />}
                {d.data.provenance === 'host-linux' && <Banner kind="warn">Host build — not a QNX binary. It cannot be deployed to a QNX target.</Banner>}
                {d.data.diagnostics?.length > 0 && <div className="border border-ink-600 rounded max-h-48 overflow-auto"><table className="w-full text-xs"><tbody>{d.data.diagnostics.map((g: any, i: number) => <tr key={i} className="hover:bg-ink-700 cursor-pointer" onClick={() => g.file && openFile(g.file.split('/').slice(-1)[0], g.line)}><td className="td"><Badge status={g.severity} /></td><td className="td mono text-accent">{g.file.split('/').pop()}:{g.line}</td><td className="td">{g.message}{g.hint && <div className="text-accent">→ {g.hint}</div>}</td></tr>)}</tbody></table></div>}
              </div>}
            </LoadState>
          </Card>
          {flash && <Card title={`Flash #${flash.id}`} actions={<><Prov p={flash.provenance} /><Badge status={flash.status} /></>}>
            <div className="space-y-2 text-xs">
              <Kv k="Board port" v={`${flash.data.port} (${flash.data.fqbn ?? flash.data.toolchain})`} />
              <ol className="space-y-0.5">{latestSteps(flash.data.steps).map((s: any, i: number) => <li key={i} className="flex gap-2"><Badge status={s.status === 'ok' ? 'success' : s.status === 'running' ? 'running' : 'failed'} label={s.status} /><span>{s.name}</span><span className="text-mute mono truncate">{s.detail}</span></li>)}</ol>
              {flash.data.error && <Banner kind="error">{flash.data.error}</Banner>}
              {flash.data.output?.length > 0 && <><div className="text-mute">uploader output</div><pre className="mono text-[11.5px] bg-ink-950 p-2 rounded max-h-32 overflow-auto whitespace-pre-wrap">{flash.data.output.join('\n')}</pre></>}
              {flash.status !== 'running' && flash.data.read_s > 0 && flash.status === 'success' && <>
                <div className="text-mute">output received from the board over serial ({flash.data.baud} baud) — device-generated</div>
                <pre className="mono text-[12px] bg-ink-950 p-2 rounded max-h-56 overflow-auto whitespace-pre-wrap">{flash.data.serial?.length ? flash.data.serial.map((l: any) => `[${l.t.toFixed(1).padStart(5)}s] ${l.text}`).join('\n') : '(nothing received)'}</pre></>}
            </div>
          </Card>}
          {(exec?.data || manual) && <Card title={exec?.data ? `Execution #${exec.id}` : 'Manual deployment'} actions={exec?.data && <><Prov p={exec.provenance} /><Badge status={exec.status} /></>}>
            {exec?.data && <div className="space-y-2 text-xs">
              <ol className="space-y-0.5">{latestSteps(exec.data.steps).map((s: any, i: number) => <li key={i} className="flex gap-2"><Badge status={s.status === 'ok' ? 'success' : s.status === 'running' ? 'running' : 'failed'} label={s.status} /><span>{s.name}</span><span className="text-mute mono truncate">{s.detail}</span></li>)}</ol>
              {trusted && <Btn primary onClick={() => deploy(true)}>Trust host key and retry</Btn>}
              {exec.data.error && <Banner kind="error">{exec.data.error}</Banner>}
              {exec.data.remote && <Kv k="Remote OS" v={`${exec.data.remote.os} ${exec.data.remote.machine} — ${exec.data.remote.is_qnx ? 'QNX identified' : 'NOT QNX'}`} />}
              {exec.data.exit_code !== undefined && <Kv k="Exit status" v={String(exec.data.exit_code)} />}
              {exec.data.stdout != null && <><div className="text-mute">stdout</div><pre className="mono text-[11.5px] bg-ink-950 p-2 rounded max-h-48 overflow-auto whitespace-pre-wrap">{exec.data.stdout || '(empty)'}</pre></>}
              {exec.data.stderr && <><div className="text-mute">stderr</div><pre className="mono text-[11.5px] bg-ink-950 p-2 rounded max-h-32 overflow-auto whitespace-pre-wrap text-bad">{exec.data.stderr}</pre></>}
            </div>}
            {manual && <div className="space-y-2 text-xs"><ol className="space-y-1">{manual.map((m) => <li key={m} className="mono whitespace-pre-wrap">{m}</li>)}</ol>
              <Field label="Paste the output you captured on the target (recorded as manually supplied, unverified)"><textarea className="inp mono h-24" value={manOut} onChange={(e) => setManOut(e.target.value)} /></Field><Btn onClick={saveManual} disabled={!manOut}>Save as manual evidence</Btn></div>}
          </Card>}
        </div>
      </div>
      <div className="grid grid-cols-2 gap-4">
        <Card title="Build history"><LoadState loading={builds.loading} error={builds.error} onRetry={builds.reload} empty={!builds.data?.length} emptyText="No builds yet.">
          <table className="w-full text-xs"><thead><tr><th className="th">#</th><th className="th">Toolchain</th><th className="th">Status</th><th className="th">Exit</th><th className="th">Time</th><th className="th">SHA-256</th></tr></thead><tbody>{builds.data?.map((b) => <tr key={b.id} onClick={() => setSel(b.id)} className={`cursor-pointer hover:bg-ink-700 ${sel === b.id ? 'bg-ink-700' : ''}`}><td className="td mono">{b.id}</td><td className="td">{b.toolchain}/{b.arch}</td><td className="td"><Badge status={b.status} /></td><td className="td mono">{b.exit_code ?? '—'}</td><td className="td mono">{b.duration_s ?? '—'}s</td><td className="td mono text-mute">{b.artifact_sha256?.slice(0, 12) ?? '—'}</td></tr>)}</tbody></table></LoadState></Card>
        <Card title="Execution evidence"><LoadState loading={execs.loading} error={execs.error} onRetry={execs.reload} empty={!execs.data?.length} emptyText="No executions recorded. Nothing is claimed as running on QNX until a QNX target executes it.">
          <table className="w-full text-xs"><tbody>{execs.data?.map((e) => <tr key={e.id} onClick={() => setExecId(e.id)} className="cursor-pointer hover:bg-ink-700"><td className="td mono">#{e.id}</td><td className="td">{e.data.target ?? '—'}</td><td className="td"><Badge status={e.status} /></td><td className="td"><Prov p={e.provenance} /></td><td className="td mono">exit {String(e.data.exit_code ?? '—')}</td></tr>)}</tbody></table></LoadState></Card>
      </div>
    </Page>
  )
}
