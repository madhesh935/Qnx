import { AlertTriangle, CheckCircle2, Info, Loader2, RefreshCw, X, XCircle } from 'lucide-react'
import { useEffect, type ReactNode } from 'react'

export const cx = (...a: (string | false | null | undefined)[]) => a.filter(Boolean).join(' ')

export function Card({ title, actions, children, className, bodyClass }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; bodyClass?: string }) {
  return (
    <section className={cx('card flex flex-col min-h-0', className)}>
      {title !== undefined && <header className="card-h"><span className="flex-1 truncate">{title}</span>{actions}</header>}
      <div className={cx('p-3 min-h-0 flex-1', bodyClass)}>{children}</div>
    </section>
  )
}

export function Btn({ children, onClick, primary, danger, disabled, title, type = 'button', className }: { children: ReactNode; onClick?: () => void; primary?: boolean; danger?: boolean; disabled?: boolean; title?: string; type?: 'button' | 'submit'; className?: string }) {
  return <button type={type} title={title} disabled={disabled} onClick={onClick} className={cx('btn', primary && 'btn-primary', danger && 'btn-danger', className)}>{children}</button>
}

export function Spinner({ label }: { label?: string }) {
  return <span className="inline-flex items-center gap-2 text-mute"><Loader2 size={14} className="animate-spin" />{label}</span>
}

const STATUS_STYLE: Record<string, string> = {
  supported: 'text-ok border-emerald-800 bg-emerald-950/40', supported_with_adapter: 'text-info border-sky-800 bg-sky-950/40',
  driver_required: 'text-warn border-amber-800 bg-amber-950/40', unsupported: 'text-bad border-red-900 bg-red-950/40', unknown: 'text-mute border-ink-500 bg-ink-700',
  success: 'text-ok border-emerald-800 bg-emerald-950/40', failed: 'text-bad border-red-900 bg-red-950/40', running: 'text-accent border-accent-dim bg-accent-dim/20', cancelled: 'text-warn border-amber-800 bg-amber-950/40',
  error: 'text-bad border-red-900 bg-red-950/40', warning: 'text-warn border-amber-800 bg-amber-950/40', info: 'text-info border-sky-800 bg-sky-950/40',
}
const STATUS_LABEL: Record<string, string> = { supported_with_adapter: 'supported w/ adapter', driver_required: 'driver required' }
export function Badge({ status, label }: { status: string; label?: string }) {
  return <span className={cx('inline-block px-1.5 py-0.5 rounded border text-[10px] uppercase tracking-wide whitespace-nowrap', STATUS_STYLE[status] ?? STATUS_STYLE.unknown)}>{label ?? STATUS_LABEL[status] ?? status.replace(/_/g, ' ')}</span>
}

const PROV: Record<string, { text: string; cls: string; tip: string }> = {
  'usb-device': { text: 'USB board', cls: 'text-ok border-emerald-800 bg-emerald-950/40', tip: 'Flashed to and read from a real USB-serial board' },
  'qnx-device': { text: 'QNX device', cls: 'text-ok border-emerald-800 bg-emerald-950/40', tip: 'Measured/executed on a target that identified itself as QNX' },
  'host-linux': { text: 'HOST (not QNX)', cls: 'text-warn border-amber-800 bg-amber-950/40', tip: 'Produced on the machine running PocketLink. A pipeline test only.' },
  'remote-non-qnx': { text: 'remote, NOT QNX', cls: 'text-warn border-amber-800 bg-amber-950/40', tip: 'Ran on a remote host that did not identify as QNX' },
  'static-analysis': { text: 'static analysis', cls: 'text-info border-sky-800 bg-sky-950/40', tip: 'Derived from source text and static reference data' },
  toolchain: { text: 'toolchain', cls: 'text-info border-sky-800 bg-sky-950/40', tip: 'Produced by a real compiler invocation' },
  'manual-unverified': { text: 'manual, unverified', cls: 'text-warn border-amber-800 bg-amber-950/40', tip: 'Supplied by the user; not verified by PocketLink' },
  'qnx-device-claimed': { text: 'imported, QNX claimed', cls: 'text-warn border-amber-800 bg-amber-950/40', tip: 'Imported file says QNX; origin not verified' },
  'not-qnx': { text: 'imported, NOT QNX', cls: 'text-warn border-amber-800 bg-amber-950/40', tip: 'Imported file was not built for QNX' },
}
export function Prov({ p }: { p?: string | null }) {
  if (!p || p === 'none' || p === 'pending') return null
  const s = PROV[p] ?? { text: p, cls: 'text-mute border-ink-500 bg-ink-700', tip: '' }
  return <span title={s.tip} className={cx('inline-block px-1.5 py-0.5 rounded border text-[10px] uppercase tracking-wide whitespace-nowrap', s.cls)}>{s.text}</span>
}

export function Banner({ kind = 'info', children, title }: { kind?: 'info' | 'warn' | 'error' | 'ok'; children: ReactNode; title?: string }) {
  const Icon = { info: Info, warn: AlertTriangle, error: XCircle, ok: CheckCircle2 }[kind]
  const cls = { info: 'border-sky-900 bg-sky-950/30 text-sky-200', warn: 'border-amber-900 bg-amber-950/30 text-amber-200', error: 'border-red-900 bg-red-950/30 text-red-200', ok: 'border-emerald-900 bg-emerald-950/30 text-emerald-200' }[kind]
  return <div className={cx('border rounded px-3 py-2 text-xs flex gap-2', cls)}><Icon size={14} className="mt-0.5 shrink-0" /><div className="min-w-0">{title && <div className="font-medium mb-0.5">{title}</div>}{children}</div></div>
}

/** Loading / error / empty wrapper used by every page section. */
export function LoadState({ loading, error, empty, emptyText, onRetry, children }: { loading: boolean; error: string | null; empty?: boolean; emptyText?: ReactNode; onRetry?: () => void; children: ReactNode }) {
  if (loading) return <div className="p-4"><Spinner label="Loading…" /></div>
  if (error) return <div className="p-3"><Banner kind="error" title="Request failed">{error}{onRetry && <button className="btn ml-3" onClick={onRetry}><RefreshCw size={12} />Retry</button>}</Banner></div>
  if (empty) return <div className="p-6 text-center text-mute text-xs">{emptyText ?? 'Nothing here yet.'}</div>
  return <>{children}</>
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return <label className="block"><span className="lbl">{label}</span>{children}{hint && <span className="block text-[10px] text-mute mt-0.5">{hint}</span>}</label>
}

export function Stat({ label, value, unit, tone }: { label: string; value: ReactNode; unit?: string; tone?: 'ok' | 'bad' | 'warn' }) {
  return (
    <div className="card px-3 py-2 min-w-[110px]">
      <div className="text-[10px] uppercase tracking-wider text-mute">{label}</div>
      <div className={cx('mono text-lg leading-tight', tone === 'ok' && 'text-ok', tone === 'bad' && 'text-bad', tone === 'warn' && 'text-warn')}>{value}{unit && <span className="text-xs text-mute ml-1">{unit}</span>}</div>
    </div>
  )
}

export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [onClose])
  return (
    <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={cx('card shadow-2xl max-h-[90vh] flex flex-col', wide ? 'w-[820px]' : 'w-[520px]')}>
        <header className="card-h"><span className="flex-1">{title}</span><button onClick={onClose} className="text-mute hover:text-white"><X size={14} /></button></header>
        <div className="p-4 overflow-auto">{children}</div>
      </div>
    </div>
  )
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { id: T; label: string }[]; value: T; onChange: (t: T) => void }) {
  return (
    <div className="flex gap-1 border-b border-ink-600">
      {tabs.map((t) => <button key={t.id} onClick={() => onChange(t.id)} className={cx('px-3 py-1.5 text-xs -mb-px border-b-2', value === t.id ? 'border-accent text-accent' : 'border-transparent text-mute hover:text-slate-200')}>{t.label}</button>)}
    </div>
  )
}

export function Kv({ k, v }: { k: string; v: ReactNode }) {
  return <div className="flex gap-3 py-0.5 text-xs"><div className="w-40 shrink-0 text-mute">{k}</div><div className="mono break-all">{v ?? <span className="text-mute">unavailable</span>}</div></div>
}

export function Page({ title, subtitle, actions, children }: { title: string; subtitle?: string; actions?: ReactNode; children: ReactNode }) {
  return (
    <div className="h-full flex flex-col min-h-0">
      <div className="px-5 pt-4 pb-3 flex items-end gap-3 border-b border-ink-700">
        <div className="flex-1 min-w-0"><h1 className="text-base font-semibold text-slate-100">{title}</h1>{subtitle && <p className="text-xs text-mute mt-0.5">{subtitle}</p>}</div>{actions}
      </div>
      <div className="flex-1 min-h-0 overflow-auto p-5 space-y-4">{children}</div>
    </div>
  )
}

export const fmt = (v: number | null | undefined, nd = 1) => (v == null || Number.isNaN(v) ? '—' : v.toFixed(nd))

/** Step events are appended as they happen ("running" then "ok"); show only the latest state per step name. */
export function latestSteps<T extends { name: string }>(steps: T[] | undefined | null): T[] {
  const out: T[] = []
  for (const s of steps ?? []) {
    const i = out.findIndex((x) => x.name === s.name)
    if (i >= 0) out[i] = s; else out.push(s)
  }
  return out
}
