import { Play, Plus, Trash2, Upload } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Badge, Banner, Btn, Card, Field, Kv, LoadState, Page, Prov, Stat, Tabs, fmt } from '../components/ui'
import { useAsync, usePoll } from '../hooks/useAsync'
import { api } from '../services/api'
import { useApp } from '../stores/app'

const TT = { contentStyle: { background: '#0f1a2e', border: '1px solid #2a3b5c', fontSize: 11 }, labelStyle: { color: '#a3b0c8' } }

export function Provenance({ prov, label }: { prov?: string; label?: string }) {
  if (!prov) return null
  const kind = prov === 'qnx-device' ? 'ok' : 'warn'
  return <Banner kind={kind} title={prov === 'qnx-device' ? 'Measured on a genuine QNX target' : prov === 'host-linux' ? 'HOST measurement — NOT QNX' : 'Origin is not a verified QNX target'}>{label}</Banner>
}

export default function RealTimeAnalyzer() {
  const { targets, activeTargetId, setActiveTarget, notify, env } = useApp()
  const runs = useAsync(() => api.get<any[]>('/realtime/runs'), [])
  const [mode, setMode] = useState<'target' | 'host'>('target')
  const [p, setP] = useState({ period_us: 1000, iterations: 2000, workload_us: 200, policy: 'fifo', priority: 50, deadline_us: '' as string | number })
  const [runId, setRunId] = useState<number | null>(null)
  const run = usePoll(runId, (id) => api.get<any>('/realtime/runs/' + id), (r) => r.status !== 'running', 1000)
  const [tab, setTab] = useState<'latency' | 'hist' | 'response' | 'sched'>('latency')
  const [csv, setCsv] = useState('')
  const [showImport, setShowImport] = useState(false)
  const target = targets.find((t) => t.id === activeTargetId)
  useEffect(() => { if (run?.data?.status && run.data.status !== 'running') runs.reload() }, [run?.data?.status, run?.status])
  const qnxFound = env?.toolchains?.qnx?.found
  const start = async () => {
    try {
      const r = await api.post('/realtime/run', { mode, target_id: mode === 'target' ? activeTargetId : null, params: { ...p, deadline_us: p.deadline_us === '' ? null : +p.deadline_us } })
      setRunId(r.id); runs.reload()
    } catch (e) { notify('error', (e as Error).message) }
  }
  const importCsv = async () => { try { const r = await api.post('/realtime/analyze', { csv }); setRunId(r.id); setShowImport(false); runs.reload() } catch (e) { notify('error', (e as Error).message) } }
  const rec = run
  const a = rec?.data?.analysis
  const num = (k: keyof typeof p) => (e: React.ChangeEvent<HTMLInputElement>) => setP({ ...p, [k]: e.target.value === '' ? '' : +e.target.value })
  return (
    <Page title="Real-Time Analyzer" subtitle="Periodic-task benchmark (clock_nanosleep, SCHED_FIFO/RR) measured on the target, recorded locally on the target and analysed here from raw timestamps."
      actions={<><Btn onClick={() => setShowImport(!showImport)}><Upload size={12} />Import CSV</Btn><Btn primary onClick={start} disabled={mode === 'target' && !activeTargetId}><Play size={12} />Run benchmark</Btn></>}>
      {mode === 'target' && !qnxFound && <Banner kind="warn" title="No QNX SDP on this machine">A target run needs the benchmark to be compiled with qcc. It will fail with a clear message until the SDP is installed — PocketLink will not substitute numbers. Use “Host” mode only to validate the analysis pipeline.</Banner>}
      <div className="grid grid-cols-[340px_1fr] gap-4">
        <div className="space-y-4">
          <Card title="Benchmark parameters"><div className="space-y-3">
            <Field label="Where to run"><select className="inp" value={mode} onChange={(e) => setMode(e.target.value as any)}><option value="target">QNX target over SSH (real measurement)</option><option value="host">This machine (pipeline test — NOT QNX)</option></select></Field>
            {mode === 'target' && <Field label="Target"><select className="inp" value={activeTargetId ?? ''} onChange={(e) => setActiveTarget(+e.target.value)}>{!targets.length && <option>(none registered)</option>}{targets.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.expected_arch})</option>)}</select></Field>}
            <div className="grid grid-cols-2 gap-2">
              <Field label="Period (µs)"><input className="inp mono" type="number" value={p.period_us} onChange={num('period_us')} /></Field>
              <Field label="Iterations"><input className="inp mono" type="number" value={p.iterations} onChange={num('iterations')} /></Field>
              <Field label="Workload (µs)"><input className="inp mono" type="number" value={p.workload_us} onChange={num('workload_us')} /></Field>
              <Field label="Deadline (µs)" hint="empty = period"><input className="inp mono" type="number" value={p.deadline_us} onChange={num('deadline_us')} /></Field>
              <Field label="Policy"><select className="inp" value={p.policy} onChange={(e) => setP({ ...p, policy: e.target.value })}><option value="fifo">SCHED_FIFO</option><option value="rr">SCHED_RR</option><option value="other">SCHED_OTHER</option></select></Field>
              <Field label="Priority"><input className="inp mono" type="number" value={p.priority} onChange={num('priority')} /></Field>
            </div>
            <div className="text-[11px] text-mute">The program reports the <b>effective</b> policy/priority read back from the thread, not just what was requested.</div>
            {target && mode === 'target' && !target.last_test?.authenticated && <div className="text-warn text-xs">Target not verified — test the connection in Device Manager first.</div>}
          </div></Card>
          <Card title="Run history"><LoadState loading={runs.loading} error={runs.error} onRetry={runs.reload} empty={!runs.data?.length} emptyText="No runs yet.">
            {runs.data?.map((r) => <button key={r.id} onClick={() => setRunId(r.id)} className={`block w-full text-left px-2 py-1.5 rounded text-xs hover:bg-ink-700 ${runId === r.id ? 'bg-ink-700' : ''}`}><div className="flex gap-2 items-center">#{r.id} {r.mode}<Badge status={r.status} /><Prov p={r.provenance} /></div><div className="text-[10px] text-mute">{r.summary ? `p99 ${fmt(r.summary.p99_us)} µs · max ${fmt(r.summary.max_us)} µs · ${r.summary.misses} misses` : r.error ?? ''}</div></button>)}</LoadState></Card>
        </div>
        <div className="space-y-4 min-w-0">
          {showImport && <Card title="Import latency_analyzer CSV (e.g. run manually on a target)"><textarea className="inp mono h-32" value={csv} onChange={(e) => setCsv(e.target.value)} placeholder="# pocketlink_latency_v1 …" /><div className="mt-2"><Btn primary onClick={importCsv} disabled={!csv}>Analyze</Btn></div></Card>}
          {!rec && <Card title="Result"><LoadState loading={false} error={null} empty emptyText="Run a benchmark or select a run." ><></></LoadState></Card>}
          {rec && rec.data.steps?.length > 0 && <Card title={`Run #${rec.id}`} actions={<><Prov p={rec.provenance} /><Badge status={rec.status} /></>}>
            <ol className="text-xs space-y-0.5">{rec.data.steps.map((s: any, i: number) => <li key={i} className="flex gap-2"><Badge status={s.status === 'ok' ? 'success' : s.status === 'running' ? 'running' : 'failed'} label={s.status} /><span>{s.name}</span><span className="mono text-mute truncate">{s.detail}</span></li>)}</ol>
            {rec.data.error && <div className="mt-2"><Banner kind="error">{rec.data.error}{rec.data.build_errors && <div className="mono">{rec.data.build_errors.join('; ')}</div>}</Banner></div>}</Card>}
          {a && <>
            <Provenance prov={rec.provenance} label={rec.data.label} />
            <div className="flex flex-wrap gap-3">
              <Stat label="Mean latency" value={fmt(a.latency_us.mean)} unit="µs" /><Stat label="Min" value={fmt(a.latency_us.min)} unit="µs" /><Stat label="Max" value={fmt(a.latency_us.max)} unit="µs" />
              <Stat label="P95" value={fmt(a.latency_us.p95)} unit="µs" /><Stat label="P99" value={fmt(a.latency_us.p99)} unit="µs" /><Stat label="Std dev" value={fmt(a.latency_us.stddev)} unit="µs" />
              <Stat label="Deadline misses" value={a.deadline.misses} tone={a.deadline.misses ? 'bad' : 'ok'} /><Stat label="Miss %" value={fmt(a.deadline.miss_percent, 2)} unit="%" tone={a.deadline.misses ? 'bad' : 'ok'} />
              <Stat label="Period dev. max |Δ|" value={fmt(a.period_deviation_us.max_abs)} unit="µs" />
            </div>
            <Card title={<Tabs tabs={[{ id: 'latency', label: 'Latency over time' }, { id: 'hist', label: 'Latency histogram' }, { id: 'response', label: 'Response vs deadline' }, { id: 'sched', label: 'Scheduling & details' }]} value={tab} onChange={setTab} />}>
              <div className="h-72">
                {tab === 'latency' && <ResponsiveContainer><LineChart data={a.series}><CartesianGrid stroke="#1d2b45" /><XAxis dataKey="i" stroke="#7b8aa6" fontSize={10} /><YAxis stroke="#7b8aa6" fontSize={10} unit="µs" /><Tooltip {...TT} /><Line type="monotone" dataKey="latency_us" stroke="#22d3ee" dot={false} strokeWidth={1.2} isAnimationActive={false} name="latency" /><Line type="monotone" dataKey="exec_us" stroke="#a78bfa" dot={false} strokeWidth={1} isAnimationActive={false} name="execution" /></LineChart></ResponsiveContainer>}
                {tab === 'hist' && <ResponsiveContainer><BarChart data={a.latency_histogram.map((b: any) => ({ x: b.from_us.toFixed(1), count: b.count }))}><CartesianGrid stroke="#1d2b45" /><XAxis dataKey="x" stroke="#7b8aa6" fontSize={10} unit="µs" /><YAxis stroke="#7b8aa6" fontSize={10} /><Tooltip {...TT} /><Bar dataKey="count" fill="#22d3ee" isAnimationActive={false} /></BarChart></ResponsiveContainer>}
                {tab === 'response' && <ResponsiveContainer><LineChart data={a.series}><CartesianGrid stroke="#1d2b45" /><XAxis dataKey="i" stroke="#7b8aa6" fontSize={10} /><YAxis stroke="#7b8aa6" fontSize={10} unit="µs" /><Tooltip {...TT} /><Line type="monotone" dataKey="response_us" stroke="#34d399" dot={false} strokeWidth={1.2} isAnimationActive={false} name="response" /><ReferenceLine y={a.config.deadline_us} stroke="#f87171" strokeDasharray="4 3" label={{ value: 'deadline', fill: '#f87171', fontSize: 10 }} /></LineChart></ResponsiveContainer>}
                {tab === 'sched' && <div className="text-xs overflow-auto h-full"><div className="grid grid-cols-2 gap-x-6">
                  <Kv k="Policy requested" v={a.scheduling.policy_requested} /><Kv k="Policy effective" v={a.scheduling.policy_effective} /><Kv k="Priority requested" v={a.scheduling.priority_requested} /><Kv k="Priority effective" v={a.scheduling.priority_effective} />
                  <Kv k="Request return code" v={a.scheduling.sched_request_rc} /><Kv k="Request error" v={a.scheduling.sched_request_error} /><Kv k="Fell back to default policy" v={a.scheduling.fallback_to_default === '1' ? 'YES — real-time policy was refused' : 'no'} /><Kv k="mlockall errno" v={a.scheduling.mlockall_errno} />
                  <Kv k="OS / machine" v={`${a.meta.os} / ${a.meta.machine}`} /><Kv k="Clock resolution" v={a.meta.clock_res_ns ? a.meta.clock_res_ns + ' ns' : null} /><Kv k="Compiled for" v={a.meta.compiled_for} /><Kv k="Iterations" v={a.iterations} />
                  <Kv k="Period / deadline" v={`${a.config.period_us} µs / ${a.config.deadline_us} µs`} /><Kv k="Observed WCET" v={`${fmt(a.observed_wcet_us)} µs`} /><Kv k="Measured utilisation" v={fmt(a.measured_utilisation * 100, 1) + ' %'} />
                  <Kv k="Exec mean / max" v={`${fmt(a.execution_us.mean)} / ${fmt(a.execution_us.max)} µs`} /><Kv k="Period deviation mean / sd" v={`${fmt(a.period_deviation_us.mean, 2)} / ${fmt(a.period_deviation_us.stddev, 2)} µs`} /><Kv k="Response p99 / max" v={`${fmt(a.response_us.p99)} / ${fmt(a.response_us.max)} µs`} /></div>
                  {a.scheduling.fallback_to_default === '1' && <div className="mt-2"><Banner kind="warn">The requested real-time scheduling was <b>not</b> applied ({a.scheduling.sched_request_error}); these numbers are for the default policy. On QNX run as a user permitted to use real-time priorities.</Banner></div>}
                  <div className="mt-2 text-mute">{a.verdict.statement}</div></div>}
              </div>
            </Card></>}
          <SchedulabilityCard />
        </div>
      </div>
    </Page>
  )
}

function SchedulabilityCard() {
  const [tasks, setTasks] = useState([{ name: 'control', C_us: 200, T_us: 1000, D_us: '', priority: 3 }, { name: 'sensor', C_us: 500, T_us: 5000, D_us: '', priority: 2 }, { name: 'logger', C_us: 2000, T_us: 20000, D_us: '', priority: 1 }])
  const [res, setRes] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const calc = async () => { setErr(null); try { setRes(await api.post('/realtime/schedulability', { tasks: tasks.map((t) => ({ ...t, D_us: t.D_us === '' ? null : +t.D_us })) })) } catch (e) { setErr((e as Error).message) } }
  const set = (i: number, k: string, v: any) => setTasks(tasks.map((t, j) => (j === i ? { ...t, [k]: v } : t)))
  return (
    <Card title="Static schedulability (what-if model — not a measurement)" actions={<><Btn onClick={() => setTasks([...tasks, { name: 't' + (tasks.length + 1), C_us: 100, T_us: 10000, D_us: '', priority: 1 }])}><Plus size={12} /></Btn><Btn primary onClick={calc}>Analyze</Btn></>}>
      <table className="w-full text-xs"><thead><tr><th className="th">Task</th><th className="th">C (µs)</th><th className="th">T (µs)</th><th className="th">D (µs)</th><th className="th">Priority (higher = more urgent)</th><th className="th">R (µs)</th><th className="th">Schedulable</th><th className="th" /></tr></thead><tbody>
        {tasks.map((t, i) => { const r = res?.tasks.find((x: any) => x.name === t.name); return (
          <tr key={i}><td className="td"><input className="inp" value={t.name} onChange={(e) => set(i, 'name', e.target.value)} /></td><td className="td"><input className="inp mono" type="number" value={t.C_us} onChange={(e) => set(i, 'C_us', +e.target.value)} /></td><td className="td"><input className="inp mono" type="number" value={t.T_us} onChange={(e) => set(i, 'T_us', +e.target.value)} /></td>
            <td className="td"><input className="inp mono" type="number" value={t.D_us} placeholder="=T" onChange={(e) => set(i, 'D_us', e.target.value)} /></td><td className="td"><input className="inp mono" type="number" value={t.priority} onChange={(e) => set(i, 'priority', +e.target.value)} /></td>
            <td className="td mono">{r ? fmt(r.response_time_us) : '—'}</td><td className="td">{r ? <Badge status={r.schedulable ? 'success' : 'failed'} label={r.schedulable ? 'yes' : 'NO'} /> : '—'}</td><td className="td"><Btn onClick={() => setTasks(tasks.filter((_, j) => j !== i))}><Trash2 size={12} /></Btn></td></tr>) })}
      </tbody></table>
      {err && <div className="mt-2"><Banner kind="error">{err}</Banner></div>}
      {res && <div className="mt-2 text-xs">Utilisation <b className="mono">{(res.utilisation * 100).toFixed(1)}%</b> (Liu &amp; Layland RM bound {(res.liu_layland_bound * 100).toFixed(1)}%) → <b className={res.schedulable ? 'text-ok' : 'text-bad'}>{res.schedulable ? 'schedulable' : 'NOT schedulable'}</b> under fixed-priority preemptive scheduling. <span className="text-mute">Model: {res.model}.</span></div>}
    </Card>
  )
}
