import { ESTADO_CREDITO_LABEL } from '../domain/finance'
import { solicitarApi } from './api'

export const MEDIOS_COBRO = {
  transferencia: 'Transferencia',
  deposito: 'Depósito',
  efectivo: 'Efectivo',
  mercadopago: 'Mercado Pago',
} as const

export type MedioCobro = keyof typeof MEDIOS_COBRO

export interface CuotaCobranza {
  ref: string
  vencimiento: string
  montoCentavos: number
  pagadoCentavos: number
  saldoCentavos: number
  diasAtraso: number
}

export interface CreditoCobranza {
  id: number
  familia: string
  telefono: string | null
  barrio: string | null
  diaVencimiento: 5 | 10 | 20
  ejecutivo: { id: number; nombre: string }
  pendiente: CuotaCobranza | null
  proximoVencimiento: string | null
  cuotasPagadas: number
  cantidadCuotas: number
  saldoTotalCentavos: number
  estado: EstadoCartera
}

export const ESTADO_CARTERA_LABEL = { ...ESTADO_CREDITO_LABEL, sin_plan: 'Sin plan' }
export type EstadoCartera = keyof typeof ESTADO_CARTERA_LABEL

export interface CarteraCobranza {
  periodo: string
  esAdmin: boolean
  creditos: CreditoCobranza[]
  resumen: {
    serie: { periodo: string; esperadoCentavos: number; cobradoCentavos: number }[]
    cuotasEnMora: number
    montoEnMoraCentavos: number
  }
}

export interface PagoPorMedio {
  medio: MedioCobro
  montoCentavos: number
  comprobanteUrl: string
}

export interface NuevoCobro {
  solicitudId: string
  nota: string
  medios: PagoPorMedio[]
}

export interface CobroRegistrado {
  id: number
  autor: { id: number; nombre: string }
  fecha: string
  nota: string
  totalCentavos: number
  saldoFavorCentavos: number
  medios: PagoPorMedio[]
  imputaciones: { cuotaRef: string; montoCentavos: number }[]
}

export interface DetalleCreditoCobranza {
  credito: CreditoCobranza
  cuotas: CuotaCobranza[]
  cobros: CobroRegistrado[]
}

export type NuevaEntradaBitacora = { texto: string } & (
  { tipo: 'nota'; fechaPrometida: null } | { tipo: 'promesa'; fechaPrometida: string }
)

export type EntradaBitacora = NuevaEntradaBitacora & {
  id: number
  autor: { id: number; nombre: string }
  fecha: string
}

const solicitar = <T>(ruta: string, init?: RequestInit) => solicitarApi<T>(`/cobranzas${ruta}`, init)

export const listarCartera = (signal?: AbortSignal) => solicitar<CarteraCobranza>('', { signal })
export const obtenerDetalleCredito = (id: number, signal?: AbortSignal) =>
  solicitar<DetalleCreditoCobranza>(`/${id}`, { signal })
export const listarCobros = (id: number, signal?: AbortSignal) =>
  solicitar<{ cobros: CobroRegistrado[] }>(`/${id}/cobros`, { signal })
export const registrarCobro = (id: number, datos: NuevoCobro) =>
  solicitar<{ cobro: CobroRegistrado }>(`/${id}/cobros`, { method: 'POST', body: JSON.stringify(datos) })
export const listarBitacora = (id: number, signal?: AbortSignal) =>
  solicitar<{ entradas: EntradaBitacora[] }>(`/${id}/bitacora`, { signal })
export const registrarEntradaBitacora = (id: number, datos: NuevaEntradaBitacora) =>
  solicitar<{ entrada: EntradaBitacora }>(`/${id}/bitacora`, { method: 'POST', body: JSON.stringify(datos) })

export function importeEnCentavos(texto: string): number {
  const partes = /^(\d{1,10})(?:[,.](\d{1,2}))?$/.exec(texto.trim())
  if (!partes) return 0
  return Number(partes[1]) * 100 + Number((partes[2] ?? '').padEnd(2, '0'))
}

const formatoARS = new Intl.NumberFormat('es-AR', { style: 'currency', currency: 'ARS' })
export const fmtCentavos = (centavos: number) => formatoARS.format(centavos / 100)
export const mensajeError = (error: unknown) =>
  error instanceof Error ? error.message : 'No se pudo completar la operación.'
export const etiquetaCuota = (ref: string) => ref.replace(/^A-/, 'Adelanto ').replace(/^C-/, 'Cuota ')
export const mensajeCobroRegistrado = (cobro: CobroRegistrado, familia: string) => {
  const excedente = cobro.saldoFavorCentavos
    ? ` ${fmtCentavos(cobro.saldoFavorCentavos)} quedaron como saldo a favor.` : ''
  return `Cobro de ${fmtCentavos(cobro.totalCentavos)} registrado para ${familia}.${excedente}`
}
