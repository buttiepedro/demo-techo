import { useEffect, useState, type FormEvent } from 'react'
import { Badge, Button, Card, CardHeader, inputClass } from './ui'
import { listarBitacora, mensajeError, registrarEntradaBitacora, type EntradaBitacora } from '../lib/cobranzas'
import { fmtDate } from '../lib/format'

const formatoFecha = new Intl.DateTimeFormat('es-AR', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'America/Argentina/Buenos_Aires',
})

export function BitacoraCobranza({ creditoId }: { creditoId: number }) {
  const [entradas, setEntradas] = useState<EntradaBitacora[] | null>(null)
  const [revision, setRevision] = useState(0)
  const [errorLista, setErrorLista] = useState('')
  const [errorGuardar, setErrorGuardar] = useState('')
  const [confirmacion, setConfirmacion] = useState('')
  const [guardando, setGuardando] = useState(false)
  const [tipo, setTipo] = useState<'nota' | 'promesa'>('nota')
  const [texto, setTexto] = useState('')
  const [fecha, setFecha] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    listarBitacora(creditoId, controller.signal).then(({ entradas }) => {
      if (!controller.signal.aborted) setEntradas(entradas)
    }).catch((causa: unknown) => {
      if (!controller.signal.aborted) setErrorLista(mensajeError(causa))
    })
    return () => controller.abort()
  }, [creditoId, revision])

  const guardar = async (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault()
    if (guardando || entradas === null) return
    setErrorGuardar('')
    setConfirmacion('')
    setGuardando(true)
    try {
      const { entrada } = await registrarEntradaBitacora(creditoId, tipo === 'promesa'
        ? { tipo, texto, fechaPrometida: fecha }
        : { tipo, texto, fechaPrometida: null })
      setEntradas((anteriores) => [entrada, ...(anteriores ?? [])])
      setTipo('nota')
      setTexto('')
      setFecha('')
      setConfirmacion(entrada.tipo === 'promesa' ? 'Promesa de pago registrada.' : 'Nota guardada.')
    } catch (causa) {
      setErrorGuardar(mensajeError(causa))
    } finally {
      setGuardando(false)
    }
  }

  return (
    <Card>
      <CardHeader title="Bitácora de cobranza" subtitle="Registrá contactos, acuerdos y promesas de pago. No modifica cuotas ni saldos." />
      <div className="space-y-4 px-5 pb-5">
        {errorLista ? (
          <div className="space-y-2">
            <p role="alert" className="text-sm text-rose-700">{errorLista}</p>
            <Button size="sm" onClick={() => { setErrorLista(''); setRevision((n) => n + 1) }}>Volver a cargar</Button>
          </div>
        ) : entradas === null ? (
          <p role="status" className="text-sm text-slate-600">Cargando bitácora…</p>
        ) : (
          <>
            <form className="space-y-3" onSubmit={(evento) => { void guardar(evento) }}>
              <fieldset disabled={guardando} className="space-y-3">
                <div className="flex flex-wrap gap-3">
                  <label className="text-sm font-medium text-slate-700">
                    Tipo de entrada
                    <select className={`${inputClass} mt-1 block`} value={tipo}
                      onChange={(e) => setTipo(e.target.value === 'promesa' ? 'promesa' : 'nota')}>
                      <option value="nota">Nota</option>
                      <option value="promesa">Promesa de pago</option>
                    </select>
                  </label>
                  {tipo === 'promesa' && (
                    <label className="text-sm font-medium text-slate-700">
                      Fecha prometida
                      <input className={`${inputClass} mt-1 block`} type="date" required value={fecha}
                        onChange={(e) => setFecha(e.target.value)} />
                    </label>
                  )}
                </div>
                <label className="block text-sm font-medium text-slate-700">
                  Detalle
                  <textarea className={`${inputClass} mt-1 block w-full`} required rows={3} maxLength={1000}
                    value={texto} onChange={(e) => setTexto(e.target.value)} />
                </label>
                <Button type="submit" disabled={guardando || !texto.trim()}>
                  {guardando ? 'Guardando…' : 'Guardar entrada'}
                </Button>
              </fieldset>
              {errorGuardar && <p role="alert" className="text-sm text-rose-700">{errorGuardar}</p>}
              {confirmacion && <p role="status" className="text-sm text-emerald-700">{confirmacion}</p>}
            </form>

            <div className="space-y-3 border-t border-slate-100 pt-4">
              <h3 className="text-sm font-semibold text-slate-900">Historial de seguimiento</h3>
              {entradas.length === 0 ? (
                <p className="text-sm text-slate-600">Todavía no hay entradas en la bitácora.</p>
              ) : (
                <ol className="space-y-3">
                  {entradas.map((entrada) => (
                    <li key={entrada.id} className="rounded-lg border border-slate-200 p-3 text-sm">
                      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                        <Badge>{entrada.tipo === 'promesa' ? 'Promesa de pago' : 'Nota'}</Badge>
                        <strong className="text-slate-800">{entrada.autor.nombre}</strong>
                        <time className="text-slate-600" dateTime={entrada.fecha}>
                          {formatoFecha.format(new Date(entrada.fecha))}
                        </time>
                      </div>
                      {entrada.fechaPrometida && (
                        <p className="mt-2 text-slate-700">Fecha prometida: {fmtDate(entrada.fechaPrometida)}</p>
                      )}
                      <p className="mt-2 whitespace-pre-wrap break-words text-slate-800">{entrada.texto}</p>
                    </li>
                  ))}
                </ol>
              )}
            </div>
          </>
        )}
      </div>
    </Card>
  )
}
