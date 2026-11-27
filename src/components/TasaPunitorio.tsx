import { useEffect, useState, type FormEvent } from 'react'
import { solicitarApi } from '../lib/api'
import { fmtDate } from '../lib/format'
import { Button, Card, CardHeader, inputClass } from './ui'

interface Tasa {
  id: number
  tasaAnualPct: string
  vigenciaDesde: string
  autor: { id: number; nombre: string }
  fechaRegistro: string
}

interface HistorialTasas {
  tasas: Tasa[]
  vigente: Tasa | null
}

const porcentaje = (valor: string) => `${new Intl.NumberFormat('es-AR', {
  maximumFractionDigits: 4,
}).format(Number(valor))} %`

const fechaRegistro = (valor: string) => new Intl.DateTimeFormat('es-AR', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'America/Argentina/Buenos_Aires',
}).format(new Date(valor))

export function TasaPunitorio() {
  const [historial, setHistorial] = useState<HistorialTasas | null>(null)
  const [revision, setRevision] = useState(0)
  const [tasa, setTasa] = useState('')
  const [vigencia, setVigencia] = useState('')
  const [cargando, setCargando] = useState(false)
  const [guardando, setGuardando] = useState(false)
  const [errorLista, setErrorLista] = useState('')
  const [errorGuardar, setErrorGuardar] = useState('')
  const [mensaje, setMensaje] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    setCargando(true)
    setErrorLista('')
    solicitarApi<HistorialTasas>('/icc/tasas-punitorio', { signal: controller.signal })
      .then((datos) => { if (!controller.signal.aborted) setHistorial(datos) })
      .catch((causa: unknown) => {
        if (!controller.signal.aborted) setErrorLista(causa instanceof Error ? causa.message : 'No se pudo cargar el historial.')
      })
      .finally(() => { if (!controller.signal.aborted) setCargando(false) })
    return () => controller.abort()
  }, [revision])

  const guardar = async (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault()
    if (guardando) return
    setGuardando(true)
    setErrorGuardar('')
    setMensaje('')
    try {
      await solicitarApi<{ tasa: Tasa }>('/icc/tasas-punitorio', {
        method: 'POST', body: JSON.stringify({ tasaAnualPct: tasa.replace(',', '.'), vigenciaDesde: vigencia }),
      })
      setTasa('')
      setVigencia('')
      setMensaje('Tasa registrada.')
      setRevision((n) => n + 1)
    } catch (causa) {
      setErrorGuardar(causa instanceof Error ? causa.message : 'No se pudo registrar la tasa.')
    } finally {
      setGuardando(false)
    }
  }

  return (
    <Card>
      <CardHeader title="Tasa anual de punitorios" subtitle="Carga manual independiente del ICC" />
      <div className="space-y-4 px-5 pb-5 pt-4">
        <p className="text-sm text-slate-600">
          Registrá la tasa informada para el Banco Nación. Cargarla no activa punitorios por sí solo ni cambia la tasa de decisiones anteriores.
        </p>
        {cargando && <p role="status" className="text-sm text-slate-600">Cargando tasas…</p>}
        {errorLista && <div>
          <p role="alert" className="text-sm text-rose-700">{errorLista}</p>
          <Button size="sm" variant="outline" onClick={() => setRevision((n) => n + 1)}>Volver a cargar</Button>
        </div>}
        {historial && !errorLista && <p className="text-sm text-slate-700">
          Tasa vigente hoy: <strong>{historial.vigente
            ? `${porcentaje(historial.vigente.tasaAnualPct)} desde ${fmtDate(historial.vigente.vigenciaDesde)}`
            : 'No hay una tasa vigente registrada.'}</strong>
        </p>}
        <form className="flex flex-wrap items-end gap-3" onSubmit={(evento) => { void guardar(evento) }}>
          <label className="text-sm font-medium text-slate-700">
            Tasa anual (%)
            <input className={`${inputClass} mt-1 block w-36`} type="text" inputMode="decimal" required
              pattern="[0-9]{1,4}([.,][0-9]{1,4})?" maxLength={9} placeholder="Ej.: 33,25"
              title="Hasta 4 cifras enteras y 4 decimales" value={tasa}
              onChange={(e) => setTasa(e.target.value)} disabled={guardando} />
          </label>
          <label className="text-sm font-medium text-slate-700">
            Vigente desde
            <input className={`${inputClass} mt-1 block`} type="date" required value={vigencia}
              onChange={(e) => setVigencia(e.target.value)} disabled={guardando} />
          </label>
          <Button type="submit" disabled={guardando}>{guardando ? 'Registrando…' : 'Registrar tasa'}</Button>
        </form>
        <p className="text-xs text-slate-500">
          Si cargás otra tasa para la misma fecha, la más reciente prevalece y las anteriores permanecen en el historial.
        </p>
        {errorGuardar && <p role="alert" className="text-sm text-rose-700">{errorGuardar}</p>}
        {mensaje && <p role="status" className="text-sm text-emerald-700">{mensaje}</p>}
        {historial && !errorLista && <section>
          <h3 className="text-sm font-semibold text-slate-900">Historial de tasas</h3>
          {historial.tasas.length === 0 ? <p className="mt-2 text-sm text-slate-600">Sin tasas registradas.</p> :
            <ol className="mt-2 space-y-2">{historial.tasas.map((item) => (
              <li key={item.id} className="rounded-lg border border-slate-200 p-3 text-sm text-slate-700">
                <strong>{porcentaje(item.tasaAnualPct)}</strong> · Vigente desde {fmtDate(item.vigenciaDesde)}
                <p className="mt-1 text-xs text-slate-500">
                  Registrada por {item.autor.nombre} · {fechaRegistro(item.fechaRegistro)}
                </p>
              </li>
            ))}</ol>}
        </section>}
      </div>
    </Card>
  )
}
