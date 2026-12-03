import { descargarArchivo, solicitarApi } from './api'

export interface ContactoOdoo {
  id: number
  name: string
  vat: string | false
  phone: string | false
}

export interface ViviendaOdoo {
  id: number
  display_name: string
  list_price: number
}

export interface NuevaCotizacion {
  solicitudId: string
  partnerId: number
  productoId: number
  responsableId: number
  ubicacion?: 'Buenos Aires' | 'Posadas'
  precioCentavos: number
  anticipoTipo: 'monto' | 'porcentaje'
  anticipoValor: number | string
  anticipoCuotas: number
  plazo: number
  tasaAnualPct: string
  vencimientoAnticipo: string
  vencimientoPrimeraCuota: string
  validez: string
}

export interface Cotizacion {
  id: number
  estado: 'creando' | 'revision' | 'rechazada' | 'cotizacion' | 'confirmada' | 'cancelada' | 'cancelando' | 'vencida'
  odooId: number | null
  numero: string | null
  totalCentavos: number | null
  creadoAt: string
  vencida: boolean
  errorSincronizacion: string | null
  puedeGestionar: boolean
  responsable: { id: number; nombre: string }
  confirmacion: {
    etapa: string
    error: string | null
    facturaId: number | null
    facturaNumero: string | null
    anticipoCentavos: number
    creditoId: number | null
    autorId: number
    fecha: string
  } | null
  datos: {
    entrada: NuevaCotizacion
    familia: string
    vivienda: string
    anticipoCentavos: number
    primeraCuotaCentavos: number
  }
}

export function estadoCotizacion(c: Cotizacion): string {
  if (c.estado === 'confirmada') return 'Confirmada'
  if (c.confirmacion) return c.confirmacion.error ? 'Confirmación con error' : 'Confirmación en curso'
  if (c.estado === 'cancelando') return 'Cancelación en verificación'
  if (c.estado === 'cancelada') return 'Cancelada'
  if (c.vencida) return 'Vencida'
  if (c.estado === 'cotizacion') return 'Borrador'
  if (c.estado === 'rechazada') return 'Rechazada por Odoo'
  if (c.estado === 'creando') return 'En creación'
  return 'Requiere verificación'
}

export const buscarContactos = (q: string, signal?: AbortSignal) =>
  solicitarApi<{ contactos: ContactoOdoo[] }>(`/ventas/contactos?q=${encodeURIComponent(q)}`, { signal })
export const listarViviendas = (signal?: AbortSignal) =>
  solicitarApi<{ viviendas: ViviendaOdoo[] }>('/ventas/viviendas', { signal })
export const listarCotizaciones = (signal?: AbortSignal, filtros?: {
  grupo?: 'confirmadas' | 'pendientes'
  q?: string
  antes?: number
  limite?: number
}) => {
  const params = new URLSearchParams()
  if (filtros?.grupo) params.set('grupo', filtros.grupo)
  if (filtros?.q) params.set('q', filtros.q)
  if (filtros?.antes !== undefined) params.set('antes', String(filtros.antes))
  if (filtros?.limite !== undefined) params.set('limite', String(filtros.limite))
  const query = params.toString()
  return solicitarApi<{ cotizaciones: Cotizacion[]; confirmacionHabilitada: boolean; siguienteAntes: number | null }>(
    `/ventas/cotizaciones${query ? `?${query}` : ''}`, { signal },
  )
}
export const obtenerCotizacion = (id: number, signal?: AbortSignal) =>
  solicitarApi<{ cotizacion: Cotizacion }>(`/ventas/cotizaciones/${id}`, { signal })
export const listarResponsables = (signal?: AbortSignal) =>
  solicitarApi<{ ejecutivos: { id: number; nombre: string }[] }>('/users/ejecutivos', { signal })
export const crearCotizacion = (datos: NuevaCotizacion) =>
  solicitarApi<{ cotizacion: Cotizacion }>('/ventas/cotizaciones', { method: 'POST', body: JSON.stringify(datos) })
export const verificarCotizacion = (id: number) =>
  solicitarApi<{ cotizacion: Cotizacion }>(`/ventas/cotizaciones/${id}/verificar`, { method: 'POST' })
export interface ResumenConfirmacion {
  revision: string
  resumen: {
    numero: string
    familia: string
    diario: string
    contabilidad?: { ubicacion: string }
    fechaFactura: string
    totalCentavos: number
    anticipoCentavos: number
    capitalSaldoCentavos: number
    primeraCuotaCentavos: number
    plazo: number
    precioBaseFacturaCentavos?: number
    pagosAnticipo: { ref: string; vencimiento: string; montoCentavos: number }[]
  }
}
export const prepararConfirmacion = (id: number) =>
  solicitarApi<ResumenConfirmacion>(`/ventas/cotizaciones/${id}/preparar`)
export const confirmarCotizacion = (id: number, revision: string) =>
  solicitarApi<{ cotizacion: Cotizacion }>(`/ventas/cotizaciones/${id}/confirmar`, {
    method: 'POST', body: JSON.stringify({ revision }),
  })
export async function descargarCotizacion(id: number): Promise<void> {
  return descargarArchivo(`/ventas/cotizaciones/${id}/pdf`, `cotizacion-${id}.pdf`)
}
