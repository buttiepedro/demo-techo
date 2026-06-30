import { useMemo } from 'react'
import { Link } from 'react-router-dom'
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
  CartesianGrid,
} from 'recharts'
import {
  Wallet,
  Users,
  AlertTriangle,
  TrendingUp,
  CircleDollarSign,
  ArrowRight,
} from 'lucide-react'
import { PageHeader } from '../components/Layout'
import { Badge, Card, CardHeader, ProgressBar, Stat, creditoTone } from '../components/ui'
import { useKpis, usePlanes } from '../store/selectors'
import { ESTADO_CREDITO_LABEL, HOY } from '../domain/finance'
import { fmtMoney, fmtMoneyShort, fmtPct, fmtPeriodo, periodoDe, addMonthsPeriodo } from '../lib/format'
import type { EstadoCredito } from '../domain/types'

export default function Dashboard() {
  const planes = usePlanes()
  const kpis = useKpis()

  // Serie de cobrabilidad de los últimos 6 meses
  const serie = useMemo(() => {
    const base = periodoDe(HOY)
    const periodos = Array.from({ length: 6 }, (_, i) => addMonthsPeriodo(base, -(5 - i)))
    return periodos.map((per) => {
      let esperado = 0
      let cobrado = 0
      for (const p of planes) {
        for (const l of p.lineas) {
          if (l.periodo === per) {
            esperado += l.monto
            cobrado += Math.min(l.pagado, l.monto)
          }
        }
      }
      return {
        periodo: per,
        label: fmtPeriodo(per).slice(0, 3),
        esperado: Math.round(esperado),
        cobrado: Math.round(cobrado),
      }
    })
  }, [planes])

  const estados: EstadoCredito[] = ['en_curso', 'adelanto', 'mora', 'finalizado']
  const COLORS: Record<EstadoCredito, string> = {
    en_curso: '#10b981',
    adelanto: '#8b5cf6',
    mora: '#f43f5e',
    finalizado: '#94a3b8',
  }
  const dataDonut = estados
    .map((e) => ({
      name: ESTADO_CREDITO_LABEL[e],
      estado: e,
      value: planes.filter((p) => p.estado === e).length,
    }))
    .filter((d) => d.value > 0)

  // Familias con mora / vencidos, para alertas
  const alertas = planes
    .filter((p) => p.estado === 'mora' || p.lineas.some((l) => l.estado === 'vencida'))
    .map((p) => {
      const criticas = p.lineas.filter((l) => l.estado === 'mora' || l.estado === 'vencida')
      const maxAtraso = Math.max(...criticas.map((l) => l.diasAtraso))
      const deuda = criticas.reduce((s, l) => s + l.saldo, 0)
      return { plan: p, cuotas: criticas.length, maxAtraso, deuda }
    })
    .sort((a, b) => b.maxAtraso - a.maxAtraso)

  return (
    <div>
      <PageHeader
        title="Dashboard de cartera"
        subtitle="Estado general de los créditos, cobrabilidad del mes y alertas de mora."
      />

      {/* KPIs */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat
          label="Créditos en cartera"
          value={kpis.totalCreditos}
          hint={`${kpis.alDia} al día · ${kpis.enAdelanto} en adelanto`}
          icon={<Users className="h-4 w-4" />}
          tone="brand"
        />
        <Stat
          label="Saldo de cartera"
          value={fmtMoneyShort(kpis.saldoCartera)}
          hint="Total pendiente de cobro"
          icon={<Wallet className="h-4 w-4" />}
        />
        <Stat
          label={`Cobrabilidad ${fmtPeriodo(periodoDe(HOY)).split(' ')[0]}`}
          value={fmtPct(kpis.cobrabilidadMes, 0)}
          hint={`${fmtMoneyShort(kpis.cobradoMes)} de ${fmtMoneyShort(kpis.esperadoMes)}`}
          icon={<TrendingUp className="h-4 w-4" />}
          tone={kpis.cobrabilidadMes >= 0.85 ? 'good' : kpis.cobrabilidadMes >= 0.6 ? 'warn' : 'bad'}
        />
        <Stat
          label="En mora"
          value={kpis.enMora}
          hint={`${kpis.cuotasVencidas} cuotas · ${fmtMoneyShort(kpis.montoEnMora)}`}
          icon={<AlertTriangle className="h-4 w-4" />}
          tone={kpis.enMora > 0 ? 'bad' : 'good'}
        />
      </div>

      {/* Charts */}
      <div className="mt-5 grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader
            title="Cobrabilidad por mes"
            subtitle="Esperado vs. cobrado (últimos 6 meses)"
          />
          <div className="h-64 px-3 py-4">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={serie} barGap={4}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e2e8f0" />
                <XAxis dataKey="label" tickLine={false} axisLine={false} fontSize={12} stroke="#94a3b8" />
                <YAxis
                  tickFormatter={(v) => fmtMoneyShort(v)}
                  tickLine={false}
                  axisLine={false}
                  fontSize={11}
                  stroke="#94a3b8"
                  width={48}
                />
                <Tooltip
                  formatter={(v: number) => fmtMoney(v)}
                  labelFormatter={(l, p) => fmtPeriodo((p?.[0]?.payload as any)?.periodo ?? l)}
                  contentStyle={{ borderRadius: 12, border: '1px solid #e2e8f0', fontSize: 12 }}
                />
                <Bar dataKey="esperado" name="Esperado" fill="#cbd5e1" radius={[4, 4, 0, 0]} />
                <Bar dataKey="cobrado" name="Cobrado" fill="#3563eb" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card>
          <CardHeader title="Estado de cartera" subtitle={`${planes.length} créditos`} />
          <div className="flex h-64 items-center px-3">
            <ResponsiveContainer width="60%" height="90%">
              <PieChart>
                <Pie
                  data={dataDonut}
                  dataKey="value"
                  nameKey="name"
                  innerRadius={42}
                  outerRadius={68}
                  paddingAngle={2}
                >
                  {dataDonut.map((d) => (
                    <Cell key={d.estado} fill={COLORS[d.estado]} />
                  ))}
                </Pie>
                <Tooltip
                  formatter={(v: number, n) => [`${v} créditos`, n]}
                  contentStyle={{ borderRadius: 12, border: '1px solid #e2e8f0', fontSize: 12 }}
                />
              </PieChart>
            </ResponsiveContainer>
            <ul className="flex-1 space-y-2 pr-2">
              {dataDonut.map((d) => (
                <li key={d.estado} className="flex items-center gap-2 text-xs">
                  <span
                    className="h-2.5 w-2.5 rounded-full"
                    style={{ backgroundColor: COLORS[d.estado] }}
                  />
                  <span className="text-slate-600">{d.name}</span>
                  <span className="ml-auto font-semibold text-slate-800">{d.value}</span>
                </li>
              ))}
            </ul>
          </div>
        </Card>
      </div>

      {/* Alertas de mora */}
      <Card className="mt-5">
        <CardHeader
          title="Alertas de cobranza"
          subtitle="Créditos con cuotas vencidas o en mora (+30 días)"
          right={
            <Link
              to="/familias"
              className="inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:text-brand-700"
            >
              Ver todas <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          }
        />
        {alertas.length === 0 ? (
          <div className="px-5 py-8 text-center text-sm text-slate-500">
            Sin alertas: toda la cartera al día. 🎉
          </div>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-100 text-left text-xs uppercase tracking-wide text-slate-400">
                <th className="px-5 py-2 font-medium">Familia</th>
                <th className="px-3 py-2 font-medium">Estado</th>
                <th className="px-3 py-2 text-right font-medium">Cuotas atrasadas</th>
                <th className="px-3 py-2 text-right font-medium">Máx. atraso</th>
                <th className="px-3 py-2 text-right font-medium">Deuda</th>
                <th className="px-5 py-2"></th>
              </tr>
            </thead>
            <tbody>
              {alertas.map(({ plan, cuotas, maxAtraso, deuda }) => (
                <tr key={plan.credito.id} className="border-b border-slate-50 hover:bg-slate-50/60">
                  <td className="px-5 py-3">
                    <div className="font-medium text-slate-800">{plan.credito.familia}</div>
                    <div className="text-xs text-slate-400">{plan.credito.modeloVivienda}</div>
                  </td>
                  <td className="px-3 py-3">
                    <Badge tone={creditoTone(plan.estado)}>
                      {ESTADO_CREDITO_LABEL[plan.estado]}
                    </Badge>
                  </td>
                  <td className="px-3 py-3 text-right tabular-nums text-slate-700">{cuotas}</td>
                  <td className="px-3 py-3 text-right tabular-nums">
                    <span className={maxAtraso > 30 ? 'font-semibold text-rose-600' : 'text-amber-600'}>
                      {maxAtraso} días
                    </span>
                  </td>
                  <td className="px-3 py-3 text-right font-medium tabular-nums text-slate-800">
                    {fmtMoney(deuda)}
                  </td>
                  <td className="px-5 py-3 text-right">
                    <Link
                      to={`/familias/${plan.credito.id}`}
                      className="text-xs font-medium text-brand-600 hover:text-brand-700"
                    >
                      Gestionar
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      <p className="mt-4 px-1 text-xs text-slate-400">
        Demo · datos sintéticos. La cobrabilidad y los saldos se recalculan en vivo a partir del
        ICC cargado y los pagos registrados.
      </p>
    </div>
  )
}
