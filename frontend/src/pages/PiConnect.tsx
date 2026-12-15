import { ExternalLink } from 'lucide-react'
import { useEffect, useState } from 'react'
import { DeviceBar, useActiveDevice } from '../components/DeviceBar'
import { Badge, Banner, Btn, Card, LoadState, Page } from '../components/ui'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { useApp } from '../stores/app'

const ACTIONS: [string, string][] = [['on', 'Turn on'], ['off', 'Turn off'], ['signin', 'Sign in'], ['signout', 'Sign out'], ['screenshare_on', 'Screen sharing on'], ['screenshare_off', 'Screen sharing off'], ['shell_on', 'Remote shell on'], ['shell_off', 'Remote shell off'], ['doctor', 'Run doctor']]

export default function PiConnect() {
  const { target, connected } = useActiveDevice()
  const { notify } = useApp()
  const st = useAsync(() => (target && connected ? api.get<any>(`/piconnect/${target.id}`) : Promise.resolve(null)), [target?.id, connected])
  const [out, setOut] = useState<any>(null)
  const [busy, setBusy] = useState<string | null>(null)
  useEffect(() => setOut(null), [target?.id])
  const run = async (a: string) => { if (!target) return; setBusy(a); try { const r = await api.post(`/piconnect/${target.id}/${a}`); setOut(r); st.reload(); if (!r.exit_code === false) notify(r.exit_code === 0 ? 'success' : 'warn', `rpi-connect ${a}: exit ${r.exit_code}`) } catch (e) { notify('error', (e as Error).message) } finally { setBusy(null) } }
  const d = st.data
  const open = (url: string) => window.open(url, '_blank')
  return (
    <Page title="Raspberry Pi Connect" subtitle="Official Raspberry Pi service for internet-based remote desktop and shell. Optional: local USB/LAN access (Terminal, Remote Desktop, Files) works without it, offline.">
      <Banner kind="info" title="Two different kinds of access">Local access (USB network / Ethernet / Wi-Fi) goes straight from this computer to the device over SSH. Raspberry Pi Connect goes through Raspberry Pi's internet service and needs the device to be online and signed in with <i>your own</i> Raspberry Pi ID. PocketLink never sees or stores Raspberry Pi account credentials: sign-in happens in your browser.</Banner>
      <DeviceBar />
      {!connected && <Banner kind="info">Connect to a Raspberry Pi first to check and manage the service on it.</Banner>}
      {connected && <LoadState loading={st.loading} error={st.error} onRetry={st.reload}>{d && <div className="grid grid-cols-3 gap-4">
        <Card title="Service status" className="col-span-2" actions={<Btn onClick={st.reload}>Refresh</Btn>}>
          <div className="space-y-2 text-xs"><div className="flex gap-2 items-center"><Badge status={d.installed ? 'success' : 'failed'} label={d.installed ? 'installed' : 'not installed'} />{d.packages.map((p: string) => <span key={p} className="mono text-mute">{p}</span>)}</div>
            {d.installed ? <pre className="mono text-[11.5px] bg-ink-950 p-2 rounded whitespace-pre-wrap">{d.raw_status || '(no status output)'}</pre> :
              <Banner kind="warn" title="Raspberry Pi Connect is not installed on this device"><ul className="list-disc ml-4 space-y-1">{d.install_guidance.map((g: string) => <li key={g}>{g}</li>)}</ul><div className="mt-2 text-mute">Install it from the Package Manager (it asks for your approval) or in the Terminal.</div></Banner>}
            {d.installed && <div className="flex flex-wrap gap-2 pt-1">{ACTIONS.map(([a, l]) => <Btn key={a} onClick={() => run(a)} disabled={!!busy} primary={a === 'signin'}>{busy === a ? '…' : l}</Btn>)}</div>}
            {!d.graphical_session && d.installed && <div className="text-warn">No graphical session detected: screen sharing needs a desktop; remote shell works on Lite.</div>}
          </div></Card>
        <Card title="Open the official interface"><div className="space-y-3 text-xs"><p>Remote desktop and shell sessions are started from the official Raspberry Pi Connect web interface, in your system browser, after you sign in there.</p>
          <Btn primary onClick={() => open(d.official_url)}><ExternalLink size={12} />Open connect.raspberrypi.com</Btn><Btn onClick={() => open(d.docs_url)}>Documentation</Btn>
          <div className="text-mute">{d.access_scope}</div></div></Card>
        {out && <Card title={`rpi-connect ${out.action}`} className="col-span-3"><pre className="mono text-[11.5px] bg-ink-950 p-2 rounded whitespace-pre-wrap">{out.output || '(no output)'}</pre>
          {out.urls.length > 0 && <div className="mt-2 flex gap-2 items-center text-xs"><span>Open the sign-in link in your browser, then authenticate with your Raspberry Pi ID:</span>{out.urls.map((u: string) => <Btn key={u} primary onClick={() => open(u)}><ExternalLink size={12} />Open link</Btn>)}</div>}</Card>}
        <Card title="Troubleshooting" className="col-span-3"><ul className="list-disc ml-5 text-xs space-y-1">{d.troubleshooting.map((t: string) => <li key={t}>{t}</li>)}</ul></Card>
      </div>}</LoadState>}
    </Page>
  )
}
