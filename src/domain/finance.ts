import type {
  Credito,
  EstadoCredito,
  EstadoCuota,
  IndiceICC,
  PlanCredito,
  PlanLinea,
} from './types'
import { addMonthsISO, addMonthsPeriodo, diffDias, periodoDe } from '../lib/format'

// Fecha "de hoy" del sistema. Fijada para que la demo sea estable y
// coincida con el contexto del documento (junio 2026).
export const HOY = '2026-06-30'

// Umbral de mora configurable (RF-25). Hoy 30 días.
export const DIAS_MORA = 30

// Desfasaje de publicación del ICC (RF-11): la cuota de un mes se ajusta
// con el ICC de 2 meses antes. Ej.: cuota de junio = cuota de mayo × (1 + ICC de abril).
export const LAG_ICC = 2

/** Monto que se financia (total menos adelanto). */
export function montoFinanciado(c: Credito): number {
  return c.montoTotal * (1 - c.adelantoPct)
}

/**
 * Valor de la primera cuota por sistema francés (RF-02).
 *   cuota = P · i·(1+i)^n / ((1+i)^n − 1)
 * con i = (1 + tasa anual efectiva)^(1/12) − 1 y n = cantidad de cuotas.
 */
export function cuotaFrancesa(P: number, tasaAnual: number, n: number): number {
  const i = Math.expm1(Math.log1p(tasaAnual) / 12)
  if (i === 0) return P / n
  const factor = (i * Math.pow(1 + i, n)) / (Math.pow(1 + i, n) - 1)
  return P * factor
}

type IndiceMap = Record<string, IndiceICC>

export function indicesPorPeriodo(indices: IndiceICC[]): IndiceMap {
  const map: IndiceMap = {}
  for (const idx of indices) map[idx.periodo] = idx
  return map
}

function estadoLinea(
  monto: number,
  pagado: number,
  vencimiento: string,
  hoy: string,
): { estado: EstadoCuota; diasAtraso: number } {
  const saldo = monto - pagado
  if (saldo <= 1) return { estado: 'pagada', diasAtraso: 0 }

  const dias = diffDias(vencimiento, hoy) // hoy - vencimiento
  if (dias > 0) {
    // vencida
    if (dias > DIAS_MORA) return { estado: 'mora', diasAtraso: dias }
    if (pagado > 0) return { estado: 'parcial', diasAtraso: dias }
    return { estado: 'vencida', diasAtraso: dias }
  }
  if (pagado > 0) return { estado: 'parcial', diasAtraso: 0 }
  return { estado: 'pendiente', diasAtraso: 0 }
}

/**
 * Genera el plan de pagos completo de un crédito (RF-03) aplicando:
 *  - adelanto en 1..6 cuotas (no indexado, plazo corto),
 *  - cuotas del crédito por sistema francés indexadas mes a mes por ICC (RF-10),
 *  - desfasaje de publicación del índice (RF-11),
 *  - imputación de los pagos cargados (incluye parciales "de a puchitos", RF-19).
 *
 * Es una función pura: ante cualquier cambio de ICC o de pagos, recalcula todo.
 */
export function generarPlan(
  c: Credito,
  indices: IndiceMap,
  hoy: string = HOY,
): PlanCredito {
  const lineas: PlanLinea[] = []

  // Pagos imputados por línea
  const pagadoPorRef: Record<string, number> = {}
  for (const p of c.pagos) {
    pagadoPorRef[p.cuotaRef] = (pagadoPorRef[p.cuotaRef] ?? 0) + p.monto
  }

  // ---- Cuotas del adelanto (no indexadas) ----
  const montoAdelanto = c.montoTotal * c.adelantoPct
  const cuotaAdelanto = montoAdelanto / c.adelantoCuotas
  for (let k = 1; k <= c.adelantoCuotas; k++) {
    const ref = `A-${k}`
    const vencimiento = addMonthsISO(c.vencimientoAdelanto, k - 1)
    const pagado = pagadoPorRef[ref] ?? 0
    const { estado, diasAtraso } = estadoLinea(cuotaAdelanto, pagado, vencimiento, hoy)
    lineas.push({
      ref,
      tipo: 'adelanto',
      nro: k,
      periodo: periodoDe(vencimiento),
      vencimiento,
      montoBase: cuotaAdelanto,
      factorICC: 1,
      monto: cuotaAdelanto,
      pagado,
      saldo: Math.max(0, cuotaAdelanto - pagado),
      estado,
      diasAtraso,
    })
  }

  // ---- Cuotas del crédito (francés + indexación ICC) ----
  const cuota1 = cuotaFrancesa(montoFinanciado(c), c.tasaAnual, c.plazoCuotas)
  let factor = 1
  for (let n = 1; n <= c.plazoCuotas; n++) {
    const ref = `C-${n}`
    const vencimiento = addMonthsISO(c.vencimientoPrimeraCuota, n - 1)
    const periodo = periodoDe(vencimiento)

    if (n > 1) {
      // Cuota(n) = Cuota(n−1) × (1 + ICC del mes con desfasaje)
      const periodoIndice = addMonthsPeriodo(periodo, -LAG_ICC)
      const icc = indices[periodoIndice]?.valor ?? 0
      factor *= 1 + icc
    }

    const monto = cuota1 * factor
    const pagado = pagadoPorRef[ref] ?? 0
    const { estado, diasAtraso } = estadoLinea(monto, pagado, vencimiento, hoy)
    lineas.push({
      ref,
      tipo: 'cuota',
      nro: n,
      periodo,
      vencimiento,
      montoBase: cuota1,
      factorICC: factor,
      monto,
      pagado,
      saldo: Math.max(0, monto - pagado),
      estado,
      diasAtraso,
    })
  }

  // ---- Agregados y estado del crédito ----
  const totalEsperado = lineas.reduce((s, l) => s + l.monto, 0)
  const totalPagado = lineas.reduce((s, l) => s + Math.min(l.pagado, l.monto), 0)
  const saldoTotal = lineas.reduce((s, l) => s + l.saldo, 0)

  const adelanto = lineas.filter((l) => l.tipo === 'adelanto')
  const adelantoCompleto = adelanto.every((l) => l.estado === 'pagada')

  const estado = derivarEstado(lineas, adelantoCompleto)
  const fechaFinEstimada = estimarFin(c, lineas, adelantoCompleto)

  return {
    credito: c,
    lineas,
    estado,
    totalEsperado,
    totalPagado,
    saldoTotal,
    adelantoCompleto,
    fechaFinEstimada,
  }
}

function derivarEstado(lineas: PlanLinea[], adelantoCompleto: boolean): EstadoCredito {
  if (lineas.every((l) => l.estado === 'pagada')) return 'finalizado'
  if (lineas.some((l) => l.estado === 'mora')) return 'mora'
  if (!adelantoCompleto) return 'adelanto'
  return 'en_curso'
}

/**
 * Gatillo de construcción (RF-35): una vez completado el adelanto, se estima
 * la fecha de finalización del crédito a partir del vencimiento de la última cuota.
 */
function estimarFin(
  c: Credito,
  lineas: PlanLinea[],
  adelantoCompleto: boolean,
): string | null {
  if (!adelantoCompleto && c.adelantoCuotas > 0) {
    // Si todavía paga el adelanto, proyectamos desde la primera cuota teórica.
    return addMonthsISO(c.vencimientoPrimeraCuota, c.plazoCuotas - 1)
  }
  const ultima = lineas.filter((l) => l.tipo === 'cuota').at(-1)
  return ultima?.vencimiento ?? null
}

// ===== KPIs de cartera =====

export interface KpiCartera {
  totalCreditos: number
  alDia: number
  enMora: number
  enAdelanto: number
  finalizados: number
  saldoCartera: number
  esperadoMes: number
  cobradoMes: number
  cobrabilidadMes: number // 0..1
  cuotasVencidas: number
  montoEnMora: number
}

export function kpisCartera(planes: PlanCredito[], hoy: string = HOY): KpiCartera {
  const periodoActual = periodoDe(hoy)
  let esperadoMes = 0
  let cobradoMes = 0
  let cuotasVencidas = 0
  let montoEnMora = 0

  for (const p of planes) {
    for (const l of p.lineas) {
      if (l.periodo === periodoActual) {
        esperadoMes += l.monto
        cobradoMes += Math.min(l.pagado, l.monto)
      }
      if (l.estado === 'vencida' || l.estado === 'mora') {
        cuotasVencidas += 1
        montoEnMora += l.saldo
      }
    }
  }

  return {
    totalCreditos: planes.length,
    alDia: planes.filter((p) => p.estado === 'en_curso').length,
    enMora: planes.filter((p) => p.estado === 'mora').length,
    enAdelanto: planes.filter((p) => p.estado === 'adelanto').length,
    finalizados: planes.filter((p) => p.estado === 'finalizado').length,
    saldoCartera: planes.reduce((s, p) => s + p.saldoTotal, 0),
    esperadoMes,
    cobradoMes,
    cobrabilidadMes: esperadoMes > 0 ? cobradoMes / esperadoMes : 1,
    cuotasVencidas,
    montoEnMora,
  }
}

export const ESTADO_CREDITO_LABEL: Record<EstadoCredito, string> = {
  adelanto: 'Pagando adelanto',
  en_curso: 'Al día',
  mora: 'En mora',
  finalizado: 'Finalizado',
}

export const ESTADO_CUOTA_LABEL: Record<EstadoCuota, string> = {
  pendiente: 'Pendiente',
  parcial: 'Pago parcial',
  pagada: 'Pagada',
  vencida: 'Vencida',
  mora: 'En mora',
}
