import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { RefreshCw, Search } from 'lucide-react'
import { PageHeader } from '../components/Layout'
import { GestionCotizacionModal } from '../components/GestionCotizacionModal'
import { Badge, Button, Card, inputClass } from '../components/ui'
import { fmtCentavos, mensajeError } from '../lib/cobranzas'
import { fmtDate } from '../lib/format'
import { estadoCotizacion, listarCotizaciones, type Cotizacion } from '../lib/ventas'
import { Alert, EmptyState, LoadingState } from '../components/Feedback'

type Grupo = 'pendientes' | 'confirmadas'

export default function Cotizaciones() {
  const [grupo, setGrupo] = useState<Grupo>('pendientes')
  const [texto, setTexto] = useState('')
  const [busqueda, setBusqueda] = useState('')
  const [cursores, setCursores] = useState<(number | undefined)[]>([undefined])
  const [revision, setRevision] = useState(0)
  const [filas, setFilas] = useState<Cotizacion[]>([])
  const [siguiente, setSiguiente] = useState<number | null>(null)
  const [cargando, setCargando] = useState(true)
  const [error, setError] = useState('')
  const [seleccionada, setSeleccionada] = useState<Cotizacion | null>(null)
  const [confirmacionHabilitada, setConfirmacionHabilitada] = useState(false)
  const cursor = cursores[cursores.length - 1]

  useEffect(() => {
    const controller = new AbortController()
    setCargando(true)
    setError('')
    setFilas([])
    setSiguiente(null)
    listarCotizaciones(controller.signal, { grupo, q: busqueda, antes: cursor, limite: 20 })
      .then((resultado) => {
        if (controller.signal.aborted) return
        setFilas(resultado.cotizaciones)
        setSiguiente(resultado.siguienteAntes)
        setConfirmacionHabilitada(resultado.confirmacionHabilitada)
      })
      .catch((causa: unknown) => {
        if (!controller.signal.aborted) setError(mensajeError(causa))
      })
      .finally(() => {
        if (!controller.signal.aborted) setCargando(false)
      })
    return () => controller.abort()
  }, [grupo, busqueda, cursor, revision])

  const cambiarGrupo = (nuevo: Grupo) => {
    setGrupo(nuevo)
    setCursores([undefined])
  }

  return (
    <div>
      <PageHeader title="Cotizaciones" subtitle="Consultá las solicitudes creadas desde la app y gestioná sus operaciones."
        actions={<div className="flex items-center gap-3">
          <Button variant="outline" loading={cargando} onClick={() => setRevision((n) => n + 1)}>
            <RefreshCw className="h-4 w-4" /> Actualizar
          </Button>
          <Link to="/ventas" className="rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white hover:bg-brand-700">
            Nueva cotización
          </Link>
        </div>} />

      <Card>
        <div className="flex flex-wrap items-end justify-between gap-4 border-b border-slate-100 p-5">
          <div className="flex flex-wrap gap-2" aria-label="Tipo de cotización">
            <Button size="sm" variant={grupo === 'pendientes' ? 'primary' : 'outline'}
              aria-pressed={grupo === 'pendientes'} onClick={() => cambiarGrupo('pendientes')}>
              Borradores y en proceso
            </Button>
            <Button size="sm" variant={grupo === 'confirmadas' ? 'primary' : 'outline'}
              aria-pressed={grupo === 'confirmadas'} onClick={() => cambiarGrupo('confirmadas')}>
              Confirmadas
            </Button>
          </div>
          <form className="flex flex-wrap items-end gap-2" onSubmit={(evento) => {
            evento.preventDefault()
            setCursores([undefined])
            setBusqueda(texto.trim())
          }}>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-slate-600">Buscar por familia, vivienda o número</span>
              <input className={inputClass} value={texto} maxLength={120} onChange={(e) => setTexto(e.target.value)}
                placeholder="Buscar cotizaciones" />
            </label>
            <Button type="submit" variant="outline"><Search className="h-4 w-4" /> Buscar</Button>
          </form>
        </div>
        <p className="px-5 pt-4 text-xs text-slate-500">
          {grupo === 'pendientes'
            ? 'Incluye borradores, vencidas, canceladas y solicitudes en proceso o revisión.'
            : 'Ventas confirmadas e incorporadas a la cartera de Microcreditos.'}
        </p>
        <Alert message={error} className="mx-5" />
        {cargando && <LoadingState text="Cargando cotizaciones…" />}
        {!cargando && !error && !filas.length && <div className="content-enter"><EmptyState title="No hay cotizaciones para este filtro" description="Probá con otra búsqueda o creá una nueva cotización." /></div>}
        {!cargando && !error && filas.length > 0 && <div className="content-enter overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-100 text-xs text-slate-500">
              <tr>
                <th scope="col" className="px-5 py-3">Cotización</th>
                <th scope="col" className="px-4 py-3">Familia / vivienda</th>
                <th scope="col" className="px-4 py-3">Creada</th>
                <th scope="col" className="px-4 py-3">Total</th>
                <th scope="col" className="px-4 py-3">Estado</th>
                <th scope="col" className="px-4 py-3">Acción</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filas.map((c) => <tr key={c.id}>
                <td className="px-5 py-3 font-semibold text-slate-800">{c.numero ?? `Solicitud #${c.id}`}</td>
                <td className="px-4 py-3"><div className="font-medium text-slate-800">{c.datos.familia}</div>
                  <div className="text-xs text-slate-500">{c.datos.vivienda}</div></td>
                <td className="px-4 py-3 text-slate-600">{fmtDate(c.creadoAt.slice(0, 10))}</td>
                <td className="px-4 py-3 text-slate-700">{c.totalCentavos === null ? '—' : fmtCentavos(c.totalCentavos)}</td>
                <td className="px-4 py-3"><Badge tone={c.vencida || c.estado === 'cancelada' ? 'bg-rose-50 text-rose-700 ring-rose-200' : c.estado === 'confirmada' ? 'bg-emerald-50 text-emerald-700 ring-emerald-200' : undefined}>{estadoCotizacion(c)}</Badge></td>
                <td className="px-4 py-3"><button type="button" onClick={() => setSeleccionada(c)} className="font-medium text-brand-700 hover:underline">Ver y gestionar</button></td>
              </tr>)}
            </tbody>
          </table>
        </div>}
        <div className="flex items-center justify-between gap-3 border-t border-slate-100 p-4">
          <span className="text-xs text-slate-500">Página {cursores.length} · hasta 20 resultados</span>
          <div className="flex gap-2">
            <Button size="sm" variant="outline" disabled={cargando || cursores.length === 1}
              onClick={() => setCursores((actual) => actual.slice(0, -1))}>Anterior</Button>
            <Button size="sm" variant="outline" disabled={cargando || siguiente === null}
              onClick={() => { if (siguiente !== null) setCursores((actual) => [...actual, siguiente]) }}>Siguiente</Button>
          </div>
        </div>
      </Card>
      {seleccionada && <GestionCotizacionModal inicial={seleccionada} confirmacionHabilitada={confirmacionHabilitada}
        onCerrar={() => setSeleccionada(null)} onActualizada={() => setRevision((n) => n + 1)} />}
    </div>
  )
}
