import { NavLink, useLocation } from 'react-router-dom'
import type { ReactNode } from 'react'
import {
  LayoutDashboard,
  TrendingUp,
  Calculator,
  Users,
  RotateCcw,
  Building2,
  Plug,
} from 'lucide-react'
import { cn } from '../lib/cn'
import { fmtDate } from '../lib/format'
import { HOY } from '../domain/finance'
import { useStore } from '../store/useStore'

const NAV = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/indices', label: 'Índices ICC', icon: TrendingUp, end: false },
  { to: '/simulador', label: 'Simulador', icon: Calculator, end: false },
  { to: '/familias', label: 'Familias', icon: Users, end: false },
  { to: '/odoo', label: 'Integración Odoo', icon: Plug, end: false },
]

export function Layout({ children }: { children: ReactNode }) {
  const resetDemo = useStore((s) => s.resetDemo)
  const location = useLocation()

  return (
    <div className="flex min-h-screen">
      {/* Sidebar */}
      <aside className="fixed inset-y-0 left-0 z-20 flex w-64 flex-col bg-brand-900 text-brand-100">
        <div className="flex items-center gap-3 px-5 py-5">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-white/10">
            <Building2 className="h-5 w-5 text-white" />
          </div>
          <div>
            <div className="text-sm font-semibold text-white">Central de Deudores</div>
            <div className="text-[11px] text-brand-300">Gestión de cobros · FS</div>
          </div>
        </div>

        <nav className="mt-2 flex-1 space-y-1 px-3">
          {NAV.map((item) => {
            const Icon = item.icon
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  cn(
                    'flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition',
                    isActive
                      ? 'bg-white/10 text-white'
                      : 'text-brand-200 hover:bg-white/5 hover:text-white',
                  )
                }
              >
                <Icon className="h-4.5 w-4.5" />
                {item.label}
              </NavLink>
            )
          })}
        </nav>

        <div className="space-y-3 px-4 pb-5">
          <button
            onClick={resetDemo}
            className="flex w-full items-center justify-center gap-2 rounded-lg border border-white/10 px-3 py-2 text-xs font-medium text-brand-200 transition hover:bg-white/5 hover:text-white"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reiniciar demo
          </button>
          <div className="rounded-lg bg-white/5 px-3 py-2 text-[11px] text-brand-300">
            Fecha del sistema
            <div className="font-semibold text-white">{fmtDate(HOY)}</div>
          </div>
        </div>
      </aside>

      {/* Main */}
      <main key={location.pathname} className="ml-64 flex-1 px-8 py-7">
        <div className="mx-auto max-w-7xl">{children}</div>
      </main>
    </div>
  )
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string
  subtitle?: string
  actions?: ReactNode
}) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
      </div>
      {actions}
    </header>
  )
}
