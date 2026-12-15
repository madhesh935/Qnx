import { Pause, Play } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Area, AreaChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { DeviceBar, useActiveDevice } from '../components/DeviceBar'
import { Banner, Btn, Card, Kv, Page, Stat, fmt } from '../components/ui'
import { api } from '../services/api'

const TT = { contentStyle: { background: '#0f1a2e', border: '1px solid #2a3b5c', fontSize: 11 }, labelStyle: { color: '#a3b0c8' } }
const bytes = (n?: number | null) => (n == null ? '—' : n > 1e9 ? (n / 1e9).toFixed(1) + ' GB' : n > 1e6 ? (n / 1e6).toFixed(0) + ' MB' : (n / 1e3).toFixed(0) + ' KB')
const rate = (n: number) => (n > 1e6 ? (n / 1e6).toFixed(2) + ' MB/s' : (n / 1e3).toFixed(1) + ' KB/s')
const dur = (s?: number | null) => (s == null ? '—' : `${Math.floor(s / 86400)}d ${Math.floor((s % 86400) / 3600)}h ${Math.floor((s % 3600) / 60)}m`)

export default function HardwareMonitor() {
  const { target, connected } = useActiveDevice()
  const [src, setSrc] = useState<'device' | 'local'>('device')
  const [ms, setMs] = useState(2000)
  const [run, setRun] = useState(true)
  const [hist, setHist] = useState<any[]>([])
  const [cur, setCur] = useState<any>(null)
  const [info, setInfo] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const alive = useRef(true)
  const key = src === 'local' ? 'local' : target?.id
  useEffect(() => { setHist([]); setCur(null); setInfo(null); setErr(null) }, [key])
  useEffect(() => { if (src === 'device' && target && connected) api.get(`/monitor/${target.id}/info`).then(setInfo).catch(() => {}) }, [target?.id, connected, src])
  useEffect(() => {
    alive.current = true
    if (!run || (src === 'device' && !(target && connected))) return
    let timer: any
    const tick = async () => {
      try {
        const s = await api.get(src === 'local' ? '/monitor/local' : `/monitor/${target!.id}/sample`)
        if (!alive.current) return
        setErr(s.ok ? null : s.error ?? 'no data'); setCur(s)
        if (s.ok) { const rx = (s.network ?? []).reduce((a: number, n: any) => a + n.rx_bps, 0), tx = (s.network ?? []).reduce((a: number, n: any) => a + n.tx_bps, 0)
          setHist((h) => [...h.slice(-119), { t: new Date().toLocaleTimeString(), cpu: s.cpu_percent, mem: s.mem_percent, temp: s.cpu_temp_c, freq: s.cpu_freq_mhz, rx, tx }]) }
      } catch (e) { setErr((e as Error).message) }
      if (alive.current) timer = setTimeout(tick, ms)
    }
    tick()
    return () => { alive.current = false; clearTimeout(timer) }
  }, [run, ms, key, connected])
  const c = cur
  const ok = c?.ok
  const chart = (k: string, color: string, unit: string, domain?: [number, number]) => (
    <ResponsiveContainer><AreaChart data={hist}><CartesianGrid stroke="#1d2b45" /><XAxis dataKey="t" stroke="#7b8aa6" fontSize={9} minTickGap={40} /><YAxis stroke="#7b8aa6" fontSize={10} unit={unit} domain={domain ?? ['auto', 'auto']} /><Tooltip {...TT} /><Area type="monotone" dataKey={k} stroke={color} fill={color} fillOpacity={0.15} isAnimationActive={false} connectNulls /></AreaChart></ResponsiveContainer>)
  return (
    <Page title="Hardware Monitor" subtitle="Live telemetry read from the device itself (/proc, sysfs, vcgencmd; pidin on QNX). Values the device does not expose are shown as unavailable — nothing is simulated.">
      <DeviceBar>
        <select className="inp !w-40" value={src} onChange={(e) => setSrc(e.target.value as any)}><option value="device">Selected device</option><option value="local">This computer (psutil)</option></select>
        <select className="inp !w-28" value={ms} onChange={(e) => setMs(+e.target.value)}>{[1000, 2000, 5000, 10000, 30000].map((v) => <option key={v} value={v}>every {v / 1000}s</option>)}</select>
        <Btn onClick={() => setRun(!run)}>{run ? <><Pause size={12} />Pause</> : <><Play size={12} />Resume</>}</Btn>
      </DeviceBar>
      {src === 'device' && !connected && <Banner kind="info">Connect to a device to start monitoring.</Banner>}
      {err && <Banner kind="warn">{err}</Banner>}
      {c?.platform === 'qnx' && c?.note && <Banner kind="info" title="QNX monitoring">{c.note}</Banner>}
      {ok && <>
        <div className="flex flex-wrap gap-3">
          {c.cpu_percent != null && <Stat label="CPU" value={fmt(c.cpu_percent, 1)} unit="%" />}<Stat label="CPU freq" value={c.cpu_freq_mhz != null ? fmt(c.cpu_freq_mhz, 0) : 'n/a'} unit={c.cpu_freq_mhz != null ? 'MHz' : ''} />
          <Stat label="CPU temp" value={c.cpu_temp_c != null ? fmt(c.cpu_temp_c, 1) : 'n/a'} unit={c.cpu_temp_c != null ? '°C' : ''} tone={c.cpu_temp_c > 80 ? 'bad' : c.cpu_temp_c > 70 ? 'warn' : undefined} />
          <Stat label="RAM" value={fmt(c.mem_percent, 1)} unit="%" /><Stat label="RAM used" value={`${bytes(c.mem_used)} / ${bytes(c.mem_total)}`} />
          <Stat label="Load avg" value={c.load_avg ? c.load_avg.map((x: number) => x.toFixed(2)).join(' ') : 'n/a'} /><Stat label="Uptime" value={dur(c.uptime_s)} /><Stat label="Cores" value={c.cpu_cores ?? 'n/a'} />
          {c.throttled && <Stat label="Pi throttled" value={c.throttled.replace('throttled=', '')} tone={/0x0$/.test(c.throttled) ? 'ok' : 'warn'} />}
        </div>
        <div className="grid grid-cols-2 gap-4">
          <Card title="CPU utilisation">{hist.some((h) => h.cpu != null) ? <div className="h-48">{chart('cpu', '#22d3ee', '%', [0, 100])}</div> : <div className="h-48 flex items-center justify-center text-xs text-mute text-center px-6">{c.cpu_note ?? 'The device does not report CPU utilisation.'}</div>}</Card>
          <Card title="Memory utilisation"><div className="h-48">{chart('mem', '#a78bfa', '%', [0, 100])}</div></Card>
          <Card title="CPU temperature">{hist.some((h) => h.temp != null) ? <div className="h-48">{chart('temp', '#f87171', '°C')}</div> : <div className="h-48 flex items-center justify-center text-xs text-mute">The device does not expose a temperature sensor (no thermal zone / vcgencmd).</div>}</Card>
          <Card title="Network traffic (all interfaces except lo)"><div className="h-48"><ResponsiveContainer><LineChart data={hist}><CartesianGrid stroke="#1d2b45" /><XAxis dataKey="t" stroke="#7b8aa6" fontSize={9} minTickGap={40} /><YAxis stroke="#7b8aa6" fontSize={10} tickFormatter={(v) => rate(v)} width={70} /><Tooltip {...TT} formatter={(v: any) => rate(+v)} /><Line dataKey="rx" name="rx" stroke="#34d399" dot={false} isAnimationActive={false} /><Line dataKey="tx" name="tx" stroke="#fbbf24" dot={false} isAnimationActive={false} /></LineChart></ResponsiveContainer></div></Card>
        </div>
        <div className="grid grid-cols-3 gap-4">
          <Card title="Storage usage" className="col-span-1"><div className="space-y-2 text-xs">{(c.disks ?? []).length === 0 && <span className="text-mute">No filesystems reported.</span>}{(c.disks ?? []).map((d: any) => <div key={d.mount}><div className="flex justify-between"><span className="mono">{d.mount}</span><span>{bytes(d.used_bytes)} / {bytes(d.size_bytes)} ({d.use_percent}%)</span></div><div className="h-2 bg-ink-700 rounded overflow-hidden mt-0.5"><div className={d.use_percent > 90 ? 'h-full bg-bad' : 'h-full bg-accent'} style={{ width: d.use_percent + '%' }} /></div></div>)}</div></Card>
          <Card title="System" className="col-span-2">{info?.os_pretty !== undefined ? <div className="grid grid-cols-2 gap-x-6 text-xs"><Kv k="OS" v={info.os_pretty} /><Kv k="Kernel / arch" v={info.kernel_arch} /><Kv k="Board model" v={info.model} /><Kv k="CPU" v={info.cpu_model} /><Kv k="IP addresses" v={<div>{(info.ip_addresses ?? []).map((x: string) => <div key={x}>{x}</div>)}</div>} /><Kv k="USB peripherals" v={(info.usb_devices ?? []).length ? <div>{(info.usb_devices ?? []).map((x: string) => <div key={x}>{x}</div>)}</div> : info.usb_note} /></div>
            : c.platform === 'qnx' ? <div className="text-xs space-y-1"><Kv k="uname" v={c.uname} />{(c.raw_info ?? []).map((l: string, i: number) => <div key={i} className="mono text-mute">{l}</div>)}</div>
            : <div className="text-xs text-mute">{src === 'local' ? 'Local host: see the sample above.' : '—'}</div>}</Card>
        </div>
        <Card title={`Running processes (${(c.processes ?? []).length})`}><div className="max-h-64 overflow-auto"><table className="w-full text-xs"><thead><tr><th className="th">PID</th>{c.platform === 'linux' && <><th className="th">User</th><th className="th">CPU %</th><th className="th">MEM %</th></>}{c.platform === 'qnx' && <><th className="th">Priority</th><th className="th">State</th></>}<th className="th">Command</th></tr></thead><tbody>
          {(c.processes ?? []).map((p: any) => <tr key={p.pid}><td className="td mono">{p.pid}</td>{c.platform === 'linux' && <><td className="td">{p.user}</td><td className="td mono">{p.cpu}</td><td className="td mono">{p.mem}</td></>}{c.platform === 'qnx' && <><td className="td mono">{p.priority}</td><td className="td">{p.state}</td></>}<td className="td mono">{p.command ?? p.name}</td></tr>)}</tbody></table></div></Card>
      </>}
    </Page>
  )
}
