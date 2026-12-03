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
  definitivo: boolean // false = provisorio, true = definitivo
}

export interface Pago {
  id: string
  fecha: string       // ISO 'YYYY-MM-DD'
  monto: number
  medio: MedioPago
  cuotaRef: string    // a qué línea del plan se imputó por FIFO (ej. 'C-3' o 'A-1')
  nota?: string
  comprobanteUrl?: string
  cargadoPor?: string // Usuario que cargó el pago (auditoría)
}

export interface NotaFamilia {
  id: string
  fecha: string       // ISO 'YYYY-MM-DD HH:mm'
  texto: string
  autor: string       // Nombre del ejecutivo que escribe la nota
}

export interface Credito {
  id: string
  familia: string
  telefono?: string
  barrio?: string
  modeloVivienda: string
  montoTotal: number
  adelantoPct: number       // 0.25
  adelantoCuotas: number    // 1..6
  plazoCuotas: number       // 1..24
  tasaAnual: number         // 0.10
  diaVencimiento: number // Día del vencimiento de las cuotas financiadas
  ejecutivoAsignado: string  // 'Rodrigo (Ejecutivo)' | 'Julieta (Ejecutiva)'
  vencimientoAdelanto: string       // ISO de la 1ª cuota del adelanto
  vencimientoPrimeraCuota: string   // ISO de la 1ª cuota del crédito
  scoringTIRR?: number
  pagos: Pago[]
  notas?: NotaFamilia[]     // Bitácora / Timeline de cobranza y promesas de pago
}

// ===== Líneas de plan calculadas (derivadas) =====

export interface PlanLinea {
  ref: string           // 'A-1' (adelanto) | 'C-3' (cuota)
  tipo: 'adelanto' | 'cuota'
  nro: number
  periodo: string       // 'YYYY-MM'
  vencimiento: string   // ISO
  montoBase: number     // valor sin indexar
  factorICC: number     // factor acumulado de indexación
  monto: number         // valor esperado actual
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
  fechaFinEstimada: string | null
}
