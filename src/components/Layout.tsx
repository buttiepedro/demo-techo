import { useEffect, useState } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import type { ReactNode } from 'react'
import {
  LayoutDashboard,
  TrendingUp,
  Calculator,
  Building2,
  LogOut,
  UserCog,
  ShieldCheck,
  FileText,
  ListFilter,
  Menu,
  X,
} from 'lucide-react'
import { cn } from '../lib/cn'
import logoTecho from '../img/logo-techo-blanco.png'
import { useAuthStore, ROL_LABEL } from '../store/useAuthStore'
import { PerfilModal } from './PerfilModal'

export function Layout({ children }: { children: ReactNode }) {
  const location = useLocation()
  const { user, logout } = useAuthStore()
  const [perfilAbierto, setPerfilAbierto] = useState(false)
  const [menuAbierto, setMenuAbierto] = useState(false)
  const [desktop, setDesktop] = useState(() => window.matchMedia('(min-width: 768px)').matches)
  useEffect(() => {
    const media = window.matchMedia('(min-width: 768px)')
    const update = () => setDesktop(media.matches)
    media.addEventListener('change', update)
    return () => media.removeEventListener('change', update)
  }, [])
  useEffect(() => { setMenuAbierto(false) }, [location.pathname])
  useEffect(() => {
    if (!menuAbierto) return
    const close = (event: KeyboardEvent) => { if (event.key === 'Escape') setMenuAbierto(false) }
    document.addEventListener('keydown', close)
    return () => document.removeEventListener('keydown', close)
  }, [menuAbierto])

  const esAdmin = user?.rol === 'admin'

  const NAV = [
    ...(esAdmin || user?.rol === 'ventas'
      ? [
          { to: '/ventas', label: 'Nueva cotización', icon: FileText, end: false },
          { to: '/cotizaciones', label: 'Cotizaciones', icon: ListFilter, end: false },
        ]
      : []),
    ...(user?.rol === 'ventas'
      ? [{ to: '/simulador', label: 'Simulador', icon: Calculator, end: false }]
      : []),
    ...(esAdmin || user?.rol === 'microcreditos' ? [
    { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
    { to: '/indices', label: 'Índices ICC', icon: TrendingUp, end: false },
    { to: '/proyectos', label: 'Proyectos', icon: Building2, end: false },
    ] : []),
    ...(esAdmin
      ? [{ to: '/usuarios', label: 'Gestión Usuarios', icon: ShieldCheck, end: false }]
      : []),
  ]

  return (
    <div className="flex min-h-screen">
      <a href="#contenido-principal" className="sr-only fixed left-4 top-4 z-[90] rounded-xl bg-white p-3 text-brand-700 shadow-xl focus:not-sr-only">Saltar al contenido</a>
      <header className="fixed inset-x-0 top-0 z-30 flex h-16 items-center justify-between border-b border-slate-200 bg-white/95 px-4 backdrop-blur md:hidden">
        <div><p className="text-sm font-bold text-brand-900">TECHO</p><p className="text-xs text-slate-500">Central de Deudores</p></div>
        <button type="button" onClick={() => setMenuAbierto((open) => !open)} aria-label={menuAbierto ? 'Cerrar navegación' : 'Abrir navegación'}
          aria-expanded={menuAbierto} aria-controls="navegacion-principal" className="rounded-xl p-2 text-brand-900">
          {menuAbierto ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </header>
      {menuAbierto && <button type="button" aria-label="Cerrar navegación" onClick={() => setMenuAbierto(false)} className="fixed inset-0 z-30 bg-slate-950/40 md:hidden" />}
      {/* Sidebar */}
      <aside id="navegacion-principal" ref={(node) => { if (node) node.inert = !desktop && !menuAbierto }} className={cn('fixed inset-y-0 left-0 z-40 flex w-64 flex-col bg-brand-900 text-brand-100 shadow-xl transition-transform md:translate-x-0', menuAbierto ? 'translate-x-0' : '-translate-x-full')}>
        <div className="flex items-center gap-3 px-5 py-5">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-white/10">
            <img src={logoTecho} alt="" className="h-7 w-7 object-contain" />
          </div>
          <div>
            <div className="text-sm font-semibold text-white">Central de Deudores</div>
            <div className="text-[11px] text-brand-300">TECHO · Microcréditos</div>
          </div>
        </div>

        <nav aria-label="Navegación principal" className="mt-2 flex-1 space-y-1 overflow-y-auto px-3">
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
              <button type="button"
                onClick={() => setPerfilAbierto(true)}
                className="mt-2 flex w-full items-center gap-2.5 rounded-lg text-left transition hover:opacity-90"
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
                    {ROL_LABEL[user.rol]}
                  </div>
                </div>
              </button>
            </div>
          )}
        </div>
      </aside>

      {/* Main */}
      <main id="contenido-principal" tabIndex={-1} key={location.pathname} className="min-w-0 flex-1 px-4 pb-8 pt-22 sm:px-6 md:ml-64 md:px-8 md:pt-8 lg:px-10">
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
    <header className="mb-7 flex flex-wrap items-center justify-between gap-4 border-b border-slate-200/80 pb-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">{title}</h1>
        {subtitle && <p className="mt-2 max-w-2xl text-sm leading-relaxed text-slate-500">{subtitle}</p>}
      </div>
      {actions}
    </header>
  )
}
