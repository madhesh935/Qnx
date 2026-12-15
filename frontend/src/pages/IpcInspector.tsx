import { Play } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Badge, Banner, Btn, Card, Field, Kv, LoadState, Page, Prov, Stat, fmt, latestSteps } from '../components/ui'
import { useAsync, usePoll } from '../hooks/useAsync'
import { api } from '../services/api'
import { useApp } from '../stores/app'
import { Provenance } from './RealTimeAnalyzer'

const TT = { contentStyle: { background: '#0f1a2e', border: '1px solid #2a3b5c', fontSize: 11 }, labelStyle: { color: '#a3b0c8' } }
export default function IpcInspector() {
  const { targets, activeTargetId, setActiveTarget, notify, env } = useApp()
  const runs = useAsync(() => api.get<any[]>('/ipc/runs'), [])
  const [mode, setMode] = useState<'target' | 'host'>('target')
  const [p, setP] = useState({ iterations: 5000, msg_size: 64 })
  const [runId, setRunId] = useState<number | null>(null)
  const run = usePoll(runId, (id) => api.get<any>('/ipc/runs/' + id), (r) => r.status !== 'running', 1000)
  useEffect(() => { if (run && run.status !== 'running') runs.reload() }, [run?.status])
  const start = async () => { try { const r = await api.post('/ipc/run', { mode, target_id: mode === 'target' ? activeTargetId : null, params: p }); setRunId(r.id); runs.reload() } catch (e) { notify('error', (e as Error).message) } }
  const a = run?.data?.analysis
  return (
    <Page title="IPC Inspector" subtitle="Round-trip time of native QNX message passing (ChannelCreate / ConnectAttach / MsgSend / MsgReceive / MsgReply) between two processes ON the target."
      actions={<Btn primary onClick={start} disabled={mode === 'target' && !activeTargetId}><Play size={12} />Run IPC benchmark</Btn>}>
      <Banner kind="info" title="Where native QNX IPC runs">Message passing happens between processes on the QNX target — never directly between your Windows/Linux host and QNX. The client process measures each round trip with CLOCK_MONOTONIC and writes the samples to the target's disk; PocketLink retrieves them after the run. In Host mode a POSIX socketpair is used instead and is labelled as such — it is not QNX IPC.</Banner>
      {mode === 'target' && !env?.toolchains?.qnx?.found && <Banner kind="warn">No QNX SDP detected here: the benchmark cannot be compiled with qcc, so a target run will fail with a clear message.</Banner>}
      <div className="grid grid-cols-[320px_1fr] gap-4">
        <div className="space-y-4">
          <Card title="Parameters"><div className="space-y-3">
            <Field label="Where to run"><select className="inp" value={mode} onChange={(e) => setMode(e.target.value as any)}><option value="target">QNX target over SSH</option><option value="host">This machine (socketpair, NOT QNX IPC)</option></select></Field>
            {mode === 'target' && <Field label="Target"><select className="inp" value={activeTargetId ?? ''} onChange={(e) => setActiveTarget(+e.target.value)}>{!targets.length && <option>(none registered)</option>}{targets.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></Field>}
            <Field label="Round trips"><input className="inp mono" type="number" value={p.iterations} onChange={(e) => setP({ ...p, iterations: +e.target.value })} /></Field>
            <Field label="Message size (bytes)"><input className="inp mono" type="number" value={p.msg_size} onChange={(e) => setP({ ...p, msg_size: +e.target.value })} /></Field>
          </div></Card>
          <Card title="History"><LoadState loading={runs.loading} error={runs.error} onRetry={runs.reload} empty={!runs.data?.length} emptyText="No IPC runs yet.">
            {runs.data?.map((r) => <button key={r.id} onClick={() => setRunId(r.id)} className={`block w-full text-left px-2 py-1.5 rounded text-xs hover:bg-ink-700 ${runId === r.id ? 'bg-ink-700' : ''}`}><div className="flex gap-2 items-center">#{r.id} {r.mode}<Badge status={r.status} /><Prov p={r.provenance} /></div><div className="text-[10px] text-mute">{r.summary ? `mean ${fmt(r.summary.mean_us, 2)} µs · p99 ${fmt(r.summary.p99_us, 2)} µs` : r.error ?? ''}</div></button>)}</LoadState></Card>
        </div>
        <div className="space-y-4 min-w-0">
          {!run && <Card title="Result"><LoadState loading={false} error={null} empty emptyText="Run the benchmark or select a run."><></></LoadState></Card>}
          {run && <Card title={`Run #${run.id}`} actions={<><Prov p={run.provenance} /><Badge status={run.status} /></>}>
            <ol className="text-xs space-y-0.5">{latestSteps(run.data.steps).map((s: any, i: number) => <li key={i} className="flex gap-2"><Badge status={s.status === 'ok' ? 'success' : s.status === 'running' ? 'running' : 'failed'} label={s.status} /><span>{s.name}</span><span className="mono text-mute truncate">{s.detail}</span></li>)}</ol>
            {run.data.error && <div className="mt-2"><Banner kind="error">{run.data.error}</Banner></div>}</Card>}
          {a && <>
            <Provenance prov={run.provenance} label={run.data.label} />
            <div className="flex flex-wrap gap-3"><Stat label="Mechanism" value={<span className="text-sm">{a.mechanism}</span>} /><Stat label="Mean RTT" value={fmt(a.rtt_us.mean, 2)} unit="µs" /><Stat label="Min" value={fmt(a.rtt_us.min, 2)} unit="µs" /><Stat label="P50" value={fmt(a.rtt_us.p50, 2)} unit="µs" /><Stat label="P95" value={fmt(a.rtt_us.p95, 2)} unit="µs" /><Stat label="P99" value={fmt(a.rtt_us.p99, 2)} unit="µs" /><Stat label="Max" value={fmt(a.rtt_us.max, 2)} unit="µs" /><Stat label="Throughput" value={fmt(a.throughput_msgs_per_s, 0)} unit="msg/s" /></div>
            <div className="grid grid-cols-2 gap-4">
              <Card title="RTT over time"><div className="h-60"><ResponsiveContainer><LineChart data={a.series}><CartesianGrid stroke="#1d2b45" /><XAxis dataKey="i" stroke="#7b8aa6" fontSize={10} /><YAxis stroke="#7b8aa6" fontSize={10} unit="µs" /><Tooltip {...TT} /><Line dataKey="rtt_us" stroke="#22d3ee" dot={false} strokeWidth={1} isAnimationActive={false} /></LineChart></ResponsiveContainer></div></Card>
              <Card title="RTT distribution"><div className="h-60"><ResponsiveContainer><BarChart data={a.histogram.map((b: any) => ({ x: b.from_us.toFixed(1), count: b.count }))}><CartesianGrid stroke="#1d2b45" /><XAxis dataKey="x" stroke="#7b8aa6" fontSize={10} /><YAxis stroke="#7b8aa6" fontSize={10} /><Tooltip {...TT} /><Bar dataKey="count" fill="#22d3ee" isAnimationActive={false} /></BarChart></ResponsiveContainer></div></Card>
            </div>
            <Card title="Details"><div className="grid grid-cols-2 gap-x-6"><Kv k="Message size" v={a.msg_size + ' bytes'} /><Kv k="Round trips" v={a.iterations} /><Kv k="OS / machine" v={run.data.remote ? `${run.data.remote.os} / ${run.data.remote.machine}` : 'this host'} /><Kv k="Compiled for" v={a.meta.compiled_for} /></div></Card></>}
        </div>
      </div>
    </Page>
  )
}
