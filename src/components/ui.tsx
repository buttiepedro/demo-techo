import type { ReactNode } from 'react'
import { Loader2 } from 'lucide-react'
import { InfoHelp } from './InfoHelp'
import { cn } from '../lib/cn'
import type { EstadoCredito, EstadoCuota } from '../domain/types'

export function Card({
  children,
  className,
}: {
  children: ReactNode
  className?: string
}) {
  return (
    <div
      className={cn(
        'app-card rounded-2xl border border-slate-200/80 bg-white shadow-sm',
        className,
      )}
    >
      {children}
    </div>
  )
}

export function CardHeader({
  title,
  subtitle,
  right,
}: {
  title: ReactNode
  subtitle?: ReactNode
  right?: ReactNode
}) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-slate-100 px-5 py-4">
      <div>
        <div className="flex items-center gap-1.5"><h3 className="text-sm font-semibold text-slate-800">{title}</h3>
          {subtitle && <InfoHelp title={typeof title === 'string' ? title : 'Acerca de esta sección'}>{subtitle}</InfoHelp>}
        </div>
      </div>
      {right}
    </div>
  )
}

export function Stat({
  label,
  value,
  hint,
  info,
  icon,
  tone = 'default',
}: {
  label: string
  value: ReactNode
  hint?: ReactNode
  info?: ReactNode
  icon?: ReactNode
  tone?: 'default' | 'good' | 'warn' | 'bad' | 'brand'
}) {
  const tones: Record<string, string> = {
    default: 'text-slate-900',
    good: 'text-emerald-600',
    warn: 'text-amber-600',
    bad: 'text-rose-600',
    brand: 'text-brand-600',
  }
  return (
    <Card className="p-5">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium uppercase tracking-wide text-slate-500">
          {label}
        </span>
        <div className="flex items-center gap-1">{info && <InfoHelp title={label}>{info}</InfoHelp>}
          {icon && <span className="text-slate-400">{icon}</span>}
        </div>
      </div>
      <div className={cn('mt-2 text-2xl font-bold tabular-nums', tones[tone])}>
        {value}
      </div>
      {hint && <div className="mt-1 text-xs text-slate-500">{hint}</div>}
    </Card>
  )
}

export function Button({
  children,
  onClick,
  variant = 'primary',
  size = 'md',
  type = 'button',
  disabled,
  loading = false,
  className,
  'aria-pressed': ariaPressed,
}: {
  children: ReactNode
  onClick?: () => void
  variant?: 'primary' | 'ghost' | 'outline' | 'danger'
  size?: 'sm' | 'md'
  type?: 'button' | 'submit'
  disabled?: boolean
  loading?: boolean
  className?: string
  'aria-pressed'?: boolean
}) {
  const variants: Record<string, string> = {
    primary: 'bg-brand-600 text-white hover:bg-brand-700 shadow-sm',
    outline: 'border border-slate-300 text-slate-700 hover:bg-slate-50',
    ghost: 'text-slate-600 hover:bg-slate-100',
    danger: 'bg-rose-600 text-white hover:bg-rose-700',
  }
  const sizes: Record<string, string> = {
    sm: 'px-3 py-1.5 text-xs',
    md: 'px-4 py-2 text-sm',
  }
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      aria-pressed={ariaPressed}
      className={cn(
        'inline-flex min-h-9 items-center justify-center gap-2 rounded-xl font-semibold transition active:translate-y-px disabled:cursor-not-allowed disabled:opacity-50 disabled:active:translate-y-0',
        variants[variant],
        sizes[size],
        loading && '[&>svg:not(:first-child)]:hidden',
        className,
      )}
    >
      {loading && <Loader2 aria-hidden="true" className="h-4 w-4 shrink-0 animate-spin" />}
      {children}
    </button>
  )
}

const CUOTA_TONES: Record<EstadoCuota, string> = {
  pagada: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  parcial: 'bg-sky-50 text-sky-700 ring-sky-200',
  pendiente: 'bg-slate-100 text-slate-600 ring-slate-200',
  vencida: 'bg-amber-50 text-amber-700 ring-amber-200',
  mora: 'bg-rose-50 text-rose-700 ring-rose-200',
}

const CREDITO_TONES: Record<EstadoCredito, string> = {
  en_curso: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  adelanto: 'bg-violet-50 text-violet-700 ring-violet-200',
  mora: 'bg-rose-50 text-rose-700 ring-rose-200',
  finalizado: 'bg-slate-100 text-slate-600 ring-slate-200',
}

export function Badge({
  children,
  tone,
  className,
}: {
  children: ReactNode
  tone?: string
  className?: string
}) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset',
        tone ?? 'bg-slate-100 text-slate-600 ring-slate-200',
        className,
      )}
    >
      {children}
    </span>
  )
}

export const cuotaTone = (e: EstadoCuota) => CUOTA_TONES[e]
export const creditoTone = (e: EstadoCredito) => CREDITO_TONES[e]

export function ProgressBar({ value, tone = 'brand' }: { value: number; tone?: string }) {
  const tones: Record<string, string> = {
    brand: 'bg-brand-500',
    good: 'bg-emerald-500',
    warn: 'bg-amber-500',
    bad: 'bg-rose-500',
  }
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
      <div
        className={cn('h-full rounded-full transition-all', tones[tone])}
        style={{ width: `${Math.min(100, Math.max(0, value * 100))}%` }}
      />
    </div>
  )
}

export function Field({
  label,
  children,
  hint,
}: {
  label: string
  children: ReactNode
  hint?: string
}) {
  return (
    <div>
      <div className="mb-1 flex min-h-7 items-center gap-1"><span className="text-xs font-semibold text-slate-600">{label}</span>
        {hint && <InfoHelp title={label}>{hint}</InfoHelp>}
      </div>
      <label className="block"><span className="sr-only">{label}</span>{children}</label>
    </div>
  )
}

export const inputClass =
  'w-full min-h-10 rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm text-slate-900 outline-none transition placeholder:text-slate-400 hover:border-slate-300 focus:border-brand-500 focus:ring-4 focus:ring-brand-100 disabled:bg-slate-50'
