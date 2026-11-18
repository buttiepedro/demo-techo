import { useMemo, useState } from 'react'
import {
  Plug,
  RefreshCw,
  CheckCircle2,
  FileText,
  Banknote,
  ArrowRight,
  Link2,
  Building2,
  AlertTriangle,
  Clock,
} from 'lucide-react'
import { PageHeader } from '../components/Layout'
import { Badge, Button, Card, CardHeader, Stat } from '../components/ui'
import { usePlanes } from '../store/selectors'
import {
  asientoFactura,
  asientoPago,
  facturasDelPeriodo,
  pagosDelPeriodo,
  resumenOdoo,
  MAPEO,
  PAYMENT_STATE_LABEL,
  PAYMENT_STATE_TONE,
  type Asiento,
  type OdooFactura,
} from '../domain/odoo'
import { HOY } from '../domain/finance'
import { fmtDate, fmtMoney, fmtMoneyShort, fmtPeriodo, periodoDe } from '../lib/format'
import { cn } from '../lib/cn'

const FLUJO = [
  { icon: Banknote, label: 'Pago en la herramienta', sub: 'incl. parciales' },
  { icon: FileText, label: 'account.payment', sub: 'registro de pago' },
  { icon: Building2, label: 'Asiento contable', sub: 'D Banco / H Deudores' },
  { icon: Link2, label: 'Conciliación', sub: 'factura ↔ pago' },
  { icon: CheckCircle2, label: 'Factura pagada', sub: 'estado sincronizado' },
]

export default function Odoo() {
  const planes = usePlanes()
  const facturas = useMemo(() => facturasDelPeriodo(planes), [planes])
  const pagos = useMemo(() => pagosDelPeriodo(planes), [planes])
  const resumen = useMemo(() => resumenOdoo(facturas, pagos), [facturas, pagos])

  const [tab, setTab] = useState<'facturas' | 'cobranzas'>('facturas')
  const [sel, setSel] = useState<string>(facturas[0]?.key ?? '')
  const [synced, setSynced] = useState<Set<string>>(new Set())
  const [syncing, setSyncing] = useState(false)

  const seleccionada = facturas.find((f) => f.key === sel) ?? facturas[0]
  const pagosDeFactura = pagos.filter((p) => p.facturaKey === seleccionada?.key)

  const totalItems = facturas.length + pagos.length
  const pendientes = totalItems - synced.size

  const sincronizar = () => {
    setSyncing(true)
    const all = new Set<string>([...facturas.map((f) => f.key), ...pagos.map((p) => p.key)])
    setTimeout(() => {
      setSynced(all)
      setSyncing(false)
    }, 1000)
  }

  return (
    <div>
      <PageHeader
        title="Integración con Odoo"
        subtitle="Simulación del flujo de facturas, pagos y asientos. No se conecta a Odoo ni usa la cartera operativa."
        actions={
          <Button onClick={sincronizar} disabled={syncing || pendientes === 0}>
            <RefreshCw className={cn('h-4 w-4', syncing && 'animate-spin')} />
            {syncing
              ? 'Sincronizando…'
              : pendientes === 0
                ? 'Todo sincronizado'
                : `Sincronizar período (${pendientes})`}
          </Button>
        }
      />

      {/* Estado de conexión (simulado) */}
      <div className="mb-5 flex flex-wrap items-center gap-4 rounded-xl border border-violet-200 bg-violet-50 px-4 py-3 text-sm">
        <span className="flex items-center gap-2 font-medium text-violet-800">
          <Plug className="h-4 w-4" />
          Odoo 17 · Conexión simulada
        </span>
        <span className="text-violet-600">Base: fs-demo.odoo.com</span>
        <span className="text-violet-600">API: JSON-RPC</span>
        <span className="ml-auto flex items-center gap-1.5 text-violet-600">
          <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-500" />
          Período {fmtPeriodo(periodoDe(HOY))}
        </span>
      </div>

      {/* Flujo de sincronización */}
      <Card className="mb-5">
        <CardHeader
          title="Cómo se sincroniza un pago"
          subtitle="Del registro de cobranza hasta la factura conciliada en Odoo"
        />
        <div className="flex flex-wrap items-center gap-2 px-5 py-5">
          {FLUJO.map((step, i) => {
            const Icon = step.icon
            return (
              <div key={step.label} className="flex items-center gap-2">
                <div className="flex items-center gap-3 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2">
                  <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-white text-violet-600 shadow-sm">
                    <Icon className="h-4 w-4" />
                  </div>
                  <div>
                    <div className="text-xs font-semibold text-slate-700">{step.label}</div>
                    <div className="text-[11px] text-slate-400">{step.sub}</div>
                  </div>
                </div>
                {i < FLUJO.length - 1 && <ArrowRight className="h-4 w-4 shrink-0 text-slate-300" />}
              </div>
            )
          })}
        </div>
      </Card>

      {/* KPIs Odoo */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat
          label="Facturas del período"
          value={resumen.totalFacturas}
          hint={`${fmtMoneyShort(resumen.facturado)} facturado`}
          icon={<FileText className="h-4 w-4" />}
          tone="brand"
        />
        <Stat
          label="Pagadas / conciliadas"
          value={resumen.pagadas}
          hint={`${resumen.enProceso} en proceso de pago`}
          icon={<CheckCircle2 className="h-4 w-4" />}
          tone="good"
        />
        <Stat
          label="Cobranzas registradas"
          value={resumen.cobranzas}
          hint={`${fmtMoneyShort(resumen.cobrado)} cobrado`}
          icon={<Banknote className="h-4 w-4" />}
        />
        <Stat
          label="Facturas vencidas"
          value={resumen.vencidas}
          hint={`${resumen.noPagadas} sin pagar`}
          icon={<AlertTriangle className="h-4 w-4" />}
          tone={resumen.vencidas > 0 ? 'bad' : 'good'}
        />
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-5">
        {/* Cola de sincronización */}
        <Card className="lg:col-span-3">
          <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3">
            <div className="inline-flex overflow-hidden rounded-lg border border-slate-200 text-sm">
              <button
                onClick={() => setTab('facturas')}
                className={cn(
                  'px-4 py-1.5 font-medium transition',
                  tab === 'facturas' ? 'bg-brand-600 text-white' : 'text-slate-500 hover:bg-slate-50',
                )}
              >
                Facturas ({facturas.length})
              </button>
              <button
                onClick={() => setTab('cobranzas')}
                className={cn(
                  'px-4 py-1.5 font-medium transition',
                  tab === 'cobranzas' ? 'bg-brand-600 text-white' : 'text-slate-500 hover:bg-slate-50',
                )}
              >
                Cobranzas ({pagos.length})
              </button>
            </div>
            <span className="text-xs text-slate-400">
              {synced.size > 0 ? `${synced.size} sincronizados` : 'Pendientes de sincronizar'}
            </span>
          </div>

          <div className="max-h-[30rem] overflow-auto">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-white">
                <tr className="border-b border-slate-100 text-left text-xs uppercase tracking-wide text-slate-400">
                  <th className="px-5 py-2 font-medium">{tab === 'facturas' ? 'Factura' : 'Pago'}</th>
                  <th className="px-3 py-2 font-medium">Cliente</th>
                  <th className="px-3 py-2 text-right font-medium">Importe</th>
                  <th className="px-3 py-2 font-medium">Estado Odoo</th>
                  <th className="px-5 py-2 font-medium">Sync</th>
                </tr>
              </thead>
              <tbody>
                {tab === 'facturas'
                  ? facturas.map((f) => (
                      <tr
                        key={f.key}
                        onClick={() => setSel(f.key)}
                        className={cn(
                          'cursor-pointer border-b border-slate-50 hover:bg-slate-50/60',
                          f.key === sel && 'bg-brand-50/50',
                        )}
                      >
                        <td className="px-5 py-2.5">
                          <div className="font-mono text-xs text-slate-700">{f.numero}</div>
                          <div className="text-[11px] text-slate-400">{f.concepto}</div>
                        </td>
                        <td className="px-3 py-2.5 text-slate-600">{f.partner}</td>
                        <td className="px-3 py-2.5 text-right tabular-nums text-slate-800">
                          {fmtMoney(f.montoTotal)}
                        </td>
                        <td className="px-3 py-2.5">
                          <Badge tone={PAYMENT_STATE_TONE[f.paymentState]}>
                            {PAYMENT_STATE_LABEL[f.paymentState]}
                          </Badge>
                          {f.vencida && (
                            <span className="ml-1 text-[11px] text-rose-500">+{f.diasAtraso}d</span>
                          )}
                        </td>
                        <td className="px-5 py-2.5">
                          <SyncBadge done={synced.has(f.key)} syncing={syncing} />
                        </td>
                      </tr>
                    ))
                  : pagos.map((p) => (
                      <tr
                        key={p.key}
                        onClick={() => setSel(p.facturaKey)}
                        className="cursor-pointer border-b border-slate-50 hover:bg-slate-50/60"
                      >
                        <td className="px-5 py-2.5">
                          <div className="font-mono text-xs text-slate-700">{p.numero}</div>
                          <div className="text-[11px] text-slate-400">
                            {p.diario}
                            {p.nota ? ` · ${p.nota}` : ''}
                          </div>
                        </td>
                        <td className="px-3 py-2.5 text-slate-600">{p.partner}</td>
                        <td className="px-3 py-2.5 text-right tabular-nums text-slate-800">
                          {fmtMoney(p.monto)}
                        </td>
                        <td className="px-3 py-2.5">
                          <Badge
                            tone={
                              p.conciliado
                                ? 'bg-emerald-50 text-emerald-700 ring-emerald-200'
                                : 'bg-sky-50 text-sky-700 ring-sky-200'
                            }
                          >
                            {p.conciliado ? 'Conciliado' : 'Pago parcial'}
                          </Badge>
                        </td>
                        <td className="px-5 py-2.5">
                          <SyncBadge done={synced.has(p.key)} syncing={syncing} />
                        </td>
                      </tr>
                    ))}
              </tbody>
            </table>
          </div>
        </Card>

        {/* Vista previa "como se vería en Odoo" */}
        <div className="lg:col-span-2">
          {seleccionada ? (
            <OdooPreview factura={seleccionada} pagos={pagosDeFactura.map((p) => asientoPago(p))} />
          ) : (
            <Card className="p-8 text-center text-sm text-slate-400">
              No hay facturas en el período.
            </Card>
          )}
        </div>
      </div>

      {/* Mapeo conceptual */}
      <Card className="mt-5">
        <CardHeader title="Mapa de sincronización" subtitle="Cómo se traduce cada concepto a Odoo" />
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-slate-100 text-left text-xs uppercase tracking-wide text-slate-400">
              <th className="px-5 py-2 font-medium">En la herramienta</th>
              <th className="px-3 py-2 font-medium">En Odoo</th>
              <th className="px-5 py-2 font-medium">Modelo técnico</th>
            </tr>
          </thead>
          <tbody>
            {MAPEO.map((m) => (
              <tr key={m.tool} className="border-b border-slate-50">
                <td className="px-5 py-2.5 font-medium text-slate-700">{m.tool}</td>
                <td className="px-3 py-2.5 text-slate-600">{m.odoo}</td>
                <td className="px-5 py-2.5 font-mono text-xs text-violet-600">{m.objeto}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <p className="mt-4 px-1 text-xs text-slate-400">
        Demo · la conexión a Odoo está simulada. Los documentos y asientos mostrados son los que la
        herramienta generaría vía API. La indexación por ICC se resuelve acá y la factura se emite en
        Odoo con el valor ya recalculado.
      </p>
    </div>
  )
}

function SyncBadge({ done, syncing }: { done: boolean; syncing: boolean }) {
  if (done)
    return (
      <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-600">
        <CheckCircle2 className="h-3.5 w-3.5" /> Sincronizado
      </span>
    )
  return (
    <span className="inline-flex items-center gap-1 text-xs font-medium text-amber-600">
      {syncing ? <RefreshCw className="h-3.5 w-3.5 animate-spin" /> : <Clock className="h-3.5 w-3.5" />}
      Pendiente
    </span>
  )
}

function OdooPreview({ factura, pagos }: { factura: OdooFactura; pagos: Asiento[] }) {
  const asiento = asientoFactura(factura)
  return (
    <div className="space-y-4">
      {/* Factura estilo Odoo */}
      <Card className="overflow-hidden">
        <div className="flex items-center justify-between bg-[#714B67] px-5 py-3 text-white">
          <div className="flex items-center gap-2">
            <Building2 className="h-4 w-4" />
            <span className="text-sm font-semibold">Factura de cliente</span>
          </div>
          <span className="font-mono text-xs opacity-90">{factura.numero}</span>
        </div>
        <div className="p-5">
          <div className="flex items-start justify-between">
            <div>
              <div className="text-xs text-slate-400">Cliente</div>
              <div className="font-semibold text-slate-800">{factura.partner}</div>
              <div className="mt-2 text-xs text-slate-400">Fecha factura</div>
              <div className="text-sm text-slate-600">{fmtDate(factura.fecha)}</div>
            </div>
            <Badge tone={PAYMENT_STATE_TONE[factura.paymentState]} className="text-xs">
              {PAYMENT_STATE_LABEL[factura.paymentState]}
            </Badge>
          </div>

          <table className="mt-4 w-full text-sm">
            <thead>
              <tr className="border-b border-slate-100 text-left text-[11px] uppercase tracking-wide text-slate-400">
                <th className="py-1.5 font-medium">Concepto</th>
                <th className="py-1.5 text-right font-medium">Importe</th>
              </tr>
            </thead>
            <tbody>
              <tr className="border-b border-slate-50">
                <td className="py-2 text-slate-600">{factura.concepto}</td>
                <td className="py-2 text-right tabular-nums text-slate-800">
                  {fmtMoney(factura.montoTotal)}
                </td>
              </tr>
            </tbody>
          </table>

          <div className="mt-3 space-y-1 border-t border-slate-100 pt-3 text-sm">
            <Row label="Total" value={fmtMoney(factura.montoTotal)} bold />
            <Row label="Pagado / conciliado" value={fmtMoney(factura.montoPagado)} tone="text-emerald-600" />
            <Row label="Adeudado" value={fmtMoney(factura.saldo)} tone={factura.saldo > 0 ? 'text-rose-600' : 'text-slate-500'} />
          </div>
        </div>
      </Card>

      {/* Asientos */}
      <AsientoCard asiento={asiento} />
      {pagos.map((a) => (
        <AsientoCard key={a.referencia} asiento={a} />
      ))}
    </div>
  )
}

function AsientoCard({ asiento }: { asiento: Asiento }) {
  const debe = asiento.lineas.reduce((s, l) => s + l.debe, 0)
  const haber = asiento.lineas.reduce((s, l) => s + l.haber, 0)
  const balanceado = Math.round(debe - haber) === 0
  return (
    <Card className="overflow-hidden">
      <div className="flex items-center justify-between border-b border-slate-100 px-4 py-2.5">
        <span className="text-xs font-semibold text-slate-700">{asiento.titulo}</span>
        <span className="font-mono text-[11px] text-slate-400">{asiento.referencia}</span>
      </div>
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-[11px] uppercase tracking-wide text-slate-400">
            <th className="px-4 py-1.5 font-medium">Cuenta</th>
            <th className="px-3 py-1.5 text-right font-medium">Debe</th>
            <th className="px-4 py-1.5 text-right font-medium">Haber</th>
          </tr>
        </thead>
        <tbody>
          {asiento.lineas.map((l, i) => (
            <tr key={i} className="border-t border-slate-50">
              <td className="px-4 py-2 text-xs text-slate-600">{l.cuenta}</td>
              <td className="px-3 py-2 text-right tabular-nums text-slate-800">
                {l.debe > 0 ? fmtMoney(l.debe) : '—'}
              </td>
              <td className="px-4 py-2 text-right tabular-nums text-slate-800">
                {l.haber > 0 ? fmtMoney(l.haber) : '—'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="flex items-center justify-end gap-2 border-t border-slate-100 px-4 py-2 text-[11px] text-emerald-600">
        <CheckCircle2 className="h-3.5 w-3.5" />
        {balanceado ? 'Asiento balanceado' : 'Descuadre'}
      </div>
    </Card>
  )
}

function Row({
  label,
  value,
  bold,
  tone,
}: {
  label: string
  value: string
  bold?: boolean
  tone?: string
}) {
  return (
    <div className="flex items-center justify-between">
      <span className="text-slate-500">{label}</span>
      <span className={cn('tabular-nums', bold ? 'font-bold text-slate-900' : 'font-medium', tone)}>
        {value}
      </span>
    </div>
  )
}
