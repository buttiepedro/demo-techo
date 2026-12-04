import { useEffect, useState } from 'react'
import { Alert, LoadingState } from './Feedback'
import { InfoHelp } from './InfoHelp'
import { AlertCircle, CheckCircle2 } from 'lucide-react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Badge, Button, Card, CardHeader, inputClass } from './ui'
import { solicitarApi } from '../lib/api'
import { addMonthsPeriodo, fmtPeriodo } from '../lib/format'

interface Indice {
  periodo: string
  variacionPct: number
  estado: 'provisorio' | 'definitivo'
  provisorioIndec: boolean
  observaciones: string | null
}

interface EstadoActualizacion {
  fecha: string
  resultado: 'ok' | 'error'
  detalle: string
  origen: 'manual' | 'programada'
}

interface Historial {
  anio: number | null
  indices: (Indice & { actualizado: string })[]
  revisiones: (Omit<Indice, 'provisorioIndec'> & { fecha: string })[]
  ultimaActualizacion: EstadoActualizacion | null
  ultimaProgramada: EstadoActualizacion | null
}

function serieParaGrafico(indices: Indice[]) {
  const ordenados = [...indices].sort((a, b) => a.periodo.localeCompare(b.periodo))
  const puntos: (Indice | null)[] = []
  for (const indice of ordenados) {
    const anterior = puntos[puntos.length - 1]
    if (anterior && addMonthsPeriodo(anterior.periodo, 1) !== indice.periodo) puntos.push(null)
    puntos.push(indice)
  }
  return puntos.map((indice, posicion) => ({
    periodo: indice?.periodo ?? '',
    valor: indice?.variacionPct ?? null,
    estado: indice?.estado ?? null,
    provisorioIndec: indice?.provisorioIndec ?? false,
    definitivo: indice?.estado === 'definitivo' ? indice.variacionPct : null,
    provisorio: indice && (indice.estado === 'provisorio'
      || puntos[posicion - 1]?.estado === 'provisorio'
      || puntos[posicion + 1]?.estado === 'provisorio') ? indice.variacionPct : null,
  }))
}

export function ConsultaICC() {
  const [anio, setAnio] = useState(() => new Intl.DateTimeFormat('es-AR', {
    year: 'numeric', timeZone: 'America/Argentina/Buenos_Aires',
  }).format(new Date()))
  const [cargando, setCargando] = useState(false)
  const [error, setError] = useState('')
  const [mensaje, setMensaje] = useState('')
  const [historial, setHistorial] = useState<Historial | null>(null)
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    solicitarApi<Historial>('/icc/historial', { signal: controller.signal })
      .then((datos) => { if (!controller.signal.aborted) setHistorial(datos) })
      .catch((causa: unknown) => {
        if (!controller.signal.aborted) setError(causa instanceof Error ? causa.message : 'No se pudo cargar el historial.')
      })
    return () => controller.abort()
  }, [revision])

  const actualizar = async () => {
    setCargando(true)
    setError('')
    setMensaje('')
    try {
      const resultado = await solicitarApi<{ cambios: number }>('/icc/sincronizar', {
        method: 'POST', body: JSON.stringify({ anio: Number(anio) }),
      })
      setMensaje(`Actualización completada: ${resultado.cambios} períodos nuevos o revisados.`)
    } catch (causa) {
      setError(causa instanceof Error ? causa.message : 'No se pudo actualizar el ICC.')
    } finally {
      setRevision((n) => n + 1)
      setCargando(false)
    }
  }

  const fecha = (valor: string) => new Intl.DateTimeFormat('es-AR', {
    dateStyle: 'short', timeStyle: 'short', timeZone: 'America/Argentina/Buenos_Aires',
  }).format(new Date(valor.endsWith('Z') || /[+-]\d\d:\d\d$/.test(valor) ? valor : `${valor}Z`))
  const porcentaje = (valor: number) => `${new Intl.NumberFormat('es-AR', {
    minimumFractionDigits: 1, maximumFractionDigits: 10,
  }).format(valor)}%`

  return (
    <Card className="mb-5">
      <CardHeader title="ICC del INDEC guardado" subtitle="Gran Buenos Aires · Nivel general · Variación mensual" />
      <div className="space-y-3 px-5 pb-5">
        <form className="flex flex-wrap items-end gap-3" onSubmit={(evento) => { evento.preventDefault(); void actualizar() }}>
          <label className="text-sm font-medium text-slate-700">
            Año a actualizar
            <input className={`${inputClass} mt-1 block w-28`} type="number" value={anio}
              onChange={(e) => { setAnio(e.target.value); setError(''); setMensaje('') }}
              min={1900} max={2099} required disabled={cargando} />
          </label>
          <Button type="submit" loading={cargando}>{cargando ? 'Actualizando…' : 'Actualizar desde INDEC'}</Button>
        </form>
        <div className="flex items-center gap-1 text-xs text-slate-500">Actualización y fijación de cuotas<InfoHelp title="Cómo se actualiza el ICC y se fija cada cuota">
          Actualización diaria a las 00:00 de Argentina; al arrancar se recupera una ejecución pendiente.
          TECHO considera definitivos los índices de dos o más meses atrás, aunque INDEC los marque como provisorios.
          Los datos sin marca provisoria también se consideran definitivos; no se vuelven a consultar.
          La cuota se fija cuando se obtiene el ICC publicado de dos meses antes de su vencimiento;
          una revisión posterior no modifica un importe ya fijado.
        </InfoHelp></div>
        {error && <Alert message={error}><p className="mt-1">Se conservan los datos guardados.</p></Alert>}
        <Alert message={mensaje} tone="success" />
        {!historial && !error && <LoadingState text="Cargando índices guardados…" />}
        {historial?.ultimaActualizacion && (
          historial.ultimaActualizacion.resultado === 'error' ? <Alert inline message={`Última actualización ${historial.ultimaActualizacion.origen}: ${fecha(historial.ultimaActualizacion.fecha)} · ${historial.ultimaActualizacion.detalle}`} /> : <p className="text-xs text-slate-600">
            Última actualización {historial.ultimaActualizacion.origen}: {fecha(historial.ultimaActualizacion.fecha)} · {historial.ultimaActualizacion.detalle}
          </p>
        )}
        {historial?.ultimaProgramada && historial.ultimaProgramada.resultado === 'error'
          && historial.ultimaActualizacion?.origen !== 'programada' && (
          <Alert inline message={`Última ejecución programada fallida: ${fecha(historial.ultimaProgramada.fecha)} · ${historial.ultimaProgramada.detalle}`} />
        )}
        {historial && (!historial.indices.length ? (
          <p className="content-enter text-sm text-slate-600">No hay índices guardados. Actualizá un año desde INDEC para consultarlos.</p>
        ) : (
          <>
            <section aria-label="Evolución del ICC" className="content-enter">
              <h3 className="mt-4 text-base font-semibold text-slate-900">Evolución del ICC</h3>
              <p className="text-xs text-slate-500">Variación mensual (%) · azul: definitivo · naranja punteado: provisorio</p>
              <div className="h-72 py-4">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={serieParaGrafico(historial.indices)}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e2e8f0" />
                    <XAxis dataKey="periodo" tickLine={false} axisLine={false} fontSize={11} stroke="#94a3b8"
                      tickFormatter={(periodo: string) => periodo ? `${fmtPeriodo(periodo).slice(0, 3)} ${periodo.slice(2, 4)}` : '…'} />
                    <YAxis tickFormatter={(valor: number) => porcentaje(valor)} tickLine={false} axisLine={false}
                      fontSize={11} stroke="#94a3b8" width={52} domain={['auto', 'auto']} />
                    <Tooltip
                      content={({ active, payload }) => {
                        const punto = payload?.[0]?.payload
                        if (!active || !punto || punto.valor === null) return null
                        return (
                          <div className="rounded-xl border border-slate-200 bg-white p-3 text-xs shadow-sm">
                            <p className="font-medium">{fmtPeriodo(punto.periodo)}</p>
                            <p>{porcentaje(punto.valor)} · {punto.estado === 'provisorio' ? 'Provisorio' : 'Definitivo'}</p>
                            {punto.provisorioIndec && <p>INDEC: dato provisorio</p>}
                          </div>
                        )
                      }}
                    />
                    <Line dataKey="definitivo" type="monotone" stroke="#3563eb" strokeWidth={2.5}
                      dot={false} activeDot={false} isAnimationActive={false} />
                    <Line dataKey="provisorio" type="monotone" stroke="#d97706" strokeWidth={2.5}
                      strokeDasharray="5 3" dot={false} activeDot={false} isAnimationActive={false} />
                    <Line dataKey="valor" type="monotone" stroke="transparent" isAnimationActive={false}
                      dot={({ cx, cy, payload }) => payload.valor === null ? <g /> : (
                        <circle key={payload.periodo} cx={cx} cy={cy} r={3}
                          fill={payload.estado === 'provisorio' ? '#d97706' : '#3563eb'} />
                      )}
                      activeDot={{ r: 5 }} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </section>
            <div className="content-enter">
              <h3 className="mt-4 text-base font-semibold text-slate-900">Histórico de índices del INDEC</h3>
              <p className="text-xs text-slate-500">{historial.indices.length} períodos guardados</p>
              <ul className="mt-2 grid grid-cols-1 gap-x-8 gap-y-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
                {historial.indices.map((indice) => (
                  <li key={indice.periodo} className="flex items-center justify-between gap-2 rounded-lg px-3 py-2">
                    <div>
                      <div className="text-sm font-medium text-slate-700">{fmtPeriodo(indice.periodo)}</div>
                      <div className="text-lg font-bold tabular-nums text-slate-900">{porcentaje(indice.variacionPct)}</div>
                      {indice.observaciones && <div className="text-xs text-slate-500">{indice.observaciones}</div>}
                      {indice.provisorioIndec && indice.estado === 'definitivo'
                        && <div className="text-xs text-slate-500">INDEC lo marca provisorio</div>}
                    </div>
                    {indice.estado === 'definitivo' ? (
                      <Badge tone="bg-emerald-50 text-emerald-700 ring-emerald-200">
                        <CheckCircle2 className="h-3 w-3" /> Definitivo
                      </Badge>
                    ) : (
                      <Badge tone="bg-amber-50 text-amber-700 ring-amber-200">
                        <AlertCircle className="h-3 w-3" /> Provisorio
                      </Badge>
                    )}
                  </li>
                ))}
              </ul>
            </div>
            <details className="content-enter">
              <summary className="cursor-pointer text-sm font-medium text-brand-700">Historial de revisiones ({historial.revisiones.length})</summary>
              <ul className="mt-2 space-y-1 text-xs text-slate-600">
                {historial.revisiones.map((r, i) => <li key={`${r.periodo}-${r.fecha}-${i}`}>
                  {fmtPeriodo(r.periodo)} · {porcentaje(r.variacionPct)} · {r.estado} · {fecha(r.fecha)}
                  {r.observaciones ? ` · ${r.observaciones}` : ''}
                </li>)}
              </ul>
            </details>
          </>
        ))}
      </div>
    </Card>
  )
}
