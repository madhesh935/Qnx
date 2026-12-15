import { FolderOpen, Save } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Banner, Btn, Card, Field, LoadState, Page } from '../components/ui'
import { useAsync } from '../hooks/useAsync'
import { api, backendUrl } from '../services/api'
import { useApp } from '../stores/app'

export default function Settings() {
  const s = useAsync(() => api.get<any>('/settings'), [])
  const { notify, refreshEnv, env } = useApp()
  const [f, setF] = useState<any>({})
  useEffect(() => { if (s.data) setF({ ...s.data, ai_api_key: '' }) }, [s.data])
  const pick = async (key: string) => { const p = await window.pocketlink?.selectFolder(); if (p) setF({ ...f, [key]: p }) }
  const save = async () => {
    try {
      const body: any = { qnx_sdp_dir: f.qnx_sdp_dir, idf_path: f.idf_path, default_remote_dir: f.default_remote_dir, ai_model: f.ai_model }
      if (f.ai_api_key) body.ai_api_key = f.ai_api_key
      await api.put('/settings', body); notify('success', 'Settings saved'); await refreshEnv(); s.reload()
    } catch (e) { notify('error', (e as Error).message) }
  }
  const q = env?.toolchains?.qnx
  return (
    <Page title="Settings" subtitle="Toolchain locations and optional AI assistance." actions={<Btn primary onClick={save}><Save size={12} />Save</Btn>}>
      <LoadState loading={s.loading} error={s.error} onRetry={s.reload}>
        <div className="grid grid-cols-2 gap-4">
          <Card title="QNX SDP 8.0">
            <div className="space-y-3">
              <Field label="SDP installation directory" hint="Directory containing qnxsdp-env.sh / qnxsdp-env.bat. PocketLink sources it itself and gives the resulting environment to qcc.">
                <div className="flex gap-2"><input className="inp mono" value={f.qnx_sdp_dir ?? ''} onChange={(e) => setF({ ...f, qnx_sdp_dir: e.target.value })} placeholder="~/qnx800  or  C:\Users\you\qnx800" />
                  {window.pocketlink && <Btn onClick={() => pick('qnx_sdp_dir')}><FolderOpen size={12} /></Btn>}</div>
              </Field>
              {q && <Banner kind={q.found ? 'ok' : 'warn'} title={q.found ? 'QNX SDP detected' : 'QNX SDP not detected'}>
                {q.found ? <>{q.version}<br />via {q.detected_via}: {q.sdp_root}</> : <>Searched:<ul className="list-disc ml-4 mono">{q.searched.slice(0, 6).map((x: string) => <li key={x}>{x}</li>)}</ul></>}</Banner>}
            </div>
          </Card>
          <Card title="Other toolchains & deployment">
            <div className="space-y-3">
              <Field label="ESP-IDF path (IDF_PATH)"><input className="inp mono" value={f.idf_path ?? ''} onChange={(e) => setF({ ...f, idf_path: e.target.value })} /></Field>
              <Field label="Default remote directory on targets" hint="Must be writable on the target (e.g. /tmp/pocketlink)."><input className="inp mono" value={f.default_remote_dir ?? ''} onChange={(e) => setF({ ...f, default_remote_dir: e.target.value })} /></Field>
            </div>
          </Card>
          <Card title="AI assistance (optional)" className="col-span-2">
            <Banner kind="info">The deterministic migration engine never needs this. If you add an Anthropic API key, the Migration Studio can send a selected unresolved snippet to the API on demand. Output is labelled AI-GENERATED and must be validated by compilation. The key is stored encrypted locally and never shown again.</Banner>
            <div className="grid grid-cols-2 gap-3 mt-3">
              <Field label={f.ai_api_key_set ? 'API key (set — enter a new value to replace)' : 'API key'}><input type="password" className="inp mono" value={f.ai_api_key ?? ''} onChange={(e) => setF({ ...f, ai_api_key: e.target.value })} autoComplete="off" /></Field>
              <Field label="Model"><input className="inp mono" value={f.ai_model ?? ''} onChange={(e) => setF({ ...f, ai_model: e.target.value })} /></Field>
            </div>
          </Card>
          <Card title="About" className="col-span-2"><div className="text-xs mono text-mute">Backend: {backendUrl()} · v{env?.app_version} · data: {env?.data_dir}</div></Card>
        </div>
      </LoadState>
    </Page>
  )
}
