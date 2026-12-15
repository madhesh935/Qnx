import Editor, { type OnMount } from '@monaco-editor/react'
import { MonitorSmartphone, ChevronDown, ChevronRight, File as FileIcon, FilePlus, Folder, FolderPlus, Hammer, Pencil, Plus, Save, Settings2, Trash2, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import '../components/monacoSetup'
import { languageFor, monaco } from '../components/monacoSetup'
import { PromptModal } from '../components/PromptModal'
import { RemoteRunPanel } from '../components/RemoteRunPanel'
import { Banner, Btn, Field, Modal, Spinner, cx } from '../components/ui'
import { api } from '../services/api'
import { useApp } from '../stores/app'
import type { Manifest, TreeNode } from '../types'

interface Tab { path: string; content: string; saved: string; binary?: boolean }

function Tree({ nodes, sel, open, toggle, onPick, depth = 0 }: { nodes: TreeNode[]; sel: string | null; open: Set<string>; toggle: (p: string) => void; onPick: (n: TreeNode) => void; depth?: number }) {
  return <>{nodes.map((n) => (
    <div key={n.path}>
      <div onClick={() => (n.type === 'dir' ? toggle(n.path) : null, onPick(n))} style={{ paddingLeft: 8 + depth * 12 }}
        className={cx('flex items-center gap-1 py-[3px] pr-2 cursor-pointer text-[12px] hover:bg-ink-700', sel === n.path && 'bg-ink-700 text-accent')}>
        {n.type === 'dir' ? (open.has(n.path) ? <ChevronDown size={12} /> : <ChevronRight size={12} />) : <span className="w-3" />}
        {n.type === 'dir' ? <Folder size={13} className="text-mute" /> : <FileIcon size={13} className="text-mute" />}<span className="truncate">{n.name}</span>
      </div>
      {n.type === 'dir' && open.has(n.path) && n.children && <Tree nodes={n.children} sel={sel} open={open} toggle={toggle} onPick={onPick} depth={depth + 1} />}
    </div>))}</>
}

export default function CodeWorkspace() {
  const { activeProjectId, projects, loadProjects, notify, openReq, lastDiagnostics, build, setActiveProject } = useApp()
  const project = projects.find((p) => p.id === activeProjectId)
  const [tree, setTree] = useState<TreeNode[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [tabs, setTabs] = useState<Tab[]>([])
  const [active, setActive] = useState<string | null>(null)
  const [openDirs, setOpenDirs] = useState<Set<string>>(new Set())
  const [sel, setSel] = useState<TreeNode | null>(null)
  const [prompt, setPrompt] = useState<null | { kind: 'file' | 'dir' | 'rename'; title: string; initial?: string }>(null)
  const [showNew, setShowNew] = useState(false)
  const [showManifest, setShowManifest] = useState(false)
  const [showRun, setShowRun] = useState(false)
  const editorRef = useRef<Parameters<OnMount>[0] | null>(null)
  const tabsRef = useRef<Tab[]>([]); tabsRef.current = tabs
  const activeRef = useRef<string | null>(null); activeRef.current = active

  const loadTree = useCallback(async () => {
    if (!activeProjectId) { setTree(null); return }
    try { setErr(null); setTree(await api.get('/projects/' + activeProjectId + '/tree')) } catch (e) { setErr((e as Error).message) }
  }, [activeProjectId])
  useEffect(() => { setTabs([]); setActive(null); setSel(null); loadTree() }, [activeProjectId, loadTree])

  const openPath = useCallback(async (path: string, line?: number) => {
    if (!activeProjectId) return
    if (!tabsRef.current.some((t) => t.path === path)) {
      try { const f = await api.get('/projects/' + activeProjectId + '/file?path=' + encodeURIComponent(path)); setTabs((t) => [...t, { path, content: f.content, saved: f.content, binary: f.binary }]) }
      catch (e) { notify('error', (e as Error).message); return }
    }
    setActive(path)
    if (line) setTimeout(() => { editorRef.current?.revealLineInCenter(line); editorRef.current?.setPosition({ lineNumber: line, column: 1 }); editorRef.current?.focus() }, 150)
  }, [activeProjectId, notify])
  useEffect(() => { if (openReq && activeProjectId) openPath(openReq.path, openReq.line) }, [openReq?.ts, activeProjectId])

  const save = useCallback(async (path?: string) => {
    const p = path ?? activeRef.current; const t = tabsRef.current.find((x) => x.path === p)
    if (!t || !activeProjectId) return
    try { await api.put('/projects/' + activeProjectId + '/file', { path: t.path, content: t.content }); setTabs((ts) => ts.map((x) => (x.path === t.path ? { ...x, saved: t.content } : x))); if (t.path === 'pocketlink.json') loadProjects() }
    catch (e) { notify('error', `Save failed: ${(e as Error).message}`) }
  }, [activeProjectId, notify, loadProjects])
  const buildNow = useCallback(async () => {
    if (!activeProjectId) return
    await Promise.all(tabsRef.current.filter((t) => t.content !== t.saved).map((t) => save(t.path)))
    try { await api.post('/build', { project_id: activeProjectId }) } catch (e) { notify('error', (e as Error).message) }
  }, [activeProjectId, save, notify])

  // compiler diagnostics -> editor markers
  const applyMarkers = useCallback(() => {
    for (const t of tabsRef.current) {
      const m = monaco.editor.getModels().find((x) => x.uri.path.endsWith('/' + t.path) || x.uri.path === t.path)
      if (!m) continue
      const marks = lastDiagnostics.filter((d: any) => d.file && (d.file.endsWith(t.path) || t.path.endsWith(d.file.split('/').pop()))).map((d: any) => ({
        severity: d.severity === 'error' ? monaco.MarkerSeverity.Error : d.severity === 'warning' ? monaco.MarkerSeverity.Warning : monaco.MarkerSeverity.Info,
        message: d.message + (d.hint ? `\n→ ${d.hint}` : ''), startLineNumber: d.line, startColumn: d.col || 1, endLineNumber: d.line, endColumn: (d.col || 1) + 40, source: 'qcc/gcc' }))
      monaco.editor.setModelMarkers(m, 'pocketlink', marks)
    }
  }, [lastDiagnostics])
  useEffect(() => { applyMarkers() }, [applyMarkers, tabs.length, active])

  const onMount: OnMount = (ed, mon) => {
    editorRef.current = ed
    ed.addCommand(mon.KeyMod.CtrlCmd | mon.KeyCode.KeyS, () => save())
    ed.addCommand(mon.KeyMod.CtrlCmd | mon.KeyCode.KeyB, () => buildNow())
    ed.addCommand(mon.KeyMod.CtrlCmd | mon.KeyCode.KeyW, () => closeTab(activeRef.current!))
    applyMarkers()
  }
  const closeTab = (p: string) => {
    const t = tabsRef.current.find((x) => x.path === p)
    if (t && t.content !== t.saved && !confirm(`Discard unsaved changes to ${p}?`)) return
    const rest = tabsRef.current.filter((x) => x.path !== p); setTabs(rest); if (activeRef.current === p) setActive(rest[rest.length - 1]?.path ?? null)
  }
  const doPrompt = async (v: string) => {
    if (!prompt || !activeProjectId) return
    const base = sel ? (sel.type === 'dir' ? sel.path : sel.path.split('/').slice(0, -1).join('/')) : ''
    try {
      if (prompt.kind === 'file') { const path = (base ? base + '/' : '') + v; await api.put(`/projects/${activeProjectId}/file`, { path, content: '' }); await loadTree(); openPath(path) }
      else if (prompt.kind === 'dir') { await api.post(`/projects/${activeProjectId}/mkdir`, { path: (base ? base + '/' : '') + v }); await loadTree() }
      else if (sel) { await api.post(`/projects/${activeProjectId}/rename`, { path: sel.path, new_path: v }); setTabs((ts) => ts.map((t) => (t.path === sel.path ? { ...t, path: v } : t))); if (active === sel.path) setActive(v); await loadTree(); loadProjects() }
    } catch (e) { notify('error', (e as Error).message) }
    setPrompt(null)
  }
  const del = async () => {
    if (!sel || !activeProjectId || !confirm(`Delete ${sel.path}?`)) return
    try { await api.del(`/projects/${activeProjectId}/file?path=${encodeURIComponent(sel.path)}`); setTabs((ts) => ts.filter((t) => !t.path.startsWith(sel.path))); setSel(null); loadTree() } catch (e) { notify('error', (e as Error).message) }
  }
  const cur = tabs.find((t) => t.path === active)
  const dirty = tabs.some((t) => t.content !== t.saved)
  useEffect(() => { const h = (e: BeforeUnloadEvent) => { if (dirty) e.preventDefault() }; window.addEventListener('beforeunload', h); return () => window.removeEventListener('beforeunload', h) }, [dirty])

  if (!projects.length) return (
    <div className="h-full flex items-center justify-center"><div className="text-center space-y-3"><div className="text-slate-300">No projects yet.</div><div className="text-mute text-xs">Create one from a template (QNX Hello World, POSIX threads, message passing, periodic RT task, ESP32, Arduino…).</div><Btn primary onClick={() => setShowNew(true)}><Plus size={12} />New project</Btn></div>{showNew && <NewProject onClose={() => setShowNew(false)} />}</div>)

  return (
    <div className="h-full flex min-h-0">
      <div className="w-60 shrink-0 border-r border-ink-700 flex flex-col bg-ink-800">
        <div className="px-2 py-2 border-b border-ink-700 flex items-center gap-1">
          <select className="inp" value={activeProjectId ?? ''} onChange={(e) => setActiveProject(+e.target.value)}>{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
          <Btn onClick={() => setShowNew(true)} title="New project"><Plus size={12} /></Btn>
        </div>
        <div className="flex gap-1 px-2 py-1 border-b border-ink-700">
          <Btn title="New file" onClick={() => setPrompt({ kind: 'file', title: 'New file', initial: '' })}><FilePlus size={12} /></Btn>
          <Btn title="New folder" onClick={() => setPrompt({ kind: 'dir', title: 'New folder' })}><FolderPlus size={12} /></Btn>
          <Btn title="Rename" disabled={!sel} onClick={() => sel && setPrompt({ kind: 'rename', title: 'Rename', initial: sel.path })}><Pencil size={12} /></Btn>
          <Btn title="Delete" danger disabled={!sel} onClick={del}><Trash2 size={12} /></Btn>
        </div>
        <div className="flex-1 overflow-auto py-1">
          {err && <div className="p-2"><Banner kind="error">{err}</Banner></div>}
          {!tree && !err && <div className="p-3"><Spinner /></div>}
          {tree && tree.length === 0 && <div className="p-3 text-xs text-mute">Empty project.</div>}
          {tree && <Tree nodes={tree} sel={sel?.path ?? null} open={openDirs} toggle={(p) => setOpenDirs((s) => { const n = new Set(s); n.has(p) ? n.delete(p) : n.add(p); return n })} onPick={(n) => { setSel(n); if (n.type === 'file') openPath(n.path) }} />}
        </div>
        <div className="p-2 border-t border-ink-700 text-[10px] text-mute leading-relaxed">Ctrl+S save · Ctrl+B build · Ctrl+F find · Ctrl+H replace · Ctrl+W close tab</div>
      </div>
      <div className="flex-1 min-w-0 flex flex-col">
        <div className="h-9 shrink-0 flex items-end border-b border-ink-700 bg-ink-800 overflow-x-auto">
          {tabs.map((t) => (
            <div key={t.path} onClick={() => setActive(t.path)} className={cx('flex items-center gap-2 px-3 h-8 text-xs cursor-pointer border-r border-ink-700 whitespace-nowrap', active === t.path ? 'bg-ink-900 text-accent border-t-2 border-t-accent' : 'text-mute hover:text-slate-200')}>
              {t.path.split('/').pop()}{t.content !== t.saved && <span className="text-warn">●</span>}<X size={11} onClick={(e) => { e.stopPropagation(); closeTab(t.path) }} className="hover:text-white" /></div>))}
          <div className="flex-1" />
          <div className="flex gap-1 px-2 pb-1">
            <Btn onClick={() => save()} disabled={!cur || cur.content === cur.saved}><Save size={12} />Save</Btn>
            <Btn onClick={() => setShowManifest(true)}><Settings2 size={12} />Manifest</Btn>
            <Btn onClick={() => setShowRun(true)} title="Sync, compile and run on a connected device"><MonitorSmartphone size={12} />Run on device</Btn>
            <Btn primary onClick={buildNow} disabled={build.running}><Hammer size={12} />{build.running ? 'Building…' : 'Build'}</Btn>
          </div>
        </div>
        <div className="flex-1 min-h-0">
          {cur ? (cur.binary ? <div className="p-6 text-mute">Binary file — not editable.</div> :
            <Editor height="100%" theme="vs-dark" path={'file:///' + cur.path} language={languageFor(cur.path)} value={cur.content} onMount={onMount}
              onChange={(v) => setTabs((ts) => ts.map((t) => (t.path === cur.path ? { ...t, content: v ?? '' } : t)))}
              options={{ fontSize: 13, minimap: { enabled: true }, lineNumbers: 'on', automaticLayout: true, scrollBeyondLastLine: false, renderWhitespace: 'selection', glyphMargin: true, fontFamily: "'JetBrains Mono', Consolas, monospace", tabSize: 4 }} />)
            : <div className="h-full flex items-center justify-center text-mute text-xs">Open a file from the explorer.{project && <span className="ml-1">Project: {project.name}</span>}</div>}
        </div>
        {lastDiagnostics.length > 0 && <div className="shrink-0 max-h-28 overflow-auto border-t border-ink-700 bg-ink-950">
          {lastDiagnostics.slice(0, 50).map((d: any, i: number) => <div key={i} onClick={() => d.file && openPath(d.file.split('/').slice(-1)[0] === d.file ? d.file : (project ? d.file.replace(project.path + '/', '') : d.file), d.line)} className="px-3 py-0.5 text-[11px] mono cursor-pointer hover:bg-ink-800 flex gap-2"><span className={d.severity === 'error' ? 'text-bad' : 'text-warn'}>{d.severity}</span><span className="text-mute">{d.file.split('/').pop()}:{d.line}</span><span className="truncate">{d.message}</span></div>)}</div>}
      </div>
      {prompt && <PromptModal title={prompt.title} label={prompt.kind === 'rename' ? 'New path (relative to project)' : 'Name'} initial={prompt.initial} onSubmit={doPrompt} onClose={() => setPrompt(null)} />}
      {showNew && <NewProject onClose={() => setShowNew(false)} />}
      {showRun && project && <RemoteRunPanel project={project} onClose={() => setShowRun(false)} />}
      {showManifest && project && <ManifestEditor pid={project.id} sources={tabs.map((t) => t.path)} onClose={() => setShowManifest(false)} />}
    </div>
  )
}

function NewProject({ onClose }: { onClose: () => void }) {
  const [tpls, setTpls] = useState<any[]>([])
  const [f, setF] = useState({ name: '', template: 'qnx_hello', platform: 'qnx', arch: 'x86_64' })
  const [err, setErr] = useState<string | null>(null)
  const { loadProjects, setActiveProject } = useApp()
  useEffect(() => { api.get('/templates').then((t) => setTpls(t)).catch((e) => setErr(e.message)) }, [])
  const t = tpls.find((x) => x.id === f.template)
  const create = async () => {
    try { const p = await api.post('/projects', { name: f.name, template: f.template || null, platform: t?.platform ?? f.platform, arch: f.arch }); await loadProjects(); setActiveProject(p.id); onClose() } catch (e) { setErr((e as Error).message) }
  }
  return (
    <Modal title="New project" onClose={onClose}>
      <div className="space-y-3">
        <Field label="Project name"><input autoFocus className="inp" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Template"><select className="inp" value={f.template} onChange={(e) => setF({ ...f, template: e.target.value })}><option value="">Empty project</option>{tpls.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></Field>
        {t && <div className="text-xs text-mute">{t.description}</div>}
        {(!t || t.platform === 'qnx') && <Field label="QNX architecture"><select className="inp" value={f.arch} onChange={(e) => setF({ ...f, arch: e.target.value })}><option value="x86_64">x86-64 (gcc_ntox86_64)</option><option value="aarch64le">ARM64 LE (gcc_ntoaarch64le)</option></select></Field>}
        {err && <Banner kind="error">{err}</Banner>}
        <div className="flex justify-end gap-2"><Btn onClick={onClose}>Cancel</Btn><Btn primary onClick={create} disabled={!f.name.trim()}>Create</Btn></div>
      </div>
    </Modal>
  )
}

function ManifestEditor({ pid, sources, onClose }: { pid: number; sources: string[]; onClose: () => void }) {
  const [m, setM] = useState<Manifest | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const { loadProjects, notify, targets } = useApp()
  useEffect(() => { api.get('/projects/' + pid + '/manifest').then(setM).catch((e) => setErr(e.message)) }, [pid])
  const lines = (v: string[]) => v.join('\n')
  const parse = (s: string) => s.split('\n').map((x) => x.trim()).filter(Boolean)
  const save = async () => { try { await api.put('/projects/' + pid + '/manifest', m); await loadProjects(); notify('success', 'Manifest saved'); onClose() } catch (e) { setErr((e as Error).message) } }
  return (
    <Modal title="Project manifest (pocketlink.json)" onClose={onClose} wide>
      {!m ? (err ? <Banner kind="error">{err}</Banner> : <Spinner />) : <div className="grid grid-cols-3 gap-3">
        <Field label="Target platform"><select className="inp" value={m.platform} onChange={(e) => setM({ ...m, platform: e.target.value as any })}><option value="qnx">QNX (qcc)</option><option value="esp32">ESP32 (ESP-IDF)</option><option value="arduino">Arduino (arduino-cli)</option><option value="generic">Generic host GCC</option></select></Field>
        <Field label="Architecture"><select className="inp" value={m.arch} onChange={(e) => setM({ ...m, arch: e.target.value as any })}><option value="x86_64">x86-64</option><option value="aarch64le">ARM64 LE</option></select></Field>
        <Field label="Language"><select className="inp" value={m.language} onChange={(e) => setM({ ...m, language: e.target.value as any })}><option value="c">C (qcc)</option><option value="c++">C++ (q++)</option></select></Field>
        <Field label="Build configuration"><select className="inp" value={m.build_config} onChange={(e) => setM({ ...m, build_config: e.target.value as any })}><option value="debug">debug (-g -O0)</option><option value="release">release (-O2)</option></select></Field>
        <Field label="Output name"><input className="inp mono" value={m.output} onChange={(e) => setM({ ...m, output: e.target.value })} /></Field>
        <Field label="Default target"><select className="inp" value={m.target_id ?? ''} onChange={(e) => setM({ ...m, target_id: e.target.value ? +e.target.value : null })}><option value="">—</option>{targets.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></Field>
        <Field label="Source files (one per line)"><textarea className="inp mono h-24" value={lines(m.sources)} onChange={(e) => setM({ ...m, sources: parse(e.target.value) })} /></Field>
        <Field label="Include dirs"><textarea className="inp mono h-24" value={lines(m.include_dirs)} onChange={(e) => setM({ ...m, include_dirs: parse(e.target.value) })} /></Field>
        <Field label="Libraries (-l…)"><textarea className="inp mono h-24" value={lines(m.libraries)} onChange={(e) => setM({ ...m, libraries: parse(e.target.value) })} /></Field>
        <Field label="Compiler flags"><textarea className="inp mono h-20" value={lines(m.cflags)} onChange={(e) => setM({ ...m, cflags: parse(e.target.value) })} /></Field>
        <Field label="Linker flags"><textarea className="inp mono h-20" value={lines(m.ldflags)} onChange={(e) => setM({ ...m, ldflags: parse(e.target.value) })} /></Field>
        {m.platform === 'arduino' && <Field label="FQBN"><input className="inp mono" value={m.fqbn ?? ''} onChange={(e) => setM({ ...m, fqbn: e.target.value })} /></Field>}
        <div className="col-span-3 text-[11px] text-mute">Open files: {sources.join(', ') || '—'}. Flags are validated by the backend (output redirection, wrappers and plugins are rejected).</div>
        {err && <div className="col-span-3"><Banner kind="error">{err}</Banner></div>}
        <div className="col-span-3 flex justify-end gap-2"><Btn onClick={onClose}>Cancel</Btn><Btn primary onClick={save}>Save manifest</Btn></div>
      </div>}
    </Modal>
  )
}
