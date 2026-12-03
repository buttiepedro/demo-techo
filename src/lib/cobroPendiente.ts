import type { NuevoCobro, NuevaPrecancelacion } from './cobranzas'

export type OperacionPendiente = {
  usuarioId: number
  tipo: 'cobro'
  datos: NuevoCobro
} | {
  usuarioId: number
  tipo: 'precancelacion'
  datos: NuevaPrecancelacion
}

const clave = (creditoId: number) => `techo_cobro_pendiente_${creditoId}`

function medioValido(valor: unknown): boolean {
  if (typeof valor !== 'object' || valor === null) return false
  if (!('medio' in valor) || !['transferencia', 'deposito', 'efectivo', 'mercadopago'].includes(String(valor.medio))
    || !('montoCentavos' in valor) || !Number.isSafeInteger(valor.montoCentavos) || Number(valor.montoCentavos) <= 0
    || !('comprobanteUrl' in valor) || typeof valor.comprobanteUrl !== 'string') return false
  return !('diarioOdooId' in valor) || (Number.isSafeInteger(valor.diarioOdooId) && Number(valor.diarioOdooId) > 0)
}

function cotizacionValida(valor: unknown): boolean {
  if (typeof valor !== 'object' || valor === null) return false
  return ['fecha', 'cuotaActualRef', 'cuotaDestinoRef', 'vencimientoDestino', 'tasaAnualPct']
    .every((campo) => campo in valor && typeof Reflect.get(valor, campo) === 'string')
    && ['cuotaActualCentavos', 'montoOriginalCentavos', 'cuotasPendientes', 'montoCentavos', 'ahorroCentavos']
      .every((campo) => campo in valor && Number.isSafeInteger(Reflect.get(valor, campo)))
}

export function leerOperacionPendiente(creditoId: number): OperacionPendiente | null {
  const guardado = localStorage.getItem(clave(creditoId))
  if (guardado === null) return null
  let valor: unknown
  try {
    valor = JSON.parse(guardado)
  } catch {
    throw new Error('No se puede leer el intento guardado. Revisá el historial antes de registrar otro cobro.')
  }
  if (typeof valor !== 'object' || valor === null || !('usuarioId' in valor)
    || typeof valor.usuarioId !== 'number' || !('tipo' in valor)
    || (valor.tipo !== 'cobro' && valor.tipo !== 'precancelacion')
    || !('datos' in valor) || typeof valor.datos !== 'object' || valor.datos === null
    || !('solicitudId' in valor.datos) || typeof valor.datos.solicitudId !== 'string'
    || !('nota' in valor.datos) || typeof valor.datos.nota !== 'string'
    || !('medios' in valor.datos) || !Array.isArray(valor.datos.medios)
    || valor.datos.medios.length === 0 || !valor.datos.medios.every(medioValido)
    || (valor.tipo === 'precancelacion' && (!('cotizacion' in valor.datos) || !cotizacionValida(valor.datos.cotizacion)))) {
    throw new Error('El intento guardado no es válido. Revisá el historial antes de registrar otro cobro.')
  }
  return valor as OperacionPendiente
}

export function guardarOperacionPendiente(creditoId: number, operacion: OperacionPendiente): void {
  if (leerOperacionPendiente(creditoId)) {
    throw new Error('Ya hay un intento pendiente para este crédito. Resolvelo antes de registrar otro.')
  }
  localStorage.setItem(clave(creditoId), JSON.stringify(operacion))
}

export function borrarOperacionPendiente(creditoId: number, solicitudId: string): void {
  const pendiente = leerOperacionPendiente(creditoId)
  if (pendiente && pendiente.datos.solicitudId !== solicitudId) {
    throw new Error('El intento pendiente cambió en otra pestaña. Revisá el historial antes de continuar.')
  }
  if (pendiente) localStorage.removeItem(clave(creditoId))
}
