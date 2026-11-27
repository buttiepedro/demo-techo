import { useEffect, useState } from 'react'
import { ArrowLeft, CreditCard } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { BitacoraCobranza } from '../components/BitacoraCobranza'
import { HistorialCobros, ModalCobro, ModalPrecancelacion } from '../components/Cobranza'
import { PageHeader } from '../components/Layout'
import { SeguimientoMora } from '../components/SeguimientoMora'
import { Badge, Button, Card, CardHeader } from '../components/ui'
import {
  etiquetaCuota, fmtCentavos, mensajeCobroRegistrado, mensajeError, obtenerDetalleCredito,
  type CuotaCobranza, type DetalleCreditoCobranza,
} from '../lib/cobranzas'
import { fmtDate } from '../lib/format'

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
  const [detalle, setDetalle] = useState<DetalleCreditoCobranza | null>(null)
  const [revision, setRevision] = useState(0)
  const [error, setError] = useState('')
  const [mostrarCobro, setMostrarCobro] = useState(false)
  const [mostrarPrecancelacion, setMostrarPrecancelacion] = useState(false)
  const [confirmacion, setConfirmacion] = useState('')
  const [seccion, setSeccion] = useState<'cobros' | 'bitacora' | 'mora'>('cobros')
  const [bitacoraAbierta, setBitacoraAbierta] = useState(false)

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
      {confirmacion && (
        <p role="status" className="mb-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
          {confirmacion}
        </p>
      )}
      {error ? (
        <Card className="p-5">
          <p role="alert" className="mb-3 text-sm text-rose-700">{error}</p>
          <Button size="sm" onClick={recargar}>Volver a cargar</Button>
        </Card>
      ) : !detalle ? (
        <p role="status" className="text-sm text-slate-600">Cargando ficha de cobranza…</p>
      ) : (
        <>
          <PageHeader title={detalle.credito.familia} subtitle={`Ficha de cobranza · Crédito #${detalle.credito.id}`} />
          <Card className="mb-5 flex flex-wrap items-center justify-between gap-4 p-5">
            <div className="text-sm text-slate-700">
              <p>Ejecutivo asignado: <strong>{detalle.credito.ejecutivo.nombre}</strong></p>
              <p>Vencimiento mensual: día {detalle.credito.diaVencimiento}</p>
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
          </Card>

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
              <h2 className="mb-2 text-base font-bold text-slate-900">Condiciones del plan financiero</h2>
              <div className="grid gap-2 text-sm text-slate-700 sm:grid-cols-2">
                <p>Capital financiado: <strong>{fmtCentavos(detalle.planFinanciero.capitalCentavos)}</strong></p>
                <p>Tasa efectiva anual: <strong>{Number(detalle.planFinanciero.tasaAnualEfectivaPct).toLocaleString('es-AR', { maximumFractionDigits: 8 })} %</strong></p>
                <p>Plazo: <strong>{detalle.planFinanciero.plazo} cuotas</strong></p>
                <p>Intereses de financiación: <strong>{fmtCentavos(detalle.planFinanciero.interesTotalCentavos)}</strong></p>
                <p>Total base: <strong>{fmtCentavos(detalle.planFinanciero.totalBaseCentavos)}</strong></p>
              </div>
              <p className="mt-3 text-xs text-slate-500">
                Plan base francés de prueba. No incluye punitorios ni genera documentos en Odoo.
                El capital e interés corresponden al plan original, no al desglose de lo abonado.
              </p>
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
            <HistorialCobros cobros={detalle.cobros} />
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
                setMostrarCobro(false)
                recargar()
              }}
            />
          )}
          {mostrarPrecancelacion && (
            <ModalPrecancelacion credito={detalle.credito} onClose={() => setMostrarPrecancelacion(false)}
              onCobroRegistrado={(cobro) => {
                setConfirmacion(`Precancelación de ${fmtCentavos(cobro.totalCentavos)} registrada para ${detalle.credito.familia}.`)
                setMostrarPrecancelacion(false)
                recargar()
              }}
            />
          )}
        </>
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
