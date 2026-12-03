import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Select } from '../components/Select'
import { Calculator, Sparkles, FileCheck2 } from 'lucide-react'
import { PageHeader } from '../components/Layout'
import { Badge, Button, Card, CardHeader, Field, Stat, inputClass } from '../components/ui'
import { useStore } from '../store/useStore'
import { generarPlan, indicesPorPeriodo, montoFinanciado, cuotaFrancesa } from '../domain/finance'
import { fmtDate, fmtMoney, fmtMoneyShort, fmtPct } from '../lib/format'
import { cn } from '../lib/cn'
import type { Credito } from '../domain/types'

export default function Simulador() {
  const navigate = useNavigate()
  const indices = useStore((s) => s.indices)
  const crearCredito = useStore((s) => s.crearCredito)

  const [familia, setFamilia] = useState('')
  const [modelo, setModelo] = useState('Módulo 48m²')
  const [montoTotal, setMontoTotal] = useState(10_000_000)
  const [modoAdelanto, setModoAdelanto] = useState<'pct' | 'monto'>('pct')
  const [adelantoPct, setAdelantoPct] = useState(25)
  const [adelantoMonto, setAdelantoMonto] = useState(2_500_000)
  const [adelantoCuotas, setAdelantoCuotas] = useState(3)
  const [plazo, setPlazo] = useState(24)
  const [tasa, setTasa] = useState(10)
  const [vencAdelanto, setVencAdelanto] = useState('2026-07-10')
  const [vencPrimera, setVencPrimera] = useState('2026-11-10')

  const pct = modoAdelanto === 'pct' ? adelantoPct / 100 : adelantoMonto / montoTotal

  const draft: Credito = useMemo(
    () => ({
      id: 'draft',
      familia: familia || 'Nueva familia',
      modeloVivienda: modelo,
      montoTotal,
      adelantoPct: pct,
      adelantoCuotas,
      plazoCuotas: plazo,
      tasaAnual: tasa / 100,
      diaVencimiento: 10,
      ejecutivoAsignado: 'Simulación',
      vencimientoAdelanto: vencAdelanto,
      vencimientoPrimeraCuota: vencPrimera,
      pagos: [],
    }),
    [familia, modelo, montoTotal, pct, adelantoCuotas, plazo, tasa, vencAdelanto, vencPrimera],
  )

  const plan = useMemo(() => generarPlan(draft, indicesPorPeriodo(indices)), [draft, indices])

  const financiado = montoFinanciado(draft)
  const primeraCuota = cuotaFrancesa(financiado, draft.tasaAnual, draft.plazoCuotas)
  const totalAdelanto = montoTotal * pct
  const totalPlan = plan.totalEsperado

  const crear = () => {
    const id = crearCredito({
      familia: familia || 'Nueva familia',
      modeloVivienda: modelo,
      montoTotal,
      adelantoPct: pct,
      adelantoCuotas,
      plazoCuotas: plazo,
      tasaAnual: tasa / 100,
      diaVencimiento: 10,
      ejecutivoAsignado: 'Simulación',
      vencimientoAdelanto: vencAdelanto,
      vencimientoPrimeraCuota: vencPrimera,
    })
    navigate(`/simulador/ejemplos/${id}`)
  }

  return (
    <div>
      <PageHeader
        title="Simulador de cotizaciones"
        subtitle="Simulación local para Ventas: no crea cotizaciones en Odoo ni créditos en la cartera operativa."
      />

      <div className="grid gap-5 lg:grid-cols-5">
        {/* Form */}
        <Card className="lg:col-span-2">
          <CardHeader title="Parámetros de la cotización" />
          <div className="space-y-4 p-5">
            <div className="grid grid-cols-2 gap-3">
              <Field label="Familia">
                <input className={inputClass} value={familia} placeholder="Apellido"
                  onChange={(e) => setFamilia(e.target.value)} />
              </Field>
              <Field label="Modelo de vivienda">
                <input className={inputClass} value={modelo}
                  onChange={(e) => setModelo(e.target.value)} />
              </Field>
            </div>

            <Field label="Monto total (ARS)" hint="Entre $5M y $16M según el modelo.">
              <input className={inputClass} type="number" value={montoTotal}
                onChange={(e) => setMontoTotal(+e.target.value)} />
            </Field>

            <div>
              <div className="mb-1 flex items-center justify-between">
                <span className="text-xs font-medium text-slate-600">Adelanto</span>
                <div className="inline-flex overflow-hidden rounded-lg border border-slate-200 text-xs">
                  {(['pct', 'monto'] as const).map((m) => (
                    <button
                      key={m}
                      onClick={() => setModoAdelanto(m)}
                      className={cn(
                        'px-2.5 py-1 font-medium transition',
                        modoAdelanto === m ? 'bg-brand-600 text-white' : 'text-slate-500 hover:bg-slate-50',
                      )}
                    >
                      {m === 'pct' ? '%' : '$'}
                    </button>
                  ))}
                </div>
              </div>
              {modoAdelanto === 'pct' ? (
                <input className={inputClass} type="number" value={adelantoPct}
                  onChange={(e) => setAdelantoPct(+e.target.value)} />
              ) : (
                <input className={inputClass} type="number" value={adelantoMonto}
                  onChange={(e) => setAdelantoMonto(+e.target.value)} />
              )}
              <span className="mt-1 block text-[11px] text-slate-400">
                {fmtMoney(totalAdelanto)} ({fmtPct(pct, 0)}) · se financian {fmtMoney(financiado)}
              </span>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <Field label="Adelanto en (cuotas)">
                <Select aria-label="Adelanto en cuotas" className={inputClass} value={adelantoCuotas}
                  onChange={(e) => setAdelantoCuotas(+e.target.value)}>
                  {[1, 2, 3, 4, 5, 6].map((n) => (
                    <option key={n} value={n}>{n} {n === 1 ? 'pago' : 'cuotas'}</option>
                  ))}
                </Select>
              </Field>
              <Field label="Plazo del crédito">
                <Select aria-label="Plazo del crédito" className={inputClass} value={plazo}
                  onChange={(e) => setPlazo(+e.target.value)}>
                  {Array.from({ length: 24 }, (_, i) => i + 1).map((n) => (
                    <option key={n} value={n}>{n} cuotas</option>
                  ))}
                </Select>
              </Field>
            </div>

            <Field label="Tasa efectiva anual (%) — sistema francés" hint="Configurable por contrato. Se convierte a tasa mensual equivalente.">
              <input className={inputClass} type="number" step="0.5" value={tasa}
                onChange={(e) => setTasa(+e.target.value)} />
            </Field>

            <div className="grid grid-cols-2 gap-3">
              <Field label="Vencimiento adelanto">
                <input className={inputClass} type="date" value={vencAdelanto}
                  onChange={(e) => setVencAdelanto(e.target.value)} />
              </Field>
              <Field label="Vencimiento 1ª cuota">
                <input className={inputClass} type="date" value={vencPrimera}
                  onChange={(e) => setVencPrimera(e.target.value)} />
              </Field>
            </div>

            <Button onClick={crear} className="w-full">
              <FileCheck2 className="h-4 w-4" />
              Abrir ficha de simulación
            </Button>
          </div>
        </Card>

        {/* Preview */}
        <div className="space-y-5 lg:col-span-3">
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <Stat label="Monto financiado" value={fmtMoneyShort(financiado)} icon={<Calculator className="h-4 w-4" />} />
            <Stat label="1ª cuota (francés)" value={fmtMoney(primeraCuota)} tone="brand" info="La primera cuota se calcula por sistema francés, con la tasa mensual equivalente a la tasa efectiva anual del contrato. Las posteriores se proyectan con el ICC disponible." icon={<Sparkles className="h-4 w-4" />} />
            <Stat label="Cuota adelanto" value={fmtMoney(totalAdelanto / adelantoCuotas)} hint={`× ${adelantoCuotas}`} />
            <Stat label="Total plan (proyectado)" value={fmtMoneyShort(totalPlan)} info="Adelanto más cuotas indexadas según la proyección. Es una simulación local, no una cotización real de Odoo." />
          </div>

          <Card>
            <CardHeader
              title="Plan de pagos generado"
              subtitle="La 1ª cuota se calcula por sistema francés; las siguientes se proyectan con el ICC cargado."
              right={<Badge tone="bg-brand-50 text-brand-700 ring-brand-200">{plan.lineas.length} líneas</Badge>}
            />
            <div className="max-h-[28rem] overflow-auto">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-white">
                  <tr className="border-b border-slate-100 text-left text-xs uppercase tracking-wide text-slate-400">
                    <th className="px-5 py-2 font-medium">#</th>
                    <th className="px-3 py-2 font-medium">Concepto</th>
                    <th className="px-3 py-2 font-medium">Vencimiento</th>
                    <th className="px-3 py-2 text-right font-medium">Ajuste ICC</th>
                    <th className="px-5 py-2 text-right font-medium">Monto</th>
                  </tr>
                </thead>
                <tbody>
                  {plan.lineas.map((l) => (
                    <tr key={l.ref} className="border-b border-slate-50">
                      <td className="px-5 py-2 tabular-nums text-slate-400">{l.ref}</td>
                      <td className="px-3 py-2">
                        {l.tipo === 'adelanto' ? (
                          <span className="text-violet-700">Adelanto {l.nro}/{adelantoCuotas}</span>
                        ) : (
                          <span className="text-slate-700">Cuota {l.nro}/{plazo}</span>
                        )}
                      </td>
                      <td className="px-3 py-2 text-slate-500">{fmtDate(l.vencimiento)}</td>
                      <td className="px-3 py-2 text-right tabular-nums text-slate-400">
                        {l.tipo === 'cuota' && l.factorICC > 1 ? `×${l.factorICC.toFixed(3)}` : '—'}
                      </td>
                      <td className="px-5 py-2 text-right font-medium tabular-nums text-slate-800">
                        {fmtMoney(l.monto)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      </div>
    </div>
  )
}
