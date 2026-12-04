import { useEffect, useState, type FormEvent } from 'react'
import { Alert, LoadingState } from './Feedback'
import { InfoHelp } from './InfoHelp'
import { Select } from './Select'
import { Badge, Button, Card, CardHeader, inputClass } from './ui'
import {
  etiquetaCuota, fmtCentavos, mensajeError, obtenerSeguimientoMora, registrarDecisionPunitorio, registrarSeguimientoMora,
  type CuotaCobranza, type EstadoMora, type EstadoSeguimiento, type SeguimientoMora as DatosSeguimiento,
} from '../lib/cobranzas'
import { fmtDate } from '../lib/format'

const estados: Record<EstadoMora, string> = {
  sin_seguimiento: 'Sin seguimiento',
  sin_contacto: 'Sin contacto',
  en_contacto: 'En contacto',
  negociacion: 'En negociación',
  incumplimiento: 'Incumplimiento de acuerdo',
}
const formatoFecha = new Intl.DateTimeFormat('es-AR', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'America/Argentina/Buenos_Aires',
})

export function SeguimientoMora({ creditoId, cuotas, onDecision }: { creditoId: number; cuotas: CuotaCobranza[]; onDecision: () => void }) {
  const [datos, setDatos] = useState<DatosSeguimiento | null>(null)
  const [revision, setRevision] = useState(0)
  const [errorLista, setErrorLista] = useState('')
  const [errorGuardar, setErrorGuardar] = useState('')
  const [confirmacion, setConfirmacion] = useState('')
  const [guardando, setGuardando] = useState(false)
  const [estado, setEstado] = useState<EstadoSeguimiento>('sin_contacto')
  const [detalle, setDetalle] = useState('')
  const [ref, setRef] = useState('')
  const [motivo, setMotivo] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    obtenerSeguimientoMora(creditoId, controller.signal).then((resultado) => {
      if (!controller.signal.aborted) setDatos(resultado)
    }).catch((causa: unknown) => {
      if (!controller.signal.aborted) setErrorLista(mensajeError(causa))
    })
    return () => controller.abort()
  }, [creditoId, revision])

  const recargar = () => {
    setDatos(null)
    setErrorLista('')
    setRevision((n) => n + 1)
  }
  const guardarEstado = async (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault()
    if (!datos || guardando) return
    setGuardando(true)
    setErrorGuardar('')
    setConfirmacion('')
    try {
      await registrarSeguimientoMora(creditoId, { estado, estadoAnterior: datos.estado, detalle })
      setDetalle('')
      setConfirmacion('Seguimiento registrado.')
      recargar()
    } catch (causa) {
      setErrorGuardar(mensajeError(causa))
    } finally {
      setGuardando(false)
    }
  }
  const guardarDecision = async (habilitado: boolean) => {
    if (!datos || guardando || !ref) return
    const anterior = datos.punitorios[ref] ?? false
    setGuardando(true)
    setErrorGuardar('')
    setConfirmacion('')
    try {
      await registrarDecisionPunitorio(creditoId, ref, { habilitado, estadoAnterior: anterior, detalle: motivo })
      setMotivo('')
      setRef('')
      setConfirmacion('Decisión sobre punitorios registrada.')
      recargar()
      onDecision()
    } catch (causa) {
      setErrorGuardar(mensajeError(causa))
    } finally {
      setGuardando(false)
    }
  }

  const elegibles = cuotas.filter((cuota) =>
    !cuota.ref.startsWith('A-') && (cuota.saldoCentavos > 0 || datos?.punitorios[cuota.ref]))
  const cuotaSeleccionada = cuotas.find((cuota) => cuota.ref === ref)

  return (
    <Card>
      <CardHeader title="Seguimiento de mora" subtitle="Registro manual por crédito y decisiones de punitorios por cuota." />
      <div className="space-y-5 px-5 pb-5">
        {errorLista ? (
          <div><Alert message={errorLista} />
            <Button size="sm" onClick={recargar}>Volver a cargar</Button></div>
        ) : !datos ? (
          <LoadingState text="Cargando seguimiento…" />
        ) : (
          <div className="content-enter space-y-5">
            <p className="text-sm text-slate-700">Estado registrado: <Badge>{estados[datos.estado]}</Badge></p>
            <form className="space-y-3" onSubmit={(evento) => { void guardarEstado(evento) }}>
              <fieldset disabled={guardando} className="space-y-3">
                <label className="block text-sm font-medium text-slate-700">Estado de seguimiento
                  <Select aria-label="Estado de seguimiento" className={`${inputClass} mt-1`} value={estado}
                    onChange={(e) => setEstado(e.target.value as EstadoSeguimiento)}>
                    <option value="sin_contacto">Sin contacto</option>
                    <option value="en_contacto">En contacto</option>
                    <option value="negociacion">En negociación</option>
                    <option value="incumplimiento">Incumplimiento de acuerdo</option>
                  </Select>
                </label>
                <label className="block text-sm font-medium text-slate-700">Detalle del seguimiento
                  <textarea className={`${inputClass} mt-1 block w-full`} required rows={2} maxLength={1000}
                    value={detalle} onChange={(e) => setDetalle(e.target.value)} />
                </label>
                <Button type="submit" loading={guardando} disabled={!detalle.trim()}>Registrar seguimiento</Button>
              </fieldset>
            </form>

            <div className="space-y-3 border-t border-slate-100 pt-4">
              <div className="flex items-center gap-1"><h3 className="text-sm font-semibold text-slate-900">Decisión sobre punitorios por cuota</h3>
                <InfoHelp title="Cómo se calculan los punitorios">Los anticipos no generan punitorios. En las cuotas financiadas, al habilitar se fija la tasa vigente y se calculan punitorios desde el día siguiente al vencimiento. Al desactivar, lo acumulado se conserva; al reactivar se cobran también los días intermedios.</InfoHelp>
              </div>
              {elegibles.length === 0 ? <p className="text-sm text-slate-600">No hay cuotas financiadas con saldo pendiente ni punitorios habilitados.</p> : (
                <form className="space-y-3" onSubmit={(evento) => {
                  evento.preventDefault()
                  void guardarDecision(cuotaSeleccionada?.punitorios?.requiereConfirmacion ? true : !(datos.punitorios[ref] ?? false))
                }}>
                  <fieldset disabled={guardando} className="space-y-3">
                    <label className="block text-sm font-medium text-slate-700">Cuota
                      <Select aria-label="Cuota" className={`${inputClass} mt-1`} required value={ref} onChange={(e) => setRef(e.target.value)}>
                        <option value="">Seleccionar cuota</option>
                        {elegibles.map((cuota) => <option key={cuota.ref} value={cuota.ref}>
                          {etiquetaCuota(cuota.ref)} · {fmtDate(cuota.vencimiento)} · {cuota.punitorios?.requiereConfirmacion ? 'Confirmación pendiente' : datos.punitorios[cuota.ref] ? 'Habilitados' : 'Desactivados'}
                        </option>)}
                      </Select>
                    </label>
                    {cuotaSeleccionada?.punitorios?.requiereConfirmacion && <p className="text-xs text-amber-700">
                      La decisión anterior solo era informativa. Confirmá para activar el cálculo con la tasa vigente.
                    </p>}
                    {cuotaSeleccionada?.punitorios && !cuotaSeleccionada.punitorios.requiereConfirmacion && <p className="text-xs text-slate-600">
                      Punitorios pendientes: {fmtCentavos(cuotaSeleccionada.punitorios.saldoCentavos)}
                      {cuotaSeleccionada.punitorios.tasaAnualPct && ` · Tasa anual: ${Number(cuotaSeleccionada.punitorios.tasaAnualPct).toLocaleString('es-AR')} %`}
                      {cuotaSeleccionada.punitorios.esperandoICC && ' · Esperando importe fijado con ICC'}
                    </p>}
                    <label className="block text-sm font-medium text-slate-700">Motivo de la decisión
                      <textarea className={`${inputClass} mt-1 block w-full`} required rows={2} maxLength={1000}
                        value={motivo} onChange={(e) => setMotivo(e.target.value)} />
                    </label>
                    <Button type="submit" loading={guardando} disabled={!ref || !motivo.trim()}>
                      {cuotaSeleccionada?.punitorios?.requiereConfirmacion ? 'Confirmar cálculo'
                        : ref && datos.punitorios[ref] ? 'Desactivar punitorios' : 'Habilitar punitorios'}
                    </Button>
                    {cuotaSeleccionada?.punitorios?.requiereConfirmacion && <Button variant="outline"
                      disabled={!motivo.trim()} onClick={() => { void guardarDecision(false) }}>
                      Desactivar decisión anterior
                    </Button>}
                  </fieldset>
                </form>
              )}
            </div>
            {errorGuardar && <div><Alert message={errorGuardar} />
              <Button size="sm" variant="outline" onClick={recargar}>Actualizar seguimiento</Button></div>}
            <Alert message={confirmacion} tone="success" />

            <div className="space-y-3 border-t border-slate-100 pt-4">
              <h3 className="text-sm font-semibold text-slate-900">Historial de seguimiento</h3>
              {datos.historial.length === 0 ? <p className="text-sm text-slate-600">Sin registros.</p> :
                <ol className="space-y-2">{datos.historial.map((item, index) => (
                  <li key={`${item.fecha}-${index}`} className="rounded-lg border border-slate-200 p-3 text-sm">
                    <Badge>{estados[item.estado]}</Badge> <strong>{item.autor.nombre}</strong> · {formatoFecha.format(new Date(item.fecha))}
                    <p className="mt-1 whitespace-pre-wrap break-words">{item.detalle}</p>
                  </li>
                ))}</ol>}
              <h3 className="text-sm font-semibold text-slate-900">Historial de decisiones por cuota</h3>
              {datos.historialPunitorios.length === 0 ? <p className="text-sm text-slate-600">Sin decisiones registradas.</p> :
                <ol className="space-y-2">{datos.historialPunitorios.map((item, index) => (
                  <li key={`${item.fecha}-${index}`} className="rounded-lg border border-slate-200 p-3 text-sm">
                    <Badge>{etiquetaCuota(item.cuotaRef)} · {item.habilitado
                      ? item.tasaAnualPct === null ? 'Habilitados solo como registro' : 'Habilitados'
                      : 'Desactivados'}</Badge>
                    {' '}<strong>{item.autor.nombre}</strong> · {formatoFecha.format(new Date(item.fecha))}
                    {item.tasaAnualPct && ` · Tasa anual: ${Number(item.tasaAnualPct).toLocaleString('es-AR')} %`}
                    <p className="mt-1 whitespace-pre-wrap break-words">{item.detalle}</p>
                  </li>
                ))}</ol>}
            </div>
          </div>
        )}
      </div>
    </Card>
  )
}
