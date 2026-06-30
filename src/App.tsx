import { Routes, Route } from 'react-router-dom'
import { Layout } from './components/Layout'
import Dashboard from './pages/Dashboard'
import Indices from './pages/Indices'
import Simulador from './pages/Simulador'
import Familias from './pages/Familias'
import FamiliaDetalle from './pages/FamiliaDetalle'
import Odoo from './pages/Odoo'

export default function App() {
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/indices" element={<Indices />} />
        <Route path="/simulador" element={<Simulador />} />
        <Route path="/familias" element={<Familias />} />
        <Route path="/familias/:id" element={<FamiliaDetalle />} />
        <Route path="/odoo" element={<Odoo />} />
      </Routes>
    </Layout>
  )
}
