import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  ArrowLeft,
  Plus,
  Trash2,
  Wallet,
  CalendarClock,
  HardHat,
  Receipt,
  CheckCircle2,
} from 'lucide-react'
import { PageHeader } from '../components/Layout'
import {
  Badge,
  Button,
  Card,
  CardHeader,
  Field,
  ProgressBar,
  Stat,
  cuotaTone,
  creditoTone,
  inputClass,
} from '../components/ui'
import { usePlan } from '../store/selectors'
import { useStore, type NuevoPago } from '../store/useStore'
import {
  ESTADO_CREDITO_LABEL,
  ESTADO_CUOTA_LABEL,
  HOY,
  montoFinanciado,
} from '../domain/finance'
import type { MedioPago, PlanLinea } from '../domain/types'
import { fmtDate, fmtMoney, fmtMoneyShort, fmtPct } from '../lib/format'
import { cn } from '../lib/cn'

const MEDIO_LABEL: Record<MedioPago, string> = {
  efectivo: 'Efectivo',
  transferencia: 'Transferencia',
  mercadopago: 'MercadoPago',
}

export default function FamiliaDetalle() {
  const { id } = useParams()
  const plan = usePlan(id)
  const registrarPagos = useStore((s) => s.registrarPagos)

  const pendientes = useMemo(
    () => (plan ? plan.lineas.filter((l) => l.estado !== 'pagada') : []),
    [plan],
  )

  // Sub-formulario de pago
  const [cuotaRef, setCuotaRef] = useState('')
  const [monto, setMonto] = useState('')
  const [fecha, setFecha] = useState(HOY)
  const [medio, setMedio] = useState<MedioPago>('transferencia')
  const [tanda, setTanda] = useState<(NuevoPago & { _label: string })[]>([])
  const [okMsg, setOkMsg] = useState<string | null>(null)

  if (!plan) {
    return (
      <div className="py-20 text-center text-slate-500">
        Crédito no encontrado.{' '}
        <Link to="/familias" className="text-brand-600">Volver a familias</Link>
      </div>
    )
  }

  const c = plan.credito
  const refActual = cuotaRef || pendientes[0]?.ref || ''
  const lineaActual = plan.lineas.find((l) => l.ref === refActual)
  const labelLinea = (l: PlanLinea) =>
    `${l.tipo === 'adelanto' ? 'Adelanto' : 'Cuota'} ${l.nro} · vence ${fmtDate(l.vencimiento)} · saldo ${fmtMoney(l.saldo)}`

  const agregarATanda = () => {
    const m = parseFloat(monto.replace(/\./g, '').replace(',', '.'))
    if (!refActual || !isFinite(m) || m <= 0) return
    const linea = plan.lineas.find((l) => l.ref === refActual)
    setTanda((t) => [
      ...t,
      {
        cuotaRef: refActual,
        monto: Math.round(m),
        fecha,
        medio,
        _label: linea ? `${linea.tipo === 'adelanto' ? 'Adelanto' : 'Cuota'} ${linea.nro}` : refActual,
      },
    ])
    setMonto('')
  }

  const registrar = () => {
    if (tanda.length === 0) return
    registrarPagos(c.id, tanda.map(({ _label, ...p }) => p))
    setOkMsg(`Se registraron ${tanda.length} pago${tanda.length > 1 ? 's' : ''} por ${fmtMoney(tanda.reduce((s, p) => s + p.monto, 0))}.`)
    setTanda([])
    setCuotaRef('')
    setTimeout(() => setOkMsg(null), 4000)
  }

  const totalTanda = tanda.reduce((s, p) => s + p.monto, 0)
  const avance = plan.totalPagado / plan.totalEsperado
  const cuotasPagas = plan.lineas.filter((l) => l.estado === 'pagada').length

  return (
    <div>
      <Link
        to="/familias"
        className="mb-3 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-700"
      >
        <ArrowLeft className="h-4 w-4" /> Familias
      </Link>

      <PageHeader
        title={c.familia}
        subtitle={`${c.modeloVivienda} · ${fmtMoney(c.montoTotal)} · ${c.plazoCuotas} cuotas · tasa ${fmtPct(c.tasaAnual, 0)}`}
        actions={<Badge tone={creditoTone(plan.estado)}>{ESTADO_CREDITO_LABEL[plan.estado]}</Badge>}
      />

      {/* Resumen */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Financiado" value={fmtMoneyShort(montoFinanciado(c))} hint={`Adelanto ${fmtPct(c.adelantoPct, 0)}`} icon={<Wallet className="h-4 w-4" />} />
        <Stat label="Cobrado" value={fmtMoneyShort(plan.totalPagado)} hint={`${cuotasPagas}/${plan.lineas.length} cuotas`} tone="good" icon={<Receipt className="h-4 w-4" />} />
        <Stat label="Saldo pendiente" value={fmtMoneyShort(plan.saldoTotal)} tone={plan.estado === 'mora' ? 'bad' : 'default'} icon={<CalendarClock className="h-4 w-4" />} />
        <Stat
          label={plan.adelantoCompleto ? 'Fin estimado' : 'Gatillo construcción'}
          value={plan.fechaFinEstimada ? fmtDate(plan.fechaFinEstimada) : '—'}
          hint={plan.adelantoCompleto ? 'Adelanto completo ✓' : 'Falta completar adelanto'}
          icon={<HardHat className="h-4 w-4" />}
          tone={plan.adelantoCompleto ? 'good' : 'warn'}
        />
      </div>

      <div className="mt-3">
        <div className="mb-1 flex items-center justify-between text-xs text-slate-400">
          <span>Avance del crédito</span>
          <span>{fmtPct(avance, 0)}</span>
        </div>
        <ProgressBar value={avance} tone={plan.estado === 'mora' ? 'bad' : 'brand'} />
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-5">
        {/* Plan de pagos */}
        <Card className="lg:col-span-3">
          <CardHeader title="Plan de pagos" subtitle="Cuotas indexadas por ICC, con imputación de pagos" />
          <div className="max-h-[32rem] overflow-auto">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-white">
                <tr className="border-b border-slate-100 text-left text-xs uppercase tracking-wide text-slate-400">
                  <th className="px-5 py-2 font-medium">Concepto</th>
                  <th className="px-3 py-2 font-medium">Vence</th>
                  <th className="px-3 py-2 text-right font-medium">Esperado</th>
                  <th className="px-3 py-2 text-right font-medium">Pagado</th>
                  <th className="px-5 py-2 font-medium">Estado</th>
                </tr>
              </thead>
              <tbody>
                {plan.lineas.map((l) => (
                  <tr
                    key={l.ref}
                    className={cn(
                      'border-b border-slate-50',
                      l.ref === refActual && 'bg-brand-50/50',
                    )}
                  >
                    <td className="px-5 py-2.5">
                      <span className={l.tipo === 'adelanto' ? 'text-violet-700' : 'text-slate-700'}>
                        {l.tipo === 'adelanto' ? 'Adelanto' : 'Cuota'} {l.nro}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-slate-500">
                      {fmtDate(l.vencimiento)}
                      {l.diasAtraso > 0 && l.estado !== 'pagada' && (
                        <span className="ml-1 text-[11px] text-rose-500">+{l.diasAtraso}d</span>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-right tabular-nums text-slate-700">{fmtMoney(l.monto)}</td>
                    <td className="px-3 py-2.5 text-right tabular-nums text-slate-500">
                      {l.pagado > 0 ? fmtMoney(l.pagado) : '—'}
                    </td>
                    <td className="px-5 py-2.5">
                      <Badge tone={cuotaTone(l.estado)}>{ESTADO_CUOTA_LABEL[l.estado]}</Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>

        {/* Carga de pagos "de a puchitos" */}
        <div className="space-y-5 lg:col-span-2">
          <Card>
            <CardHeader
              title="Registrar pagos"
              subtitle='Cargá varios pagos parciales de una misma familia ("de a puchitos") y registralos juntos.'
            />
            <div className="space-y-3 p-5">
              <Field label="Imputar a">
                <select className={inputClass} value={refActual} onChange={(e) => setCuotaRef(e.target.value)}>
                  {pendientes.length === 0 && <option>Crédito sin saldo pendiente</option>}
                  {pendientes.map((l) => (
                    <option key={l.ref} value={l.ref}>{labelLinea(l)}</option>
                  ))}
                </select>
              </Field>

              <div className="grid grid-cols-2 gap-3">
                <Field label="Monto">
                  <input
                    className={inputClass}
                    inputMode="decimal"
                    placeholder={lineaActual ? String(Math.round(lineaActual.saldo)) : '0'}
                    value={monto}
                    onChange={(e) => setMonto(e.target.value)}
                  />
                </Field>
                <Field label="Fecha">
                  <input className={inputClass} type="date" value={fecha} onChange={(e) => setFecha(e.target.value)} />
                </Field>
              </div>

              <Field label="Medio de pago">
                <select className={inputClass} value={medio} onChange={(e) => setMedio(e.target.value as MedioPago)}>
                  {(Object.keys(MEDIO_LABEL) as MedioPago[]).map((m) => (
                    <option key={m} value={m}>{MEDIO_LABEL[m]}</option>
                  ))}
                </select>
              </Field>

              <div className="flex gap-2">
                <Button variant="outline" size="sm" onClick={agregarATanda} className="flex-1">
                  <Plus className="h-4 w-4" /> Agregar a la tanda
                </Button>
                {lineaActual && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => setMonto(String(Math.round(lineaActual.saldo)))}
                  >
                    Saldo total
                  </Button>
                )}
              </div>

              {tanda.length > 0 && (
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                  <div className="mb-2 text-xs font-medium text-slate-500">
                    Tanda a registrar ({tanda.length})
                  </div>
                  <ul className="space-y-1.5">
                    {tanda.map((p, i) => (
                      <li key={i} className="flex items-center justify-between text-sm">
                        <span className="text-slate-600">
                          {p._label} · {MEDIO_LABEL[p.medio]}
                        </span>
                        <span className="flex items-center gap-2">
                          <span className="font-medium tabular-nums text-slate-800">{fmtMoney(p.monto)}</span>
                          <button onClick={() => setTanda((t) => t.filter((_, j) => j !== i))}>
                            <Trash2 className="h-3.5 w-3.5 text-slate-400 hover:text-rose-500" />
                          </button>
                        </span>
                      </li>
                    ))}
                  </ul>
                  <div className="mt-2 flex items-center justify-between border-t border-slate-200 pt-2 text-sm font-semibold text-slate-800">
                    <span>Total</span>
                    <span className="tabular-nums">{fmtMoney(totalTanda)}</span>
                  </div>
                </div>
              )}

              <Button onClick={registrar} disabled={tanda.length === 0} className="w-full">
                <Receipt className="h-4 w-4" />
                Registrar {tanda.length > 0 ? `${tanda.length} pago${tanda.length > 1 ? 's' : ''}` : 'pagos'}
              </Button>

              {okMsg && (
                <div className="flash flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700">
                  <CheckCircle2 className="h-4 w-4" /> {okMsg}
                </div>
              )}
            </div>
          </Card>

          {/* Historial de pagos */}
          <Card>
            <CardHeader title="Historial de pagos" subtitle={`${c.pagos.length} comprobantes`} />
            <div className="max-h-72 overflow-auto p-2">
              {c.pagos.length === 0 ? (
                <div className="px-3 py-6 text-center text-sm text-slate-400">Sin pagos registrados aún.</div>
              ) : (
                <ul className="divide-y divide-slate-50">
                  {[...c.pagos].reverse().map((p) => (
                    <li key={p.id} className="flex items-center justify-between px-3 py-2 text-sm">
                      <div>
                        <div className="text-slate-700">{fmtMoney(p.monto)}</div>
                        <div className="text-[11px] text-slate-400">
                          {fmtDate(p.fecha)} · {MEDIO_LABEL[p.medio]} · {p.cuotaRef}
                          {p.nota ? ` · ${p.nota}` : ''}
                        </div>
                      </div>
                      <Badge tone="bg-slate-100 text-slate-500 ring-slate-200">{p.cuotaRef}</Badge>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </Card>
        </div>
      </div>
    </div>
  )
}
