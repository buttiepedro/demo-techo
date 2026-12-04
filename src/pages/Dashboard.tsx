import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Select } from '../components/Select'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
  CartesianGrid,
} from 'recharts'
import {
  Wallet,
  Users,
  AlertTriangle,
  TrendingUp,
  Phone,
  CheckCircle2,
  Calendar,
  UserCheck,
  CreditCard,
} from 'lucide-react'
import { HistorialCobros, ModalCobro } from '../components/Cobranza'
import { PageHeader } from '../components/Layout'
import { Alert, LoadingState } from '../components/Feedback'
import { InfoHelp } from '../components/InfoHelp'
import { Badge, Button, Card, CardHeader, Stat } from '../components/ui'
import { useAuthStore } from '../store/useAuthStore'
import { fmtDate, fmtMoneyShort, fmtPct, fmtPeriodo } from '../lib/format'
import {
  ESTADO_CARTERA_LABEL, cobroRequiereAtencionOdoo, etiquetaCuota, fmtCentavos, listarCartera, listarCobros, mensajeCobroRegistrado, mensajeError,
  type CarteraCobranza, type CobroRegistrado, type CreditoCobranza, type EstadoCartera,
} from '../lib/cobranzas'

const COLORES: Record<EstadoCartera, string> = {
  en_curso: '#10b981',
  adelanto: '#8b5cf6',
  mora: '#f43f5e',
  finalizado: '#64748b',
  sin_plan: '#cbd5e1',
}
const importeCorto = (centavos: number) => fmtMoneyShort(centavos / 100)

export default function Dashboard() {
  const { user } = useAuthStore()
  const [cartera, setCartera] = useState<CarteraCobranza | null>(null)
  const [errorCartera, setErrorCartera] = useState('')
  const [revision, setRevision] = useState(0)
  const esAdmin = cartera?.esAdmin ?? false
  const [filtroVencimiento, setFiltroVencimiento] = useState('todos')
  const [filtroEjecutivo, setFiltroEjecutivo] = useState('todos')
  const [cobroExitoso, setCobroExitoso] = useState<string | null>(null)
  const [advertenciaOdoo, setAdvertenciaOdoo] = useState(false)
  const [modalCobro, setModalCobro] = useState<CreditoCobranza | null>(null)
  const [historialId, setHistorialId] = useState<number | null>(null)
  const [historial, setHistorial] = useState<{ id: number; revision: number; cobros: CobroRegistrado[] } | null>(null)
  const [errorHistorial, setErrorHistorial] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    setErrorCartera('')
    listarCartera(controller.signal).then((datos) => {
      if (!controller.signal.aborted) setCartera(datos)
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) {
        setCartera(null)
        setErrorCartera(mensajeError(error))
      }
    })
    return () => controller.abort()
  }, [revision, user?.id])

  const creditoHistorial = cartera?.creditos.find((credito) => credito.id === historialId)
  const idHistorialVisible = creditoHistorial?.id
  useEffect(() => {
    if (idHistorialVisible === undefined) return
    const controller = new AbortController()
    setErrorHistorial('')
    listarCobros(idHistorialVisible, controller.signal).then(({ cobros }) => {
      if (!controller.signal.aborted) setHistorial({ id: idHistorialVisible, revision, cobros })
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setErrorHistorial(mensajeError(error))
    })
    return () => controller.abort()
  }, [idHistorialVisible, revision])

  const cuotasFiltradas = (cartera?.creditos ?? []).flatMap((credito) =>
    credito.pendiente &&
    (filtroVencimiento === 'todos' || String(Number(credito.pendiente.vencimiento.slice(-2))) === filtroVencimiento) &&
    (!esAdmin || filtroEjecutivo === 'todos' || String(credito.ejecutivo.id) === filtroEjecutivo)
      ? [{ credito, cuota: credito.pendiente }] : [],
  )
  const diasVencimiento = [...new Set((cartera?.creditos ?? []).flatMap((credito) =>
    credito.pendiente ? [String(Number(credito.pendiente.vencimiento.slice(-2)))] : [],
  ))].sort((a, b) => Number(a) - Number(b))
  const ejecutivosDisponibles = new Map(cartera?.creditos.map(({ ejecutivo }) => [ejecutivo.id, ejecutivo.nombre]))

  const abrirModalCobro = (item: CreditoCobranza) => {
    setModalCobro(item)
    setCobroExitoso(null)
  }

  const creditos = cartera?.creditos ?? []
  const serie = cartera?.resumen.serie ?? []
  const actual = serie.find((mes) => mes.periodo === cartera?.periodo)
  const cobrabilidad = actual && actual.esperadoCentavos > 0
    ? actual.cobradoCentavos / actual.esperadoCentavos : null
  const dataDonut = (Object.keys(COLORES) as EstadoCartera[])
    .map((e) => ({
      name: ESTADO_CARTERA_LABEL[e],
      estado: e,
      value: creditos.filter((credito) => credito.estado === e).length,
    }))
    .filter((d) => d.value > 0)

  return (
    <div>
      <PageHeader
        title="Gestión Diaria de Cobranzas y Cartera"
        subtitle="Seguimiento de cuotas por cobrar en el mes, alertas operativas y estado de cartera TECHO."
      />

      <Alert message={cobroExitoso ?? ''} tone={advertenciaOdoo ? 'warning' : 'success'} />

      {cartera && (
      <div className="content-enter grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat
          label="Créditos en cartera"
          value={creditos.length}
          hint={`${creditos.filter((c) => c.estado === 'en_curso').length} en curso · ${creditos.filter((c) => c.estado === 'adelanto').length} en adelanto`}
          icon={<Users className="h-4 w-4" />}
          tone="brand"
        />
        <Stat
          label="Saldo de cartera"
          value={importeCorto(creditos.reduce((saldo, c) => saldo + c.saldoTotalCentavos, 0))}
          info="Suma de los saldos pendientes. Incluye importes base de cuotas futuras aún sin ICC."
          icon={<Wallet className="h-4 w-4" />}
        />
        <Stat
          label={`Cobrabilidad ${fmtPeriodo(cartera.periodo).split(' ')[0]}`}
          info="Importe cobrado del período dividido por el importe esperado del mismo período, multiplicado por 100. Si no hay importe esperado, no se calcula un porcentaje."
          value={cobrabilidad === null ? '—' : fmtPct(cobrabilidad, 0)}
          hint={actual?.esperadoCentavos ? `${importeCorto(actual.cobradoCentavos)} de ${importeCorto(actual.esperadoCentavos)}` : 'Sin cuotas del mes'}
          icon={<TrendingUp className="h-4 w-4" />}
          tone={cobrabilidad === null ? undefined : cobrabilidad >= 0.85 ? 'good' : cobrabilidad >= 0.6 ? 'warn' : 'bad'}
        />
        <Stat
          label="En mora (+30 días)"
          value={creditos.filter((credito) => credito.estado === 'mora').length}
          hint={`${cartera.resumen.cuotasEnMora} cuotas en mora · ${importeCorto(cartera.resumen.montoEnMoraCentavos)}`}
          icon={<AlertTriangle className="h-4 w-4" />}
          tone={cartera.resumen.cuotasEnMora > 0 ? 'bad' : 'good'}
        />
      </div>
      )}

      {/* ============================================================== */}
      {/* VISTA OPERATIVA: LISTA SÁBANA DE CUOTAS POR COBRAR             */}
      {/* ============================================================== */}
      <Card className="mt-6 border-brand-200 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-100 p-5">
          <div>
            <div className="flex items-center gap-2">
              <h3 className="text-base font-bold text-slate-900">
                Cuotas por Cobrar{cartera ? ` · Período ${fmtPeriodo(cartera.periodo)}` : ''}
              </h3>
              <InfoHelp title="Cómo se ordenan las cuotas por cobrar">Se muestra la cuota impaga más antigua por crédito. Un pago parcial actualiza su saldo sin quitarla de la lista.</InfoHelp>
              {!esAdmin && (
                <span className="rounded-full bg-brand-50 px-2.5 py-0.5 text-xs font-semibold text-brand-800 ring-1 ring-inset ring-brand-300">
                  Mi Cartera ({user?.nombre})
                </span>
              )}
            </div>
          </div>

          {/* Filtros dinámicos */}
          <div className="flex flex-wrap items-center gap-3">
            {/* Filtrar por el día real de vencimiento de la cuota pendiente */}
            <div className="flex items-center gap-1.5 text-xs">
              <Calendar className="h-3.5 w-3.5 text-slate-400" />
              <span className="font-semibold text-slate-600">Vencimiento:</span>
              <div className="flex rounded-lg border border-slate-200 bg-slate-50 p-0.5">
                {['todos', ...diasVencimiento].map((dia) => (
                  <button
                    key={dia}
                    onClick={() => setFiltroVencimiento(dia)}
                    className={`rounded-md px-2.5 py-1 text-xs font-semibold transition ${
                      filtroVencimiento === dia
                        ? 'bg-brand-900 text-white shadow-xs'
                        : 'text-slate-600 hover:text-slate-900'
                    }`}
                  >
                    {dia === 'todos' ? 'Todos' : `Día ${dia}`}
                  </button>
                ))}
              </div>
            </div>

            {/* Selector de Ejecutivo: SOLO VISIBLE PARA ADMINISTRADORES */}
            {esAdmin && (
              <div className="flex items-center gap-1.5 text-xs">
                <UserCheck className="h-3.5 w-3.5 text-slate-400" />
                <span className="font-semibold text-slate-600">Ejecutivo:</span>
                <Select aria-label="Ejecutivo"
                  value={filtroEjecutivo}
                  onChange={(e) => setFiltroEjecutivo(e.target.value)}
                  className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800 focus:border-brand-600 focus:outline-none"
                >
                  <option value="todos">Todos los ejecutivos</option>
                  {Array.from(ejecutivosDisponibles, ([id, nombre]) => (
                    <option key={id} value={id}>
                      {nombre}
                    </option>
                  ))}
                </Select>
              </div>
            )}
          </div>
        </div>

        {/* Tabla sábana */}
        <div className="overflow-x-auto">
          {errorCartera ? (
            <Alert message={errorCartera} className="m-5">
              <button type="button" className="underline" onClick={() => setRevision((n) => n + 1)}>Volver a cargar</button>
            </Alert>
          ) : !cartera ? (
            <LoadingState text="Cargando cartera…" />
          ) : cuotasFiltradas.length === 0 ? (
            <div className="content-enter py-12 text-center">
              <CheckCircle2 className="mx-auto h-8 w-8 text-emerald-500" />
              <div className="mt-2 text-sm font-semibold text-slate-800">
                ¡No hay cuotas pendientes para este filtro!
              </div>
              <div className="text-xs text-slate-500">
                No quedan cuotas por cobrar en este período con los filtros seleccionados.
              </div>
            </div>
          ) : (
            <table className="content-enter w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50/70 text-xs font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-5 py-3">Familia / Contacto</th>
                  <th className="px-4 py-3">Vencimiento</th>
                  <th className="px-4 py-3">Cuota</th>
                  {esAdmin && <th className="px-4 py-3">Ejecutivo Asignado</th>}
                  <th className="px-4 py-3 text-right">Saldo a Cobrar</th>
                  <th className="px-4 py-3 text-center">Estado</th>
                  <th className="px-5 py-3 text-right">Acción</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {cuotasFiltradas.map(({ credito: c, cuota }) => (
                  <tr key={c.id} className="hover:bg-slate-50/60 transition">
                    <td className="px-5 py-3.5">
                      <div className="font-semibold text-slate-900">{c.familia}</div>
                      <div className="mt-0.5 flex items-center gap-3 text-xs text-slate-500">
                        {c.telefono && (
                          <span className="flex items-center gap-1 text-brand-700">
                            <Phone className="h-3 w-3" />
                            {c.telefono}
                          </span>
                        )}
                        {c.barrio && <span>{c.barrio}</span>}
                      </div>
                    </td>

                    <td className="px-4 py-3.5 text-xs">
                      <div className="font-semibold text-slate-800">Vencimiento del plan</div>
                      <div className="text-slate-500">Vence: {fmtDate(cuota.vencimiento)}</div>
                    </td>

                    <td className="px-4 py-3.5">
                      <span className="inline-flex items-center rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-800">
                        {etiquetaCuota(cuota.ref)}
                      </span>
                    </td>

                    {esAdmin && (
                      <td className="px-4 py-3.5 text-xs text-slate-600">
                        <span className="font-medium text-slate-800">{c.ejecutivo.nombre}</span>
                      </td>
                    )}

                    <td className="px-4 py-3.5 text-right font-bold tabular-nums text-slate-900">
                      {fmtCentavos(cuota.saldoTotalCentavos)}
                      {!!cuota.punitorios?.saldoCentavos && <div className="text-[11px] font-normal text-amber-700">Incluye {fmtCentavos(cuota.punitorios.saldoCentavos)} de punitorios</div>}
                      {!cuota.importeFijado && <div className="text-[11px] font-normal text-amber-700">Base sin ICC</div>}
                      {cuota.pagadoCentavos > 0 && (
                        <div className="text-[11px] font-normal text-emerald-600">
                          (abonado: {fmtCentavos(cuota.pagadoCentavos)})
                        </div>
                      )}
                    </td>

                    <td className="px-4 py-3.5 text-center">
                      <Badge
                        tone={
                          cuota.diasAtraso > 30
                            ? 'bg-rose-50 text-rose-700 ring-rose-200'
                            : cuota.diasAtraso > 0
                              ? 'bg-amber-50 text-amber-700 ring-amber-200'
                              : cuota.pagadoCentavos > 0
                                ? 'bg-sky-50 text-sky-700 ring-sky-200'
                                : 'bg-slate-100 text-slate-600 ring-slate-200'
                        }
                      >
                        {!cuota.importeFijado ? 'Sin fijar' : cuota.diasAtraso > 0 ? `${cuota.diasAtraso} días de atraso` : cuota.pagadoCentavos > 0 ? 'Parcial' : 'Pendiente'}
                      </Badge>
                    </td>

                    <td className="px-5 py-3.5 text-right">
                      <div className="flex items-center justify-end gap-2">
                        <Button
                          size="sm"
                          onClick={() => abrirModalCobro(c)}
                          className="h-8 px-3 text-xs bg-emerald-600 text-white hover:bg-emerald-700 shadow-sm transition active:scale-95"
                        >
                          <CreditCard className="h-3.5 w-3.5" />
                          Cobrar
                        </Button>
                        <Link className="whitespace-nowrap text-xs text-brand-700 hover:underline" to={`/cobranzas/${c.id}`}>
                          Ver ficha
                        </Link>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </Card>

      {cartera && (
        <Card className="mt-6 p-5">
          <h3 className="text-base font-bold text-slate-900">Historial de cobros</h3>
          <div className="mt-3 flex flex-wrap items-end gap-3">
            <label className="text-sm text-slate-700">
              Crédito
              <Select aria-label="Crédito"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                value={historialId ?? ''}
                onChange={(e) => {
                  setHistorial(null)
                  setErrorHistorial('')
                  setHistorialId(e.target.value ? Number(e.target.value) : null)
                }}
              >
                <option value="">Seleccioná un crédito</option>
                {cartera.creditos.map((c) => <option key={c.id} value={c.id}>{c.familia} · #{c.id}</option>)}
              </Select>
            </label>
            {creditoHistorial && (
              <>
                <Button size="sm" onClick={() => abrirModalCobro(creditoHistorial)}>Registrar cobro</Button>
                <Link className="pb-2 text-sm text-brand-700 hover:underline" to={`/cobranzas/${creditoHistorial.id}`}>
                  Ver ficha
                </Link>
              </>
            )}
          </div>
          {creditoHistorial && (errorHistorial ? (
            <Alert message={errorHistorial}>
              <button type="button" className="underline" onClick={() => setRevision((n) => n + 1)}>Reintentar</button>
            </Alert>
          ) : historial?.id !== creditoHistorial.id || historial.revision !== revision ? (
            <LoadingState text="Cargando historial…" />
          ) : (
            <div className="content-enter"><HistorialCobros creditoId={creditoHistorial.id} cobros={historial.cobros} /></div>
          ))}
        </Card>
      )}

      {modalCobro && (
        <ModalCobro
          credito={modalCobro}
          onClose={() => setModalCobro(null)}
          onCobroRegistrado={(cobro) => {
            setCobroExitoso(mensajeCobroRegistrado(cobro, modalCobro.familia))
            setAdvertenciaOdoo(cobroRequiereAtencionOdoo(cobro))
            setHistorialId(modalCobro.id)
            setModalCobro(null)
            setCartera(null)
            setRevision((n) => n + 1)
          }}
        />
      )}

      {/* Gráficos de Gestión Financiera */}
      {cartera && (
      <div className="content-enter mt-6 grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader
            title="Evolución de Cobrabilidad"
            subtitle="Importe esperado vs. imputado por mes de vencimiento (últimos 6 meses)"
          />
          <div className="h-64 px-3 py-4">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={serie} barGap={4}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e2e8f0" />
                <XAxis dataKey="periodo" tickFormatter={(periodo: string) => fmtPeriodo(periodo).slice(0, 3)} tickLine={false} axisLine={false} fontSize={12} stroke="#94a3b8" />
                <YAxis
                  tickFormatter={importeCorto}
                  tickLine={false}
                  axisLine={false}
                  fontSize={11}
                  stroke="#94a3b8"
                  width={48}
                />
                <Tooltip
                  formatter={(v: number) => fmtCentavos(v)}
                  labelFormatter={(periodo: string) => fmtPeriodo(periodo)}
                  contentStyle={{ borderRadius: 12, border: '1px solid #e2e8f0', fontSize: 12 }}
                />
                <Bar dataKey="esperadoCentavos" name="Esperado" fill="#cbd5e1" radius={[4, 4, 0, 0]} />
                <Bar dataKey="cobradoCentavos" name="Imputado" fill="#1e3a6d" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card>
          <CardHeader title="Estado de Cartera" subtitle={`${creditos.length} créditos en la cartera visible`} />
          {!dataDonut.length ? <p className="px-5 pb-5 text-sm text-slate-600">No hay créditos para mostrar.</p> : (
          <div className="flex h-64 items-center px-3">
            <ResponsiveContainer width="60%" height="90%">
              <PieChart>
                <Pie
                  data={dataDonut}
                  dataKey="value"
                  nameKey="name"
                  innerRadius={42}
                  outerRadius={68}
                  paddingAngle={2}
                >
                  {dataDonut.map((d) => (
                    <Cell key={d.estado} fill={COLORES[d.estado]} />
                  ))}
                </Pie>
                <Tooltip
                  formatter={(v: number, n) => [`${v} créditos`, n]}
                  contentStyle={{ borderRadius: 12, border: '1px solid #e2e8f0', fontSize: 12 }}
                />
              </PieChart>
            </ResponsiveContainer>
            <ul className="flex-1 space-y-2 pr-2">
              {dataDonut.map((d) => (
                <li key={d.estado} className="flex items-center gap-2 text-xs">
                  <span
                    className="h-2.5 w-2.5 rounded-full"
                    style={{ backgroundColor: COLORES[d.estado] }}
                  />
                  <span className="text-slate-600">{d.name}</span>
                  <span className="ml-auto font-semibold text-slate-800">{d.value}</span>
                </li>
              ))}
            </ul>
          </div>
          )}
        </Card>
      </div>
      )}
    </div>
  )
}
