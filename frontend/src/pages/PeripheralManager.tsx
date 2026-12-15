import { Play, Square } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { DeviceBar, useActiveDevice } from '../components/DeviceBar'
import { Badge, Banner, Btn, Card, Field, Kv, LoadState, Page, Tabs, fmt } from '../components/ui'
import { api } from '../services/api'
import { useApp } from '../stores/app'

const toHex = (s: string) => Array.from(new TextEncoder().encode(s)).map((b) => b.toString(16).padStart(2, '0')).join('')
const num = (s: string) => (s.trim().toLowerCase().startsWith('0x') ? parseInt(s, 16) : parseInt(s, 10))

export default function PeripheralManager() {
  const { target, connected } = useActiveDevice()
  const { notify } = useApp()
  const [ov, setOv] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const [tab, setTab] = useState<'uart' | 'i2c' | 'spi' | 'pwm' | 'adc'>('uart')
  const load = async () => { if (!target) return; setErr(null); try { setOv(await api.get(`/periph/${target.id}/overview`)) } catch (e) { setErr((e as Error).message) } }
  useEffect(() => { setOv(null); if (connected) load() }, [target?.id, connected])
  const tid = target?.id
  const call = async <T,>(fn: () => Promise<T>) => { try { return await fn() } catch (e) { notify('error', (e as Error).message); return null } }

  // UART
  const [dev, setDev] = useState('')
  const [baud, setBaud] = useState(115200)
  const [txt, setTxt] = useState('')
  const [asHex, setAsHex] = useState(false)
  const [ackTx, setAckTx] = useState(false)
  const [readMs, setReadMs] = useState(1000)
  const [uartLog, setUartLog] = useState<string[]>([])
  const [mon, setMon] = useState(false)
  const monRef = useRef(false)
  const exch = async (send: boolean) => {
    const hex = send ? (asHex ? txt.replace(/\s/g, '') : toHex(txt)) : ''
    const r: any = await call(() => api.post(`/periph/${tid}/uart`, { device: dev, baud, send_hex: hex, read_ms: readMs, confirm_send: send && ackTx }))
    if (r) setUartLog((l) => [...l.slice(-300), ...(hex ? [`${r.ts} TX ${hex}`] : []), ...(r.rx_bytes ? [`${r.ts} RX ${r.rx_hex}  “${r.rx_text.replace(/[^\x20-\x7e]/g, '·')}”`] : [])])
    return r
  }
  useEffect(() => { monRef.current = mon; if (!mon) return; (async () => { while (monRef.current) { const r = await exch(false); if (!r) { setMon(false); break } } })() }, [mon])

  // I2C
  const [bus, setBus] = useState(1)
  const [ackScan, setAckScan] = useState(false)
  const [scanRes, setScanRes] = useState<any>(null)
  const [reg, setReg] = useState({ addr: '0x48', reg: '0x00', size: 'b' })
  const [regRes, setRegRes] = useState<any>(null)
  // SPI
  const [spi, setSpi] = useState({ bus: 0, cs: 0, speed_hz: 100000, mode: 0, tx_hex: '9f000000', confirm: false })
  const [spiRes, setSpiRes] = useState<any>(null)
  // PWM
  const [pwm, setPwm] = useState<any>(null)
  const [pw, setPw] = useState({ chip: 'pwmchip0', channel: 0, frequency_hz: 1000, duty_percent: 50, enable: true, confirm: false })
  const loadPwm = async () => { const r: any = await call(() => api.get(`/periph/${tid}/pwm`)); if (r) { setPwm(r); if (r.chips[0]) setPw((p) => ({ ...p, chip: r.chips[0].chip })) } }
  const [adc, setAdc] = useState<any>(null)
  useEffect(() => { if (tab === 'pwm' && connected) loadPwm(); if (tab === 'adc' && connected) call(() => api.get(`/periph/${tid}/adc`)).then(setAdc) }, [tab, connected, tid])

  return (
    <Page title="Peripheral Manager" subtitle="Diagnostics for the interfaces the device really exposes: UART, I2C, SPI, PWM and external ADCs. Every transmit/probe action asks for confirmation; unsupported interfaces are reported, not faked.">
      <DeviceBar />
      {!connected && <Banner kind="info">Connect to a Linux device (e.g. Raspberry Pi) to manage its peripherals.</Banner>}
      {err && <Banner kind="error">{err}</Banner>}
      {connected && ov && <>
        <div className="grid grid-cols-4 gap-3 text-xs">
          <Card title="UART"><div className="mono">{ov.uart.ports.length ? ov.uart.ports.join(' ') : 'none'}</div></Card>
          <Card title="I2C"><div className="mono">{ov.i2c.buses.length ? ov.i2c.buses.map((b: number) => `i2c-${b}`).join(' ') : 'none'}</div><div className="text-mute mt-1">i2c-tools: {ov.i2c.i2c_tools_installed ? 'yes' : 'no'}</div></Card>
          <Card title="SPI"><div className="mono">{ov.spi.devices.length ? ov.spi.devices.join(' ') : 'none'}</div></Card>
          <Card title="ADC (IIO)"><div>{ov.adc.present ? ov.adc.devices.map((d: any) => d.name).join(', ') : 'none present'}</div></Card>
        </div>
        <Tabs tabs={[{ id: 'uart', label: 'UART' }, { id: 'i2c', label: 'I2C' }, { id: 'spi', label: 'SPI' }, { id: 'pwm', label: 'PWM' }, { id: 'adc', label: 'ADC' }]} value={tab} onChange={setTab} />
        {tab === 'uart' && <Card title="UART terminal">
          {ov.uart.note && <Banner kind="warn">{ov.uart.note}</Banner>}
          <div className="grid grid-cols-4 gap-3 mt-3"><Field label="Device"><select className="inp mono" value={dev} onChange={(e) => setDev(e.target.value)}><option value="">— select —</option>{ov.uart.ports.map((p: string) => <option key={p}>{p}</option>)}</select></Field>
            <Field label="Baud"><select className="inp" value={baud} onChange={(e) => setBaud(+e.target.value)}>{[1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600].map((b) => <option key={b}>{b}</option>)}</select></Field>
            <Field label="Listen window (ms)"><input className="inp mono" type="number" value={readMs} onChange={(e) => setReadMs(+e.target.value)} /></Field>
            <div className="flex items-end gap-2"><Btn onClick={() => exch(false)} disabled={!dev}>Read once</Btn>{!mon ? <Btn primary onClick={() => setMon(true)} disabled={!dev}><Play size={12} />Monitor</Btn> : <Btn danger onClick={() => setMon(false)}><Square size={12} />Stop</Btn>}</div></div>
          <div className="flex gap-2 items-end mt-3"><Field label={asHex ? 'Hex bytes to send' : 'Text to send'}><input className="inp mono" value={txt} onChange={(e) => setTxt(e.target.value)} /></Field><label className="text-xs flex items-center gap-1 pb-2"><input type="checkbox" checked={asHex} onChange={(e) => setAsHex(e.target.checked)} />hex</label>
            <label className="text-xs flex items-center gap-1 pb-2"><input type="checkbox" checked={ackTx} onChange={(e) => setAckTx(e.target.checked)} />I authorise transmitting</label><Btn primary onClick={() => exch(true)} disabled={!dev || !txt || !ackTx}>Send</Btn></div>
          <div className="mono text-[11.5px] bg-ink-950 rounded p-2 mt-3 h-44 overflow-auto">{uartLog.length === 0 ? <span className="text-mute">No traffic yet. Communication is also logged to a file on this computer.</span> : uartLog.map((l, i) => <div key={i}>{l}</div>)}</div>
        </Card>}
        {tab === 'i2c' && <Card title="I2C bus">
          {ov.i2c.note && <Banner kind="warn">{ov.i2c.note}</Banner>}
          {ov.i2c.config_lines.length > 0 && <div className="text-xs text-mute mono mt-2">config: {ov.i2c.config_lines.join(' · ')}</div>}
          <div className="flex items-end gap-3 mt-3"><Field label="Bus"><select className="inp !w-28" value={bus} onChange={(e) => setBus(+e.target.value)}>{ov.i2c.buses.length ? ov.i2c.buses.map((b: number) => <option key={b} value={b}>i2c-{b}</option>) : <option value={bus}>i2c-{bus}</option>}</select></Field>
            <label className="text-xs flex items-center gap-1 pb-2"><input type="checkbox" checked={ackScan} onChange={(e) => setAckScan(e.target.checked)} />scanning probes every address and can upset some devices — I authorise it</label>
            <Btn primary disabled={!ackScan} onClick={async () => setScanRes(await call(() => api.post(`/periph/${tid}/i2c/scan`, { bus, confirm: ackScan })))}>Scan bus</Btn></div>
          {scanRes && <div className="mt-3 text-xs"><div>Devices found on i2c-{scanRes.bus}: <span className="mono text-accent">{scanRes.devices.join(' ') || 'none'}</span></div><pre className="mono text-[11px] bg-ink-950 p-2 rounded mt-1">{scanRes.raw}</pre></div>}
          <div className="border-t border-ink-600 mt-4 pt-3"><div className="text-xs text-mute mb-2">Read a register (explicit device configuration — never guessed)</div>
            <div className="flex items-end gap-3"><Field label="Address"><input className="inp mono !w-24" value={reg.addr} onChange={(e) => setReg({ ...reg, addr: e.target.value })} /></Field><Field label="Register"><input className="inp mono !w-24" value={reg.reg} onChange={(e) => setReg({ ...reg, reg: e.target.value })} /></Field><Field label="Size"><select className="inp !w-24" value={reg.size} onChange={(e) => setReg({ ...reg, size: e.target.value })}><option value="b">byte</option><option value="w">word</option></select></Field>
              <Btn onClick={async () => setRegRes(await call(() => api.post(`/periph/${tid}/i2c/read`, { bus, address: num(reg.addr), register: num(reg.reg), size: reg.size })))}>Read</Btn></div>
            {regRes && (regRes.ok ? <div className="mt-2 text-xs">Value: <span className="mono text-accent">{regRes.value}</span> ({regRes.address}, reg {regRes.register})</div> : <div className="mt-2"><Banner kind="error">Communication error: {regRes.error}</Banner></div>)}</div>
        </Card>}
        {tab === 'spi' && <Card title="SPI">
          {ov.spi.note && <Banner kind="warn">{ov.spi.note}</Banner>}
          {!ov.spi.spidev_python_installed && ov.spi.devices.length > 0 && <Banner kind="warn">python3-spidev is not installed on the device: transfers need it (<span className="mono">sudo apt install python3-spidev</span> via Package Manager).</Banner>}
          <div className="grid grid-cols-5 gap-3 mt-3"><Field label="Bus"><input className="inp mono" type="number" value={spi.bus} onChange={(e) => setSpi({ ...spi, bus: +e.target.value })} /></Field><Field label="Chip select"><input className="inp mono" type="number" value={spi.cs} onChange={(e) => setSpi({ ...spi, cs: +e.target.value })} /></Field>
            <Field label="Speed (Hz)"><input className="inp mono" type="number" value={spi.speed_hz} onChange={(e) => setSpi({ ...spi, speed_hz: +e.target.value })} /></Field><Field label="Mode"><select className="inp" value={spi.mode} onChange={(e) => setSpi({ ...spi, mode: +e.target.value })}>{[0, 1, 2, 3].map((m) => <option key={m}>{m}</option>)}</select></Field><Field label="TX bytes (hex)"><input className="inp mono" value={spi.tx_hex} onChange={(e) => setSpi({ ...spi, tx_hex: e.target.value })} /></Field></div>
          <div className="flex items-center gap-3 mt-3"><label className="text-xs flex items-center gap-1"><input type="checkbox" checked={spi.confirm} onChange={(e) => setSpi({ ...spi, confirm: e.target.checked })} />I authorise clocking this data to the attached device</label><Btn primary disabled={!spi.confirm} onClick={async () => setSpiRes(await call(() => api.post(`/periph/${tid}/spi`, spi)))}>Transfer</Btn></div>
          {spiRes && <div className="mt-3 text-xs mono"><div>TX: {spiRes.tx_hex}</div><div>RX: <span className="text-accent">{spiRes.rx_hex}</span></div></div>}
        </Card>}
        {tab === 'pwm' && <Card title="Hardware PWM (sysfs)"><LoadState loading={!pwm} error={null}>{pwm && <>
          {!pwm.supported ? <Banner kind="warn">{pwm.note}</Banner> : <div className="space-y-2 text-xs">{pwm.chips.map((c: any) => <div key={c.chip}><span className="mono">{c.chip}</span> — {c.npwm} channel(s){c.exported.map((e: any) => <div key={e.channel} className="ml-4 mono text-mute">{e.channel}: {e.frequency_hz} Hz, duty {e.duty_percent}% — {e.enabled ? 'enabled' : 'disabled'}</div>)}</div>)}
            <div className="grid grid-cols-5 gap-3 pt-2"><Field label="Chip"><select className="inp" value={pw.chip} onChange={(e) => setPw({ ...pw, chip: e.target.value })}>{pwm.chips.map((c: any) => <option key={c.chip}>{c.chip}</option>)}</select></Field><Field label="Channel"><input className="inp mono" type="number" value={pw.channel} onChange={(e) => setPw({ ...pw, channel: +e.target.value })} /></Field>
              <Field label="Frequency (Hz, 1–10 MHz)"><input className="inp mono" type="number" value={pw.frequency_hz} onChange={(e) => setPw({ ...pw, frequency_hz: +e.target.value })} /></Field><Field label="Duty (%)"><input className="inp mono" type="number" value={pw.duty_percent} onChange={(e) => setPw({ ...pw, duty_percent: +e.target.value })} /></Field>
              <Field label="Output"><select className="inp" value={pw.enable ? '1' : '0'} onChange={(e) => setPw({ ...pw, enable: e.target.value === '1' })}><option value="1">enable</option><option value="0">disable</option></select></Field></div>
            <div className="flex items-center gap-3"><label className="flex items-center gap-1"><input type="checkbox" checked={pw.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.checked })} />enabling drives an external pin — I authorise it</label><Btn primary disabled={pw.enable && !pw.confirm} onClick={async () => { const r: any = await call(() => api.post(`/periph/${tid}/pwm`, pw)); if (r) { notify('success', `PWM set: ${fmt(r.applied.frequency_hz, 1)} Hz, ${fmt(r.applied.duty_percent, 1)} %`); loadPwm() } }}>Apply</Btn></div></div>}</>}</LoadState></Card>}
        {tab === 'adc' && <Card title="Analog inputs (IIO)" actions={<Btn onClick={async () => setAdc(await call(() => api.get(`/periph/${tid}/adc`)))}>Refresh</Btn>}>{adc && (adc.present ?
          adc.devices.map((d: any) => <div key={d.device} className="mb-3"><div className="text-xs mb-1"><span className="mono">{d.device}</span> — {d.name}</div><table className="w-full text-xs"><thead><tr><th className="th">Channel</th><th className="th">Raw</th><th className="th">Scale (mV/LSB)</th><th className="th">Voltage</th></tr></thead><tbody>{d.channels.map((c: any) => <tr key={c.channel}><td className="td mono">{c.channel}</td><td className="td mono">{c.raw ?? '—'}</td><td className="td mono">{c.scale_mv_per_lsb ?? '—'}</td><td className="td mono text-accent">{c.volts != null ? c.volts.toFixed(4) + ' V' : '—'}</td></tr>)}</tbody></table></div>) :
          <Banner kind="warn" title="No ADC present">{adc.note}</Banner>)}</Card>}
      </>}
    </Page>
  )
}
