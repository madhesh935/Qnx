import { DiffEditor } from '@monaco-editor/react'
import { Hammer, Sparkles } from 'lucide-react'
import { useEffect, useState } from 'react'
import '../components/monacoSetup'
import { languageFor } from '../components/monacoSetup'
import { Badge, Banner, Btn, Card, Field, LoadState, Page, Tabs } from '../components/ui'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { useApp } from '../stores/app'

export default function MigrationStudio() {
  const { activeProjectId, notify, openFile } = useApp()
  const profiles = useAsync(() => api.get<any[]>('/hardware/profiles'), [])
  const sources = useAsync(() => (activeProjectId ? api.get<string[]>(`/projects/${activeProjectId}/sources`) : Promise.resolve([])), [activeProjectId])
  const ai = useAsync(() => api.get<any>('/migrate/ai-status'), [])
  const [file, setFile] = useState('')
  const [srcPlat, setSrcPlat] = useState<'arduino' | 'freertos' | 'generic'>('arduino')
  const [profile, setProfile] = useState('qnx_x86_64')
  const [tick, setTick] = useState('')
  const [an, setAn] = useState<any>(null)
  const [acc, setAcc] = useState<Set<string>>(new Set())
  const [res, setRes] = useState<any>(null)
  const [comp, setComp] = useState<any>(null)
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const [tab, setTab] = useState<'changes' | 'diff' | 'files' | 'unresolved'>('changes')
  const [fileSel, setFileSel] = useState('')
  const [aiOut, setAiOut] = useState<Record<string, any>>({})
  useEffect(() => { if (sources.data?.length && !sources.data.includes(file)) setFile(sources.data[0]) }, [sources.data])
  useEffect(() => { setAn(null); setRes(null); setComp(null) }, [file, srcPlat, profile, tick, activeProjectId])
  const body = (extra: object = {}) => ({ project_id: activeProjectId, file, source_platform: srcPlat, profile_id: profile, tick_rate_hz: tick ? +tick : null, ...extra })

  const analyze = async () => {
    setBusy('analyze'); setErr(null); setComp(null)
    try { const a = await api.post('/migrate/analyze', body()); setAn(a); setAcc(new Set(a.changes.filter((c: any) => c.default_accept).map((c: any) => c.id))); setRes(null); setTab('changes') } catch (e) { setErr((e as Error).message) } finally { setBusy('') }
  }
  const preview = async (save: 'none' | 'new_dir' | 'overwrite' = 'none') => {
    setBusy('apply'); setErr(null)
    try { const r = await api.post('/migrate/apply', body({ accepted: [...acc], save })); setRes(r); setFileSel(r.main_file); setTab('diff'); if (save !== 'none') notify('success', `Written: ${r.written.join(', ')}`) } catch (e) { setErr((e as Error).message) } finally { setBusy('') }
  }
  const compile = async () => {
    setBusy('compile'); setErr(null)
    try { setComp(await api.post('/migrate/compile', body({ accepted: [...acc], save: 'none' }))) } catch (e) { setErr((e as Error).message) } finally { setBusy('') }
  }
  const askAi = async (c: any) => {
    try { setAiOut({ ...aiOut, [c.id]: await api.post('/migrate/ai-suggest', { snippet: c.original, api: c.api, explanation: c.explanation, board: profiles.data?.find((p) => p.id === profile)?.board }) }) } catch (e) { notify('error', (e as Error).message) }
  }
  const toggle = (id: string) => setAcc((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n })
  const files = res ? Object.keys(res.files) : []
  return (
    <Page title="Migration Studio" subtitle="Deterministic, rule-based migration (Arduino / FreeRTOS / generic embedded C → QNX/POSIX). Your original files are never changed unless you explicitly overwrite."
      actions={<Btn primary onClick={analyze} disabled={!file || !!busy}>{busy === 'analyze' ? 'Analyzing…' : '1 · Analyze'}</Btn>}>
      <Card title="Source and destination">
        <div className="grid grid-cols-5 gap-3 items-end">
          <Field label="Source file"><select className="inp" value={file} onChange={(e) => setFile(e.target.value)}>{sources.data?.map((s) => <option key={s}>{s}</option>)}{!sources.data?.length && <option value="">(no source files)</option>}</select></Field>
          <Field label="Source platform"><select className="inp" value={srcPlat} onChange={(e) => setSrcPlat(e.target.value as any)}><option value="arduino">Arduino</option><option value="freertos">FreeRTOS</option><option value="generic">Generic embedded C / ESP-IDF</option></select></Field>
          <Field label="Destination (hardware profile)"><select className="inp" value={profile} onChange={(e) => setProfile(e.target.value)}>{profiles.data?.filter((p) => p.toolchain_adapter === 'qnx').map((p) => <option key={p.id} value={p.id}>{p.board}</option>)}</select></Field>
          <Field label="FreeRTOS tick rate (Hz)" hint="Required unless configTICK_RATE_HZ is a literal in the file"><input className="inp mono" value={tick} onChange={(e) => setTick(e.target.value.replace(/\D/g, ''))} placeholder="auto" /></Field>
          <Btn onClick={() => file && openFile(file)} disabled={!file}>Open in editor</Btn>
        </div>
      </Card>
      {err && <Banner kind="error">{err}</Banner>}
      {!an && !busy && <LoadState loading={false} error={null} empty emptyText="Pick a file and press Analyze."><></></LoadState>}
      {an && <>
        {an.notes.map((n: string) => <Banner key={n} kind="warn">{n}</Banner>)}
        <div className="flex items-center gap-2 text-xs"><span className="text-mute">{an.changes.length} proposed changes · {an.unresolved.length} need manual work · parser {an.parser} {an.needs_tick_rate && <> · FreeRTOS tick rate: {an.tick_rate.value ?? 'UNKNOWN'} ({an.tick_rate.source})</>}</span><span className="flex-1" />
          <Btn onClick={() => preview('none')} disabled={!!busy} primary>{busy === 'apply' ? 'Applying…' : '2 · Preview migration'}</Btn>
          <Btn onClick={compile} disabled={!!busy}><Hammer size={12} />{busy === 'compile' ? 'Compiling…' : '3 · Compile'}</Btn>
          <Btn onClick={() => preview('new_dir')} disabled={!!busy}>Save to migrated/</Btn>
          <Btn danger onClick={() => confirm(`Overwrite ${file} with the migrated source? This changes your original.`) && preview('overwrite')} disabled={!!busy}>Overwrite original</Btn></div>
        <Card title={<Tabs tabs={[{ id: 'changes', label: `Changes (${an.changes.length})` }, { id: 'diff', label: 'Side-by-side diff' }, { id: 'files', label: `Generated files${res ? ` (${files.length})` : ''}` }, { id: 'unresolved', label: `Unresolved (${an.unresolved.length})` }]} value={tab} onChange={setTab} />} bodyClass="overflow-auto">
          {tab === 'changes' && <>
            <div className="flex gap-2 mb-2"><Btn onClick={() => setAcc(new Set(an.changes.map((c: any) => c.id)))}>Accept all</Btn><Btn onClick={() => setAcc(new Set())}>Reject all</Btn><Btn onClick={() => setAcc(new Set(an.changes.filter((c: any) => c.kind !== 'manual').map((c: any) => c.id)))}>Only automatic</Btn></div>
            <LoadState loading={false} error={null} empty={!an.changes.length} emptyText="No migratable constructs found in this file."><table className="w-full text-xs"><thead><tr><th className="th w-8" /><th className="th">Line</th><th className="th">API</th><th className="th">Action</th><th className="th">Target status</th><th className="th">Explanation</th></tr></thead><tbody>
              {an.changes.map((c: any) => (
                <tr key={c.id} className={c.kind === 'manual' ? 'bg-amber-950/10' : ''}><td className="td"><input type="checkbox" checked={acc.has(c.id)} onChange={() => toggle(c.id)} /></td><td className="td mono">{c.line}</td><td className="td mono">{c.api}</td>
                  <td className="td mono">{c.kind === 'manual' ? <span className="text-warn">MANUAL marker</span> : c.kind === 'adapter' ? <span className="text-info">needs helper</span> : c.kind === 'replace' ? <>→ <span className="text-accent">{c.replacement.length > 40 ? c.replacement.slice(0, 40) + '…' : c.replacement}</span></> : c.kind}</td>
                  <td className="td"><Badge status={c.status} /></td><td className="td text-slate-300">{c.explanation}</td></tr>))}</tbody></table></LoadState></>}
          {tab === 'diff' && (res ? <div className="h-[460px]"><DiffEditor keepCurrentOriginalModel keepCurrentModifiedModel height="100%" theme="vs-dark" language={languageFor(res.main_file)} original={res.original} modified={res.migrated} options={{ readOnly: true, renderSideBySide: true, automaticLayout: true, fontSize: 12 }} /></div> : <div className="text-xs text-mute p-4">Press “Preview migration” to generate the migrated source.</div>)}
          {tab === 'files' && (res ? <div className="space-y-2"><div className="flex gap-1 flex-wrap">{files.map((f) => <button key={f} onClick={() => setFileSel(f)} className={`px-2 py-1 text-xs rounded border ${fileSel === f ? 'border-accent text-accent' : 'border-ink-500 text-mute'}`}>{f}</button>)}</div>
            <div className="h-[420px]"><DiffEditor keepCurrentOriginalModel keepCurrentModifiedModel height="100%" theme="vs-dark" language={languageFor(fileSel)} original="" modified={res.files[fileSel] ?? ''} options={{ readOnly: true, renderSideBySide: false, automaticLayout: true, fontSize: 12 }} /></div>
            <div className="text-[11px] text-mute">Helpers included: {res.helpers.join(', ') || 'none'} · AI-generated: no · Applied {res.applied.length} changes{res.skipped.length ? `, skipped ${res.skipped.length} (overlap)` : ''}</div></div> : <div className="text-xs text-mute p-4">Preview first.</div>)}
          {tab === 'unresolved' && <LoadState loading={false} error={null} empty={!an.unresolved.length} emptyText="Everything in this file maps to a rule."><div className="space-y-2">
            {an.unresolved.map((c: any) => (
              <div key={c.id} className="card p-2 text-xs"><div className="flex gap-2 items-center"><span className="mono text-accent cursor-pointer" onClick={() => openFile(file, c.line)}>line {c.line}</span><span className="mono">{c.api}</span><Badge status={c.status} /><span className="flex-1" />
                {ai.data?.configured ? <Btn onClick={() => askAi(c)}><Sparkles size={12} />Ask AI</Btn> : <span className="text-mute text-[10px]">AI assist not configured (optional)</span>}</div>
                <div className="text-slate-300 mt-1">{c.explanation}</div>{c.suggestion && <div className="text-mute mt-1">Suggestion: <span className="mono">{c.suggestion}</span></div>}
                {aiOut[c.id] && <div className="mt-2 border border-amber-900 rounded p-2 bg-amber-950/20"><div className="text-warn text-[10px] uppercase mb-1">{aiOut[c.id].label}</div><pre className="whitespace-pre-wrap mono text-[11px]">{aiOut[c.id].suggestion}</pre></div>}</div>))}</div></LoadState>}
        </Card>
        {comp && <Banner kind={comp.success ? 'ok' : 'error'} title={`Compile: ${comp.summary}`}>
          <div className="text-[11px]">Method: <b>{comp.method}</b>{comp.method !== 'qcc' && ' — QCC not used; this does not verify QNX API availability.'}</div>
          {comp.diagnostics?.length > 0 && <div className="mono mt-1 max-h-32 overflow-auto">{comp.diagnostics.slice(0, 20).map((d: any, i: number) => <div key={i}>{d.severity} {d.file.split('/').pop()}:{d.line} {d.message}{d.hint && <span className="text-accent"> → {d.hint}</span>}</div>)}</div>}
          {comp.errors?.length > 0 && <div className="mono mt-1">{comp.errors.join('; ')}</div>}</Banner>}
      </>}
    </Page>
  )
}
