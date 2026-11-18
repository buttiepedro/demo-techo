import { useRef, useState } from 'react'
import { CheckCircle2, CreditCard, X } from 'lucide-react'
import { useAuthStore } from '../store/useAuthStore'
import {
  MEDIOS_COBRO, etiquetaCuota, fmtCentavos, importeEnCentavos, mensajeError, registrarCobro,
  type CobroRegistrado, type CreditoCobranza, type MedioCobro, type NuevoCobro,
} from '../lib/cobranzas'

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
    medioInicial(credito.pendiente ? (credito.pendiente.saldoCentavos / 100).toFixed(2).replace('.', ',') : ''),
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
              <span className="font-bold text-slate-900">{fmtCentavos(credito.pendiente?.saldoCentavos ?? 0)}</span>
            </div>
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
          <p className="text-xs text-slate-600">Se aplica a las cuotas más antiguas hasta fin de mes. El excedente queda como saldo a favor.</p>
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
            {cobro.saldoFavorCentavos > 0 && (
              <div className="text-xs text-emerald-700">{fmtCentavos(cobro.saldoFavorCentavos)} guardados como saldo a favor</div>
            )}
          </li>
        ))}
      </ul>
    </>
  )
}
