import { beforeEach, test } from 'node:test'
import assert from 'node:assert/strict'
import {
  borrarOperacionPendiente, guardarOperacionPendiente, leerOperacionPendiente,
} from '../src/lib/cobroPendiente.ts'

const datos = {
  solicitudId: '4e50381a-8926-4f41-a9af-7c232b6a0755',
  nota: 'Prueba',
  medios: [{ medio: 'efectivo', montoCentavos: 10000, comprobanteUrl: '' }],
}

beforeEach(() => {
  const valores = new Map()
  globalThis.localStorage = {
    getItem: (clave) => valores.get(clave) ?? null,
    setItem: (clave, valor) => valores.set(clave, valor),
    removeItem: (clave) => valores.delete(clave),
  }
})

test('conserva el mismo intento entre aperturas y bloquea otro para el crédito', () => {
  const intento = { usuarioId: 3, tipo: 'cobro', datos }
  guardarOperacionPendiente(1, intento)
  assert.deepEqual(leerOperacionPendiente(1), intento)
  assert.throws(() => guardarOperacionPendiente(1, { ...intento, tipo: 'precancelacion' }), /pendiente/)
  assert.equal(leerOperacionPendiente(2), null)
  assert.throws(() => borrarOperacionPendiente(1, 'otro'), /otra pestaña/)
  assert.deepEqual(leerOperacionPendiente(1), intento)
  borrarOperacionPendiente(1, datos.solicitudId)
  assert.equal(leerOperacionPendiente(1), null)
})

test('conserva la cotización original de una precancelación para reintentar', () => {
  const cotizacion = {
    fecha: '2026-03-05', cuotaActualRef: 'C-1', cuotaDestinoRef: 'C-12',
    vencimientoDestino: '2027-02-05', cuotaActualCentavos: 10000,
    montoOriginalCentavos: 10000, tasaAnualPct: '10', cuotasPendientes: 11,
    montoCentavos: 9000, ahorroCentavos: 1000,
  }
  const intento = { usuarioId: 3, tipo: 'precancelacion', datos: { ...datos, cotizacion } }
  guardarOperacionPendiente(1, intento)
  assert.deepEqual(leerOperacionPendiente(1), intento)
})

test('no reemplaza datos dañados ni oculta fallos de almacenamiento', () => {
  localStorage.setItem('techo_cobro_pendiente_1', '{')
  assert.throws(() => leerOperacionPendiente(1), /No se puede leer/)
  assert.throws(() => guardarOperacionPendiente(1, { usuarioId: 3, tipo: 'cobro', datos }), /No se puede leer/)
  localStorage.setItem('techo_cobro_pendiente_1', JSON.stringify({ usuarioId: 3, tipo: 'cobro', datos: { ...datos, medios: [null] } }))
  assert.throws(() => leerOperacionPendiente(1), /no es válido/)
  localStorage.setItem = () => { throw new Error('almacenamiento no disponible') }
  assert.throws(() => guardarOperacionPendiente(2, { usuarioId: 3, tipo: 'cobro', datos }), /no disponible/)
})
