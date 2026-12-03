import { useEffect, useState } from 'react'
import { Download, RefreshCw, X } from 'lucide-react'
import { fmtCentavos, mensajeError } from '../lib/cobranzas'
import { fmtDate } from '../lib/format'
import {
  confirmarCotizacion, crearCotizacion, descargarCotizacion, estadoCotizacion, obtenerCotizacion,
  prepararConfirmacion, verificarCotizacion, type Cotizacion, type ResumenConfirmacion,
} from '../lib/ventas'
import { ConfirmacionVenta } from './ConfirmacionVenta'
import { Badge, Button } from './ui'
import { Alert, LoadingState } from './Feedback'

export function GestionCotizacionModal({ inicial, confirmacionHabilitada, onCerrar, onActualizada }: {
  inicial: Cotizacion
  confirmacionHabilitada: boolean
  onCerrar: () => void
  onActualizada: () => void
}) {
  const [cotizacion, setCotizacion] = useState(inicial)
  const [cargando, setCargando] = useState(true)
  const [detalleActualizado, setDetalleActualizado] = useState(false)
  const [ocupado, setOcupado] = useState(false)
  const [error, setError] = useState('')
  const [mensaje, setMensaje] = useState('')
  const [resumen, setResumen] = useState<ResumenConfirmacion | null>(null)
  const [aceptada, setAceptada] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    obtenerCotizacion(inicial.id, controller.signal).then(({ cotizacion: actual }) => {
      if (!controller.signal.aborted) {
        setCotizacion(actual)
        setDetalleActualizado(true)
      }
    }).catch((causa: unknown) => {
      if (!controller.signal.aborted) setError(mensajeError(causa))
    }).finally(() => {
      if (!controller.signal.aborted) setCargando(false)
    })
    return () => controller.abort()
  }, [inicial.id])

  useEffect(() => {
    const cerrar = (evento: KeyboardEvent) => {
      if (evento.key === 'Escape' && !ocupado) {
        if (resumen) setResumen(null)
        else onCerrar()
      }
    }
    document.addEventListener('keydown', cerrar)
    return () => document.removeEventListener('keydown', cerrar)
  }, [ocupado, resumen, onCerrar])

  const operar = async (accion: () => Promise<void>) => {
    setOcupado(true)
    setError('')
    setMensaje('')
    try {
      await accion()
    } catch (causa: unknown) {
      setError(mensajeError(causa))
      try {
        const { cotizacion: actual } = await obtenerCotizacion(inicial.id)
        setCotizacion(actual)
        setDetalleActualizado(true)
        if (actual.vencida) setResumen(null)
        onActualizada()
      } catch (fallo: unknown) {
        setError((actual) => `${actual} No se pudo actualizar el estado: ${mensajeError(fallo)}`)
      }
    } finally {
      setOcupado(false)
    }
  }

  const actualizar = (actual: Cotizacion, texto: string) => {
    setCotizacion(actual)
    setDetalleActualizado(true)
    setMensaje(texto)
    onActualizada()
  }

  const c = cotizacion
  return <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/40 p-4">
    <div role="dialog" aria-modal="true" aria-labelledby={resumen ? 'titulo-confirmacion-venta' : 'titulo-cotizacion'}
      className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl bg-white p-6 shadow-2xl">
      {resumen ? <ConfirmacionVenta datos={resumen} aceptada={aceptada} ocupado={ocupado} error={error}
        onAceptada={setAceptada} onCerrar={() => setResumen(null)}
        onConfirmar={() => void operar(async () => {
          const resultado = await confirmarCotizacion(c.id, resumen.revision)
          setResumen(null)
          actualizar(resultado.cotizacion, 'Confirmación realizada. La factura y el crédito figuran en el detalle.')
        })} /> : <>
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 id="titulo-cotizacion" className="text-lg font-semibold text-slate-900">{c.numero ?? `Solicitud #${c.id}`}</h2>
            <p className="mt-1 text-sm text-slate-600">{c.datos.familia} · {c.datos.vivienda}</p>
          </div>
          <button type="button" aria-label="Cerrar detalle" disabled={ocupado} onClick={onCerrar} className="rounded-lg p-1 text-slate-500 hover:bg-slate-100 disabled:opacity-50">
            <X className="h-5 w-5" />
          </button>
        </div>
        <div className="mt-4"><Badge tone={c.vencida ? 'bg-rose-50 text-rose-700 ring-rose-200' : undefined}>{estadoCotizacion(c)}</Badge></div>
        <dl className="my-4 grid grid-cols-2 gap-3 text-sm text-slate-700">
          <div><dt className="text-xs text-slate-500">Total cotizado</dt><dd>{c.totalCentavos === null ? 'Pendiente de Odoo' : fmtCentavos(c.totalCentavos)}</dd></div>
          <div><dt className="text-xs text-slate-500">Válida hasta</dt><dd>{fmtDate(c.datos.entrada.validez)}</dd></div>
          <div><dt className="text-xs text-slate-500">Anticipo {c.confirmacion ? 'acordado' : 'propuesto'}</dt><dd>{fmtCentavos(c.confirmacion?.anticipoCentavos ?? c.datos.anticipoCentavos)} · {c.datos.entrada.anticipoCuotas} pagos</dd></div>
          <div><dt className="text-xs text-slate-500">Saldo</dt><dd>{c.datos.entrada.plazo} cuotas · TEA {c.datos.entrada.tasaAnualPct} %</dd></div>
          <div><dt className="text-xs text-slate-500">Primer anticipo</dt><dd>{fmtDate(c.datos.entrada.vencimientoAnticipo)}</dd></div>
          <div><dt className="text-xs text-slate-500">Primera cuota del saldo</dt><dd>{fmtDate(c.datos.entrada.vencimientoPrimeraCuota)}</dd></div>
          <div><dt className="text-xs text-slate-500">Responsable al crear la cotización</dt><dd>{c.responsable.nombre}</dd></div>
          <div><dt className="text-xs text-slate-500">Almacén</dt><dd>{c.datos.entrada.ubicacion ?? 'Sin definir'}</dd></div>
          {c.confirmacion?.facturaId && <div><dt className="text-xs text-slate-500">Factura del anticipo</dt><dd>{c.confirmacion.facturaNumero === '/' ? 'Borrador' : c.confirmacion.facturaNumero ?? `#${c.confirmacion.facturaId}`}</dd></div>}
          {c.confirmacion?.creditoId && <div><dt className="text-xs text-slate-500">Crédito en cartera</dt><dd>#{c.confirmacion.creditoId}</dd></div>}
        </dl>
        {c.vencida && <p className="mb-3 rounded-lg bg-rose-50 p-3 text-sm text-rose-700">Esta cotización venció. Generá una nueva para poder confirmarla.</p>}
        {!c.puedeGestionar && <p className="mb-3 text-xs text-slate-600">Solo quien creó esta cotización o un administrador puede gestionarla.</p>}
        <Alert inline message={c.confirmacion?.error === error ? '' : c.confirmacion?.error ?? ''} />
        <Alert inline message={c.errorSincronizacion === error ? '' : c.errorSincronizacion ?? ''} />
        <Alert message={error} />
        <Alert message={mensaje} tone="success" />
        {cargando && <LoadingState compact text="Actualizando cotización…" />}
        {ocupado && <LoadingState compact text="Procesando operación en Odoo…" />}
        {c.puedeGestionar && !confirmacionHabilitada && c.estado === 'cotizacion' && !c.vencida && <p className="mb-3 text-xs text-amber-700">La confirmación está bloqueada por configuración contable.</p>}
        <div className="flex flex-wrap gap-2">
          {c.puedeGestionar && c.estado === 'rechazada' && <Button size="sm" variant="outline" disabled={ocupado || cargando || !detalleActualizado} onClick={() => void operar(async () => {
            const resultado = await crearCotizacion(c.datos.entrada)
            actualizar(resultado.cotizacion, 'Cotización creada tras corregir el rechazo de Odoo.')
          })}>Reintentar solicitud rechazada</Button>}
          {c.puedeGestionar && <Button size="sm" variant="outline" disabled={ocupado || cargando} onClick={() => void operar(async () => {
            const resultado = await verificarCotizacion(c.id)
            actualizar(resultado.cotizacion, 'Estado verificado en Odoo sin reenviar operaciones.')
          })}><RefreshCw className="h-3.5 w-3.5" /> Verificar en Odoo</Button>}
          <Button size="sm" variant="outline" disabled={ocupado || cargando || !['cotizacion', 'confirmada'].includes(c.estado)}
            onClick={() => void operar(() => descargarCotizacion(c.id))}><Download className="h-3.5 w-3.5" /> Descargar PDF</Button>
          {c.puedeGestionar && c.estado === 'cotizacion' && c.confirmacion?.etapa !== 'completa' &&
            <Button size="sm" disabled={ocupado || cargando || !detalleActualizado || !confirmacionHabilitada || c.vencida}
              onClick={() => void operar(async () => {
                const datos = await prepararConfirmacion(c.id)
                setAceptada(false)
                setResumen(datos)
              })}>{c.confirmacion ? 'Continuar confirmación' : 'Registrar aceptación'}</Button>}
        </div>
      </>}
    </div>
  </div>
}
