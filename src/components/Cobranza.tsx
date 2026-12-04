import { useEffect, useRef, useState } from 'react'
import { Select } from './Select'
import { Alert, LoadingState } from './Feedback'
import { InfoHelp } from './InfoHelp'
import { Button, inputClass } from './ui'
import { CheckCircle2, CreditCard, Download, X } from 'lucide-react'
import { useAuthStore } from '../store/useAuthStore'
import { useUIStore } from '../store/useUIStore'
import {
  MEDIOS_COBRO, cotizarPrecancelacion, etiquetaCuota, fmtCentavos, importeEnCentavos, mensajeError,
  descargarComprobante, registrarCobro, registrarPrecancelacion, listarDiariosOdoo,
  type CobroRegistrado, type CotizacionPrecancelacion, type CreditoCobranza, type MedioCobro,
  type DiarioOdoo,
} from '../lib/cobranzas'
import { fmtDate } from '../lib/format'
import {
  borrarOperacionPendiente, guardarOperacionPendiente, leerOperacionPendiente, type OperacionPendiente,
} from '../lib/cobroPendiente'

interface MedioFormulario {
  medio: MedioCobro
  importe: string
  comprobanteUrl: string
  diarioOdooId: string
}

const medioInicial = (importe = ''): MedioFormulario => ({ medio: 'transferencia', importe, comprobanteUrl: '', diarioOdooId: '' })
const campoCobro = `mt-1 ${inputClass}`

function useDestinosOdoo(credito: CreditoCobranza) {
  const [diarios, setDiarios] = useState<DiarioOdoo[]>([])
  const [cargando, setCargando] = useState(credito.vinculadoOdoo)
  const [error, setError] = useState('')
  useEffect(() => {
    if (!credito.vinculadoOdoo) return
    const controller = new AbortController()
    setCargando(true)
    setError('')
    listarDiariosOdoo(credito.id, controller.signal).then((datos) => {
      if (!controller.signal.aborted) setDiarios(datos.diarios)
    }).catch((causa: unknown) => {
      if (!controller.signal.aborted) setError(mensajeError(causa))
    }).finally(() => {
      if (!controller.signal.aborted) setCargando(false)
    })
    return () => controller.abort()
  }, [credito.id, credito.vinculadoOdoo])
  return { diarios, cargando, error }
}

const destinosParaMedio = (diarios: DiarioOdoo[], medio: MedioCobro) =>
  diarios.filter((d) => d.tipo === (medio === 'efectivo' ? 'cash' : 'bank')
    && (medio !== 'mercadopago' || d.nombre.toLowerCase().includes('mercado pago')))

interface ModalCobroProps {
  credito: CreditoCobranza
  onClose: () => void
  onCobroRegistrado: (cobro: CobroRegistrado) => void
}

function useOperacionPendiente(creditoId: number, onCobroRegistrado: (cobro: CobroRegistrado) => void) {
  const usuarioId = useAuthStore((s) => s.user?.id)
  const [pendiente, setPendiente] = useState<OperacionPendiente | null>(null)
  const [error, setError] = useState('')
  const [procesando, setProcesando] = useState(false)
  const enviando = useRef(false)
  const [errorLectura, setErrorLectura] = useState('')

  const cargar = () => {
    try {
      setPendiente(leerOperacionPendiente(creditoId))
      setErrorLectura('')
    } catch (causa) {
      setErrorLectura(mensajeError(causa))
    }
  }

  useEffect(() => {
    cargar()
    const actualizar = () => cargar()
    window.addEventListener('storage', actualizar)
    return () => window.removeEventListener('storage', actualizar)
  }, [creditoId])

  const enviar = async (operacion: OperacionPendiente, nueva: boolean) => {
    if (enviando.current) return
    enviando.current = true
    setProcesando(true)
    setError('')
    try {
      if (nueva) {
        guardarOperacionPendiente(creditoId, operacion)
        setPendiente(operacion)
      } else {
        const guardada = leerOperacionPendiente(creditoId)
        if (!guardada || guardada.usuarioId !== usuarioId || guardada.datos.solicitudId !== operacion.datos.solicitudId) {
          throw new Error('El intento cambió o pertenece a otro usuario. Revisá el historial.')
        }
      }
      const resultado = operacion.tipo === 'cobro'
        ? await registrarCobro(creditoId, operacion.datos)
        : await registrarPrecancelacion(creditoId, operacion.datos)
      borrarOperacionPendiente(creditoId, operacion.datos.solicitudId)
      setPendiente(null)
      onCobroRegistrado(resultado.cobro)
    } catch (causa) {
      setError(`${mensajeError(causa)} Revisá el historial. No cargues otro pago sin resolver este intento.`)
      cargar()
    } finally {
      enviando.current = false
      setProcesando(false)
    }
  }

  const liberar = () => {
    if (!pendiente || pendiente.usuarioId !== usuarioId) return
    if (!window.confirm('Solo liberá el intento si revisaste el historial y confirmaste que no hay una operación en curso. Podrías duplicar el cobro. ¿Ya lo verificaste?')) return
    try {
      borrarOperacionPendiente(creditoId, pendiente.datos.solicitudId)
      setPendiente(null)
      setError('')
    } catch (causa) {
      setError(mensajeError(causa))
      cargar()
    }
  }

  return { pendiente, error, errorLectura, procesando, usuarioId, enviar, liberar }
}

function RecuperarCobro({ operacion, onClose }: {
  operacion: ReturnType<typeof useOperacionPendiente>
  onClose: () => void
}) {
  const { pendiente, error, errorLectura, procesando, usuarioId, enviar, liberar } = operacion
  const propio = pendiente?.usuarioId === usuarioId
  return <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
    <div role="dialog" aria-modal="true" aria-labelledby="titulo-cobro-pendiente" className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-2xl">
      <h3 id="titulo-cobro-pendiente" className="font-bold">Revisar operación pendiente</h3>
      <Alert message={errorLectura} />
      {pendiente && (propio ? <>
        <p className="mt-3 text-sm">Hay un intento de {pendiente.tipo === 'cobro' ? 'cobro' : 'precancelación'} pendiente de confirmar:
          {' '}<strong>{fmtCentavos(pendiente.datos.medios.reduce((suma, m) => suma + m.montoCentavos, 0))}</strong>.
          Reintentar usa exactamente los mismos datos y el mismo identificador.</p>
        <p className="mt-2 text-xs text-slate-600">{pendiente.datos.medios.map((medio) =>
          `${MEDIOS_COBRO[medio.medio]}: ${fmtCentavos(medio.montoCentavos)}`).join(' · ')}
          {pendiente.tipo === 'precancelacion' && ` · ${etiquetaCuota(pendiente.datos.cotizacion.cuotaDestinoRef)}`}
          {pendiente.datos.nota && ` · ${pendiente.datos.nota}`}</p>
        <p className="mt-2 text-xs text-amber-800">Si hubo un error, revisá el historial antes de liberar el intento. El proceso anterior podría seguir en curso.</p>
        <div className="mt-4 flex flex-wrap gap-2">
          <button type="button" disabled={procesando} onClick={() => void enviar(pendiente, false)} className="rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white disabled:opacity-50">
            {procesando ? 'Confirmando…' : 'Reintentar el mismo intento'}
          </button>
          <button type="button" disabled={procesando} onClick={liberar} className="rounded-xl border border-amber-400 px-4 py-2 text-xs text-amber-900 disabled:opacity-50">
            Liberar tras revisar historial
          </button>
        </div>
      </> : <p role="alert" className="mt-3 text-sm text-amber-800">Hay un intento pendiente de otro usuario en este navegador. Ese usuario debe revisarlo y resolverlo antes de registrar otro cobro aquí.</p>)}
      <Alert message={error} />
      <button type="button" disabled={procesando} onClick={onClose} className="mt-4 rounded-xl px-4 py-2 text-xs text-slate-600 disabled:opacity-50">Cerrar</button>
    </div>
  </div>
}

export function ModalCobro({ credito, onClose, onCobroRegistrado }: ModalCobroProps) {
  const nombre = useAuthStore((s) => s.user?.nombre)
  const operacion = useOperacionPendiente(credito.id, onCobroRegistrado)
  const [mediosCobro, setMediosCobro] = useState(() => [
    medioInicial(credito.pendiente?.importeFijado ? (credito.pendiente.saldoTotalCentavos / 100).toFixed(2).replace('.', ',') : ''),
  ])
  const [notaCobro, setNotaCobro] = useState('')
  const procesandoCobro = operacion.procesando
  const [errorCobro, setErrorCobro] = useState('')
  const destinos = useDestinosOdoo(credito)

  const modificarMedio = (i: number, cambio: Partial<MedioFormulario>) =>
    setMediosCobro((medios) => medios.map((medio, index) => index === i ? { ...medio, ...cambio } : medio))

  const confirmarCobro = async () => {
    if (operacion.procesando) return
    if (credito.vinculadoOdoo && mediosCobro.some((m) => !m.diarioOdooId)) {
      setErrorCobro('Elegí la cuenta de destino en Odoo para cada medio.')
      return
    }
    const medios = mediosCobro.map(({ medio, importe, comprobanteUrl, diarioOdooId }) => ({
      medio, montoCentavos: importeEnCentavos(importe), comprobanteUrl: comprobanteUrl.trim(),
      ...(credito.vinculadoOdoo ? { diarioOdooId: Number(diarioOdooId) } : {}),
    }))
    if (medios.some((medio) => medio.montoCentavos === 0)) {
      setErrorCobro('Ingresá un importe positivo por medio, con hasta dos decimales (ej.: 1200,50).')
      return
    }
    if (operacion.usuarioId === undefined) {
      setErrorCobro('No se pudo identificar al usuario. Volvé a iniciar sesión.')
      return
    }
    const solicitudId = Array.from(
      crypto.getRandomValues(new Uint8Array(16)), (n) => n.toString(16).padStart(2, '0'),
    ).join('')
    const datos = { solicitudId, nota: notaCobro, medios }
    await operacion.enviar({ tipo: 'cobro', usuarioId: operacion.usuarioId, datos }, true)
  }

  if (operacion.pendiente || operacion.errorLectura) return <RecuperarCobro operacion={operacion} onClose={onClose} />

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 animate-in fade-in">
      <div role="dialog" aria-modal="true" aria-labelledby="titulo-cobro" className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl bg-white p-6 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <div className="flex items-center gap-2">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-100 text-emerald-800">
              <CreditCard className="h-5 w-5" />
            </div>
            <div>
              <h3 id="titulo-cobro" className="text-base font-bold text-slate-900">Registrar Cobranza</h3>
              <p className="text-xs text-slate-500">{credito.familia}</p>
            </div>
          </div>
          <button type="button" aria-label="Cerrar" disabled={procesandoCobro} onClick={onClose} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600">
            <X className="h-5 w-5" />
          </button>
        </div>

        <form className="mt-4 space-y-3.5" onSubmit={(event) => { event.preventDefault(); void confirmarCobro() }}>
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs">
            <div className="flex justify-between">
              <span className="text-slate-500">Primera cuota pendiente:</span>
              <span className="font-semibold text-slate-800">
                {credito.pendiente ? etiquetaCuota(credito.pendiente.ref) : 'Sin cuotas pendientes en el período'}
              </span>
            </div>
            <div className="mt-1 flex justify-between">
              <span className="text-slate-500">Saldo pendiente:</span>
              <span className="font-bold text-slate-900">{credito.pendiente && !credito.pendiente.importeFijado
                ? 'Esperando ICC' : fmtCentavos(credito.pendiente?.saldoTotalCentavos ?? 0)}</span>
            </div>
            {!!credito.pendiente?.punitorios?.saldoCentavos && <div className="mt-1 flex justify-between">
              <span className="text-slate-500">Incluye punitorios:</span>
              <span>{fmtCentavos(credito.pendiente.punitorios.saldoCentavos)}</span>
            </div>}
            <div className="mt-1 flex justify-between">
              <span className="text-slate-500">Usuario que registra:</span>
              <span className="font-medium text-brand-700">{nombre}</span>
            </div>
          </div>

          {destinos.cargando && <LoadingState compact text="Consultando cuentas de destino en Odoo…" />}
          <Alert message={destinos.error} />
          <fieldset disabled={procesandoCobro || destinos.cargando || !!destinos.error} className="space-y-3">
            {mediosCobro.map((medio, i) => (
              <fieldset key={i} className="grid grid-cols-2 gap-2 rounded-lg border border-slate-200 p-3 text-xs">
                <legend className="px-1 font-semibold">Medio {i + 1}</legend>
                <label>
                  Medio de pago
                  <Select aria-label={`Medio de pago ${i + 1}`} className={campoCobro} value={medio.medio} onChange={(e) => modificarMedio(i, { medio: e.target.value as MedioCobro, diarioOdooId: '' })}>
                    {Object.entries(MEDIOS_COBRO).map(([id, nombreMedio]) => <option key={id} value={id}>{nombreMedio}</option>)}
                  </Select>
                </label>
                <label>
                  Importe (ARS)
                  <input className={campoCobro} inputMode="decimal" required value={medio.importe} onChange={(e) => modificarMedio(i, { importe: e.target.value })} />
                </label>
                {credito.vinculadoOdoo && <label className="col-span-2">
                  Cuenta de destino en Odoo
                  <Select required aria-label={`Cuenta de destino ${i + 1}`} className={campoCobro} value={medio.diarioOdooId}
                    onChange={(e) => modificarMedio(i, { diarioOdooId: e.target.value })}>
                    <option value="">Seleccionar cuenta</option>
                    {destinosParaMedio(destinos.diarios, medio.medio).map((d) => <option key={d.id} value={d.id}>{d.nombre}</option>)}
                  </Select>
                </label>}
                <label className="col-span-2">
                  Enlace al comprobante (opcional)
                  <input className={campoCobro} type="url" maxLength={2048} value={medio.comprobanteUrl} onChange={(e) => modificarMedio(i, { comprobanteUrl: e.target.value })} />
                </label>
                {mediosCobro.length > 1 && (
                  <button type="button" className="w-fit text-rose-700 underline" onClick={() => setMediosCobro((medios) => medios.filter((_, n) => n !== i))}>
                    Quitar medio {i + 1}
                  </button>
                )}
              </fieldset>
            ))}
            <button type="button" className="text-sm font-semibold text-brand-700 underline" disabled={mediosCobro.length >= 10} onClick={() => setMediosCobro((medios) => [...medios, medioInicial()])}>
              + Agregar medio de pago
            </button>
            <label className="block text-xs font-semibold text-slate-700">
              Nota / Comentario (opcional)
              <input className={campoCobro} maxLength={500} value={notaCobro} onChange={(e) => setNotaCobro(e.target.value)} />
            </label>
          </fieldset>

          <div className="text-sm">
            Total: <strong>{fmtCentavos(mediosCobro.reduce((suma, medio) => suma + importeEnCentavos(medio.importe), 0))}</strong>
          </div>
          <div className="flex items-center gap-1 text-xs text-slate-500">Cómo se aplica el cobro<InfoHelp title="Imputación y contabilización del cobro">
            <p>Se aplica a las cuotas más antiguas hasta fin de mes, primero a sus punitorios y luego al saldo de cuota. El excedente queda como saldo a favor.</p>
            {credito.vinculadoOdoo && <p>Cuotas financiadas: primero capital y luego interés, sobre el mismo vencimiento de la factura total. Los intereses se facturan como diferidos y se devengan al vencer, no al cobrar. ICC y punitorios requieren sus comprobantes.</p>}
          </InfoHelp></div>
          <Alert message={errorCobro || operacion.error} />

          <div className="mt-5 flex justify-end gap-2 pt-2">
            <button type="button" disabled={procesandoCobro} onClick={onClose} className="rounded-xl px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100">
              Cancelar
            </button>
            <Button type="submit" loading={procesandoCobro} disabled={destinos.cargando || !!destinos.error} className="bg-emerald-600 hover:bg-emerald-700">
              {procesandoCobro ? 'Confirmando…' : <><CheckCircle2 className="h-4 w-4" /> Confirmar Cobro</>}
            </Button>
          </div>
        </form>
      </div>
    </div>
  )
}

function BotonComprobante({ creditoId, cobro }: { creditoId: number; cobro: CobroRegistrado }) {
  const [descargando, setDescargando] = useState(false)

  async function descargar() {
    setDescargando(true)
    try {
      await descargarComprobante(creditoId, cobro)
    } catch (causa: unknown) {
      useUIStore.getState().notify(mensajeError(causa))
    } finally {
      setDescargando(false)
    }
  }

  return (
    <Button size="sm" variant="outline" loading={descargando} onClick={() => void descargar()}>
      <Download size={15} />
      {descargando ? 'Generando PDF…' : 'Descargar comprobante'}
    </Button>
  )
}

export function HistorialCobros({ creditoId, cobros }: { creditoId: number; cobros: CobroRegistrado[] }) {
  if (!cobros.length) return <p className="mt-3 text-sm text-slate-600">Todavía no hay cobros registrados.</p>

  return (
    <>
      <p className="mt-3 text-sm">
        Saldo a favor sin aplicar: <strong>{fmtCentavos(cobros.reduce((suma, c) => suma + c.saldoFavorCentavos, 0))}</strong>
      </p>
      <ul className="mt-2 divide-y divide-slate-200">
        {cobros.map((cobro) => (
          <li key={cobro.id} className="py-3 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="font-semibold">{fmtCentavos(cobro.totalCentavos)} · {cobro.autor.nombre}</div>
                {cobro.comprobante && <p className="text-xs text-slate-500">{cobro.comprobante.numero} · Comprobante de la app</p>}
              </div>
              {cobro.comprobante && <BotonComprobante creditoId={creditoId} cobro={cobro} />}
            </div>
            {cobro.odoo && <div className={`mt-1 rounded-lg p-2 text-xs ${cobro.odoo.estado === 'sincronizado' ? 'bg-emerald-50 text-emerald-800' : 'bg-amber-50 text-amber-900'}`}>
              {cobro.odoo.estado === 'sincronizado' ? 'Registrado en Odoo · conciliación bancaria posterior.'
                : cobro.odoo.estado === 'pendiente_comprobantes'
                  ? `Dinero registrado en Odoo. ${fmtCentavos(cobro.odoo.pendienteComprobantesCentavos)} pendientes de aplicar contra sus notas de débito/crédito.`
                  : cobro.odoo.estado === 'pendiente_factura_total'
                    ? 'Recibo emitido en Odoo. Se aplicará al emitir la factura total cuando el anticipo esté cancelado.'
                  : 'Cobro guardado en la app. Sincronización con Odoo pendiente: no volver a cargarlo.'}
              {cobro.odoo.error && <Alert inline message={cobro.odoo.error} />}
              <p>{cobro.odoo.pagos.map((p) => p.id ? `Pago Odoo #${p.id}` : 'Pago pendiente de envío').join(' · ')}</p>
            </div>}
            {cobro.precancelacion && <div className="text-xs font-semibold text-brand-700">
              Precancelación de {etiquetaCuota(cobro.precancelacion.cuotaDestinoRef)} · ahorro estimado {fmtCentavos(cobro.precancelacion.ahorroCentavos)}
            </div>}
            {cobro.precancelacion && <InfoHelp title="Cálculo registrado de la precancelación">
              Base: {etiquetaCuota(cobro.precancelacion.cuotaActualRef)} ({fmtCentavos(cobro.precancelacion.cuotaActualCentavos)}) ·
              tasa efectiva anual {Number(cobro.precancelacion.tasaAnualPct).toLocaleString('es-AR', { maximumFractionDigits: 8 })} % ·
              {` ${cobro.precancelacion.cuotasPendientes} cuotas pendientes`}
              <br />Importe previo de la cuota: {fmtCentavos(cobro.precancelacion.montoOriginalCentavos)}
            </InfoHelp>}
            <div className="text-slate-600">
              {new Date(cobro.fecha).toLocaleString('es-AR', { timeZone: 'America/Argentina/Buenos_Aires' })}
              {cobro.nota && ` · ${cobro.nota}`}
            </div>
            <ul className="mt-1 text-slate-700">
              {cobro.medios.map((medio, index) => (
                <li key={index}>
                  {MEDIOS_COBRO[medio.medio]}: {fmtCentavos(medio.montoCentavos)}
                  {medio.comprobanteUrl && (
                    <> · <a href={medio.comprobanteUrl} target="_blank" rel="noopener noreferrer" className="text-brand-700 underline">Ver respaldo del pago</a></>
                  )}
                </li>
              ))}
            </ul>
            {cobro.imputaciones.map((i) => (
              <div key={i.cuotaRef} className="text-xs text-slate-600">{etiquetaCuota(i.cuotaRef)}: {fmtCentavos(i.montoCentavos)} imputados</div>
            ))}
            {cobro.imputacionesPunitorio.map((i) => (
              <div key={i.cuotaRef} className="text-xs text-slate-600">{etiquetaCuota(i.cuotaRef)}: {fmtCentavos(i.montoCentavos)} de punitorios</div>
            ))}
            {cobro.saldoFavorCentavos > 0 && (
              <div className="text-xs text-emerald-700">{fmtCentavos(cobro.saldoFavorCentavos)} guardados como saldo a favor</div>
            )}
          </li>
        ))}
      </ul>
    </>
  )
}

export function ModalPrecancelacion({ credito, onClose, onCobroRegistrado }: ModalCobroProps) {
  const operacion = useOperacionPendiente(credito.id, onCobroRegistrado)
  const destinos = useDestinosOdoo(credito)
  const [diarioOdooId, setDiarioOdooId] = useState('')
  const [cotizacion, setCotizacion] = useState<CotizacionPrecancelacion | null>(null)
  const [revision, setRevision] = useState(0)
  const [medio, setMedio] = useState<MedioCobro>('transferencia')
  const [comprobanteUrl, setComprobanteUrl] = useState('')
  const [nota, setNota] = useState('')
  const [error, setError] = useState('')
  const [cargando, setCargando] = useState(true)
  const procesando = operacion.procesando

  useEffect(() => {
    const controller = new AbortController()
    setCargando(true)
    setCotizacion(null)
    setError('')
    cotizarPrecancelacion(credito.id, controller.signal).then(({ cotizacion: resultado }) => {
      if (!controller.signal.aborted) setCotizacion(resultado)
    }).catch((causa: unknown) => {
      if (!controller.signal.aborted) setError(mensajeError(causa))
    }).finally(() => {
      if (!controller.signal.aborted) setCargando(false)
    })
    return () => controller.abort()
  }, [credito.id, revision])

  const confirmar = async () => {
    if (!cotizacion || procesando) return
    if (credito.vinculadoOdoo && !diarioOdooId) {
      setError('Elegí la cuenta de destino en Odoo.')
      return
    }
    const medios = [{
      medio, montoCentavos: cotizacion.montoCentavos, comprobanteUrl: comprobanteUrl.trim(),
      ...(credito.vinculadoOdoo ? { diarioOdooId: Number(diarioOdooId) } : {}),
    }]
    if (operacion.usuarioId === undefined) {
      setError('No se pudo identificar al usuario. Volvé a iniciar sesión.')
      return
    }
    const solicitudId = Array.from(
      crypto.getRandomValues(new Uint8Array(16)), (n) => n.toString(16).padStart(2, '0'),
    ).join('')
    const datos = { solicitudId, nota, medios, cotizacion }
    setError('')
    await operacion.enviar({ tipo: 'precancelacion', usuarioId: operacion.usuarioId, datos }, true)
  }

  if (operacion.pendiente || operacion.errorLectura) return <RecuperarCobro operacion={operacion} onClose={onClose} />

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
      <div role="dialog" aria-modal="true" aria-labelledby="titulo-precancelacion" className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl bg-white p-6 shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <div>
            <h3 id="titulo-precancelacion" className="text-base font-bold text-slate-900">Precancelar una cuota</h3>
            <p className="text-xs text-slate-500">{credito.familia}</p>
          </div>
          <button type="button" aria-label="Cerrar" disabled={procesando} onClick={onClose} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100">
            <X className="h-5 w-5" />
          </button>
        </div>
        {cargando && <LoadingState text="Calculando precancelación…" />}
        {cotizacion && (
          <form className="content-enter mt-4 space-y-4" onSubmit={(event) => { event.preventDefault(); void confirmar() }}>
            <div className="space-y-1 rounded-xl border border-slate-200 bg-slate-50 p-3 text-sm">
              <p>Cuota a cancelar: <strong>{etiquetaCuota(cotizacion.cuotaDestinoRef)}</strong> · vence {fmtDate(cotizacion.vencimientoDestino)}</p>
              <p>Cuota actual: <strong>{etiquetaCuota(cotizacion.cuotaActualRef)} · {fmtCentavos(cotizacion.cuotaActualCentavos)}</strong></p>
              <p>Cuotas futuras pendientes: <strong>{cotizacion.cuotasPendientes}</strong></p>
              <p>Tasa efectiva anual del plan: <strong>{Number(cotizacion.tasaAnualPct).toLocaleString('es-AR', { maximumFractionDigits: 8 })} %</strong></p>
              <p>Ahorro estimado: <strong>{fmtCentavos(cotizacion.ahorroCentavos)}</strong></p>
              <p>Importe a pagar: <strong>{fmtCentavos(cotizacion.montoCentavos)}</strong></p>
            </div>
            <div className="flex items-center gap-1 text-xs text-slate-500">Cálculo de la precancelación<InfoHelp title="Cómo se calcula la precancelación">
              <p>Se cancela únicamente la última cuota pendiente. El importe es la cuota actual dividida por (1 + tasa mensual) elevado a la cantidad de cuotas futuras pendientes. La tasa mensual equivale a (1 + TEA) elevado a 1/12, menos 1.</p>
              <p>El ahorro compara el pago con la cuota actual y supone que su valor no cambia. El saldo a favor existente no se aplica.</p>
            </InfoHelp></div>
            {destinos.cargando && <LoadingState compact text="Consultando cuentas de destino…" />}
            <Alert message={destinos.error} />
            {credito.vinculadoOdoo && <p className="text-xs text-amber-800">El cobro se enviará a Odoo. Su aplicación a la cuota adelantada requiere habilitar y validar los comprobantes de precancelación; cualquier bloqueo quedará visible en la ficha.</p>}
            <fieldset disabled={procesando || destinos.cargando || !!destinos.error} className="space-y-3">
              <label className="block text-xs font-semibold text-slate-700">Medio de pago
                <Select aria-label="Medio de pago" className={campoCobro} value={medio} onChange={(e) => { setMedio(e.target.value as MedioCobro); setDiarioOdooId('') }}>
                  {Object.entries(MEDIOS_COBRO).map(([id, nombreMedio]) => <option key={id} value={id}>{nombreMedio}</option>)}
                </Select>
              </label>
              {credito.vinculadoOdoo && <label className="block text-xs font-semibold text-slate-700">Cuenta de destino en Odoo
                <Select required aria-label="Cuenta de destino" className={campoCobro} value={diarioOdooId} onChange={(e) => setDiarioOdooId(e.target.value)}>
                  <option value="">Seleccionar cuenta</option>
                  {destinosParaMedio(destinos.diarios, medio).map((d) => <option key={d.id} value={d.id}>{d.nombre}</option>)}
                </Select>
              </label>}
              <label className="block text-xs font-semibold text-slate-700">Enlace al comprobante (opcional)
                <input className={campoCobro} type="url" maxLength={2048} value={comprobanteUrl} onChange={(e) => setComprobanteUrl(e.target.value)} />
              </label>
              <label className="block text-xs font-semibold text-slate-700">Nota / Comentario (opcional)
                <input className={campoCobro} maxLength={500} value={nota} onChange={(e) => setNota(e.target.value)} />
              </label>
            </fieldset>
            <div className="flex justify-end gap-2">
              <button type="button" disabled={procesando} onClick={onClose} className="rounded-xl px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100">Cancelar</button>
              <Button type="submit" loading={procesando} disabled={destinos.cargando || !!destinos.error} className="bg-emerald-600 hover:bg-emerald-700">
                {procesando ? 'Confirmando…' : 'Confirmar precancelación'}
              </Button>
            </div>
          </form>
        )}
        {(error || operacion.error) && <div className="mt-4 space-y-2">
          <Alert message={error || operacion.error} />
          <button type="button" disabled={procesando} className="text-sm font-semibold text-brand-700 underline" onClick={() => setRevision((n) => n + 1)}>
            Volver a calcular
          </button>
        </div>}
      </div>
    </div>
  )
}
