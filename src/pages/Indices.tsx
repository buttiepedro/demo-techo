import { useMemo, useState } from 'react'
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
} from 'recharts'
import { Zap, CheckCircle2, AlertCircle, Info } from 'lucide-react'
import { PageHeader } from '../components/Layout'
import { ConsultaICC } from '../components/ConsultaICC'
import { Badge, Button, Card, CardHeader, Field, inputClass } from '../components/ui'
import { useStore } from '../store/useStore'
import { generarPlan, indicesPorPeriodo, LAG_ICC, HOY } from '../domain/finance'
import { addMonthsPeriodo, fmtMoney, fmtPct, fmtPeriodo, periodoDe } from '../lib/format'
import { cn } from '../lib/cn'

interface Resumen {
  periodo: string
  periodoAfectadoDesde: string
  cuotasAfectadas: number
  creditosAfectados: number
  delta: number
}

export default function Indices() {
  const indices = useStore((s) => s.indices)
  const creditos = useStore((s) => s.creditos)
  const cargarICC = useStore((s) => s.cargarICC)
  const ultimoTocado = useStore((s) => s.ultimoIndiceTocado)

  const ordenados = useMemo(
    () => [...indices].sort((a, b) => b.periodo.localeCompare(a.periodo)),
    [indices],
  )
  const last = ordenados[0]?.periodo ?? periodoDe(HOY)

  const candidatos = useMemo(() => {
    const set = new Set<string>()
    indices.filter((i) => !i.definitivo).forEach((i) => set.add(i.periodo))
    for (let k = 1; k <= 3; k++) set.add(addMonthsPeriodo(last, k))
    return [...set].sort()
  }, [indices, last])

  const [periodo, setPeriodo] = useState(candidatos[0] ?? addMonthsPeriodo(last, 1))
  const [valorPct, setValorPct] = useState('2.3')
  const [definitivo, setDefinitivo] = useState(true)
  const [resumen, setResumen] = useState<Resumen | null>(null)

  const serieChart = useMemo(
    () =>
      [...indices]
        .sort((a, b) => a.periodo.localeCompare(b.periodo))
        .map((i) => ({ periodo: i.periodo, label: fmtPeriodo(i.periodo).slice(0, 3), valor: +(i.valor * 100).toFixed(2) })),
    [indices],
  )

  const aplicar = () => {
    const valor = parseFloat(valorPct.replace(',', '.')) / 100
    if (!isFinite(valor)) return

    // Calcular impacto ANTES de aplicar, para mostrarlo
    const mapAntes = indicesPorPeriodo(indices)
    const after = [
      ...indices.filter((i) => i.periodo !== periodo),
      { periodo, valor, definitivo },
    ]
    const mapDespues = indicesPorPeriodo(after)

    let cuotasAfectadas = 0
    let delta = 0
    const creditosAfectados = new Set<string>()
    for (const c of creditos) {
      const la = generarPlan(c, mapAntes).lineas
      const ld = generarPlan(c, mapDespues).lineas
      for (let i = 0; i < la.length; i++) {
        if (Math.round(la[i].monto) !== Math.round(ld[i].monto)) {
          cuotasAfectadas++
          delta += ld[i].monto - la[i].monto
          creditosAfectados.add(c.id)
        }
      }
    }

    cargarICC(periodo, valor, definitivo)
    setResumen({
      periodo,
      periodoAfectadoDesde: addMonthsPeriodo(periodo, LAG_ICC),
      cuotasAfectadas,
      creditosAfectados: creditosAfectados.size,
      delta,
    })
  }

  return (
    <div>
      <PageHeader
        title="Motor de indexación · ICC"
        subtitle="Consultá la serie oficial y probá la indexación en la cartera simulada."
      />

      <ConsultaICC />
      <h2 className="mb-3 text-base font-semibold text-slate-900">Simulación de indexación</h2>
      <div className="mb-5 flex items-start gap-3 rounded-xl border border-brand-100 bg-brand-50 px-4 py-3 text-sm text-brand-800">
        <Info className="mt-0.5 h-4 w-4 shrink-0" />
        <p>
          La cuota se ajusta con la fórmula{' '}
          <span className="font-semibold">Cuota(n) = Cuota(n−1) × (1 + ICC)</span>, usando el índice
          con <span className="font-semibold">{LAG_ICC} meses de desfasaje</span>
          {' '}(la cuota de junio usa el ICC de abril). La simulación usa el valor cargado para ese
          mes, incluso si es provisorio. Si no hay un valor cargado, no aplica ajuste para esa cuota.
        </p>
      </div>

      <div className="grid gap-5 lg:grid-cols-5">
        {/* Cargar ICC */}
        <div className="lg:col-span-2">
          <Card>
            <CardHeader title="Cargar / actualizar ICC" subtitle="Solo afecta los datos de simulación" />
            <div className="space-y-4 p-5">
              <Field label="Período">
                <select
                  className={inputClass}
                  value={periodo}
                  onChange={(e) => setPeriodo(e.target.value)}
                >
                  {candidatos.map((p) => {
                    const existente = indices.find((i) => i.periodo === p)
                    return (
                      <option key={p} value={p}>
                        {fmtPeriodo(p)}
                        {existente && !existente.definitivo ? ' · provisorio' : ''}
                        {!existente ? ' · sin cargar' : ''}
                      </option>
                    )
                  })}
                </select>
              </Field>

              <Field label="Variación ICC del mes (%)" hint="Ej.: 2,3 representa un 2,3% mensual.">
                <input
                  className={inputClass}
                  value={valorPct}
                  inputMode="decimal"
                  onChange={(e) => setValorPct(e.target.value)}
                />
              </Field>

              <label className="flex items-center gap-2 text-sm text-slate-700">
                <input
                  type="checkbox"
                  checked={definitivo}
                  onChange={(e) => setDefinitivo(e.target.checked)}
                  className="h-4 w-4 rounded border-slate-300 text-brand-600 focus:ring-brand-500"
                />
                Valor definitivo (destildá si es provisorio)
              </label>

              <Button onClick={aplicar} className="w-full">
                <Zap className="h-4 w-4" />
                Recalcular simulación
              </Button>

              {resumen && (
                <div className="flash rounded-xl border border-emerald-200 bg-emerald-50 p-4">
                  <div className="flex items-center gap-2 text-sm font-semibold text-emerald-800">
                    <CheckCircle2 className="h-4 w-4" />
                    Recálculo aplicado
                  </div>
                  <p className="mt-1 text-sm text-emerald-700">
                    Se recalcularon{' '}
                    <span className="font-bold">{resumen.cuotasAfectadas} cuotas</span> en{' '}
                    <span className="font-bold">{resumen.creditosAfectados} créditos</span>, desde{' '}
                    {fmtPeriodo(resumen.periodoAfectadoDesde)} en adelante.
                  </p>
                  <p className="mt-2 text-sm text-emerald-700">
                    Impacto en la cobranza futura proyectada:{' '}
                    <span className="font-bold">
                      {resumen.delta >= 0 ? '+' : ''}
                      {fmtMoney(resumen.delta)}
                    </span>
                  </p>
                </div>
              )}
            </div>
          </Card>
        </div>

        {/* Evolución ICC */}
        <Card className="lg:col-span-3">
          <CardHeader title="Evolución del ICC simulado" subtitle="Variación mensual (%)" />
          <div className="h-72 px-3 py-4">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={serieChart}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e2e8f0" />
                <XAxis dataKey="label" tickLine={false} axisLine={false} fontSize={11} stroke="#94a3b8" />
                <YAxis
                  tickFormatter={(v) => `${v}%`}
                  tickLine={false}
                  axisLine={false}
                  fontSize={11}
                  stroke="#94a3b8"
                  width={42}
                  domain={[0, 'auto']}
                />
                <Tooltip
                  formatter={(v: number) => [`${v}%`, 'ICC']}
                  labelFormatter={(l, p) => fmtPeriodo((p?.[0]?.payload as any)?.periodo ?? l)}
                  contentStyle={{ borderRadius: 12, border: '1px solid #e2e8f0', fontSize: 12 }}
                />
                <Line
                  type="monotone"
                  dataKey="valor"
                  stroke="#3563eb"
                  strokeWidth={2.5}
                  dot={{ r: 3, fill: '#3563eb' }}
                  activeDot={{ r: 5 }}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </Card>
      </div>

      {/* Histórico de índices */}
      <Card className="mt-5">
        <CardHeader title="Histórico de índices simulados" subtitle={`${indices.length} períodos cargados`} />
        <div className="grid grid-cols-2 gap-x-8 gap-y-1 p-4 sm:grid-cols-3 lg:grid-cols-4">
          {ordenados.map((i) => (
            <div
              key={i.periodo}
              className={cn(
                'flex items-center justify-between rounded-lg px-3 py-2',
                i.periodo === ultimoTocado && 'flash',
              )}
            >
              <div>
                <div className="text-sm font-medium text-slate-700">{fmtPeriodo(i.periodo)}</div>
                <div className="text-lg font-bold tabular-nums text-slate-900">
                  {fmtPct(i.valor, 1)}
                </div>
              </div>
              {i.definitivo ? (
                <Badge tone="bg-emerald-50 text-emerald-700 ring-emerald-200">
                  <CheckCircle2 className="h-3 w-3" /> Definitivo
                </Badge>
              ) : (
                <Badge tone="bg-amber-50 text-amber-700 ring-amber-200">
                  <AlertCircle className="h-3 w-3" /> Provisorio
                </Badge>
              )}
            </div>
          ))}
        </div>
      </Card>
    </div>
  )
}
