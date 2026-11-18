import { useState } from 'react'
import { Badge, Button, Card, CardHeader, inputClass } from './ui'
import { solicitarApi } from '../lib/api'
import { fmtPct, fmtPeriodo } from '../lib/format'

interface SerieIndec {
  anio: number
  indices: {
    periodo: string
    variacionPct: number
    estado: 'provisorio' | 'observado' | 'sin_marca'
    observaciones: string | null
  }[]
}

const ESTADOS: Record<SerieIndec['indices'][number]['estado'], string> = {
  provisorio: 'Provisorio',
  observado: 'Con observaciones',
  sin_marca: 'Sin marca de provisorio',
}

export function ConsultaICC() {
  const [anio, setAnio] = useState(() => new Intl.DateTimeFormat('es-AR', {
    year: 'numeric', timeZone: 'America/Argentina/Buenos_Aires',
  }).format(new Date()))
  const [cargando, setCargando] = useState(false)
  const [error, setError] = useState('')
  const [serie, setSerie] = useState<SerieIndec | null>(null)

  const consultar = async () => {
    setCargando(true)
    setError('')
    setSerie(null)
    try {
      setSerie(await solicitarApi<SerieIndec>(`/icc/indec?${new URLSearchParams({ anio })}`))
    } catch (causa) {
      setError(causa instanceof Error ? causa.message : 'No se pudo consultar la serie oficial.')
    } finally {
      setCargando(false)
    }
  }

  return (
    <Card className="mb-5">
      <CardHeader title="Consultar ICC del INDEC" subtitle="Gran Buenos Aires · Nivel general · Variación respecto del mes anterior" />
      <div className="space-y-3 px-5 pb-5">
        <form className="flex flex-wrap items-end gap-3" onSubmit={(evento) => { evento.preventDefault(); void consultar() }}>
          <label className="text-sm font-medium text-slate-700">
            Año
            <input className={`${inputClass} mt-1 block w-28`} type="number" value={anio}
              onChange={(e) => setAnio(e.target.value)} min={1900} max={2099} required disabled={cargando} />
          </label>
          <Button type="submit" disabled={cargando}>{cargando ? 'Consultando…' : 'Consultar INDEC'}</Button>
        </form>
        <p className="text-xs text-slate-600">Solo lectura. No se guardan índices ni se recalculan cuotas.</p>
        {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
        {serie && (!serie.indices.length ? (
          <p role="status" className="text-sm text-slate-600">No hay variaciones mensuales disponibles para {serie.anio}.</p>
        ) : (
          <div className="overflow-x-auto">
            <p className="text-xs text-slate-600">
              El proveedor puede marcar varios meses como provisorios. Que un mes no tenga esa marca
              no confirma que sea definitivo.
            </p>
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 text-xs text-slate-600">
                <tr>
                  <th scope="col" className="py-2 pr-3">Período</th>
                  <th scope="col" className="py-2 pr-3">Variación mensual</th>
                  <th scope="col" className="py-2">Estado informado</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {serie.indices.map((indice) => (
                  <tr key={indice.periodo}>
                    <th scope="row" className="py-2 pr-3 font-medium">{fmtPeriodo(indice.periodo)}</th>
                    <td className="py-2 pr-3 tabular-nums">{fmtPct(indice.variacionPct / 100, 1)}</td>
                    <td className="py-2">
                      <Badge>{ESTADOS[indice.estado]}</Badge>
                      {indice.estado === 'observado' && <span className="ml-2 text-xs text-slate-600">{indice.observaciones}</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
      </div>
    </Card>
  )
}
