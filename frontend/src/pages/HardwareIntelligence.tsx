import { useEffect, useState } from 'react'
import { Badge, Banner, Btn, Card, Kv, LoadState, Page } from '../components/ui'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { useApp } from '../stores/app'

export default function HardwareIntelligence() {
  const profiles = useAsync(() => api.get<any[]>('/hardware/profiles'), [])
  const labels = useAsync(() => api.get<Record<string, string>>('/hardware/capabilities'), [])
  const { targets, activeTargetId } = useApp()
  const [sel, setSel] = useState<string>('qnx_x86_64')
  const prof = useAsync(() => api.get<any>('/hardware/profiles/' + sel), [sel])
  const [req, setReq] = useState<string[]>(['gpio', 'adc', 'pwm'])
  const [cmp, setCmp] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const target = targets.find((t) => t.id === activeTargetId)
  const rt = target?.last_test?.runtime_capabilities ?? {}
  const compare = async () => { setErr(null); try { setCmp(await api.post('/hardware/compare', { profile_id: sel, requirements: req })) } catch (e) { setErr((e as Error).message) } }
  useEffect(() => { setCmp(null) }, [sel])
  const caps = prof.data?.capabilities ?? {}
  return (
    <Page title="Hardware Intelligence" subtitle="Static reference capability database, with runtime evidence from registered targets shown separately.">
      <Banner kind="info" title="Static reference vs runtime-verified">Statuses below come from structured JSON profiles (static reference data). They are never presented as verified. Where a registered target has been tested over SSH, discovered device nodes are shown as separate runtime evidence.</Banner>
      <div className="grid grid-cols-[260px_1fr] gap-4">
        <Card title="Profiles"><LoadState loading={profiles.loading} error={profiles.error} onRetry={profiles.reload}>
          {profiles.data?.map((p) => <button key={p.id} onClick={() => setSel(p.id)} className={`block w-full text-left px-2 py-2 rounded text-xs hover:bg-ink-700 ${sel === p.id ? 'bg-ink-700 text-accent' : ''}`}>{p.board}<div className="text-[10px] text-mute">{p.architecture} · {p.operating_system}</div></button>)}
        </LoadState></Card>
        <div className="space-y-4">
          <Card title={prof.data?.board ?? 'Profile'}>
            <LoadState loading={prof.loading} error={prof.error} onRetry={prof.reload}>
              {prof.data && <>
                <div className="grid grid-cols-2 gap-x-6">
                  <Kv k="Architecture" v={prof.data.architecture} /><Kv k="Operating system" v={prof.data.operating_system} /><Kv k="Toolchain adapter" v={prof.data.toolchain_adapter} />
                  <Kv k="CPU" v={prof.data.cpu.description} /><Kv k="Memory" v={prof.data.memory.known} /><Kv k="Frameworks" v={prof.data.frameworks.join(', ')} /><Kv k="Interfaces" v={prof.data.interfaces.join(', ')} /><Kv k="Kind" v={prof.data.kind} />
                </div>
                <table className="w-full text-xs mt-3"><thead><tr><th className="th">Capability</th><th className="th">Status</th><th className="th">Basis</th><th className="th">Notes</th><th className="th">Runtime evidence ({target?.name ?? 'no target'})</th></tr></thead><tbody>
                  {Object.entries<any>(caps).map(([k, c]) => (
                    <tr key={k}><td className="td">{labels.data?.[k] ?? k}</td><td className="td"><Badge status={c.status} /></td><td className="td text-mute">{c.basis}{c.verified ? '' : ' · unverified'}</td><td className="td text-slate-300">{c.note}</td>
                      <td className="td mono text-mute">{rt[k] ? `${rt[k].device_nodes.join(', ')}` : '—'}</td></tr>))}
                </tbody></table>
                {prof.data.constraints.length > 0 && <div className="mt-3 text-xs"><div className="text-mute mb-1">Known constraints</div><ul className="list-disc ml-5">{prof.data.constraints.map((c: string) => <li key={c}>{c}</li>)}</ul></div>}
                <div className="mt-3 text-xs"><div className="text-mute mb-1">Source documentation</div>{prof.data.references.map((r: any) => <div key={r.url} className="mono text-info">{r.title} — {r.url}</div>)}</div>
              </>}
            </LoadState>
          </Card>
          <Card title="Capability comparison" actions={<Btn primary onClick={compare}>Compare</Btn>}>
            <div className="text-xs text-mute mb-2">Which capabilities does your software require? Check them and compare against <span className="text-slate-200">{prof.data?.board}</span>.</div>
            <div className="flex flex-wrap gap-2 mb-3">{Object.keys(caps).map((k) => (
              <label key={k} className="flex items-center gap-1 text-xs"><input type="checkbox" checked={req.includes(k)} onChange={(e) => setReq(e.target.checked ? [...req, k] : req.filter((x) => x !== k))} />{labels.data?.[k] ?? k}</label>))}</div>
            {err && <Banner kind="error">{err}</Banner>}
            {cmp && <>
              <table className="w-full text-xs"><tbody>{cmp.rows.map((r: any) => <tr key={r.capability}><td className="td">{r.label}</td><td className="td"><Badge status={r.status} /></td><td className="td text-slate-300">{r.note}</td></tr>)}</tbody></table>
              <div className="mt-2 text-xs">{cmp.all_supported ? <span className="text-ok">All required capabilities are supported (possibly with adapters).</span> : <span className="text-warn">Some requirements are unsupported, need drivers, or are unknown.</span>}</div>
            </>}
          </Card>
        </div>
      </div>
    </Page>
  )
}
