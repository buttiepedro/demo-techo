import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Search, ChevronRight, Plus } from 'lucide-react'
import { PageHeader } from '../components/Layout'
import { Badge, Button, Card, ProgressBar, creditoTone } from '../components/ui'
import { usePlanes } from '../store/selectors'
import { ESTADO_CREDITO_LABEL } from '../domain/finance'
import { fmtDate, fmtMoney } from '../lib/format'

export default function Familias() {
  const planes = usePlanes()
  const [q, setQ] = useState('')

  const filtrados = useMemo(() => {
    const term = q.trim().toLowerCase()
    const base = term
      ? planes.filter(
          (p) =>
            p.credito.familia.toLowerCase().includes(term) ||
            p.credito.modeloVivienda.toLowerCase().includes(term),
        )
      : planes
    return [...base].sort((a, b) => a.credito.familia.localeCompare(b.credito.familia))
  }, [planes, q])

  return (
    <div>
      <PageHeader
        title="Familias"
        subtitle="Seguimiento individual de cada crédito: estado, próximas cuotas e historial."
        actions={
          <Link to="/simulador">
            <Button>
              <Plus className="h-4 w-4" />
              Nuevo crédito
            </Button>
          </Link>
        }
      />

      <div className="mb-4 flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 shadow-sm">
        <Search className="h-4 w-4 text-slate-400" />
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Buscar por familia o modelo de vivienda…"
          className="w-full bg-transparent text-sm text-slate-700 outline-none placeholder:text-slate-400"
        />
        <span className="text-xs text-slate-400">{filtrados.length} créditos</span>
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        {filtrados.map((p) => {
          const proxima = p.lineas.find((l) => l.estado !== 'pagada')
          const pagadasCuotas = p.lineas.filter((l) => l.estado === 'pagada').length
          const avance = pagadasCuotas / p.lineas.length
          return (
            <Link key={p.credito.id} to={`/familias/${p.credito.id}`}>
              <Card className="p-5 transition hover:border-brand-300 hover:shadow-md">
                <div className="flex items-start justify-between">
                  <div>
                    <div className="font-semibold text-slate-800">{p.credito.familia}</div>
                    <div className="text-xs text-slate-400">{p.credito.modeloVivienda}</div>
                  </div>
                  <Badge tone={creditoTone(p.estado)}>{ESTADO_CREDITO_LABEL[p.estado]}</Badge>
                </div>

                <div className="mt-4 flex items-center justify-between text-sm">
                  <div>
                    <div className="text-xs text-slate-400">Saldo pendiente</div>
                    <div className="font-semibold tabular-nums text-slate-800">
                      {fmtMoney(p.saldoTotal)}
                    </div>
                  </div>
                  <div className="text-right">
                    <div className="text-xs text-slate-400">Próxima cuota</div>
                    <div className="font-medium tabular-nums text-slate-700">
                      {proxima ? fmtDate(proxima.vencimiento) : '—'}
                    </div>
                  </div>
                </div>

                <div className="mt-4">
                  <div className="mb-1 flex items-center justify-between text-[11px] text-slate-400">
                    <span>{pagadasCuotas} de {p.lineas.length} cuotas</span>
                    <span className="flex items-center gap-0.5 text-brand-600">
                      Ver detalle <ChevronRight className="h-3 w-3" />
                    </span>
                  </div>
                  <ProgressBar
                    value={avance}
                    tone={p.estado === 'mora' ? 'bad' : p.estado === 'finalizado' ? 'good' : 'brand'}
                  />
                </div>
              </Card>
            </Link>
          )
        })}
      </div>
    </div>
  )
}
