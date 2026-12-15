import Editor from '@monaco-editor/react'
import { ArrowUp, Download, File as FileIcon, FilePenLine, Folder, FolderPlus, Info, Pencil, Play, Save, Search, Square, Trash2, Upload, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import '../components/monacoSetup'
import { languageFor } from '../components/monacoSetup'
import { DeviceBar, useActiveDevice } from '../components/DeviceBar'
import { PromptModal } from '../components/PromptModal'
import { Badge, Banner, Btn, Card, Kv, Modal, Page, Spinner, cx } from '../components/ui'
import { api } from '../services/api'
import { useApp } from '../stores/app'

interface Entry { name: string; type: 'dir' | 'file' | 'link'; size: number; mtime: number; mode: string | null; octal?: string | null }
const human = (n: number) => (n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1048576).toFixed(1)} MB`)
const join = (a: string, b: string) => (a.endsWith('/') ? a + b : a + '/' + b)
const parent = (p: string) => (p === '/' ? '/' : p.replace(/\/[^/]+\/?$/, '') || '/')

function Pane({ title, path, setPath, entries, sel, setSel, onOpen, err, loading, up }: { title: string; path: string; setPath: (p: string) => void; entries: Entry[]; sel: Entry | null; setSel: (e: Entry | null) => void; onOpen: (e: Entry) => void; err: string | null; loading: boolean; up: () => void }) {
  const [edit, setEdit] = useState(path)
  useEffect(() => setEdit(path), [path])
  return (
    <Card title={title} className="flex-1 min-w-0 h-[420px]" bodyClass="!p-0 flex flex-col">
      <div className="flex gap-1 p-1.5 border-b border-ink-600"><Btn onClick={up} title="Parent directory"><ArrowUp size={12} /></Btn><input className="inp mono" value={edit} onChange={(e) => setEdit(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && setPath(edit)} /></div>
      <div className="flex-1 overflow-auto">
        {loading && <div className="p-3"><Spinner /></div>}{err && <div className="p-2"><Banner kind="error">{err}</Banner></div>}
        {!loading && !err && <table className="w-full text-[11.5px]"><thead><tr><th className="th">Name</th><th className="th">Size</th><th className="th">Modified</th><th className="th">Permissions</th></tr></thead><tbody>
          {entries.length === 0 && <tr><td className="td text-mute" colSpan={4}>Empty directory</td></tr>}
          {entries.map((e) => (
            <tr key={e.name} onClick={() => setSel(e)} onDoubleClick={() => onOpen(e)} className={cx('cursor-pointer hover:bg-ink-700', sel?.name === e.name && 'bg-ink-700 text-accent')}>
              <td className="td"><span className="flex items-center gap-1.5">{e.type === 'dir' ? <Folder size={12} className="text-accent" /> : <FileIcon size={12} className="text-mute" />}{e.name}</span></td>
              <td className="td mono">{e.type === 'dir' ? '—' : human(e.size)}</td><td className="td mono text-mute">{e.mtime ? new Date(e.mtime * 1000).toLocaleString() : '—'}</td><td className="td mono text-mute">{e.mode ?? '—'}</td></tr>))}
        </tbody></table>}
      </div>
    </Card>
  )
}

function EditorModal({ tid, path, onClose }: { tid: number; path: string; onClose: () => void }) {
  const { notify, lastEvent } = useApp()
  const [text, setText] = useState<string | null>(null)
  const [saved, setSaved] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const [job, setJob] = useState<{ id: number; status: string; lines: string[]; exit?: number | null } | null>(null)
  useEffect(() => { api.get(`/files/${tid}/read?path=${encodeURIComponent(path)}`).then((r) => { if (r.binary) setErr('Binary file — not editable'); else { setText(r.content); setSaved(r.content) } }).catch((e) => setErr(e.message)) }, [tid, path])
  const save = async () => { try { await api.put(`/files/${tid}/write`, { path, content: text }); setSaved(text!); notify('success', `Saved ${path} on the device`); return true } catch (e) { notify('error', (e as Error).message); return false } }
  const dir = path.replace(/\/[^/]+$/, '') || '/'
  const base = path.split('/').pop()!
  const command = () => /\.py$/.test(base) ? `python3 ${JSON.stringify(base)}` : /\.sh$/.test(base) ? `sh ${JSON.stringify(base)}` : /\.(c)$/.test(base) ? `gcc -Wall ${JSON.stringify(base)} -o /tmp/pl_${base}.out && /tmp/pl_${base}.out` : /\.(cpp|cc)$/.test(base) ? `g++ -Wall ${JSON.stringify(base)} -o /tmp/pl_${base}.out && /tmp/pl_${base}.out` : null
  const run = async () => {
    const cmd = command(); if (!cmd) return notify('warn', 'No interpreter known for this file type')
    if (text !== saved && !(await save())) return
    try { const r = await api.post('/exec/run', { target_id: tid, remote_dir: dir, action: 'custom', command: cmd }); setJob({ id: r.id, status: 'running', lines: [] }) } catch (e) { notify('error', (e as Error).message) }
  }
  useEffect(() => {
    if (!job || job.status !== 'running') return
    const t = setInterval(async () => { const j = await api.get(`/exec/jobs/${job.id}?since=${job.lines.length}`); setJob((x) => x && { ...x, status: j.status, lines: [...x.lines, ...j.lines], exit: j.exit_code }) }, 500)
    return () => clearInterval(t)
  }, [job?.id, job?.status, job?.lines.length, lastEvent?.seq])
  return (
    <Modal title={`Edit on device — ${path}`} onClose={() => { if (text === saved || confirm('Discard unsaved changes?')) onClose() }} wide>
      {err ? <Banner kind="error">{err}</Banner> : text === null ? <Spinner /> : <div className="space-y-2">
        <div className="flex gap-2"><Btn primary onClick={save} disabled={text === saved}><Save size={12} />Save to device</Btn><Btn onClick={run} disabled={!command() || job?.status === 'running'}><Play size={12} />Save &amp; run</Btn>
          {job?.status === 'running' && <Btn danger onClick={() => api.post(`/exec/jobs/${job.id}/stop`)}><Square size={12} />Stop</Btn>}<span className="text-xs text-mute self-center">{text !== saved ? 'unsaved changes' : 'saved'} · runs in {dir}</span></div>
        <div className="h-[360px] border border-ink-600"><Editor height="100%" theme="vs-dark" language={languageFor(path)} value={text} onChange={(v) => setText(v ?? '')} options={{ fontSize: 13, automaticLayout: true, minimap: { enabled: false } }} /></div>
        {job && <div><div className="flex gap-2 text-xs mb-1"><Badge status={job.status === 'running' ? 'running' : job.status === 'success' ? 'success' : 'failed'} label={job.status} />{job.exit != null && <span className="mono">exit {job.exit}</span>}</div><pre className="mono text-[11.5px] bg-ink-950 p-2 rounded max-h-44 overflow-auto whitespace-pre-wrap">{job.lines.join('\n') || '(no output yet)'}</pre></div>}
      </div>}
    </Modal>
  )
}

export default function FileExplorer() {
  const { target, connected } = useActiveDevice()
  const { notify } = useApp()
  const [rPath, setRPath] = useState('~')
  const [rEntries, setREntries] = useState<Entry[]>([])
  const [rErr, setRErr] = useState<string | null>(null)
  const [rLoad, setRLoad] = useState(false)
  const [lPath, setLPath] = useState('')
  const [lEntries, setLEntries] = useState<Entry[]>([])
  const [lErr, setLErr] = useState<string | null>(null)
  const [lSel, setLSel] = useState<Entry | null>(null)
  const [rSel, setRSel] = useState<Entry | null>(null)
  const [dlg, setDlg] = useState<null | { kind: 'mkdir' | 'rename'; title: string; initial?: string }>(null)
  const [del, setDel] = useState<Entry | null>(null)
  const [props, setProps] = useState<any>(null)
  const [edit, setEdit] = useState<string | null>(null)
  const [q, setQ] = useState('')
  const [results, setResults] = useState<string[] | null>(null)
  const [xfers, setXfers] = useState<any[]>([])
  const tid = target?.id

  const loadR = useCallback(async (p: string) => {
    if (!tid || !connected) return
    setRLoad(true); setRErr(null); setRSel(null)
    try { const r = await api.get(`/files/${tid}/list?path=${encodeURIComponent(p)}`); setRPath(r.path); setREntries(r.entries) } catch (e) { setRErr((e as Error).message) } finally { setRLoad(false) }
  }, [tid, connected])
  const loadL = useCallback(async (p?: string) => {
    setLErr(null); setLSel(null)
    try { const r = await api.get(`/files/local${p ? '?path=' + encodeURIComponent(p) : ''}`); setLPath(r.path); setLEntries(r.entries) } catch (e) { setLErr((e as Error).message) }
  }, [])
  useEffect(() => { loadL() }, [loadL])
  useEffect(() => { setRPath('~'); setREntries([]); if (connected) loadR('~') }, [tid, connected])
  useEffect(() => { const t = setInterval(() => api.get<any[]>('/transfers').then(setXfers).catch(() => {}), 800); return () => clearInterval(t) }, [])
  const wasRunning = useRef(false)
  useEffect(() => { const r = xfers.some((x) => x.status === 'running'); if (wasRunning.current && !r) { loadR(rPath); loadL(lPath) } wasRunning.current = r }, [xfers])

  const upload = async () => {
    if (!lSel || !tid) return
    try { await api.post(`/files/${tid}/transfer`, { kind: 'upload', local: join(lPath, lSel.name), remote: lSel.type === 'dir' ? rPath : join(rPath, lSel.name) }) } catch (e) { notify('error', (e as Error).message) }
  }
  const download = async () => {
    if (!rSel || !tid) return
    try { await api.post(`/files/${tid}/transfer`, { kind: 'download', local: rSel.type === 'dir' ? join(lPath, rSel.name) : lPath, remote: join(rPath, rSel.name) }) } catch (e) { notify('error', (e as Error).message) }
  }
  const doDlg = async (v: string) => {
    if (!tid || !dlg) return
    try {
      if (dlg.kind === 'mkdir') await api.post(`/files/${tid}/mkdir`, { path: join(rPath, v) })
      else if (rSel) await api.post(`/files/${tid}/rename`, { path: join(rPath, rSel.name), new_path: v.startsWith('/') ? v : join(rPath, v) })
      loadR(rPath)
    } catch (e) { notify('error', (e as Error).message) }
    setDlg(null)
  }
  const doDelete = async () => { if (!tid || !del) return; try { await api.post(`/files/${tid}/delete`, { path: join(rPath, del.name), confirm: true }); notify('success', `Deleted ${del.name}`); loadR(rPath) } catch (e) { notify('error', (e as Error).message) } setDel(null) }
  const showProps = async () => { if (rSel && tid) try { setProps(await api.get(`/files/${tid}/props?path=${encodeURIComponent(join(rPath, rSel.name))}`)) } catch (e) { notify('error', (e as Error).message) } }
  const search = async () => { if (tid && q) try { setResults((await api.get(`/files/${tid}/search?q=${encodeURIComponent(q)}&root=${encodeURIComponent(rPath)}`)).results) } catch (e) { notify('error', (e as Error).message) } }
  const openR = (e: Entry) => (e.type === 'dir' ? loadR(join(rPath, e.name)) : setEdit(join(rPath, e.name)))

  return (
    <Page title="File Explorer" subtitle="Dual-pane SFTP: your computer on the left, the connected device on the right. Edit device files in Monaco, save back and run them.">
      <DeviceBar />
      {!connected && <Banner kind="info">Connect to a device to browse its files. If the connection works but listing fails with “no SFTP subsystem”, the image has no sftp-server (common on minimal QNX/embedded images) — use the terminal.</Banner>}
      <div className="flex flex-wrap gap-2">
        <Btn primary onClick={upload} disabled={!lSel || !connected}><Upload size={12} />Upload →</Btn><Btn primary onClick={download} disabled={!rSel || !connected}><Download size={12} />← Download</Btn>
        <Btn onClick={() => setDlg({ kind: 'mkdir', title: 'New directory on device' })} disabled={!connected}><FolderPlus size={12} />New folder</Btn>
        <Btn onClick={() => rSel && setDlg({ kind: 'rename', title: 'Rename / move', initial: join(rPath, rSel.name) })} disabled={!rSel}><Pencil size={12} />Rename / move</Btn>
        <Btn danger onClick={() => rSel && setDel(rSel)} disabled={!rSel}><Trash2 size={12} />Delete</Btn><Btn onClick={showProps} disabled={!rSel}><Info size={12} />Properties</Btn>
        <Btn onClick={() => rSel && rSel.type !== 'dir' && setEdit(join(rPath, rSel.name))} disabled={!rSel || rSel.type === 'dir'}><FilePenLine size={12} />Edit / run</Btn>
        <div className="flex gap-1 ml-auto"><input className="inp !w-48" placeholder="search names under current dir" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && search()} /><Btn onClick={search} disabled={!q || !connected}><Search size={12} /></Btn></div>
      </div>
      <div className="flex gap-4">
        <Pane title="This computer" path={lPath} setPath={loadL} entries={lEntries} sel={lSel} setSel={setLSel} err={lErr} loading={false} up={() => loadL(parent(lPath))} onOpen={(e) => e.type === 'dir' && loadL(join(lPath, e.name))} />
        <Pane title={`Device${target ? ' — ' + target.name : ''}`} path={rPath} setPath={loadR} entries={rEntries} sel={rSel} setSel={setRSel} err={rErr} loading={rLoad} up={() => loadR(parent(rPath))} onOpen={openR} />
      </div>
      {results && <Card title={`Search results (${results.length})`} actions={<Btn onClick={() => setResults(null)}><X size={12} /></Btn>}><div className="max-h-40 overflow-auto mono text-xs">{results.length === 0 ? 'No matches.' : results.map((r) => <div key={r} className="py-0.5 cursor-pointer hover:text-accent" onClick={() => { loadR(parent(r)); setResults(null) }}>{r}</div>)}</div></Card>}
      <Card title="Transfers"><div className="space-y-1.5 text-xs">{xfers.length === 0 && <span className="text-mute">No transfers yet.</span>}
        {xfers.slice(0, 6).map((x) => { const pct = x.total ? Math.min(100, Math.round((100 * (x.bytes + (x._cur_done ?? 0))) / x.total)) : x.status === 'done' ? 100 : 0
          return <div key={x.id} className="flex items-center gap-3"><Badge status={x.status === 'done' ? 'success' : x.status === 'running' ? 'running' : x.status === 'cancelled' ? 'warning' : 'failed'} label={x.status} /><span className="w-16">{x.kind}</span><span className="mono truncate w-64" title={x.current ?? ''}>{x.current ?? x.src}</span>
            <div className="flex-1 h-2 bg-ink-700 rounded overflow-hidden"><div className="h-full bg-accent" style={{ width: pct + '%' }} /></div><span className="mono w-28 text-right">{human(x.bytes)} / {human(x.total)}</span>
            {x.status === 'running' && <Btn danger onClick={() => api.post(`/transfers/${x.id}/cancel`)}>Cancel</Btn>}{x.error && <span className="text-bad">{x.error}</span>}</div> })}</div></Card>
      {dlg && <PromptModal title={dlg.title} label={dlg.kind === 'mkdir' ? 'Directory name' : 'New path (absolute, or relative to the current directory)'} initial={dlg.initial} onSubmit={doDlg} onClose={() => setDlg(null)} />}
      {del && <Modal title="Delete from device?" onClose={() => setDel(null)}><p className="text-sm mb-1">This permanently deletes <span className="mono text-bad">{join(rPath, del.name)}</span>{del.type === 'dir' ? ' and everything inside it' : ''}.</p><p className="text-xs text-mute mb-4">It cannot be undone.</p><div className="flex justify-end gap-2"><Btn onClick={() => setDel(null)}>Cancel</Btn><Btn danger onClick={doDelete}>Delete permanently</Btn></div></Modal>}
      {props && <Modal title="Properties" onClose={() => setProps(null)}><div className="space-y-1"><Kv k="Path" v={props.path} /><Kv k="Type" v={props.type} /><Kv k="Size" v={`${props.size} bytes`} /><Kv k="Permissions" v={`${props.mode} (${props.octal})`} /><Kv k="Owner uid:gid" v={`${props.uid}:${props.gid}`} /><Kv k="Modified" v={new Date(props.mtime * 1000).toLocaleString()} />{props.link_target && <Kv k="Link target" v={props.link_target} />}</div>
        <div className="mt-3 flex gap-2 items-center text-xs"><span className="text-mute">chmod</span><input id="chm" className="inp mono !w-20" defaultValue={props.octal?.replace('0o', '')} /><Btn onClick={async () => { try { await api.post(`/files/${tid}/chmod`, { path: props.path, mode: (document.getElementById('chm') as HTMLInputElement).value }); notify('success', 'Permissions changed'); setProps(null); loadR(rPath) } catch (e) { notify('error', (e as Error).message) } }}>Apply</Btn></div></Modal>}
      {edit && tid && <EditorModal tid={tid} path={edit} onClose={() => setEdit(null)} />}
    </Page>
  )
}
