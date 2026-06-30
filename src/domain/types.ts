// ===== Modelo de dominio: microcréditos para vivienda indexados por ICC =====

export type EstadoCuota =
  | 'pendiente'
  | 'parcial'
  | 'pagada'
  | 'vencida'
  | 'mora'

export type EstadoCredito =
  | 'adelanto'      // todavía pagando el adelanto (la vivienda aún no se construye)
  | 'en_curso'      // al día con las cuotas del crédito
  | 'mora'          // tiene al menos una cuota con +30 días de atraso
  | 'finalizado'    // crédito totalmente pagado

export type MedioPago = 'efectivo' | 'transferencia' | 'mercadopago'

export interface IndiceICC {
  periodo: string   // 'YYYY-MM'
  valor: number     // variación mensual, ej. 0.042 = 4,2%
  definitivo: boolean // false = provisorio (último disponible), true = publicado definitivo
}

export interface Pago {
  id: string
  fecha: string       // ISO 'YYYY-MM-DD'
  monto: number
  medio: MedioPago
  cuotaRef: string    // a qué línea del plan se imputa (ej. 'C-3' o 'A-1')
  nota?: string
}

export interface Credito {
  id: string
  familia: string
  modeloVivienda: string
  montoTotal: number
  adelantoPct: number       // 0.25
  adelantoCuotas: number    // 1..6
  plazoCuotas: number       // 1..24
  tasaAnual: number         // 0.10
  vencimientoAdelanto: string       // ISO de la 1ª cuota del adelanto
  vencimientoPrimeraCuota: string   // ISO de la 1ª cuota del crédito
  scoringTIRR?: number
  pagos: Pago[]
}

// ===== Líneas de plan calculadas (derivadas, no se persisten) =====

export interface PlanLinea {
  ref: string           // 'A-1' (adelanto) | 'C-3' (cuota)
  tipo: 'adelanto' | 'cuota'
  nro: number
  periodo: string       // 'YYYY-MM'
  vencimiento: string   // ISO
  montoBase: number     // valor sin indexar (cuota 1 del francés)
  factorICC: number     // factor acumulado de indexación
  monto: number         // valor esperado actual (montoBase * factorICC)
  pagado: number
  saldo: number
  estado: EstadoCuota
  diasAtraso: number
}

export interface PlanCredito {
  credito: Credito
  lineas: PlanLinea[]
  estado: EstadoCredito
  totalEsperado: number
  totalPagado: number
  saldoTotal: number
  adelantoCompleto: boolean
  fechaFinEstimada: string | null  // gatillo de construcción
}
