// ===== Capa de vinculación con Odoo (simulada) =====
// La herramienta resuelve el cálculo indexado y la cobranza; a Odoo se le
// empujan los hechos económicos: facturas de cliente, registros de pago y
// sus asientos contables, conciliados entre sí.

import type { MedioPago, PlanCredito } from './types'
import { HOY } from './finance'
import { addMonthsPeriodo, diffDias, periodoDe } from '../lib/format'

export type OdooMoveState = 'draft' | 'posted'
export type OdooPaymentState = 'paid' | 'partial' | 'not_paid'

// Plan de cuentas (simplificado, estilo Argentina)
export const CUENTAS = {
  caja: '1.1.01.001 · Caja',
  banco: '1.1.02.001 · Banco c/c',
  mercadopago: '1.1.02.005 · MercadoPago',
  deudores: '1.1.03.001 · Deudores por crédito de vivienda',
  ingresos: '4.1.01.001 · Ingresos por financiación de vivienda',
} as const

const CUENTA_MEDIO: Record<MedioPago, string> = {
  efectivo: CUENTAS.caja,
  transferencia: CUENTAS.banco,
  mercadopago: CUENTAS.mercadopago,
}

const DIARIO_MEDIO: Record<MedioPago, string> = {
  efectivo: 'Caja',
  transferencia: 'Banco',
  mercadopago: 'MercadoPago',
}

export interface OdooFactura {
  key: string // creditoId:cuotaRef
  numero: string // INV/2026/0007
  partnerId: string
  partner: string
  creditoId: string
  cuotaRef: string
  concepto: string
  fecha: string
  periodo: string
  montoTotal: number
  montoPagado: number
  saldo: number
  state: OdooMoveState
  paymentState: OdooPaymentState
  vencida: boolean
  diasAtraso: number
}

export interface OdooPago {
  key: string
  numero: string // BNK1/2026/0042
  partner: string
  facturaKey: string
  fecha: string
  monto: number
  medio: MedioPago
  diario: string
  conciliado: boolean
  nota?: string
}

export interface AsientoLinea {
  cuenta: string
  debe: number
  haber: number
}

export interface Asiento {
  titulo: string
  referencia: string
  fecha: string
  lineas: AsientoLinea[]
}

const PERIODO_ACTUAL = periodoDe(HOY)

/** Facturas del período corriente: una por cuota cuyo vencimiento cae en el mes. */
export function facturasDelPeriodo(planes: PlanCredito[], hoy: string = HOY): OdooFactura[] {
  const periodoActual = periodoDe(hoy)
  const out: OdooFactura[] = []

  for (const p of planes) {
    for (const l of p.lineas) {
      if (l.periodo !== periodoActual) continue
      const dias = diffDias(l.vencimiento, hoy)
      const paymentState: OdooPaymentState =
        l.estado === 'pagada' ? 'paid' : l.pagado > 0 ? 'partial' : 'not_paid'
      out.push({
        key: `${p.credito.id}:${l.ref}`,
        numero: '',
        partnerId: p.credito.id,
        partner: p.credito.familia,
        creditoId: p.credito.id,
        cuotaRef: l.ref,
        concepto: `${l.tipo === 'adelanto' ? 'Adelanto' : 'Cuota'} ${l.nro} · ${p.credito.modeloVivienda}`,
        fecha: l.vencimiento,
        periodo: l.periodo,
        montoTotal: Math.round(l.monto),
        montoPagado: Math.round(Math.min(l.pagado, l.monto)),
        saldo: Math.round(l.saldo),
        state: 'posted',
        paymentState,
        vencida: dias > 0 && paymentState !== 'paid',
        diasAtraso: Math.max(0, dias),
      })
    }
  }

  out.sort((a, b) => a.partner.localeCompare(b.partner))
  const anio = periodoActual.slice(0, 4)
  out.forEach((f, i) => (f.numero = `INV/${anio}/${String(i + 1).padStart(4, '0')}`))
  return out
}

/** Pagos (cobranzas) registrados en el período corriente, ligados a su factura. */
export function pagosDelPeriodo(planes: PlanCredito[], hoy: string = HOY): OdooPago[] {
  const periodoActual = periodoDe(hoy)
  const out: OdooPago[] = []

  for (const p of planes) {
    for (const pago of p.credito.pagos) {
      if (periodoDe(pago.fecha) !== periodoActual) continue
      const linea = p.lineas.find((l) => l.ref === pago.cuotaRef)
      const conciliado = linea ? linea.estado === 'pagada' : false
      out.push({
        key: pago.id,
        numero: '',
        partner: p.credito.familia,
        facturaKey: `${p.credito.id}:${pago.cuotaRef}`,
        fecha: pago.fecha,
        monto: Math.round(pago.monto),
        medio: pago.medio,
        diario: DIARIO_MEDIO[pago.medio],
        conciliado,
        nota: pago.nota,
      })
    }
  }

  out.sort((a, b) => a.fecha.localeCompare(b.fecha))
  const anio = periodoActual.slice(0, 4)
  out.forEach((p, i) => (p.numero = `BNK1/${anio}/${String(i + 1).padStart(4, '0')}`))
  return out
}

/** Asiento que genera Odoo al confirmar la factura de la cuota. */
export function asientoFactura(f: OdooFactura): Asiento {
  return {
    titulo: 'Asiento de la factura',
    referencia: f.numero,
    fecha: f.fecha,
    lineas: [
      { cuenta: CUENTAS.deudores, debe: f.montoTotal, haber: 0 },
      { cuenta: CUENTAS.ingresos, debe: 0, haber: f.montoTotal },
    ],
  }
}

/** Asiento que genera Odoo al registrar el pago (cobranza). */
export function asientoPago(p: OdooPago): Asiento {
  return {
    titulo: 'Asiento de la cobranza',
    referencia: p.numero,
    fecha: p.fecha,
    lineas: [
      { cuenta: CUENTA_MEDIO[p.medio], debe: p.monto, haber: 0 },
      { cuenta: CUENTAS.deudores, debe: 0, haber: p.monto },
    ],
  }
}

export interface ResumenOdoo {
  periodo: string
  totalFacturas: number
  facturado: number
  pagadas: number
  enProceso: number
  noPagadas: number
  vencidas: number
  cobranzas: number
  cobrado: number
  conciliadas: number
}

export function resumenOdoo(facturas: OdooFactura[], pagos: OdooPago[]): ResumenOdoo {
  return {
    periodo: PERIODO_ACTUAL,
    totalFacturas: facturas.length,
    facturado: facturas.reduce((s, f) => s + f.montoTotal, 0),
    pagadas: facturas.filter((f) => f.paymentState === 'paid').length,
    enProceso: facturas.filter((f) => f.paymentState === 'partial').length,
    noPagadas: facturas.filter((f) => f.paymentState === 'not_paid').length,
    vencidas: facturas.filter((f) => f.vencida).length,
    cobranzas: pagos.length,
    cobrado: pagos.reduce((s, p) => s + p.monto, 0),
    conciliadas: pagos.filter((p) => p.conciliado).length,
  }
}

export const PAYMENT_STATE_LABEL: Record<OdooPaymentState, string> = {
  paid: 'Pagada',
  partial: 'En proceso de pago',
  not_paid: 'No pagada',
}

export const PAYMENT_STATE_TONE: Record<OdooPaymentState, string> = {
  paid: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  partial: 'bg-sky-50 text-sky-700 ring-sky-200',
  not_paid: 'bg-slate-100 text-slate-600 ring-slate-200',
}

// Mapa conceptual herramienta <-> Odoo (para la explicación en pantalla)
export const MAPEO: Array<{ tool: string; odoo: string; objeto: string }> = [
  { tool: 'Familia', odoo: 'Cliente', objeto: 'res.partner' },
  { tool: 'Cuota del mes (indexada)', odoo: 'Factura de cliente', objeto: 'account.move' },
  { tool: 'Confirmar la cuota', odoo: 'Asiento: D Deudores / H Ingresos', objeto: 'account.move.line' },
  { tool: 'Pago registrado', odoo: 'Registro de pago', objeto: 'account.payment' },
  { tool: 'Asiento del pago', odoo: 'D Caja/Banco / H Deudores', objeto: 'account.move.line' },
  { tool: 'Imputación del pago', odoo: 'Conciliación factura ↔ pago', objeto: 'account.partial.reconcile' },
  { tool: 'Pago "de a puchitos"', odoo: 'Varios pagos → factura parcial', objeto: 'account.payment[]' },
]
