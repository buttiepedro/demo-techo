import { useEffect, useRef, useState } from 'react'
import { CheckCircle2, CreditCard, X } from 'lucide-react'
import { useAuthStore } from '../store/useAuthStore'
import {
  MEDIOS_COBRO, cotizarPrecancelacion, etiquetaCuota, fmtCentavos, importeEnCentavos, mensajeError,
  registrarCobro, registrarPrecancelacion,
  type CobroRegistrado, type CotizacionPrecancelacion, type CreditoCobranza, type MedioCobro,
  type NuevoCobro, type NuevaPrecancelacion,
} from '../lib/cobranzas'
import { fmtDate } from '../lib/format'

interface MedioFormulario {
  medio: MedioCobro
  importe: string
  comprobanteUrl: string
}

const medioInicial = (importe = ''): MedioFormulario => ({ medio: 'transferencia', importe, comprobanteUrl: '' })
const campoCobro = 'mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm'

interface ModalCobroProps {
  credito: CreditoCobranza
  onClose: () => void
  onCobroRegistrado: (cobro: CobroRegistrado) => void
}

export function ModalCobro({ credito, onClose, onCobroRegistrado }: ModalCobroProps) {
  const nombre = useAuthStore((s) => s.user?.nombre)
  const [mediosCobro, setMediosCobro] = useState(() => [
    medioInicial(credito.pendiente?.importeFijado ? (credito.pendiente.saldoTotalCentavos / 100).toFixed(2).replace('.', ',') : ''),
  ])
  const [notaCobro, setNotaCobro] = useState('')
  const [procesandoCobro, setProcesandoCobro] = useState(false)
  const [errorCobro, setErrorCobro] = useState('')
  const intento = useRef<NuevoCobro | null>(null)
  const enviando = useRef(false)

  const modificarMedio = (i: number, cambio: Partial<MedioFormulario>) =>
    setMediosCobro((medios) => medios.map((medio, index) => index === i ? { ...medio, ...cambio } : medio))

  const confirmarCobro = async () => {
    if (enviando.current) return
    const medios = mediosCobro.map(({ medio, importe, comprobanteUrl }) => ({
      medio, montoCentavos: importeEnCentavos(importe), comprobanteUrl: comprobanteUrl.trim(),
    }))
    if (medios.some((medio) => medio.montoCentavos === 0)) {
      setErrorCobro('Ingresá un importe positivo por medio, con hasta dos decimales (ej.: 1200,50).')
      return
    }
    const previo = intento.current
    // Reusar la clave si se perdió la respuesta, sin duplicar el cobro.
    const mismoCobro = previo?.nota === notaCobro && JSON.stringify(previo.medios) === JSON.stringify(medios)
    const solicitudId = mismoCobro ? previo.solicitudId : Array.from(
      crypto.getRandomValues(new Uint8Array(16)), (n) => n.toString(16).padStart(2, '0'),
    ).join('')
    const datos = { solicitudId, nota: notaCobro, medios }
    intento.current = datos
    enviando.current = true
    setProcesandoCobro(true)
    setErrorCobro('')
    let respuesta: { cobro: CobroRegistrado }
    try {
      respuesta = await registrarCobro(credito.id, datos)
    } catch (error) {
      setErrorCobro(`${mensajeError(error)} Si no sabés si se registró, reintentá sin cambiar los datos o revisá el historial.`)
      return
    } finally {
      enviando.current = false
      setProcesandoCobro(false)
    }
    onCobroRegistrado(respuesta.cobro)
  }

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

          <fieldset disabled={procesandoCobro} className="space-y-3">
            {mediosCobro.map((medio, i) => (
              <fieldset key={i} className="grid grid-cols-2 gap-2 rounded-lg border border-slate-200 p-3 text-xs">
                <legend className="px-1 font-semibold">Medio {i + 1}</legend>
                <label>
                  Medio de pago
                  <select className={campoCobro} value={medio.medio} onChange={(e) => modificarMedio(i, { medio: e.target.value as MedioCobro })}>
                    {Object.entries(MEDIOS_COBRO).map(([id, nombreMedio]) => <option key={id} value={id}>{nombreMedio}</option>)}
                  </select>
                </label>
                <label>
                  Importe (ARS)
                  <input className={campoCobro} inputMode="decimal" required value={medio.importe} onChange={(e) => modificarMedio(i, { importe: e.target.value })} />
                </label>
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
          <p className="text-xs text-slate-600">Se aplica a las cuotas más antiguas hasta fin de mes, primero a sus punitorios y luego al saldo de cuota. El excedente queda como saldo a favor.</p>
          {errorCobro && <p role="alert" className="text-sm text-rose-700">{errorCobro}</p>}

          <div className="mt-5 flex justify-end gap-2 pt-2">
            <button type="button" disabled={procesandoCobro} onClick={onClose} className="rounded-xl px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100">
              Cancelar
            </button>
            <button type="submit" disabled={procesandoCobro} className="flex items-center gap-1.5 rounded-xl bg-emerald-600 px-5 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-emerald-700 disabled:opacity-50">
              {procesandoCobro ? 'Confirmando…' : <><CheckCircle2 className="h-4 w-4" /> Confirmar Cobro</>}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

export function HistorialCobros({ cobros }: { cobros: CobroRegistrado[] }) {
  if (!cobros.length) return <p className="mt-3 text-sm text-slate-600">Todavía no hay cobros registrados.</p>

  return (
    <>
      <p className="mt-3 text-sm">
        Saldo a favor sin aplicar: <strong>{fmtCentavos(cobros.reduce((suma, c) => suma + c.saldoFavorCentavos, 0))}</strong>
      </p>
      <ul className="mt-2 divide-y divide-slate-200">
        {cobros.map((cobro) => (
          <li key={cobro.id} className="py-3 text-sm">
            <div className="font-semibold">{fmtCentavos(cobro.totalCentavos)} · {cobro.autor.nombre}</div>
            {cobro.precancelacion && <div className="text-xs font-semibold text-brand-700">
              Precancelación de {etiquetaCuota(cobro.precancelacion.cuotaDestinoRef)} · ahorro estimado {fmtCentavos(cobro.precancelacion.ahorroCentavos)}
            </div>}
            {cobro.precancelacion && <div className="text-xs text-slate-600">
              Base: {etiquetaCuota(cobro.precancelacion.cuotaActualRef)} ({fmtCentavos(cobro.precancelacion.cuotaActualCentavos)}) ·
              tasa efectiva anual {Number(cobro.precancelacion.tasaAnualPct).toLocaleString('es-AR', { maximumFractionDigits: 8 })} % ·
              {` ${cobro.precancelacion.cuotasPendientes} cuotas pendientes`}
              <br />Importe previo de la cuota: {fmtCentavos(cobro.precancelacion.montoOriginalCentavos)}
            </div>}
            <div className="text-slate-600">
              {new Date(cobro.fecha).toLocaleString('es-AR', { timeZone: 'America/Argentina/Buenos_Aires' })}
              {cobro.nota && ` · ${cobro.nota}`}
            </div>
            <ul className="mt-1 text-slate-700">
              {cobro.medios.map((medio, index) => (
                <li key={index}>
                  {MEDIOS_COBRO[medio.medio]}: {fmtCentavos(medio.montoCentavos)}
                  {medio.comprobanteUrl && (
                    <> · <a href={medio.comprobanteUrl} target="_blank" rel="noopener noreferrer" className="text-brand-700 underline">Ver comprobante</a></>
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
  const [cotizacion, setCotizacion] = useState<CotizacionPrecancelacion | null>(null)
  const [revision, setRevision] = useState(0)
  const [medio, setMedio] = useState<MedioCobro>('transferencia')
  const [comprobanteUrl, setComprobanteUrl] = useState('')
  const [nota, setNota] = useState('')
  const [error, setError] = useState('')
  const [cargando, setCargando] = useState(true)
  const [procesando, setProcesando] = useState(false)
  const intento = useRef<NuevaPrecancelacion | null>(null)
  const enviando = useRef(false)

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
    if (!cotizacion || enviando.current) return
    const medios = [{ medio, montoCentavos: cotizacion.montoCentavos, comprobanteUrl: comprobanteUrl.trim() }]
    const previo = intento.current
    const mismo = previo?.nota === nota && JSON.stringify(previo.medios) === JSON.stringify(medios)
      && JSON.stringify(previo.cotizacion) === JSON.stringify(cotizacion)
    const solicitudId = mismo ? previo.solicitudId : Array.from(
      crypto.getRandomValues(new Uint8Array(16)), (n) => n.toString(16).padStart(2, '0'),
    ).join('')
    const datos = { solicitudId, nota, medios, cotizacion }
    intento.current = datos
    enviando.current = true
    setProcesando(true)
    setError('')
    try {
      const { cobro } = await registrarPrecancelacion(credito.id, datos)
      onCobroRegistrado(cobro)
    } catch (causa) {
      setError(`${mensajeError(causa)} Si no sabés si se registró, reintentá sin cambiar los datos o revisá el historial antes de recalcular.`)
    } finally {
      enviando.current = false
      setProcesando(false)
    }
  }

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
        {cargando && <p role="status" className="mt-4 text-sm text-slate-600">Calculando precancelación…</p>}
        {cotizacion && (
          <form className="mt-4 space-y-4" onSubmit={(event) => { event.preventDefault(); void confirmar() }}>
            <div className="space-y-1 rounded-xl border border-slate-200 bg-slate-50 p-3 text-sm">
              <p>Cuota a cancelar: <strong>{etiquetaCuota(cotizacion.cuotaDestinoRef)}</strong> · vence {fmtDate(cotizacion.vencimientoDestino)}</p>
              <p>Cuota actual: <strong>{etiquetaCuota(cotizacion.cuotaActualRef)} · {fmtCentavos(cotizacion.cuotaActualCentavos)}</strong></p>
              <p>Cuotas futuras pendientes: <strong>{cotizacion.cuotasPendientes}</strong></p>
              <p>Tasa efectiva anual del plan: <strong>{Number(cotizacion.tasaAnualPct).toLocaleString('es-AR', { maximumFractionDigits: 8 })} %</strong></p>
              <p>Ahorro estimado: <strong>{fmtCentavos(cotizacion.ahorroCentavos)}</strong></p>
              <p>Importe a pagar: <strong>{fmtCentavos(cotizacion.montoCentavos)}</strong></p>
            </div>
            <p className="text-xs text-slate-600">Se cancela únicamente la última cuota pendiente. El ahorro compara el pago con la cuota actual y supone que su valor no cambia. El saldo a favor existente no se aplica.</p>
            <fieldset disabled={procesando} className="space-y-3">
              <label className="block text-xs font-semibold text-slate-700">Medio de pago
                <select className={campoCobro} value={medio} onChange={(e) => setMedio(e.target.value as MedioCobro)}>
                  {Object.entries(MEDIOS_COBRO).map(([id, nombreMedio]) => <option key={id} value={id}>{nombreMedio}</option>)}
                </select>
              </label>
              <label className="block text-xs font-semibold text-slate-700">Enlace al comprobante (opcional)
                <input className={campoCobro} type="url" maxLength={2048} value={comprobanteUrl} onChange={(e) => setComprobanteUrl(e.target.value)} />
              </label>
              <label className="block text-xs font-semibold text-slate-700">Nota / Comentario (opcional)
                <input className={campoCobro} maxLength={500} value={nota} onChange={(e) => setNota(e.target.value)} />
              </label>
            </fieldset>
            <div className="flex justify-end gap-2">
              <button type="button" disabled={procesando} onClick={onClose} className="rounded-xl px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100">Cancelar</button>
              <button type="submit" disabled={procesando} className="rounded-xl bg-emerald-600 px-5 py-2 text-xs font-semibold text-white disabled:opacity-50">
                {procesando ? 'Confirmando…' : 'Confirmar precancelación'}
              </button>
            </div>
          </form>
        )}
        {error && <div className="mt-4 space-y-2">
          <p role="alert" className="text-sm text-rose-700">{error}</p>
          <button type="button" disabled={procesando} className="text-sm font-semibold text-brand-700 underline" onClick={() => setRevision((n) => n + 1)}>
            Volver a calcular
          </button>
        </div>}
      </div>
    </div>
  )
}
