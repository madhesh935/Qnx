import { Download, FileText } from 'lucide-react'
import { useState } from 'react'
import { Btn, Card, Field, LoadState, Page } from '../components/ui'
import { useAsync } from '../hooks/useAsync'
import { api, downloadUrl } from '../services/api'
import { useApp } from '../stores/app'

export default function Reports() {
  const { projects, activeProjectId, notify } = useApp()
  const list = useAsync(() => api.get<any[]>('/reports'), [])
  const [sel, setSel] = useState<number | null>(null)
  const [title, setTitle] = useState('PocketLink Engineering Report')
  const [scope, setScope] = useState<'project' | 'all'>('project')
  const [busy, setBusy] = useState(false)
  const doc = useAsync(() => (sel ? api.get<any>('/reports/' + sel) : Promise.resolve(null)), [sel])
  const gen = async () => {
    setBusy(true)
    try { const r = await api.post('/reports', { project_id: scope === 'project' ? activeProjectId : null, title }); notify('success', `Report #${r.id} generated`); await list.reload(); setSel(r.id) }
    catch (e) { notify('error', (e as Error).message) } finally { setBusy(false) }
  }
  const dl = async (fmt: string) => { window.open(await downloadUrl(`/reports/${sel}/download?format=${fmt}`), '_blank') }
  return (
    <Page title="Engineering Reports" subtitle="Reports are generated from persisted evidence (builds, scans, migrations, executions, measurements) with provenance labels.">
      <div className="grid grid-cols-[320px_1fr] gap-4 h-[calc(100%-8px)]">
        <div className="space-y-4">
          <Card title="Generate">
            <div className="space-y-3">
              <Field label="Title"><input className="inp" value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
              <Field label="Scope"><select className="inp" value={scope} onChange={(e) => setScope(e.target.value as any)}>
                <option value="project">Active project ({projects.find((p) => p.id === activeProjectId)?.name ?? 'none'})</option><option value="all">All projects</option></select></Field>
              <Btn primary onClick={gen} disabled={busy}><FileText size={12} />{busy ? 'Generating…' : 'Generate report'}</Btn>
            </div>
          </Card>
          <Card title="History">
            <LoadState loading={list.loading} error={list.error} onRetry={list.reload} empty={!list.data?.length} emptyText="No reports yet.">
              {list.data?.map((r) => <button key={r.id} onClick={() => setSel(r.id)} className={`block w-full text-left px-2 py-1.5 rounded text-xs hover:bg-ink-700 ${sel === r.id ? 'bg-ink-700 text-accent' : ''}`}>#{r.id} {r.title}<div className="text-[10px] text-mute">{new Date(r.created_at).toLocaleString()} · {r.project ?? 'all projects'}</div></button>)}
            </LoadState>
          </Card>
        </div>
        <Card title={sel ? `Report #${sel}` : 'Preview'} className="min-h-[400px]" bodyClass="overflow-auto" actions={sel ? <><Btn onClick={() => dl('md')}><Download size={12} />.md</Btn><Btn onClick={() => dl('html')}><Download size={12} />.html</Btn></> : undefined}>
          <LoadState loading={doc.loading && !!sel} error={doc.error} empty={!sel} emptyText="Select or generate a report.">
            <pre className="mono text-[11.5px] whitespace-pre-wrap text-slate-300">{doc.data?.markdown}</pre>
          </LoadState>
        </Card>
      </div>
    </Page>
  )
}
