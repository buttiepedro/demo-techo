import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Search, ChevronRight } from 'lucide-react'
import { PageHeader } from '../components/Layout'
import { Badge, Button, Card, ProgressBar, creditoTone } from '../components/ui'
import { ESTADO_CARTERA_LABEL, fmtCentavos, listarCartera, mensajeError, type CarteraCobranza } from '../lib/cobranzas'
import { fmtDate } from '../lib/format'
import { Alert, EmptyState, LoadingState } from '../components/Feedback'

export default function Proyectos() {
  const [cartera, setCartera] = useState<CarteraCobranza | null>(null)
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  const [q, setQ] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    listarCartera(controller.signal).then((datos) => {
      if (!controller.signal.aborted) setCartera(datos)
    }).catch((causa: unknown) => {
      if (!controller.signal.aborted) setError(mensajeError(causa))
    })
    return () => controller.abort()
  }, [revision])

  const term = q.trim().toLowerCase()
  const filtrados = (cartera?.creditos ?? []).filter((c) =>
    [c.familia, c.barrio, c.ejecutivo.nombre].some((campo) => campo?.toLowerCase().includes(term)),
  )

  return (
    <div>
      <PageHeader
        title="Proyectos"
        subtitle="Seguimiento individual de cada crédito: estado, próximas cuotas e historial."
      />

      <div className="mb-4 flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 shadow-sm">
        <Search className="h-4 w-4 text-slate-400" />
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          aria-label="Buscar créditos"
          placeholder="Buscar por familia, barrio o ejecutivo…"
          className="w-full bg-transparent text-sm text-slate-700 outline-none placeholder:text-slate-400"
        />
        {cartera && <span className="text-xs text-slate-400">{filtrados.length} créditos</span>}
      </div>

      {error ? (
        <Card className="p-5">
          <Alert message={error} />
          <Button size="sm" onClick={() => { setError(''); setRevision((n) => n + 1) }}>Volver a cargar</Button>
        </Card>
      ) : !cartera ? (
        <LoadingState text="Cargando proyectos…" />
      ) : !filtrados.length ? (
        <div className="content-enter"><EmptyState title={term ? 'No hay proyectos para esta búsqueda' : 'No hay proyectos en tu cartera'} /></div>
      ) : (
      <div className="content-enter grid gap-3 md:grid-cols-2">
        {filtrados.map((c) => {
          const avance = c.cantidadCuotas ? c.cuotasPagadas / c.cantidadCuotas : 0
          return (
            <Link key={c.id} to={`/cobranzas/${c.id}`}>
              <Card className="p-5 transition hover:border-brand-300 hover:shadow-md">
                <div className="flex items-start justify-between">
                  <div>
                    <div className="font-semibold text-slate-800">{c.familia}</div>
                    <div className="text-xs text-slate-500">{c.ejecutivo.nombre}{c.barrio && ` · ${c.barrio}`}</div>
                  </div>
                  <Badge tone={c.estado === 'sin_plan' ? undefined : creditoTone(c.estado)}>{ESTADO_CARTERA_LABEL[c.estado]}</Badge>
                </div>

                <div className="mt-4 flex items-center justify-between text-sm">
                  <div>
                    <div className="text-xs text-slate-400">Saldo pendiente</div>
                    <div className="font-semibold tabular-nums text-slate-800">
                      {fmtCentavos(c.saldoTotalCentavos)}
                    </div>
                    {c.tieneCuotasSinICC && <div className="text-xs text-amber-700">Incluye cuotas base sin ICC</div>}
                  </div>
                  <div className="text-right">
                    <div className="text-xs text-slate-400">Primera cuota impaga</div>
                    <div className="font-medium tabular-nums text-slate-700">
                      {c.proximoVencimiento ? fmtDate(c.proximoVencimiento) : '—'}
                    </div>
                  </div>
                </div>

                <div className="mt-4">
                  <div className="mb-1 flex items-center justify-between text-[11px] text-slate-400">
                    <span>{c.cuotasPagadas} de {c.cantidadCuotas} cuotas pagadas</span>
                    <span className="flex items-center gap-0.5 text-brand-600">
                      Ver detalle <ChevronRight className="h-3 w-3" />
                    </span>
                  </div>
                  <ProgressBar
                    value={avance}
                    tone={c.estado === 'mora' ? 'bad' : c.estado === 'finalizado' ? 'good' : 'brand'}
                  />
                </div>
              </Card>
            </Link>
          )
        })}
      </div>
      )}
    </div>
  )
}
