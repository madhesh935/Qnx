import { useEffect, useRef, useState } from 'react'
import { DeviceBar, useActiveDevice } from '../components/DeviceBar'
import { Badge, Banner, Btn, Card, Kv, LoadState, Modal, Page, cx } from '../components/ui'
import { useAsync } from '../hooks/useAsync'
import { api } from '../services/api'
import { useApp } from '../stores/app'

const KIND_STYLE: Record<string, string> = { power: 'bg-red-900/50 border-red-700 text-red-200', ground: 'bg-ink-600 border-ink-500 text-slate-400', reserved: 'bg-amber-900/40 border-amber-700 text-amber-200', gpio: 'bg-sky-900/40 border-sky-700 text-sky-100' }

export default function GpioController() {
  const { target, connected } = useActiveDevice()
  const { notify } = useApp()
  const header = useAsync(() => (target ? api.get<any>(`/gpio/${target.id}/header`) : Promise.resolve(null)), [target?.id])
  const det = useAsync(() => (target && connected ? api.get<any>(`/gpio/${target.id}/detect`) : Promise.resolve(null)), [target?.id, connected])
  const [state, setState] = useState<Record<string, any>>({})
  const [live, setLive] = useState(false)
  const [sel, setSel] = useState<any>(null)
  const [log, setLog] = useState<string[]>([])
  const [confirm, setConfirm] = useState<null | { kind: 'set' | 'test'; level?: number }>(null)
  const [ack, setAck] = useState(false)
  const [pull, setPull] = useState('none')
  const [changed, setChanged] = useState<Set<string>>(new Set())
  const prev = useRef<Record<string, any>>({})
  const backend = det.data?.backend
  const err = useRef<string | null>(null)

  const poll = async () => {
    if (!target || !backend) return
    try {
      const r = await api.get<any>(`/gpio/${target.id}/state?backend=${backend}`)
      const ch = new Set<string>()
      Object.entries<any>(r.pins).forEach(([g, v]) => { const o = prev.current[g]; if (o && (o.level !== v.level || o.mode !== v.mode)) { ch.add(g); setLog((l) => [`${new Date().toLocaleTimeString()}  GPIO${g}: ${o.mode}/${o.level} → ${v.mode}/${v.level}`, ...l].slice(0, 60)) } })
      prev.current = r.pins; setState(r.pins); setChanged(ch); setTimeout(() => setChanged(new Set()), 900)
    } catch (e) { if (err.current !== (e as Error).message) { err.current = (e as Error).message; notify('error', (e as Error).message) } }
  }
  useEffect(() => { prev.current = {}; setState({}); if (backend && connected) poll() }, [backend, connected, target?.id])
  useEffect(() => { if (!live) return; const t = setInterval(poll, 1000); return () => clearInterval(t) }, [live, backend, target?.id])

  const doSet = async (mode: string, level?: number, ext = false) => {
    if (!sel || !target) return
    try { const r = await api.post<any>(`/gpio/${target.id}/set`, { backend, gpio: sel.gpio, mode, level, pull: mode === 'input' ? pull : null, confirm_external: ext }); notify('success', `GPIO${sel.gpio}: ${r.readback.mode}, level ${r.readback.level}`); poll() } catch (e) { notify('error', (e as Error).message) }
  }
  const doTest = async () => {
    try { const r = await api.post<any>(`/gpio/${target!.id}/test`, { backend, gpio: sel.gpio, confirm_external: true }); notify(r.passed ? 'success' : 'warn', `GPIO${sel.gpio} test ${r.passed ? 'passed' : 'FAILED'} (${r.steps.map((s: any) => `${s.drive}→${s.readback_level}`).join(', ')})`); poll() } catch (e) { notify('error', (e as Error).message) }
  }
  const pins: any[] = header.data?.pins ?? []
  const cell = (p: any) => {
    const s = p.gpio != null ? state[String(p.gpio)] : null
    return (
      <button key={p.pin} onClick={() => setSel(p)} className={cx('flex items-center gap-1.5 px-2 py-1 rounded border text-[11px] w-44', KIND_STYLE[p.kind], sel?.pin === p.pin && 'ring-2 ring-accent', p.pin % 2 === 0 ? 'flex-row-reverse text-right' : '', changed.has(String(p.gpio)) && 'animate-pulse ring-2 ring-warn')}>
        <span className="mono w-5 text-[10px] opacity-70">{p.pin}</span><span className="flex-1 truncate">{p.label}{p.alt.length ? <span className="opacity-60"> · {p.alt[0]}</span> : ''}</span>
        {s && <span className={cx('w-2.5 h-2.5 rounded-full border', s.level === 1 ? 'bg-ok border-ok' : s.level === 0 ? 'bg-transparent border-mute' : 'bg-ink-500')} title={`${s.mode} level ${s.level}`} />}
      </button>)
  }
  const rows = Array.from({ length: 20 }, (_, i) => [pins.find((p) => p.pin === 2 * i + 1), pins.find((p) => p.pin === 2 * i + 2)])
  const s = sel && sel.gpio != null ? state[String(sel.gpio)] : null
  return (
    <Page title="GPIO Controller" subtitle="Interactive 40-pin header with live pin state read from the device. Power, ground and the HAT ID pins can never be configured; driving an output needs your confirmation.">
      <DeviceBar />
      {!connected && <Banner kind="info">Connect to a Raspberry Pi to control its GPIO. Microcontrollers, QNX and boards without a header map are not controllable from here.</Banner>}
      <LoadState loading={header.loading} error={header.error}>{header.data && pins.length === 0 && <Banner kind="warn">{header.data.note}</Banner>}</LoadState>
      {connected && det.data && <Card title="GPIO backend">
        <div className="text-xs space-y-1"><div className="flex gap-2 items-center"><Badge status={backend ? 'success' : 'failed'} label={backend ?? 'none available'} /><span className="text-mute">model: {det.data.model ?? 'unknown'} · tools: {Object.keys(det.data.tools).join(', ') || 'none'}</span></div>
          {det.data.notes.map((n: string) => <div key={n} className={n.includes('NOT used') || n.includes('No GPIO') ? 'text-warn' : 'text-mute'}>{n}</div>)}</div></Card>}
      {pins.length > 0 && header.data.board !== 'jetson' && <div className="grid grid-cols-[auto_1fr] gap-4">
        <Card title={`${header.data.board} — 40-pin header (odd pins left, even right)`} actions={<><label className="text-[10px] normal-case flex items-center gap-1"><input type="checkbox" checked={live} onChange={(e) => setLive(e.target.checked)} disabled={!backend} />live monitor (1 s)</label><Btn onClick={poll} disabled={!backend}>Read all</Btn></>}>
          <div className="space-y-1">{rows.map(([a, b], i) => <div key={i} className="flex gap-3 justify-center">{a && cell(a)}{b && cell(b)}</div>)}</div>
          <div className="flex gap-3 mt-3 text-[10px] text-mute flex-wrap"><span>● high</span><span>○ low</span><span className="text-red-300">■ power</span><span>■ ground</span><span className="text-amber-300">■ reserved (HAT ID EEPROM)</span><span className="text-sky-300">■ GPIO</span></div>
        </Card>
        <div className="space-y-4 min-w-0">
          <Card title={sel ? `Pin ${sel.pin} — ${sel.label}` : 'Pin details'}>
            {!sel ? <div className="text-xs text-mute">Select a pin on the header.</div> : <div className="space-y-2 text-xs">
              <Kv k="Physical pin" v={sel.pin} /><Kv k="Type" v={sel.kind} /><Kv k="BCM GPIO" v={sel.gpio ?? 'n/a'} /><Kv k="Alternate functions (typical)" v={sel.alt.join(', ') || 'none'} />
              {s && <><Kv k="Live function" v={`${s.function} (${s.mode})`} /><Kv k="Live level" v={s.level} /><Kv k="Pull" v={s.pull ?? '—'} /></>}
              {!sel.configurable && <Banner kind="warn">{sel.kind === 'power' ? 'Power pin' : sel.kind === 'ground' ? 'Ground pin' : 'Reserved for the HAT ID EEPROM'} — PocketLink refuses to configure it as GPIO.</Banner>}
              {sel.configurable && <div className="pt-2 border-t border-ink-600 space-y-2">
                <div className="flex gap-2 items-center"><span className="text-mute w-20">Input</span><select className="inp !w-28" value={pull} onChange={(e) => setPull(e.target.value)}><option value="none">no pull</option><option value="up">pull-up</option><option value="down">pull-down</option></select><Btn onClick={() => doSet('input')} disabled={!backend || !det.data?.writable}>Set input</Btn><Btn onClick={() => sel && poll()}>Read</Btn></div>
                <div className="flex gap-2 items-center"><span className="text-mute w-20">Output</span><Btn onClick={() => { setAck(false); setConfirm({ kind: 'set', level: 1 }) }} disabled={!det.data?.writable}>Drive HIGH</Btn><Btn onClick={() => { setAck(false); setConfirm({ kind: 'set', level: 0 }) }} disabled={!det.data?.writable}>Drive LOW</Btn><Btn onClick={() => { setAck(false); setConfirm({ kind: 'test' }) }} disabled={!det.data?.writable}>Run toggle test</Btn></div>
                {!det.data?.writable && <div className="text-warn">The selected backend is read-only (needs pinctrl or raspi-gpio).</div>}
                <div className="text-[10px] text-mute">PWM: use Peripheral Manager → PWM (hardware PWM via sysfs).</div></div>}
            </div>}
          </Card>
          <Card title="State changes (live monitor)"><div className="mono text-[11px] max-h-40 overflow-auto">{log.length === 0 ? <span className="text-mute">Enable “live monitor” and change a pin to see transitions.</span> : log.map((l, i) => <div key={i}>{l}</div>)}</div></Card>
        </div>
      </div>}
      {header.data?.board === 'jetson' && <Banner kind="warn">{header.data.note}</Banner>}
      {confirm && sel && <Modal title="Confirm output change" onClose={() => setConfirm(null)}>
        <Banner kind="warn" title="This can energise external equipment">{confirm.kind === 'test' ? <>The test drives GPIO{sel.gpio} HIGH then LOW, then restores its previous state.</> : <>This drives GPIO{sel.gpio} (pin {sel.pin}) <b>{confirm.level ? 'HIGH (3.3 V)' : 'LOW (0 V)'}</b>.</>} Anything wired to it will see the change.</Banner>
        <label className="flex items-center gap-2 text-xs mt-3"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />I have checked that nothing connected to this pin can be damaged or cause harm.</label>
        <div className="mt-4 flex justify-end gap-2"><Btn onClick={() => setConfirm(null)}>Cancel</Btn><Btn primary disabled={!ack} onClick={async () => { const c = confirm; setConfirm(null); if (c.kind === 'test') await doTest(); else await doSet('output', c.level, true) }}>Proceed</Btn></div></Modal>}
    </Page>
  )
}
