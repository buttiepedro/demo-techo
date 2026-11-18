import { Navigate, Routes, Route } from 'react-router-dom'
import { Layout } from './components/Layout'
import { ProtectedRoute } from './components/ProtectedRoute'
import Dashboard from './pages/Dashboard'
import CreditoCobranzaDetalle from './pages/CreditoCobranzaDetalle'
import Indices from './pages/Indices'
import Simulador from './pages/Simulador'
import Familias from './pages/Familias'
import FamiliaDetalle from './pages/FamiliaDetalle'
import Odoo from './pages/Odoo'
import Usuarios from './pages/Usuarios'
import Login from './pages/Login'

export default function App() {
  return (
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
                <Route path="/" element={<Dashboard />} />
                <Route path="/cobranzas/:creditoId" element={<CreditoCobranzaDetalle />} />
                <Route path="/indices" element={<Indices />} />
                <Route path="/simulador" element={<Simulador />} />
                <Route path="/familias" element={<Familias />} />
                <Route path="/familias/:id" element={<Navigate to="/familias" replace />} />
                <Route path="/simulador/ejemplos/:id" element={<FamiliaDetalle />} />
                <Route path="/odoo" element={<Odoo />} />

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
  )
}
