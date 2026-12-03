import { useEffect, type ReactNode } from 'react'
import { AlertCircle, AlertTriangle, CheckCircle2, Info, Loader2, X } from 'lucide-react'
import { cn } from '../lib/cn'
import { useUIStore, type Notification, type NotificationTone } from '../store/useUIStore'
import { useAuthStore } from '../store/useAuthStore'

const icons = { error: AlertCircle, warning: AlertTriangle, success: CheckCircle2, info: Info }
const colors = {
  error: 'border-rose-200 bg-rose-50 text-rose-900',
  warning: 'border-amber-200 bg-amber-50 text-amber-900',
  success: 'border-emerald-200 bg-emerald-50 text-emerald-900',
  info: 'border-sky-200 bg-sky-50 text-sky-900',
}

export function Alert({ message, tone = 'error', inline = false, children, className }: {
  message: string
  tone?: NotificationTone
  inline?: boolean
  children?: ReactNode
  className?: string
}) {
  const notify = useUIStore((state) => state.notify)
  useEffect(() => { if (message && !inline) notify(message, tone) }, [message, tone, inline, notify])
  const Icon = icons[tone]
  if (!message) return null
  if (!inline) return children ? <div className={cn('my-3 text-sm text-slate-600', className)}>{children}</div> : null
  return <div role={tone === 'error' || tone === 'warning' ? 'alert' : 'status'} className={cn('my-3 flex items-start gap-3 rounded-xl border p-3 text-sm', colors[tone], className)}>
    <Icon aria-hidden="true" className="mt-0.5 h-4 w-4 shrink-0" />
    <div className="min-w-0 break-words"><p>{message}</p>{children}</div>
  </div>
}

export function LoadingState({ text = 'Cargando información…', compact = false }: { text?: string; compact?: boolean }) {
  return <div role="status" className={cn('flex items-center justify-center gap-3 text-sm text-slate-500', compact ? 'py-3' : 'min-h-36 p-6')}>
    <Loader2 aria-hidden="true" className="h-5 w-5 shrink-0 animate-spin text-brand-600" />
    <span>{text}</span>
  </div>
}

export function EmptyState({ title, description, children }: { title: string; description?: string; children?: ReactNode }) {
  return <div className="flex flex-col items-center gap-2 px-6 py-12 text-center">
    <div className="mb-1 rounded-2xl bg-slate-100 p-3"><Info aria-hidden="true" className="h-6 w-6 text-slate-400" /></div>
    <h3 className="text-sm font-semibold text-slate-800">{title}</h3>
    {description && <p className="max-w-md text-sm text-slate-500">{description}</p>}
    {children}
  </div>
}

function Toast({ notification }: { notification: Notification }) {
  const dismiss = useUIStore((state) => state.dismiss)
  const { id, message, tone } = notification
  useEffect(() => {
    if (tone !== 'success') return
    const timer = window.setTimeout(() => dismiss(id), 6000)
    return () => window.clearTimeout(timer)
  }, [id, tone, dismiss])
  const Icon = icons[tone]
  return <div role={tone === 'error' || tone === 'warning' ? 'alert' : 'status'}
    className={cn('toast-enter flex items-start gap-3 rounded-2xl border p-4 shadow-xl', colors[tone])}>
    <Icon aria-hidden="true" className="mt-0.5 h-5 w-5 shrink-0" />
    <div className="min-w-0 flex-1">
      <p className="text-sm font-semibold">{({ error: 'No se pudo completar', warning: 'Requiere atención', success: 'Operación completada', info: 'Información' })[tone]}</p>
      <p className="mt-1 break-words text-sm leading-relaxed">{message}</p>
    </div>
    <button type="button" aria-label="Cerrar notificación" onClick={() => dismiss(id)} className="rounded-lg p-1 hover:bg-black/5">
      <X aria-hidden="true" className="h-4 w-4" />
    </button>
  </div>
}

export function AppFeedback() {
  const userId = useAuthStore((state) => state.user?.id)
  const clearNotifications = useUIStore((state) => state.clearNotifications)
  useEffect(() => { clearNotifications() }, [userId, clearNotifications])
  const pending = useUIStore((state) => state.pending)
  const notifications = useUIStore((state) => state.notifications)
  return <>
    {pending > 0 && <div role="status" className="request-indicator pointer-events-none fixed inset-x-0 top-0 z-[80]">
      <div className="h-1 overflow-hidden bg-brand-100"><div className="request-progress h-full w-1/3 bg-brand-500" /></div>
      <span className="sr-only">Procesando solicitudes…</span>
    </div>}
    <section aria-label="Notificaciones" className="pointer-events-none fixed inset-x-3 bottom-3 z-[100] flex max-h-[60dvh] flex-col gap-3 overflow-y-auto sm:inset-x-auto sm:bottom-5 sm:right-5 sm:w-96">
      {notifications.map((notification) => <div key={notification.id} className="pointer-events-auto"><Toast notification={notification} /></div>)}
    </section>
  </>
}
