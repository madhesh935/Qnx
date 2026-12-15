import { Play, Square, Upload } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../services/api'
import { useApp } from '../stores/app'
import { DeviceBar, useActiveDevice } from './DeviceBar'
import { Badge, Banner, Btn, Field, Kv, Modal } from './ui'

/** Run on device: sync project → compile on the device → run → live output → stop → log. Preserves the QNX cross-compile flow (Build & Deploy). */
export function RemoteRunPanel({ project, onClose }: { project: { id: number; name: string; slug: string; manifest: any }; onClose: () => void }) {
  const { target, connected, facts } = useActiveDevice()
  const { notify, setPage } = useApp()
  const [dir, setDir] = useState(`~/pocketlink/${project.slug}`)
  const [tools, setTools] = useState<any>(null)
  const [job, setJob] = useState<{ id: number; status: string; lines: string[]; exit: number | null; record?: number } | null>(null)
  const [custom, setCustom] = useState('')
  const [syncMsg, setSyncMsg] = useState<string | null>(null)
  useEffect(() => { setTools(null); if (target && connected) api.get(`/exec/${target.id}/toolchains`).then(setTools).catch(() => setTools(null)) }, [target?.id, connected])
  useEffect(() => {
    if (!job || job.status !== 'running') return
    const t = setInterval(async () => { const j = await api.get(`/exec/jobs/${job.id}?since=${job.lines.length}`); setJob((x) => x && { ...x, status: j.status, lines: [...x.lines, ...j.lines], exit: j.exit_code, record: j.record_id }) }, 400)
    return () => clearInterval(t)
  }, [job?.id, job?.status, job?.lines.length])
  const go = async (action: string) => {
    if (!target) return
    try { const r = await api.post('/exec/run', { project_id: project.id, target_id: target.id, remote_dir: dir, action, command: action === 'custom' ? custom : null }); setJob({ id: r.id, status: 'running', lines: [`$ ${r.command}`], exit: null }) } catch (e) { notify('error', (e as Error).message) }
  }
  const sync = async () => { try { const r = await api.post('/exec/sync', { project_id: project.id, target_id: target!.id, remote_dir: dir }); setSyncMsg(`${r.files} files (${r.bytes} bytes) → ${r.remote_dir}`) } catch (e) { notify('error', (e as Error).message) } }
  const running = job?.status === 'running'
  const isQnx = !!(facts?.is_qnx)
  return (
    <Modal title={`Run on device — ${project.name}`} onClose={onClose} wide>
      <div className="space-y-3">
        <DeviceBar />
        {isQnx && <Banner kind="warn" title="QNX target">QNX images normally have no compiler. Cross-compile with qcc and deploy from <button className="underline" onClick={() => { onClose(); setPage('build') }}>Build &amp; Deploy</button> — that workflow is unchanged.</Banner>}
        {connected && tools && <div className="text-xs grid grid-cols-2 gap-x-6"><Kv k="Architecture" v={tools.arch} /><Kv k="Compilers / interpreters found" v={Object.entries(tools.tools).filter(([, v]) => v).map(([k]) => k).join(', ') || 'none'} /></div>}
        {connected && tools && !tools.can_compile_c && !tools.can_run_python && <Banner kind="warn">No compiler or Python interpreter on the device. Install build tools (Package Manager) or cross-compile on this computer.</Banner>}
        <Field label="Remote project directory (~ is the device user's home)"><input className="inp mono" value={dir} onChange={(e) => setDir(e.target.value)} /></Field>
        <div className="flex flex-wrap gap-2">
          <Btn onClick={sync} disabled={!connected}><Upload size={12} />Sync files</Btn><Btn onClick={() => go('compile')} disabled={!connected || running}>Compile</Btn><Btn onClick={() => go('run')} disabled={!connected || running}><Play size={12} />Run</Btn>
          <Btn primary onClick={() => go('compile_run')} disabled={!connected || running}>Compile &amp; run</Btn>{running && <Btn danger onClick={() => api.post(`/exec/jobs/${job!.id}/stop`)}><Square size={12} />Stop</Btn>}
        </div>
        <div className="flex gap-2 items-end"><Field label="Or a custom command (runs in the directory above)"><input className="inp mono" value={custom} onChange={(e) => setCustom(e.target.value)} placeholder="make -j4 && ./build/app --flag" /></Field><Btn onClick={() => go('custom')} disabled={!connected || running || !custom}>Run command</Btn></div>
        {syncMsg && <div className="text-xs text-ok">Synced {syncMsg}</div>}
        {job && <div><div className="flex gap-2 items-center text-xs mb-1"><Badge status={running ? 'running' : job.status === 'success' ? 'success' : job.status === 'stopped' ? 'warning' : 'failed'} label={job.status} />{job.exit != null && <span className="mono">exit {job.exit}</span>}{job.record && !running && <span className="text-mute">log saved (record #{job.record})</span>}</div>
          <pre className="mono text-[11.5px] bg-ink-950 p-2 rounded h-52 overflow-auto whitespace-pre-wrap">{job.lines.join('\n')}</pre></div>}
      </div>
    </Modal>
  )
}
