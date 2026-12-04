import { beforeEach, test } from 'node:test'
import assert from 'node:assert/strict'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'
import { useUIStore } from '../src/store/useUIStore.ts'

beforeEach(() => useUIStore.setState({ pending: 0, notifications: [] }))

test('mantiene la carga concurrente y finaliza cada solicitud una sola vez', async () => {
  const first = useUIStore.getState().beginRequest()
  const second = useUIStore.getState().beginRequest()
  assert.equal(useUIStore.getState().pending, 2)
  first()
  first()
  assert.equal(useUIStore.getState().pending, 1)
  await assert.rejects(async () => {
    try { throw new Error('red interrumpida') } finally { second() }
  }, /red interrumpida/)
  assert.equal(useUIStore.getState().pending, 0)
})

test('no duplica el mismo error y permite avisar de nuevo después de cerrarlo', () => {
  const { notify, dismiss } = useUIStore.getState()
  notify('No se pudo registrar el cobro.')
  notify('No se pudo registrar el cobro.')
  notify('Hay una operación pendiente.', 'warning')
  assert.equal(useUIStore.getState().notifications.length, 2)
  const id = useUIStore.getState().notifications[0].id
  dismiss(id)
  assert.equal(useUIStore.getState().notifications.length, 1)
  notify('No se pudo registrar el cobro.')
  assert.equal(useUIStore.getState().notifications.length, 2)
  assert.notEqual(useUIStore.getState().notifications[1].id, id)
})

test('confirma anticipos sin advertencia y conserva avisos por fallos reales de Odoo', async () => {
  const storage = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true, value: { getItem: () => null },
  })
  let server
  try {
    server = await createServer({ server: { middlewareMode: true, watch: null }, appType: 'custom' })
    const { cobroRequiereAtencionOdoo, mensajeCobroRegistrado } = await server.ssrLoadModule('/src/lib/cobranzas.ts')
    const cobro = {
      totalCentavos: 10000, saldoFavorCentavos: 0,
      odoo: { estado: 'pendiente_factura_total', error: null },
    }
    assert.equal(cobroRequiereAtencionOdoo(cobro), false)
    const mensaje = mensajeCobroRegistrado(cobro, 'Familia')
    assert.match(mensaje, /Recibo registrado en Odoo/)
    assert.doesNotMatch(mensaje, /Atención|No vuelvas|revisá/)

    cobro.odoo.error = 'Facturación bloqueada'
    assert.equal(cobroRequiereAtencionOdoo(cobro), true)
    assert.match(mensajeCobroRegistrado(cobro, 'Familia'), /Facturación bloqueada/)
    for (const estado of ['pendiente', 'pendiente_comprobantes']) {
      cobro.odoo = { estado, error: null }
      assert.equal(cobroRequiereAtencionOdoo(cobro), true)
      assert.match(mensajeCobroRegistrado(cobro, 'Familia'), /No vuelvas a cargarlo/)
    }
    cobro.odoo = { estado: 'sincronizado', error: null }
    assert.equal(cobroRequiereAtencionOdoo(cobro), false)
    cobro.odoo = null
    assert.equal(cobroRequiereAtencionOdoo(cobro), false)
  } finally {
    await server?.close()
    if (storage) Object.defineProperty(globalThis, 'localStorage', storage)
    else delete globalThis.localStorage
  }
})

test('no repite los toasts en tarjetas y conserva las acciones y advertencias persistentes', async () => {
  const storage = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true, value: { getItem: () => null },
  })

  let server
  try {
    server = await createServer({ server: { middlewareMode: true, watch: null }, appType: 'custom' })
    const { Alert } = await server.ssrLoadModule('/src/components/Feedback.tsx')
    for (const tone of ['success', 'error', 'warning']) {
      assert.equal(renderToStaticMarkup(createElement(Alert, { message: 'Resultado de prueba', tone })), '')
    }

    const retry = renderToStaticMarkup(createElement(Alert, {
      message: 'Error de prueba',
      children: createElement('button', { type: 'button' }, 'Reintentar'),
    }))
    assert.match(retry, /Reintentar/)
    assert.doesNotMatch(retry, /Error de prueba/)

    const persistent = renderToStaticMarkup(createElement(Alert, {
      message: 'Requiere revision', tone: 'warning', inline: true,
    }))
    assert.match(persistent, /Requiere revision/)
    assert.match(persistent, /role="alert"/)
  } finally {
    await server?.close()
    if (storage) Object.defineProperty(globalThis, 'localStorage', storage)
    else delete globalThis.localStorage
  }
})

test('ofrece y descarga el PDF autenticado aunque Odoo esté pendiente, sin inventar históricos', async () => {
  const storage = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
  const documento = Object.getOwnPropertyDescriptor(globalThis, 'document')
  const fetchOriginal = globalThis.fetch
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true, value: { getItem: () => null },
  })

  let server
  try {
    server = await createServer({ server: { middlewareMode: true, watch: null }, appType: 'custom' })
    const { HistorialCobros } = await server.ssrLoadModule('/src/components/Cobranza.tsx')
    const cobro = {
      id: 8, autor: { id: 1, nombre: 'Ejecutivo' }, fecha: '2026-03-05T12:00:00Z',
      nota: '', totalCentavos: 1000, saldoFavorCentavos: 0,
      medios: [{ medio: 'efectivo', montoCentavos: 1000, comprobanteUrl: 'https://example.invalid/respaldo' }],
      imputaciones: [{ cuotaRef: 'A-1', montoCentavos: 1000 }], imputacionesPunitorio: [],
      precancelacion: null, comprobante: { numero: 'TECHO-00000008' },
      odoo: { estado: 'pendiente', error: null, pendienteComprobantesCentavos: 0, pagos: [] },
    }
    const actual = renderToStaticMarkup(createElement(HistorialCobros, { creditoId: 2, cobros: [cobro] }))
    assert.match(actual, /Descargar comprobante/)
    assert.match(actual, /TECHO-00000008/)
    assert.match(actual, /Sincronización con Odoo pendiente/)
    assert.match(actual, /Ver respaldo del pago/)
    const anterior = renderToStaticMarkup(createElement(HistorialCobros, {
      creditoId: 2, cobros: [{ ...cobro, comprobante: null }],
    }))
    assert.doesNotMatch(anterior, /Descargar comprobante/)
    assert.match(anterior, /Ver respaldo del pago/)
    const { descargarComprobante } = await server.ssrLoadModule('/src/lib/cobranzas.ts')
    const { useAuthStore } = await server.ssrLoadModule('/src/store/useAuthStore.ts')
    const { useUIStore: feedback } = await server.ssrLoadModule('/src/store/useUIStore.ts')
    useAuthStore.setState({ token: 'token-de-prueba' })
    const enlaces = []
    Object.defineProperty(globalThis, 'document', {
      configurable: true, value: {
        createElement: (tag) => {
          assert.equal(tag, 'a')
          return { href: '', download: '', click() { enlaces.push({ href: this.href, nombre: this.download }) } }
        },
      },
    })
    const contenidoPDF = '%PDF-1.4\nContenido de prueba'
    globalThis.fetch = async (ruta, init) => {
      assert.equal(ruta, '/api/cobranzas/2/cobros/8/comprobante')
      assert.equal(init.headers.Authorization, 'Bearer token-de-prueba')
      return new Response(contenidoPDF, { headers: { 'Content-Type': 'application/pdf' } })
    }
    await descargarComprobante(2, cobro)
    assert.equal(enlaces.length, 1)
    assert.equal(enlaces[0].nombre, 'comprobante-TECHO-00000008.pdf')
    assert.equal(await (await fetchOriginal(enlaces[0].href)).text(), contenidoPDF)
    globalThis.fetch = async () => new Response(JSON.stringify({ error: 'Descarga no autorizada' }), { status: 404 })
    await assert.rejects(descargarComprobante(2, cobro), /Descarga no autorizada/)
    assert.equal(enlaces.length, 1)
    assert.equal(feedback.getState().notifications.at(-1).message, 'Descarga no autorizada')
  } finally {
    globalThis.fetch = fetchOriginal
    if (documento) Object.defineProperty(globalThis, 'document', documento)
    else delete globalThis.document
    await server?.close()
    if (storage) Object.defineProperty(globalThis, 'localStorage', storage)
    else delete globalThis.localStorage
  }
})
