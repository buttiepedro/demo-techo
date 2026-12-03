import { Navigate, Routes, Route } from 'react-router-dom'
import { Layout } from './components/Layout'
import { ProtectedRoute } from './components/ProtectedRoute'
import Dashboard from './pages/Dashboard'
import CreditoCobranzaDetalle from './pages/CreditoCobranzaDetalle'
import Indices from './pages/Indices'
import Simulador from './pages/Simulador'
import Proyectos from './pages/Proyectos'
import FamiliaDetalle from './pages/FamiliaDetalle'
import Usuarios from './pages/Usuarios'
import Login from './pages/Login'
import Ventas from './pages/Ventas'
import Cotizaciones from './pages/Cotizaciones'
import { AppFeedback } from './components/Feedback'

export default function App() {
  const operativa = (pagina: JSX.Element) => (
    <ProtectedRoute allowedRoles={['admin', 'microcreditos']}>{pagina}</ProtectedRoute>
  )
  return (
    <>
    <AppFeedback />
    <Routes>
      {/* Ruta pública */}
      <Route path="/login" element={<Login />} />

      {/* Rutas protegidas dentro del Layout */}
      <Route
        path="/*"
        element={
          <ProtectedRoute>
            <Layout>
              <Routes>
                <Route path="/ventas" element={<ProtectedRoute allowedRoles={['admin', 'ventas']}><Ventas /></ProtectedRoute>} />
                <Route path="/cotizaciones" element={<ProtectedRoute allowedRoles={['admin', 'ventas']}><Cotizaciones /></ProtectedRoute>} />
                <Route path="/" element={operativa(<Dashboard />)} />
                <Route path="/cobranzas/:creditoId" element={operativa(<CreditoCobranzaDetalle />)} />
                <Route path="/indices" element={operativa(<Indices />)} />
                <Route path="/simulador" element={<ProtectedRoute allowedRoles={['ventas']}><Simulador /></ProtectedRoute>} />
                <Route path="/proyectos" element={operativa(<Proyectos />)} />
                <Route path="/familias" element={<Navigate to="/proyectos" replace />} />
                <Route path="/familias/:id" element={<Navigate to="/proyectos" replace />} />
                <Route path="/simulador/ejemplos/:id" element={<ProtectedRoute allowedRoles={['ventas']}><FamiliaDetalle /></ProtectedRoute>} />

                {/* Ruta estrictamente exclusiva para Administradores */}
                <Route
                  path="/usuarios"
                  element={
                    <ProtectedRoute allowedRoles={['admin']}>
                      <Usuarios />
                    </ProtectedRoute>
                  }
                />
              </Routes>
            </Layout>
          </ProtectedRoute>
        }
      />
    </Routes>
    </>
  )
}
