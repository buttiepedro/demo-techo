import { useState } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import type { ReactNode } from 'react'
import {
  LayoutDashboard,
  TrendingUp,
  Calculator,
  Users,
  Building2,
  Plug,
  LogOut,
  UserCog,
  ShieldCheck,
} from 'lucide-react'
import { cn } from '../lib/cn'
import { useAuthStore } from '../store/useAuthStore'
import { PerfilModal } from './PerfilModal'

export function Layout({ children }: { children: ReactNode }) {
  const location = useLocation()
  const { user, logout } = useAuthStore()
  const [perfilAbierto, setPerfilAbierto] = useState(false)

  const esAdmin = user?.rol === 'admin'

  const NAV = [
    { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
    { to: '/indices', label: 'Índices ICC', icon: TrendingUp, end: false },
    { to: '/simulador', label: 'Simulador', icon: Calculator, end: false },
    { to: '/familias', label: 'Familias', icon: Users, end: false },
    { to: '/odoo', label: 'Integración Odoo', icon: Plug, end: false },
    ...(esAdmin
      ? [{ to: '/usuarios', label: 'Gestión Usuarios', icon: ShieldCheck, end: false }]
      : []),
  ]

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
            <div className="text-[11px] text-brand-300">TECHO · Microcréditos</div>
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

        <div className="px-4 pb-5">
          {user && (
            <div className="rounded-xl bg-white/5 p-3 text-xs">
              <div className="flex items-center justify-between text-brand-300">
                <span className="text-[10px] uppercase tracking-wider">Sesión activa</span>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => setPerfilAbierto(true)}
                    title="Editar mis datos"
                    className="text-brand-300 transition hover:text-white"
                  >
                    <UserCog className="h-3.5 w-3.5" />
                  </button>
                  <button
                    onClick={logout}
                    title="Cerrar sesión"
                    className="text-brand-300 transition hover:text-white"
                  >
                    <LogOut className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
              <div
                onClick={() => setPerfilAbierto(true)}
                className="mt-2 flex cursor-pointer items-center gap-2.5 rounded-lg transition hover:opacity-90"
              >
                <span
                  className={cn(
                    'flex h-7 w-7 shrink-0 items-center justify-center rounded-full font-semibold',
                    user.rol === 'admin'
                      ? 'bg-blue-600 text-white'
                      : 'bg-orange-500 text-white',
                  )}
                >
                  {user.nombre.charAt(0)}
                </span>
                <div className="min-w-0 flex-1">
                  <div className="truncate font-semibold text-white">{user.nombre}</div>
                  <div className="truncate text-[11px] text-brand-300">
                    {user.rol === 'admin' ? 'Administrador' : 'Ejecutivo/a'}
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      </aside>

      {/* Main */}
      <main key={location.pathname} className="ml-64 flex-1 px-8 py-7">
        <div className="mx-auto max-w-7xl">{children}</div>
      </main>

      {/* Modal Perfil */}
      <PerfilModal isOpen={perfilAbierto} onClose={() => setPerfilAbierto(false)} />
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
