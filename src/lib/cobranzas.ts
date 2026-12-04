import { ESTADO_CREDITO_LABEL } from '../domain/finance'
import { descargarArchivo, solicitarApi } from './api'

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
  saldoTotalCentavos: number
  punitorios: {
    habilitado: boolean
    requiereConfirmacion: boolean
    generadoCentavos: number
    pagadoCentavos: number
    saldoCentavos: number
    tasaAnualPct: string | null
    esperandoICC: boolean
  } | null
  diasAtraso: number
  importeFijado: boolean
  precancelada: boolean
  iccAplicado: { periodo: string; variacionPct: string; provisorio: boolean; fecha: string } | null
}

export interface CreditoCobranza {
  id: number
  familia: string
  telefono: string | null
  barrio: string | null
  diaVencimiento: number
  ejecutivo: { id: number; nombre: string }
  pendiente: CuotaCobranza | null
  proximoVencimiento: string | null
  cuotasPagadas: number
  cantidadCuotas: number
  saldoTotalCentavos: number
  tieneCuotasSinICC: boolean
  estado: EstadoCartera
  vinculadoOdoo: boolean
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
  diarioOdooId?: number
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
  imputacionesPunitorio: { cuotaRef: string; montoCentavos: number }[]
  precancelacion: CotizacionPrecancelacion | null
  comprobante: { numero: string } | null
  odoo: {
    estado: 'sincronizado' | 'pendiente' | 'pendiente_comprobantes' | 'pendiente_factura_total'
    error: string | null
    pendienteComprobantesCentavos: number
    pagos: { id: number | null; etapa: string; diarioId: number }[]
  } | null
}

export interface CotizacionPrecancelacion {
  fecha: string
  cuotaActualRef: string
  cuotaDestinoRef: string
  vencimientoDestino: string
  cuotaActualCentavos: number
  montoOriginalCentavos: number
  tasaAnualPct: string
  cuotasPendientes: number
  montoCentavos: number
  ahorroCentavos: number
}

export interface NuevaPrecancelacion extends NuevoCobro {
  cotizacion: CotizacionPrecancelacion
}

export interface DetalleCreditoCobranza {
  cambiosResponsable: {
    id: number
    anterior: { id: number; nombre: string }
    nuevo: { id: number; nombre: string }
    autor: { id: number; nombre: string }
    fecha: string
  }[]
  integracionOdoo: {
    habilitado: boolean
    facturaAnticipo: string | null
    facturaSaldo: string | null
    etapaSaldo: string
    error: string | null
    errorDevengamiento: string | null
    errorIcc: string | null
    advertencia: string
    interesesHabilitados: boolean
    notasIccHabilitadas: boolean
    notasPunitorioHabilitadas: boolean
    precancelacionesHabilitadas: boolean
    requiereRevisionContable: boolean
    devengamientos: {
      cuotaRef: string
      montoCentavos: number
      etapa: string
      numero: string | null
      error: string | null
    }[]
    notasIcc: {
      cuotaRef: string
      montoCentavos: number
      etapa: string
      numero: string | null
      error: string | null
    }[]
    notasInteres: {
      cuotaRef: string
      montoCentavos: number
      etapa: string
      numero: string | null
      error: string | null
    }[]
    notasPunitorio: {
      cobroId: number
      cuotaRef: string
      montoCentavos: number
      etapa: string
      numero: string | null
      error: string | null
    }[]
    ajustesPrecancelacion: {
      cobroId: number
      cuotaRef: string
      montoCentavos: number
      etapa: string
      numero: string | null
      error: string | null
      interesBonificadoCentavos: number
      repartoVigente: boolean
      iccComplementarioCentavos: number
      redondeoCentavos: number
      tipoDocumento: 'nota' | 'asiento' | 'sin_ajuste'
    }[]
  } | null
  credito: CreditoCobranza
  cuotas: CuotaCobranza[]
  cobros: CobroRegistrado[]
  vistaPreviaICC: {
    cuotas: { ref: string; actualCentavos: number; estimadoCentavos: number; pagadoCentavos: number; requiereRevision: boolean }[]
    periodoFaltante: string | null
  } | null
  planFinanciero: {
    capitalCentavos: number
    tasaAnualEfectivaPct: string
    plazo: number
    version: string
    interesTotalCentavos: number
    totalBaseCentavos: number
    cuotas: { ref: string; capitalCentavos: number; interesCentavos: number }[]
  } | null
}

export type NuevaEntradaBitacora = { texto: string } & (
  { tipo: 'nota'; fechaPrometida: null } | { tipo: 'promesa'; fechaPrometida: string }
)

export type EntradaBitacora = NuevaEntradaBitacora & {
  id: number
  autor: { id: number; nombre: string }
  fecha: string
}

export type EstadoSeguimiento = 'sin_contacto' | 'en_contacto' | 'negociacion' | 'incumplimiento'
export type EstadoMora = EstadoSeguimiento | 'sin_seguimiento'
export interface EventoMora {
  estado: EstadoSeguimiento
  detalle: string
  autor: { id: number; nombre: string }
  fecha: string
}
export interface DecisionPunitorio {
  cuotaRef: string
  habilitado: boolean
  detalle: string
  autor: { id: number; nombre: string }
  fecha: string
  tasaAnualPct: string | null
}
export interface SeguimientoMora {
  estado: EstadoMora
  historial: EventoMora[]
  punitorios: Record<string, boolean>
  historialPunitorios: DecisionPunitorio[]
}

const solicitar = <T>(ruta: string, init?: RequestInit) => solicitarApi<T>(`/cobranzas${ruta}`, init)

export const listarCartera = (signal?: AbortSignal) => solicitar<CarteraCobranza>('', { signal })
export const obtenerDetalleCredito = (id: number, signal?: AbortSignal) =>
  solicitar<DetalleCreditoCobranza>(`/${id}`, { signal })
export const reasignarResponsable = (id: number, responsableId: number, responsableAnteriorId: number) =>
  solicitar<{ responsable: { id: number; nombre: string } }>(`/${id}/responsable`, {
    method: 'PUT', body: JSON.stringify({ responsableId, responsableAnteriorId }),
  })
export const listarCobros = (id: number, signal?: AbortSignal) =>
  solicitar<{ cobros: CobroRegistrado[] }>(`/${id}/cobros`, { signal })
export const descargarComprobante = (creditoId: number, cobro: CobroRegistrado) => {
  if (!cobro.comprobante) throw new Error('Este cobro no tiene comprobante generado por la app.')
  return descargarArchivo(
    `/cobranzas/${creditoId}/cobros/${cobro.id}/comprobante`,
    `comprobante-${cobro.comprobante.numero}.pdf`,
  )
}
export const registrarCobro = (id: number, datos: NuevoCobro) =>
  solicitar<{ cobro: CobroRegistrado }>(`/${id}/cobros`, { method: 'POST', body: JSON.stringify(datos) })
export interface DiarioOdoo {
  id: number
  nombre: string
  tipo: 'bank' | 'cash'
}
export const listarDiariosOdoo = (id: number, signal?: AbortSignal) =>
  solicitar<{ diarios: DiarioOdoo[] }>(`/${id}/odoo/diarios`, { signal })
export const sincronizarCreditoOdoo = (id: number) =>
  solicitar<{ integracionOdoo: DetalleCreditoCobranza['integracionOdoo'] }>(`/${id}/odoo/sincronizar`, { method: 'POST' })
export const cotizarPrecancelacion = (id: number, signal?: AbortSignal) =>
  solicitar<{ cotizacion: CotizacionPrecancelacion }>(`/${id}/precancelacion`, { signal })
export const registrarPrecancelacion = (id: number, datos: NuevaPrecancelacion) =>
  solicitar<{ cobro: CobroRegistrado }>(`/${id}/precancelacion`, { method: 'POST', body: JSON.stringify(datos) })
export const listarBitacora = (id: number, signal?: AbortSignal) =>
  solicitar<{ entradas: EntradaBitacora[] }>(`/${id}/bitacora`, { signal })
export const registrarEntradaBitacora = (id: number, datos: NuevaEntradaBitacora) =>
  solicitar<{ entrada: EntradaBitacora }>(`/${id}/bitacora`, { method: 'POST', body: JSON.stringify(datos) })
export const obtenerSeguimientoMora = (id: number, signal?: AbortSignal) =>
  solicitar<SeguimientoMora>(`/${id}/seguimiento-mora`, { signal })
export const registrarSeguimientoMora = (id: number, datos: { estado: EstadoSeguimiento; estadoAnterior: EstadoMora; detalle: string }) =>
  solicitar<{ seguimiento: EventoMora }>(`/${id}/seguimiento-mora`, { method: 'POST', body: JSON.stringify(datos) })
export const registrarDecisionPunitorio = (id: number, ref: string, datos: { habilitado: boolean; estadoAnterior: boolean; detalle: string }) =>
  solicitar<{ decision: DecisionPunitorio }>(`/${id}/cuotas/${encodeURIComponent(ref)}/punitorios`, { method: 'POST', body: JSON.stringify(datos) })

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
export const cobroRequiereAtencionOdoo = (cobro: CobroRegistrado) =>
  !!cobro.odoo && (!!cobro.odoo.error || !['sincronizado', 'pendiente_factura_total'].includes(cobro.odoo.estado))
export const mensajeCobroRegistrado = (cobro: CobroRegistrado, familia: string) => {
  const excedente = cobro.saldoFavorCentavos
    ? ` ${fmtCentavos(cobro.saldoFavorCentavos)} quedaron como saldo a favor.` : ''
  const odoo = !cobro.odoo ? '' : cobro.odoo.error
    ? ` Atención: el cobro ya está guardado en la app; la sincronización con Odoo requiere revisión: ${cobro.odoo.error}. No vuelvas a cargarlo: revisá la sincronización en la ficha.`
    : cobro.odoo.estado === 'sincronizado'
    ? ' Pago registrado y aplicado en Odoo según las imputaciones; la conciliación bancaria es posterior.'
    : cobro.odoo.estado === 'pendiente_factura_total'
      ? ' Recibo registrado en Odoo; se aplicará cuando se emita la factura total al cancelar el anticipo.'
    : ` Atención: el cobro ya está guardado en la app; ${cobro.odoo.estado === 'pendiente_comprobantes'
      ? 'el dinero se registró en Odoo pero requiere comprobantes para terminar de aplicarlo'
      : 'Odoo sigue pendiente'}. No vuelvas a cargarlo: revisá la sincronización en la ficha.`
  return `Cobro de ${fmtCentavos(cobro.totalCentavos)} registrado para ${familia}.${excedente}${odoo}`
}
