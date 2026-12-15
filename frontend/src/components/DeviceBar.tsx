import { Plug, PlugZap } from 'lucide-react'
import { useEffect, useState } from 'react'
import { ApiError, api } from '../services/api'
import { useApp } from '../stores/app'
import { Badge, Btn, Modal, cx } from './ui'

/** Device selector + connection control shared by every device-access page. Handles SSH host-key confirmation. */
export function DeviceBar({ children, filter }: { children?: React.ReactNode; filter?: (t: any) => boolean }) {
  const { targets, activeTargetId, setActiveTarget, conn, setConn, notify, loadTargets } = useApp()
  const list = filter ? targets.filter(filter) : targets
  const t = targets.find((x) => x.id === activeTargetId)
  const c = t ? conn[t.id] : undefined
  const [busy, setBusy] = useState(false)
  const [hk, setHk] = useState<{ fingerprint: string; key_type: string } | null>(null)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    if (!t) return
    api.get(`/devices/${t.id}/status`).then((s) => setConn(t.id, { connected: s.connected })).catch(() => {})
  }, [t?.id])

  const connect = async (accept = false) => {
    if (!t) return
    setBusy(true); setErr(null)
    try {
      const r = await api.post(`/devices/${t.id}/connect`, { accept_host_key: accept })
      setConn(t.id, { connected: true, facts: r.facts }); setHk(null); loadTargets()
      notify('success', `${t.name}: connected${r.facts?.identified ? ' — identified by the device as ' + (r.facts.identified.model ?? r.facts.identified.board_id) : ''}`)
    } catch (e) {
      const ae = e as ApiError
      if (ae.code === 'host_key_unknown') setHk({ fingerprint: ae.data.fingerprint, key_type: ae.data.key_type })
      else { setErr(ae.message); setConn(t.id, { connected: false }) }
    } finally { setBusy(false) }
  }
  const disconnect = async () => { if (t) { await api.post(`/devices/${t.id}/disconnect`); setConn(t.id, { connected: false }); notify('info', `${t.name}: disconnected`) } }

  return (
    <div className="card px-3 py-2 flex flex-wrap items-center gap-3">
      <label className="flex items-center gap-2 text-xs text-mute">Device
        <select className="inp !w-52" value={activeTargetId ?? ''} onChange={(e) => setActiveTarget(+e.target.value)}>
          {list.length === 0 && <option value="">(register a device first)</option>}{list.map((x) => <option key={x.id} value={x.id}>{x.name} — {x.host}</option>)}
        </select>
      </label>
      {t && <Badge status={c?.connected ? 'success' : 'unknown'} label={c?.connected ? 'connected' : 'not connected'} />}
      {t && c?.facts && <span className="text-[11px] text-mute mono">{c.facts.os} {c.facts.arch}{c.facts.model ? ' · ' + c.facts.model : ''}{c.facts.is_qnx ? ' · QNX' : ''}</span>}
      {t && (c?.connected ? <Btn onClick={disconnect}><PlugZap size={12} />Disconnect</Btn> : <Btn primary disabled={busy} onClick={() => connect(false)}><Plug size={12} />{busy ? 'Connecting…' : 'Connect'}</Btn>)}
      {err && <span className="text-bad text-xs max-w-[420px] truncate" title={err}>{err}</span>}
      <div className="flex-1" />{children}
      {hk && (
        <Modal title="Trust this SSH host key?" onClose={() => setHk(null)}>
          <p className="text-xs mb-2">First connection to <span className="mono">{t?.host}:{t?.port}</span>. Verify the fingerprint (e.g. on the device: <span className="mono">ssh-keygen -lf /etc/ssh/ssh_host_*_key.pub</span>) before trusting.</p>
          <div className={cx('mono text-xs card p-2 mb-3 break-all')}>{hk.key_type} {hk.fingerprint}</div>
          <div className="flex justify-end gap-2"><Btn onClick={() => setHk(null)}>Cancel</Btn><Btn primary onClick={() => connect(true)}>Trust and connect</Btn></div>
        </Modal>)}
    </div>
  )
}

/** Hook: active target + connected flag. */
export function useActiveDevice() {
  const { targets, activeTargetId, conn } = useApp()
  const t = targets.find((x) => x.id === activeTargetId) ?? null
  return { target: t, connected: !!(t && conn[t.id]?.connected), facts: t ? conn[t.id]?.facts : undefined }
}
