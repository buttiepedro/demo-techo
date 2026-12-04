import { useEffect, useState } from 'react'
import { ArrowLeft, CreditCard } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { BitacoraCobranza } from '../components/BitacoraCobranza'
import { HistorialCobros, ModalCobro, ModalPrecancelacion } from '../components/Cobranza'
import { PageHeader } from '../components/Layout'
import { SeguimientoMora } from '../components/SeguimientoMora'
import { Badge, Button, Card, CardHeader } from '../components/ui'
import {
  etiquetaCuota, fmtCentavos, mensajeCobroRegistrado, mensajeError, obtenerDetalleCredito, sincronizarCreditoOdoo,
  type CuotaCobranza, type DetalleCreditoCobranza,
} from '../lib/cobranzas'
import { fmtDate } from '../lib/format'
import { Alert, LoadingState } from '../components/Feedback'
import { InfoHelp } from '../components/InfoHelp'
import { Select } from '../components/Select'
import { ErrorApi } from '../lib/api'
import { reasignarResponsable } from '../lib/cobranzas'
import { listarResponsables } from '../lib/ventas'
import { useAuthStore } from '../store/useAuthStore'
import { useUIStore } from '../store/useUIStore'

function CambiarResponsable({ creditoId, actual, onActualizado, onCerrar }: {
  creditoId: number
  actual: { id: number; nombre: string }
  onActualizado: () => void
  onCerrar: () => void
}) {
  const [responsables, setResponsables] = useState<{ id: number; nombre: string }[] | null>(null)
  const [seleccionado, setSeleccionado] = useState('')
  const [cargando, setCargando] = useState(true)
  const [guardando, setGuardando] = useState(false)
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    setCargando(true)
    listarResponsables(controller.signal).then(({ ejecutivos }) => {
      if (!controller.signal.aborted) setResponsables(ejecutivos.filter((u) => u.id !== actual.id))
    }).catch(() => {
      if (!controller.signal.aborted) setResponsables(null)
    }).finally(() => {
      if (!controller.signal.aborted) setCargando(false)
    })
    return () => controller.abort()
  }, [actual.id, revision])

  async function guardar(evento: React.FormEvent) {
    evento.preventDefault()
    if (!seleccionado || guardando) return
    setGuardando(true)
    try {
      const { responsable } = await reasignarResponsable(creditoId, Number(seleccionado), actual.id)
      useUIStore.getState().notify(`Proyecto asignado a ${responsable.nombre}.`, 'success')
      onActualizado()
    } catch (causa: unknown) {
      if (causa instanceof ErrorApi && causa.status === 409) onActualizado()
    } finally {
      setGuardando(false)
    }
  }

  return <form onSubmit={(evento) => void guardar(evento)} className="mt-4 w-full rounded-xl border border-slate-200 bg-slate-50 p-4">
    <p className="mb-3 text-sm text-slate-600">El proyecto pasará a la cartera del nuevo responsable. Se conservan las cuotas, pagos y notas.</p>
    {cargando ? <LoadingState compact text="Cargando responsables…" /> : responsables === null
      ? <Button size="sm" variant="outline" onClick={() => setRevision((n) => n + 1)}>Reintentar carga</Button>
      : responsables.length === 0
        ? <p className="text-sm text-slate-600">No hay otros usuarios activos de Microcréditos.</p>
        : <label className="content-enter block max-w-sm text-sm font-medium text-slate-700">
          Nuevo responsable de Microcréditos
          <Select aria-label="Nuevo responsable de Microcréditos" required value={seleccionado}
            onChange={(evento) => setSeleccionado(evento.target.value)} disabled={guardando}>
            <option value="">Seleccionar responsable</option>
            {responsables.map((u) => <option key={u.id} value={u.id}>{u.nombre}</option>)}
          </Select>
        </label>}
    <div className="mt-3 flex gap-2">
      <Button type="submit" size="sm" loading={guardando} disabled={!seleccionado}>Confirmar cambio</Button>
      <Button size="sm" variant="outline" disabled={guardando} onClick={onCerrar}>Cancelar</Button>
    </div>
  </form>
}

function EstadoCuota({ cuota }: { cuota: CuotaCobranza }) {
  if (cuota.precancelada) return <Badge tone="bg-emerald-50 text-emerald-700 ring-emerald-200">Precancelada</Badge>
  if (!cuota.importeFijado) return <Badge tone="bg-amber-50 text-amber-700 ring-amber-200">Sin fijar</Badge>
  if (cuota.saldoTotalCentavos === 0) return <Badge tone="bg-emerald-50 text-emerald-700 ring-emerald-200">Pagada</Badge>
  if (cuota.diasAtraso > 0) {
    return (
      <Badge tone="bg-amber-50 text-amber-700 ring-amber-200">
        {cuota.pagadoCentavos > 0 ? 'Parcial · ' : ''}{cuota.diasAtraso} días de atraso
      </Badge>
    )
  }
  return <Badge>{cuota.pagadoCentavos > 0 ? 'Parcial' : 'Pendiente'}</Badge>
}

function Detalle({ id }: { id: number }) {
  const esAdmin = useAuthStore((state) => state.user?.rol === 'admin')
  const [detalle, setDetalle] = useState<DetalleCreditoCobranza | null>(null)
  const [revision, setRevision] = useState(0)
  const [error, setError] = useState('')
  const [mostrarCobro, setMostrarCobro] = useState(false)
  const [mostrarPrecancelacion, setMostrarPrecancelacion] = useState(false)
  const [confirmacion, setConfirmacion] = useState('')
  const [seccion, setSeccion] = useState<'cobros' | 'bitacora' | 'mora'>('cobros')
  const [bitacoraAbierta, setBitacoraAbierta] = useState(false)
  const [sincronizando, setSincronizando] = useState(false)
  const [errorOdoo, setErrorOdoo] = useState('')
  const [advertenciaCobro, setAdvertenciaCobro] = useState(false)
  const [cambiarResponsable, setCambiarResponsable] = useState(false)

  const recargar = () => {
    setDetalle(null)
    setError('')
    setRevision((n) => n + 1)
  }

  useEffect(() => {
    const controller = new AbortController()
    obtenerDetalleCredito(id, controller.signal).then((datos) => {
      if (!controller.signal.aborted) setDetalle(datos)
    }).catch((causa: unknown) => {
      if (!controller.signal.aborted) setError(mensajeError(causa))
    })
    return () => controller.abort()
  }, [id, revision])

  return (
    <>
      <Alert message={confirmacion} tone={advertenciaCobro ? 'warning' : 'success'} />
      {error ? (
        <Card className="p-5">
          <Alert message={error} />
          <Button size="sm" onClick={recargar}>Volver a cargar</Button>
        </Card>
      ) : !detalle ? (
        <LoadingState text="Cargando ficha de cobranza…" />
      ) : (
        <div className="content-enter">
          <PageHeader title={detalle.credito.familia} subtitle={`Ficha de cobranza · Crédito #${detalle.credito.id}`} />
          <Card className="mb-5 flex flex-wrap items-center justify-between gap-4 p-5">
            <div className="text-sm text-slate-700">
              <p>Ejecutivo asignado: <strong>{detalle.credito.ejecutivo.nombre}</strong></p>
              {esAdmin && !cambiarResponsable && <Button size="sm" variant="outline" className="mt-2"
                onClick={() => setCambiarResponsable(true)}>Cambiar responsable</Button>}
              <p>Cuotas financiadas: día {detalle.credito.diaVencimiento} (en meses cortos, último día)</p>
              {detalle.credito.telefono && <p>Teléfono: {detalle.credito.telefono}</p>}
              {detalle.credito.barrio && <p>Barrio: {detalle.credito.barrio}</p>}
            </div>
            {seccion === 'cobros' && (
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" onClick={() => { setConfirmacion(''); setMostrarPrecancelacion(true) }}>
                  Precancelar una cuota
                </Button>
                <Button onClick={() => { setConfirmacion(''); setMostrarCobro(true) }}>
                  <CreditCard className="h-4 w-4" /> Registrar cobro
                </Button>
              </div>
            )}
            {esAdmin && cambiarResponsable && <CambiarResponsable creditoId={id} actual={detalle.credito.ejecutivo}
              onCerrar={() => setCambiarResponsable(false)} onActualizado={() => { setCambiarResponsable(false); recargar() }} />}
            {detalle.cambiosResponsable.length > 0 && <details className="w-full text-xs text-slate-600">
              <summary className="cursor-pointer font-medium">Historial de responsables</summary>
              <ul className="mt-2 space-y-1">
                {detalle.cambiosResponsable.map((cambio) => <li key={cambio.id}>
                  {new Date(cambio.fecha).toLocaleString('es-AR', { timeZone: 'America/Argentina/Buenos_Aires' })}
                  {' · '}{cambio.anterior.nombre} → {cambio.nuevo.nombre} · por {cambio.autor.nombre}
                </li>)}
              </ul>
            </details>}
          </Card>

          {detalle.integracionOdoo && <Card className="mb-5 space-y-2 p-5 text-sm">
            <div className="flex items-center justify-between gap-3">
              <h2 className="font-semibold">Sincronización con Odoo</h2>
              <InfoHelp title="Cómo se contabilizan las operaciones en Odoo">{detalle.integracionOdoo.advertencia}</InfoHelp>
            </div>
            <p>{detalle.integracionOdoo.facturaAnticipo
              ? `Factura del anticipo: ${detalle.integracionOdoo.facturaAnticipo}`
              : 'Recibos del anticipo: se emite uno por cada pago'}</p>
            <p>{detalle.integracionOdoo.requiereRevisionContable ? 'Factura del saldo anterior' : 'Factura total'} ({detalle.integracionOdoo.requiereRevisionContable ? 'esquema anterior' : 'capital e intereses diferidos'}): {detalle.integracionOdoo.etapaSaldo === 'completa'
              ? detalle.integracionOdoo.facturaSaldo
              : detalle.integracionOdoo.facturaSaldo ? `Borrador / pendiente de publicación · ${detalle.integracionOdoo.facturaSaldo}`
                : 'Pendiente de cancelar el anticipo para emitir la factura total'}</p>
            <p className="text-xs">Intereses diferidos y devengamiento: {detalle.integracionOdoo.interesesHabilitados ? 'integración habilitada' : 'emisión bloqueada por configuración'}.</p>
            <p className="text-xs">Notas ICC: {detalle.integracionOdoo.notasIccHabilitadas ? 'integración habilitada' : 'emisión bloqueada por configuración'}.</p>
            <p className="text-xs">Notas de punitorios cobrados: {detalle.integracionOdoo.notasPunitorioHabilitadas ? 'integración habilitada' : 'emisión bloqueada por configuración'}.</p>
            <p className="text-xs">Comprobantes de precancelación: {detalle.integracionOdoo.precancelacionesHabilitadas ? 'integración habilitada' : 'emisión bloqueada por configuración'}.</p>
            {detalle.integracionOdoo.ajustesPrecancelacion.length > 0 && <ul className="space-y-1 text-xs">
              {detalle.integracionOdoo.ajustesPrecancelacion.map((ajuste) => <li key={ajuste.cobroId}>
                Cobro #{ajuste.cobroId} · {etiquetaCuota(ajuste.cuotaRef)} · {ajuste.tipoDocumento === 'asiento' ? 'Compensación ICC / intereses sin cambio de deuda' : ajuste.montoCentavos < 0 ? 'Nota de crédito'
                  : ajuste.montoCentavos > 0 ? 'Nota de débito' : 'Sin diferencia de deuda'} · {fmtCentavos(Math.abs(ajuste.montoCentavos))} · {ajuste.numero || 'Sin número'} · {ajuste.etapa}
                {ajuste.repartoVigente
                  ? <InfoHelp title={`Desglose de precancelación · ${etiquetaCuota(ajuste.cuotaRef)}`}>Intereses futuros bonificados del plan: {fmtCentavos(ajuste.interesBonificadoCentavos)} · ajuste ICC complementario: {fmtCentavos(ajuste.iccComplementarioCentavos)}
                    {ajuste.redondeoCentavos > 0 && <> (incluye {fmtCentavos(ajuste.redondeoCentavos)} de redondeo)</>}.
                    {' '}Sin reducción de capital; el interés restante se devenga a sus vencimientos.</InfoHelp>
                  : <Alert inline message="Reparto contable anterior: requiere regularización. No se modificarán automáticamente sus comprobantes." tone="warning" />}
                {ajuste.error && <Alert inline message={ajuste.error} />}
              </li>)}
            </ul>}
            {detalle.integracionOdoo.notasPunitorio.length > 0 && <ul className="space-y-1 text-xs">
              {detalle.integracionOdoo.notasPunitorio.map((nota) => <li key={`${nota.cobroId}-${nota.cuotaRef}`}>
                Cobro #{nota.cobroId} · {etiquetaCuota(nota.cuotaRef)} · punitorio {fmtCentavos(nota.montoCentavos)} · {nota.numero || 'Sin número'} · {nota.etapa}
                {nota.error && <Alert inline message={nota.error} />}
              </li>)}
            </ul>}
            {detalle.integracionOdoo.notasIcc.length > 0 && <ul className="space-y-1 text-xs">
              {detalle.integracionOdoo.notasIcc.map((nota) => <li key={nota.cuotaRef}>
                {etiquetaCuota(nota.cuotaRef)} · {fmtCentavos(nota.montoCentavos)} · {nota.numero || 'Sin número'} · {nota.etapa}
                {nota.error && <Alert inline message={nota.error} />}
              </li>)}
            </ul>}
            {detalle.integracionOdoo.requiereRevisionContable && <Alert inline tone="warning" message="Este crédito tiene operaciones del esquema anterior. Requiere revisión contable; no se modifican comprobantes publicados ni se agregan intereses automáticamente." />}
            {detalle.integracionOdoo.devengamientos.length > 0 && <ul className="space-y-1 text-xs">
              {detalle.integracionOdoo.devengamientos.map((devengo) => <li key={devengo.cuotaRef}>
                {etiquetaCuota(devengo.cuotaRef)} · interés {fmtCentavos(devengo.montoCentavos)} · {devengo.etapa === 'completa'
                  ? `Asiento publicado: ${devengo.numero}`
                  : `Pendiente · ${devengo.etapa}`}
                {devengo.error && <Alert inline message={devengo.error} />}
              </li>)}
            </ul>}
            {detalle.integracionOdoo.notasInteres.length > 0 && <ul className="space-y-1 text-xs">
              {detalle.integracionOdoo.notasInteres.map((nota) => <li key={nota.cuotaRef}>
                Esquema anterior · {etiquetaCuota(nota.cuotaRef)} · {fmtCentavos(nota.montoCentavos)} · {nota.etapa === 'completa'
                  ? `Publicada: ${nota.numero}`
                  : nota.numero ? `${nota.numero} · ${nota.etapa}` : 'Sin emitir; no se enviará como nota de débito'}
                {nota.error && <Alert inline message={nota.error} />}
              </li>)}
            </ul>}
            {!detalle.integracionOdoo.habilitado && <p className="text-amber-800">Sincronización deshabilitada por configuración.</p>}
            <Alert inline={!errorOdoo} message={errorOdoo || detalle.integracionOdoo.error || ''} />
            <Alert inline message={detalle.integracionOdoo.errorDevengamiento ?? ''} />
            <Alert inline message={detalle.integracionOdoo.errorIcc ?? ''} />
            <Button size="sm" variant="outline" loading={sincronizando} disabled={!detalle.integracionOdoo.habilitado} onClick={() => {
              setSincronizando(true)
              setErrorOdoo('')
              sincronizarCreditoOdoo(id).catch((causa: unknown) => setErrorOdoo(mensajeError(causa)))
                .finally(() => { setSincronizando(false); recargar() })
            }}>{sincronizando ? 'Sincronizando…' : 'Sincronizar / recuperar operaciones'}</Button>
          </Card>}

          <div role="group" aria-label="Secciones de la ficha" className="mb-4 flex flex-wrap gap-2">
            <Button variant={seccion === 'cobros' ? 'primary' : 'outline'} aria-pressed={seccion === 'cobros'}
              onClick={() => setSeccion('cobros')}>Cuotas y cobros</Button>
            <Button variant={seccion === 'bitacora' ? 'primary' : 'outline'} aria-pressed={seccion === 'bitacora'}
              onClick={() => { setBitacoraAbierta(true); setSeccion('bitacora') }}>Bitácora / Notas</Button>
            <Button variant={seccion === 'mora' ? 'primary' : 'outline'} aria-pressed={seccion === 'mora'}
              onClick={() => setSeccion('mora')}>Seguimiento de mora</Button>
          </div>

          <div hidden={seccion !== 'cobros'}>
          {detalle.planFinanciero && (
            <Card className="mb-5 p-5">
              <div className="mb-2 flex items-center gap-1"><h2 className="text-base font-bold text-slate-900">Condiciones del plan financiero</h2>
                <InfoHelp title="Cómo se calcula y cancela el plan financiero">Plan base francés. Dentro de cada cuota se cancela primero capital y luego interés. Los intereses se facturan como diferidos y se devengan al vencimiento, independientemente del cobro. El capital e interés corresponden al plan original, no al desglose de lo abonado.</InfoHelp>
              </div>
              <div className="grid gap-2 text-sm text-slate-700 sm:grid-cols-2">
                <p>Capital financiado: <strong>{fmtCentavos(detalle.planFinanciero.capitalCentavos)}</strong></p>
                <p>Tasa efectiva anual: <strong>{Number(detalle.planFinanciero.tasaAnualEfectivaPct).toLocaleString('es-AR', { maximumFractionDigits: 8 })} %</strong></p>
                <p>Plazo: <strong>{detalle.planFinanciero.plazo} cuotas</strong></p>
                <p>Intereses de financiación: <strong>{fmtCentavos(detalle.planFinanciero.interesTotalCentavos)}</strong></p>
                <p>Total base: <strong>{fmtCentavos(detalle.planFinanciero.totalBaseCentavos)}</strong></p>
              </div>
            </Card>
          )}
          <Card className="mb-5">
            <CardHeader title="Plan de cuotas" subtitle="Las cuotas futuras muestran el importe base hasta obtener el ICC correspondiente." />
            {detalle.cuotas.length ? (
              <div className="overflow-x-auto">
                <table className="w-full whitespace-nowrap text-left text-sm">
                  <thead className="bg-slate-50 text-xs font-semibold uppercase text-slate-500">
                    <tr>
                      <th scope="col" className="px-5 py-3">Cuota</th>
                      <th scope="col" className="px-4 py-3">Vencimiento</th>
                      {detalle.planFinanciero && <>
                        <th scope="col" className="px-4 py-3 text-right">Capital base</th>
                        <th scope="col" className="px-4 py-3 text-right">Interés base</th>
                      </>}
                      <th scope="col" className="px-4 py-3 text-right">Importe</th>
                      <th scope="col" className="px-4 py-3 text-right">Abonado</th>
                      <th scope="col" className="px-4 py-3 text-right">Saldo</th>
                      <th scope="col" className="px-5 py-3">Estado</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 tabular-nums">
                    {detalle.cuotas.map((cuota) => {
                      const componente = detalle.planFinanciero?.cuotas.find((c) => c.ref === cuota.ref)
                      return (
                      <tr key={cuota.ref}>
                        <th scope="row" className="px-5 py-3 font-semibold">{etiquetaCuota(cuota.ref)}</th>
                        <td className="px-4 py-3">{fmtDate(cuota.vencimiento)}</td>
                        {detalle.planFinanciero && <>
                          <td className="px-4 py-3 text-right">{componente ? fmtCentavos(componente.capitalCentavos) : 'Sin desglose'}</td>
                          <td className="px-4 py-3 text-right">{componente ? fmtCentavos(componente.interesCentavos) : 'Sin desglose'}</td>
                        </>}
                        <td className="px-4 py-3 text-right">{fmtCentavos(cuota.montoCentavos)}
                          {!cuota.importeFijado && <div className="text-xs text-amber-700">Base sin ICC</div>}
                          {cuota.iccAplicado && <div className="text-xs text-slate-500">
                            {cuota.precancelada ? 'ICC fijado antes de precancelar' : 'ICC'} {cuota.iccAplicado.periodo}: {Number(cuota.iccAplicado.variacionPct).toLocaleString('es-AR', { maximumFractionDigits: 10 })} %
                            {cuota.iccAplicado.provisorio ? ' · INDEC lo marcaba provisorio al fijar' : ''}
                          </div>}
                          {cuota.precancelada && <div className="text-xs text-emerald-700">Importe de precancelación</div>}
                        </td>
                        <td className="px-4 py-3 text-right">{fmtCentavos(cuota.pagadoCentavos)}</td>
                        <td className="px-4 py-3 text-right font-semibold">{fmtCentavos(cuota.saldoTotalCentavos)}
                          {!!cuota.punitorios?.saldoCentavos && <div className="text-xs font-normal text-amber-700">
                            Cuota: {fmtCentavos(cuota.saldoCentavos)} · Punitorios: {fmtCentavos(cuota.punitorios.saldoCentavos)}
                          </div>}
                          {cuota.punitorios?.esperandoICC && <div className="text-xs font-normal text-amber-700">Punitorios pendientes de ICC</div>}
                        </td>
                        <td className="px-5 py-3"><EstadoCuota cuota={cuota} /></td>
                      </tr>
                    )})}
                  </tbody>
                </table>
              </div>
            ) : <p className="px-5 pb-5 text-sm text-slate-600">Este crédito todavía no tiene cuotas registradas.</p>}
          </Card>

          <Card className="p-5">
            <h2 className="text-base font-bold text-slate-900">Historial de cobros</h2>
            <HistorialCobros creditoId={detalle.credito.id} cobros={detalle.cobros} />
          </Card>
          </div>

          {bitacoraAbierta && (
            <div hidden={seccion !== 'bitacora'}><BitacoraCobranza creditoId={id} /></div>
          )}
          {seccion === 'mora' && <SeguimientoMora creditoId={id} cuotas={detalle.cuotas}
            onDecision={() => setRevision((n) => n + 1)} />}

          {mostrarCobro && (
            <ModalCobro
              credito={detalle.credito}
              onClose={() => setMostrarCobro(false)}
              onCobroRegistrado={(cobro) => {
                setConfirmacion(mensajeCobroRegistrado(cobro, detalle.credito.familia))
                setAdvertenciaCobro(!!cobro.odoo && cobro.odoo.estado !== 'sincronizado')
                setMostrarCobro(false)
                recargar()
              }}
            />
          )}
          {mostrarPrecancelacion && (
            <ModalPrecancelacion credito={detalle.credito} onClose={() => setMostrarPrecancelacion(false)}
              onCobroRegistrado={(cobro) => {
                setConfirmacion(mensajeCobroRegistrado(cobro, detalle.credito.familia))
                setAdvertenciaCobro(!!cobro.odoo && cobro.odoo.estado !== 'sincronizado')
                setMostrarPrecancelacion(false)
                recargar()
              }}
            />
          )}
        </div>
      )}
    </>
  )
}

export default function CreditoCobranzaDetalle() {
  const { creditoId } = useParams()
  const id = Number(creditoId)
  return (
    <div>
      <Link to="/" className="mb-4 inline-flex items-center gap-2 text-sm font-medium text-brand-700 hover:underline">
        <ArrowLeft className="h-4 w-4" /> Volver a Cuotas por Cobrar
      </Link>
      {creditoId && /^\d+$/.test(creditoId) && id > 0 && id <= 2_147_483_647
        ? <Detalle key={id} id={id} />
        : <p role="alert" className="text-sm text-rose-700">Crédito no encontrado.</p>}
    </div>
  )
}
