import { Play, Square } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Badge, Banner, Btn, Card, Field, Kv, LoadState, Page } from '../components/ui'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { useApp } from '../stores/app'

export default function VirtualLab() {
  const st = useAsync(() => api.get<any>('/vlab/status'), [])
  const { notify, loadTargets, setPage } = useApp()
  const [f, setF] = useState({ arch: 'x86_64', image_path: '', image_kind: 'disk', memory_mb: 1024, ssh_host_port: 2222, extra: '' })
  const [busy, setBusy] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => { const t = setInterval(() => { if (st.data?.running) st.reload() }, 2000); return () => clearInterval(t) }, [st.data?.running])
  useEffect(() => { box.current?.scrollTo({ top: box.current.scrollHeight }) }, [st.data?.console?.length])
  const start = async () => {
    setBusy(true)
    try { await api.post('/vlab/start', { arch: f.arch, image_path: f.image_path, image_kind: f.image_kind, memory_mb: +f.memory_mb, ssh_host_port: +f.ssh_host_port, extra_args: f.extra.split(/\s+/).filter(Boolean) }); notify('success', 'QEMU started'); st.reload() }
    catch (e) { notify('error', (e as Error).message) } finally { setBusy(false) }
  }
  const stop = async () => { await api.post('/vlab/stop'); st.reload() }
  const register = async () => {
    try { await api.post('/targets', { name: `qemu-${f.arch}-${f.ssh_host_port}`, host: '127.0.0.1', port: +f.ssh_host_port, username: 'root', auth_method: 'password', expected_arch: f.arch, target_type: f.arch === 'x86_64' ? 'qnx_qemu' : 'qnx_other', remote_dir: '/tmp/pocketlink' }); await loadTargets(); notify('success', 'Target registered. Test the connection in Device Manager.'); setPage('devices') }
    catch (e) { notify('error', (e as Error).message) }
  }
  const d = st.data
  return (
    <Page title="Virtual Lab" subtitle="Run a QNX image in QEMU and use it as a deployment target. PocketLink ships no QNX images — you build one with your own SDP.">
      <LoadState loading={st.loading && !d} error={st.error} onRetry={st.reload}>
        {d && <>
          <div className="grid grid-cols-3 gap-4">
            <Card title="Detected tooling"><div className="space-y-1">
              <Kv k="qemu-system-x86_64" v={d.qemu.x86_64 ?? <Badge status="failed" label="not found" />} /><Kv k="qemu-system-aarch64" v={d.qemu.aarch64le ?? <Badge status="failed" label="not found" />} /><Kv k="mkqnximage" v={d.mkqnximage ?? <Badge status="failed" label="not found" />} />
              <Kv k="VM state" v={<Badge status={d.running ? 'running' : 'unknown'} label={d.running ? `running (pid ${d.pid})` : d.exit_code != null ? `exited (${d.exit_code})` : 'stopped'} />} /></div></Card>
            <Card title="How to get a QNX image" className="col-span-2"><ol className="text-xs list-decimal ml-4 space-y-1">{d.instructions.map((i: string) => <li key={i}>{i.replace(/^\d+\.\s*/, '')}</li>)}</ol></Card>
          </div>
          {!d.qemu.x86_64 && !d.qemu.aarch64le && <Banner kind="warn" title="QEMU is not installed">Install QEMU (Linux: <span className="mono">apt install qemu-system-x86 qemu-system-arm</span>; Windows: qemu.org). The lab cannot launch until it is available. No simulated "virtual QNX" is offered in its place.</Banner>}
          <Card title="Launch virtual target" actions={d.running ? <Btn danger onClick={stop}><Square size={12} />Stop</Btn> : undefined}>
            <div className="grid grid-cols-4 gap-3">
              <Field label="Architecture"><select className="inp" value={f.arch} onChange={(e) => setF({ ...f, arch: e.target.value })}><option value="x86_64">x86-64</option><option value="aarch64le">ARM64 (virt)</option></select></Field>
              <Field label="Image type"><select className="inp" value={f.image_kind} onChange={(e) => setF({ ...f, image_kind: e.target.value })}><option value="disk">Bootable disk image</option><option value="kernel">Kernel / IFS (-kernel)</option></select></Field>
              <Field label="Memory (MB)"><input className="inp mono" type="number" value={f.memory_mb} onChange={(e) => setF({ ...f, memory_mb: +e.target.value })} /></Field>
              <Field label="Host port → target :22"><input className="inp mono" type="number" value={f.ssh_host_port} onChange={(e) => setF({ ...f, ssh_host_port: +e.target.value })} /></Field>
              <div className="col-span-3"><Field label="Image path"><input className="inp mono" value={f.image_path} onChange={(e) => setF({ ...f, image_path: e.target.value })} placeholder="/path/to/output/disk-qemu.vmdk or ifs.bin" /></Field></div>
              <Field label="Extra QEMU args"><input className="inp mono" value={f.extra} onChange={(e) => setF({ ...f, extra: e.target.value })} placeholder="-enable-kvm" /></Field>
            </div>
            <div className="mt-3 flex gap-2"><Btn primary onClick={start} disabled={busy || d.running || !f.image_path}><Play size={12} />Start QEMU</Btn><Btn onClick={register}>Register forwarded SSH port as target</Btn></div>
            {d.command && <div className="mt-3 mono text-[11px] text-mute break-all">$ {d.command.join(' ')}</div>}
          </Card>
          <Card title="Console (QEMU stdout/serial)" className="h-72" bodyClass="!p-0 overflow-hidden flex flex-col">
            <div ref={box} className="flex-1 overflow-auto mono text-[11.5px] p-2 bg-ink-950">{d.console.length ? d.console.map((l: string, i: number) => <div key={i} className="whitespace-pre-wrap">{l}</div>) : <span className="text-mute">No console output.</span>}</div>
          </Card>
        </>}
      </LoadState>
    </Page>
  )
}
