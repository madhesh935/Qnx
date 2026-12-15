import { ScanSearch } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Badge, Banner, Btn, Card, Field, LoadState, Page, Stat, Tabs, fmt } from '../components/ui'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { useApp } from '../stores/app'
import type { Finding } from '../types'

const STATUSES = ['supported', 'supported_with_adapter', 'driver_required', 'unknown', 'unsupported']
export default function CompatibilityScanner() {
  const { activeProjectId, projects, openFile, notify } = useApp()
  const profiles = useAsync(() => api.get<any[]>('/hardware/profiles'), [])
  const hist = useAsync(() => api.get<any[]>('/scans' + (activeProjectId ? `?project_id=${activeProjectId}` : '')), [activeProjectId])
  const [profile, setProfile] = useState('qnx_x86_64')
  const [platform, setPlatform] = useState('auto')
  const [rep, setRep] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [filter, setFilter] = useState<string>('all')
  const [tab, setTab] = useState<'findings' | 'score' | 'caps'>('findings')
  useEffect(() => setRep(null), [activeProjectId])
  const run = async () => {
    if (!activeProjectId) return
    setBusy(true); setErr(null)
    try { setRep(await api.post('/scan', { project_id: activeProjectId, profile_id: profile, source_platform: platform })); hist.reload() } catch (e) { setErr((e as Error).message); notify('error', (e as Error).message) } finally { setBusy(false) }
  }
  const project = projects.find((p) => p.id === activeProjectId)
  const rows: Finding[] = rep ? rep.findings.filter((f: Finding) => filter === 'all' || f.status === filter) : []
  return (
    <Page title="Compatibility Scanner" subtitle="Static analysis of your source (tree-sitter) against a target's capabilities. The score is derived only from the listed findings by documented rules."
      actions={<Btn primary onClick={run} disabled={busy || !activeProjectId}><ScanSearch size={12} />{busy ? 'Scanning…' : 'Scan project'}</Btn>}>
      <Card title="Scan configuration">
        <div className="grid grid-cols-4 gap-3 items-end">
          <Field label="Project"><div className="inp">{project?.name ?? '— none —'}</div></Field>
          <Field label="Target hardware profile"><select className="inp" value={profile} onChange={(e) => setProfile(e.target.value)}>{profiles.data?.map((p) => <option key={p.id} value={p.id}>{p.board}</option>)}</select></Field>
          <Field label="Source platform"><select className="inp" value={platform} onChange={(e) => setPlatform(e.target.value)}><option value="auto">Auto-detect</option><option value="arduino">Arduino</option><option value="freertos">FreeRTOS</option><option value="esp-idf">ESP-IDF</option><option value="posix">POSIX</option></select></Field>
          <div className="text-[11px] text-mute">Scans all .c/.cpp/.h/.ino files in the project (build and migrated folders excluded).</div>
        </div>
      </Card>
      {err && <Banner kind="error">{err}</Banner>}
      {!rep && !busy && <Card title="Result"><LoadState loading={false} error={null} empty emptyText={activeProjectId ? 'Run a scan to see findings.' : 'Create or select a project first.'}><></></LoadState></Card>}
      {rep && <>
        <div className="flex gap-3 flex-wrap">
          <Stat label="Compatibility score" value={rep.score.score} unit="/100" tone={rep.score.score >= 85 ? 'ok' : rep.score.score >= 60 ? 'warn' : 'bad'} />
          <Stat label="Findings" value={rep.findings.length} /><Stat label="Manual review" value={rep.manual_review_count} tone={rep.manual_review_count ? 'warn' : 'ok'} />
          {STATUSES.map((s) => <Stat key={s} label={s.replace(/_/g, ' ')} value={rep.counts[s] ?? 0} />)}
        </div>
        <Banner kind="info" title={`Target: ${rep.board}`}>Parser: {rep.files.map((f: any) => `${f.file} (${f.parser}, platform ${f.platform})`).join('; ')}. {rep.notes[0]}</Banner>
        <Card title={<Tabs tabs={[{ id: 'findings', label: `Findings (${rep.findings.length})` }, { id: 'score', label: 'Score explanation' }, { id: 'caps', label: 'Required capabilities' }]} value={tab} onChange={setTab} />}>
          {tab === 'findings' && <>
            <div className="flex gap-2 mb-2 text-xs items-center">Filter: {['all', ...STATUSES].map((s) => <button key={s} onClick={() => setFilter(s)} className={`px-2 py-0.5 rounded border ${filter === s ? 'border-accent text-accent' : 'border-ink-500 text-mute'}`}>{s.replace(/_/g, ' ')}</button>)}</div>
            <LoadState loading={false} error={null} empty={!rows.length} emptyText="No findings with this filter.">
              <table className="w-full text-xs"><thead><tr><th className="th">Location</th><th className="th">API</th><th className="th">Status</th><th className="th">Sev.</th><th className="th">Explanation</th><th className="th">Suggested replacement</th><th className="th">Adapter</th><th className="th">Conf.</th><th className="th">Review</th></tr></thead><tbody>
                {rows.map((f, i) => (
                  <tr key={i} className="hover:bg-ink-700/60 cursor-pointer" onClick={() => openFile(f.file, f.line)} title="Open in Code Workspace">
                    <td className="td mono whitespace-nowrap text-accent">{f.file}:{f.line}</td><td className="td mono">{f.api}</td><td className="td"><Badge status={f.status} /></td><td className="td"><Badge status={f.severity} /></td>
                    <td className="td text-slate-300 max-w-[360px]">{f.explanation}</td><td className="td text-mute max-w-[220px]">{f.suggestion ?? '—'}</td><td className="td mono text-mute">{f.adapter ?? '—'}</td><td className="td mono">{Math.round(f.confidence * 100)}%</td><td className="td">{f.manual_review ? <Badge status="warning" label="manual" /> : <span className="text-mute">no</span>}</td></tr>))}
              </tbody></table>
            </LoadState></>}
          {tab === 'score' && <div className="text-xs space-y-3">
            <div className="mono card p-2">{rep.score.rules.formula} → 100 − {fmt(rep.score.total_penalty, 0)} = <b className="text-accent">{rep.score.score}</b> ({rep.score.grade})</div>
            <div>Penalty weights: {Object.entries<number>(rep.score.rules.status_weight).map(([k, v]) => `${k.replace(/_/g, ' ')}=${v}`).join(', ')}; +{rep.score.rules.manual_review_extra} if manual review is needed; each (API, status) pair counts at most {rep.score.rules.max_repeat_per_api_status}×; unrecognised headers weigh {rep.score.rules.unknown_header_weight}.</div>
            <table className="w-full"><thead><tr><th className="th">Location</th><th className="th">API</th><th className="th">Status</th><th className="th">Penalty</th></tr></thead><tbody>
              {rep.score.breakdown.map((b: any, i: number) => <tr key={i}><td className="td mono">{b.file}:{b.line}</td><td className="td mono">{b.api}</td><td className="td"><Badge status={b.status} /></td><td className="td mono">−{b.penalty}</td></tr>)}</tbody></table></div>}
          {tab === 'caps' && <LoadState loading={false} error={null} empty={!rep.required_capabilities.rows.length} emptyText="The source requires no hardware capabilities from the capability database.">
            <table className="w-full text-xs"><thead><tr><th className="th">Capability required by source</th><th className="th">On {rep.board}</th><th className="th">Note</th></tr></thead><tbody>
              {rep.required_capabilities.rows.map((r: any) => <tr key={r.capability}><td className="td">{r.label}</td><td className="td"><Badge status={r.status} /></td><td className="td text-slate-300">{r.note}{r.runtime_evidence && <div className="text-ok mono">runtime evidence: {r.runtime_evidence.device_nodes.join(', ')}</div>}</td></tr>)}</tbody></table></LoadState>}
        </Card>
      </>}
      <Card title="Scan history"><LoadState loading={hist.loading} error={hist.error} empty={!hist.data?.length} emptyText="No scans yet." onRetry={hist.reload}>
        <table className="w-full text-xs"><tbody>{hist.data?.map((h) => <tr key={h.id} className="cursor-pointer hover:bg-ink-700/60" onClick={async () => { try { setRep(await api.get('/scans/' + h.id)); setProfile((await api.get<any>('/scans/' + h.id)).profile_id) } catch (e) { notify('error', (e as Error).message) } }}><td className="td mono">#{h.id}</td><td className="td">{new Date(h.created_at).toLocaleString()}</td><td className="td">{h.board}</td><td className="td mono">{h.score}/100</td><td className="td">{h.findings} findings</td></tr>)}</tbody></table></LoadState></Card>
    </Page>
  )
}
