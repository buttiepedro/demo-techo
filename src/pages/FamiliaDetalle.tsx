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
  Phone,
  MapPin,
  UserCheck,
  Link2,
  MessageSquare,
  Send,
  Clock,
  FileText,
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
import { useAuthStore } from '../store/useAuthStore'
import {
  ESTADO_CREDITO_LABEL,
  ESTADO_CUOTA_LABEL,
  HOY,
  montoFinanciado,
} from '../domain/finance'
import type { MedioPago, PlanLinea, NotaFamilia } from '../domain/types'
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
  const registrarCobroFIFO = useStore((s) => s.registrarCobroFIFO)
  const agregarNotaFamilia = useStore((s) => s.agregarNotaFamilia)
  const eliminarNotaFamilia = useStore((s) => s.eliminarNotaFamilia)
  const { user } = useAuthStore()

  const pendientes = useMemo(
    () => (plan ? plan.lineas.filter((l) => l.estado !== 'pagada') : []),
    [plan],
  )

  // Sub-formulario de cobro
  const [monto, setMonto] = useState('')
  const [fecha, setFecha] = useState(HOY)
  const [medio, setMedio] = useState<MedioPago>('transferencia')
  const [nota, setNota] = useState('')
  const [comprobanteUrl, setComprobanteUrl] = useState('')
  const [tanda, setTanda] = useState<NuevoPago[]>([])
  const [okMsg, setOkMsg] = useState<string | null>(null)

  // Estado de Bitácora / Notas independientes
  const [nuevaNotaTexto, setNuevaNotaTexto] = useState('')
  const [tabDerecha, setTabDerecha] = useState<'cobranza' | 'notas'>('cobranza')

  if (!plan) {
    return (
      <div className="py-20 text-center text-slate-500">
        Crédito no encontrado.{' '}
        <Link to="/simulador" className="text-brand-600">Volver al simulador</Link>
      </div>
    )
  }

  const c = plan.credito
  const proximaCuota = pendientes[0]

  const agregarATanda = () => {
    const m = parseFloat(monto.replace(/\./g, '').replace(',', '.'))
    if (!isFinite(m) || m <= 0) return
    setTanda((t) => [
      ...t,
      {
        monto: Math.round(m),
        fecha,
        medio,
        nota: nota || undefined,
        comprobanteUrl: comprobanteUrl || undefined,
        cargadoPor: user?.nombre || 'Ejecutivo',
      },
    ])
    setMonto('')
    setNota('')
    setComprobanteUrl('')
  }

  const registrar = () => {
    if (tanda.length === 0) return
    const { pagosAplicados, totalMonto } = registrarCobroFIFO(c.id, tanda)
    setOkMsg(`Se registraron ${tanda.length} pago(s) por ${fmtMoney(totalMonto)}. Se aplicaron en ${pagosAplicados} cuota(s) por orden FIFO.`)
    setTanda([])
    setTimeout(() => setOkMsg(null), 5000)
  }

  const handleCrearNota = (e: React.FormEvent) => {
    e.preventDefault()
    if (!nuevaNotaTexto.trim()) return
    agregarNotaFamilia(c.id, nuevaNotaTexto.trim(), user?.nombre || 'Ejecutivo')
    setNuevaNotaTexto('')
  }

  const totalTanda = tanda.reduce((s, p) => s + p.monto, 0)
  const avance = plan.totalPagado / plan.totalEsperado
  const cuotasPagas = plan.lineas.filter((l) => l.estado === 'pagada').length
  const notas = c.notas || []

  return (
    <div>
      <Link
        to="/simulador"
        className="mb-3 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-700"
      >
        <ArrowLeft className="h-4 w-4" /> Simulador
      </Link>

      <PageHeader
        title={c.familia}
        subtitle={`Simulación · ${c.modeloVivienda} · ${fmtMoney(c.montoTotal)} · ${c.plazoCuotas} cuotas · Vence día ${c.diaVencimiento}`}
        actions={
          <div className="flex items-center gap-3">
            <Badge tone="bg-slate-100 text-slate-700 ring-slate-300">
              <UserCheck className="h-3.5 w-3.5" />
              {c.ejecutivoAsignado}
            </Badge>
            <Badge tone={creditoTone(plan.estado)}>{ESTADO_CREDITO_LABEL[plan.estado]}</Badge>
          </div>
        }
      />

      {/* Datos de contacto y ubicación */}
      <div className="mb-4 flex flex-wrap items-center gap-6 rounded-xl border border-slate-200 bg-white px-5 py-3 text-xs text-slate-600 shadow-xs">
        {c.telefono && (
          <span className="flex items-center gap-1.5 font-medium text-slate-800">
            <Phone className="h-4 w-4 text-brand-600" />
            {c.telefono}
          </span>
        )}
        {c.barrio && (
          <span className="flex items-center gap-1.5 font-medium text-slate-800">
            <MapPin className="h-4 w-4 text-rose-500" />
            {c.barrio}
          </span>
        )}
        <span className="flex items-center gap-1 text-slate-500">
          Vencimiento mensual: <strong className="text-slate-800">Día {c.diaVencimiento}</strong> de cada mes
        </span>
      </div>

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
        {/* Columna Izquierda: Plan de Pagos */}
        <Card className="lg:col-span-3">
          <CardHeader
            title="Plan de pagos indexado"
            subtitle="Las cuotas se van cancelando estrictamente en orden cronológico (FIFO)"
          />
          <div className="max-h-[38rem] overflow-auto">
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
                      l.ref === proximaCuota?.ref && 'bg-amber-50/50',
                    )}
                  >
                    <td className="px-5 py-2.5">
                      <span className={l.tipo === 'adelanto' ? 'text-violet-700 font-medium' : 'text-slate-700 font-medium'}>
                        {l.tipo === 'adelanto' ? 'Adelanto' : 'Cuota'} {l.nro}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-slate-500">
                      {fmtDate(l.vencimiento)}
                      {l.diasAtraso > 0 && l.estado !== 'pagada' && (
                        <span className="ml-1 text-[11px] font-semibold text-rose-500">+{l.diasAtraso}d</span>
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

        {/* Columna Derecha: Selector de Pestañas (Registrar Cobro vs. Bitácora de Notas) */}
        <div className="space-y-4 lg:col-span-2">
          {/* Tabs */}
          <div className="flex rounded-xl border border-slate-200 bg-slate-100 p-1">
            <button
              type="button"
              onClick={() => setTabDerecha('cobranza')}
              className={cn(
                'flex flex-1 items-center justify-center gap-2 rounded-lg py-2 text-xs font-semibold transition',
                tabDerecha === 'cobranza'
                  ? 'bg-white text-slate-900 shadow-xs'
                  : 'text-slate-500 hover:text-slate-900',
              )}
            >
              <Receipt className="h-3.5 w-3.5" />
              Registrar Cobranza
            </button>
            <button
              type="button"
              onClick={() => setTabDerecha('notas')}
              className={cn(
                'flex flex-1 items-center justify-center gap-2 rounded-lg py-2 text-xs font-semibold transition',
                tabDerecha === 'notas'
                  ? 'bg-white text-slate-900 shadow-xs'
                  : 'text-slate-500 hover:text-slate-900',
              )}
            >
              <MessageSquare className="h-3.5 w-3.5" />
              Bitácora / Notas ({notas.length})
            </button>
          </div>

          {tabDerecha === 'cobranza' ? (
            <>
              {/* Card de Cobranza FIFO */}
              <Card>
                <CardHeader
                  title="Registrar Cobranza"
                  subtitle="Imputación automática a la cuota más antigua (FIFO por ley)."
                />
                <div className="space-y-3 p-5">
                  {proximaCuota ? (
                    <div className="rounded-xl border border-brand-200 bg-brand-50/60 p-3 text-xs">
                      <div className="font-semibold text-brand-900">
                        Próxima cuota impaga: {proximaCuota.tipo === 'adelanto' ? 'Adelanto' : 'Cuota'} {proximaCuota.nro}
                      </div>
                      <div className="mt-0.5 text-brand-700">
                        Saldo pendiente: <strong>{fmtMoney(proximaCuota.saldo)}</strong> · Vence {fmtDate(proximaCuota.vencimiento)}
                      </div>
                    </div>
                  ) : (
                    <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-800">
                      ¡Crédito totalmente al día! No registra cuotas vencidas.
                    </div>
                  )}

                  <div className="grid grid-cols-2 gap-3">
                    <Field label="Monto recibido">
                      <input
                        className={inputClass}
                        inputMode="decimal"
                        placeholder={proximaCuota ? String(Math.round(proximaCuota.saldo)) : '0'}
                        value={monto}
                        onChange={(e) => setMonto(e.target.value)}
                      />
                    </Field>
                    <Field label="Fecha de pago">
                      <input className={inputClass} type="date" value={fecha} onChange={(e) => setFecha(e.target.value)} />
                    </Field>
                  </div>

                  <Field label="Medio de cobro">
                    <select className={inputClass} value={medio} onChange={(e) => setMedio(e.target.value as MedioPago)}>
                      {(Object.keys(MEDIO_LABEL) as MedioPago[]).map((m) => (
                        <option key={m} value={m}>{MEDIO_LABEL[m]}</option>
                      ))}
                    </select>
                  </Field>

                  <Field label="Link o URL del Comprobante (opcional)">
                    <div className="relative">
                      <Link2 className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                      <input
                        className={cn(inputClass, 'pl-9')}
                        placeholder="https://drive... o número de transferencia"
                        value={comprobanteUrl}
                        onChange={(e) => setComprobanteUrl(e.target.value)}
                      />
                    </div>
                  </Field>

                  <Field label="Nota del pago (opcional)">
                    <input
                      className={inputClass}
                      placeholder="Ej. Transferencia Banco Nación / Pago parcial"
                      value={nota}
                      onChange={(e) => setNota(e.target.value)}
                    />
                  </Field>

                  <div className="flex gap-2 pt-1">
                    <Button variant="outline" size="sm" onClick={agregarATanda} className="flex-1">
                      <Plus className="h-4 w-4" /> Agregar a la tanda
                    </Button>
                    {proximaCuota && (
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => setMonto(String(Math.round(proximaCuota.saldo)))}
                      >
                        Cuota completa
                      </Button>
                    )}
                  </div>

                  {tanda.length > 0 && (
                    <div className="rounded-xl border border-slate-200 bg-slate-50 p-3">
                      <div className="mb-2 text-xs font-semibold text-slate-700">
                        Pagos a asentar ({tanda.length})
                      </div>
                      <ul className="space-y-1.5">
                        {tanda.map((p, i) => (
                          <li key={i} className="flex items-center justify-between text-xs">
                            <span className="text-slate-600">
                              {MEDIO_LABEL[p.medio]} {p.nota ? `· ${p.nota}` : ''}
                            </span>
                            <span className="flex items-center gap-2">
                              <span className="font-bold tabular-nums text-slate-900">{fmtMoney(p.monto)}</span>
                              <button onClick={() => setTanda((t) => t.filter((_, j) => j !== i))}>
                                <Trash2 className="h-3.5 w-3.5 text-slate-400 hover:text-rose-500" />
                              </button>
                            </span>
                          </li>
                        ))}
                      </ul>
                      <div className="mt-2 flex items-center justify-between border-t border-slate-200 pt-2 text-xs font-bold text-slate-800">
                        <span>Total a imputar</span>
                        <span className="tabular-nums text-sm text-brand-900">{fmtMoney(totalTanda)}</span>
                      </div>
                    </div>
                  )}

                  <Button onClick={registrar} disabled={tanda.length === 0} className="w-full">
                    <Receipt className="h-4 w-4" />
                    Registrar e Imputar por FIFO
                  </Button>

                  {okMsg && (
                    <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
                      <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                      <span>{okMsg}</span>
                    </div>
                  )}
                </div>
              </Card>

              {/* Historial de comprobantes */}
              <Card>
                <CardHeader title="Historial de pagos" subtitle={`${c.pagos.length} comprobantes asentados`} />
                <div className="max-h-60 overflow-auto p-2">
                  {c.pagos.length === 0 ? (
                    <div className="px-3 py-6 text-center text-xs text-slate-400">Sin pagos registrados aún.</div>
                  ) : (
                    <ul className="divide-y divide-slate-100">
                      {[...c.pagos].reverse().map((p) => (
                        <li key={p.id} className="flex items-center justify-between px-3 py-2 text-xs">
                          <div>
                            <div className="font-semibold text-slate-800">{fmtMoney(p.monto)}</div>
                            <div className="text-[11px] text-slate-500">
                              {fmtDate(p.fecha)} · {MEDIO_LABEL[p.medio]}
                              {p.cargadoPor && <span className="text-brand-700"> · Por {p.cargadoPor}</span>}
                            </div>
                            {p.nota && <div className="text-[11px] italic text-slate-400">{p.nota}</div>}
                          </div>
                          <Badge tone="bg-slate-100 text-slate-600 ring-slate-200">{p.cuotaRef}</Badge>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </Card>
            </>
          ) : (
            /* TAB DE NOTAS / BITÁCORA CRM */
            <Card>
              <CardHeader
                title="Bitácora de Cobranza y Seguimiento"
                subtitle="Dejá asentadas promesas de pago, motivos de atraso o acuerdos con la familia."
              />
              <div className="p-5">
                {/* Formulario para agregar nueva nota */}
                <form onSubmit={handleCrearNota} className="space-y-3">
                  <div>
                    <label className="block text-xs font-semibold text-slate-700">
                      Nueva nota o compromiso de pago:
                    </label>
                    <textarea
                      rows={3}
                      required
                      placeholder="Ej. Se llamó a la familia. Prometen transferir el 20 tras cobrar aguinaldo / Hablaron con Rodri."
                      value={nuevaNotaTexto}
                      onChange={(e) => setNuevaNotaTexto(e.target.value)}
                      className="mt-1.5 w-full rounded-xl border border-slate-300 p-3 text-xs text-slate-900 placeholder:text-slate-400 focus:border-brand-600 focus:outline-none focus:ring-1 focus:ring-brand-600"
                    />
                  </div>

                  <div className="flex justify-end">
                    <Button type="submit" size="sm" className="gap-1.5 text-xs">
                      <Send className="h-3.5 w-3.5" />
                      Guardar Nota
                    </Button>
                  </div>
                </form>

                {/* Lista de notas existentes */}
                <div className="mt-6 border-t border-slate-100 pt-4">
                  <div className="text-xs font-bold uppercase tracking-wider text-slate-400 mb-3">
                    Historial de Comentarios ({notas.length})
                  </div>

                  {notas.length === 0 ? (
                    <div className="py-8 text-center text-xs text-slate-400">
                      No hay notas registradas para esta familia todavía.
                    </div>
                  ) : (
                    <div className="space-y-3 max-h-96 overflow-y-auto pr-1">
                      {notas.map((n) => (
                        <div
                          key={n.id}
                          className="rounded-xl border border-slate-200/90 bg-slate-50/70 p-3 text-xs shadow-2xs"
                        >
                          <div className="flex items-center justify-between text-slate-500">
                            <span className="font-semibold text-brand-900">{n.autor}</span>
                            <div className="flex items-center gap-2">
                              <span className="flex items-center gap-1 text-[11px] text-slate-400">
                                <Clock className="h-3 w-3" />
                                {n.fecha}
                              </span>
                              <button
                                onClick={() => eliminarNotaFamilia(c.id, n.id)}
                                className="text-slate-400 hover:text-rose-600"
                                title="Eliminar nota"
                              >
                                <Trash2 className="h-3 w-3" />
                              </button>
                            </div>
                          </div>
                          <p className="mt-1.5 text-slate-800 whitespace-pre-wrap leading-relaxed">
                            {n.texto}
                          </p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </Card>
          )}
        </div>
      </div>
    </div>
  )
}
