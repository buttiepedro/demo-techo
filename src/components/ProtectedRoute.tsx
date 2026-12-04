import { useEffect, useRef } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { useAuthStore, type Rol } from '../store/useAuthStore'
import { HouseLoader } from './HouseLoader'

interface ProtectedRouteProps {
  children: JSX.Element
  allowedRoles?: Rol[]
}

export function ProtectedRoute({ children, allowedRoles }: ProtectedRouteProps) {
  const { token, user, checkAuth } = useAuthStore()
  const estabaVerificando = useRef(Boolean(token && !user))
  const location = useLocation()

  useEffect(() => {
    if (token && !user && !useAuthStore.getState().loading) {
      void checkAuth()
    }
  }, [token, user, checkAuth])

  if (!token) {
    return <Navigate to="/login" state={{ from: location }} replace />
  }

  if (!user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50">
        <HouseLoader size="lg" text="Iniciando sesión en TECHO…" />
      </div>
    )
  }

  if (allowedRoles && !allowedRoles.includes(user.rol)) {
    return <Navigate to={user.rol === 'ventas' ? '/ventas' : '/'} replace />
  }

  return estabaVerificando.current ? <div className="content-enter">{children}</div> : children
}
