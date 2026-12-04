import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Download, FilePlus2, RefreshCw } from 'lucide-react'
import { ContactoSelector } from '../components/ContactoSelector'
import { ConfirmacionVenta } from '../components/ConfirmacionVenta'
import { Select } from '../components/Select'
import { PageHeader } from '../components/Layout'
import { Badge, Button, Card, CardHeader, Field, inputClass } from '../components/ui'
import { fmtCentavos, importeEnCentavos, mensajeError } from '../lib/cobranzas'
import { ErrorApi } from '../lib/api'
import { Alert, LoadingState } from '../components/Feedback'
import { InfoHelp } from '../components/InfoHelp'
import {
  crearCotizacion, descargarCotizacion, listarCotizaciones, listarResponsables,
  listarViviendas, verificarCotizacion, type ContactoOdoo, type Cotizacion, type NuevaCotizacion,
  prepararConfirmacion, confirmarCotizacion, obtenerCotizacion, type ResumenConfirmacion, type ViviendaOdoo,
} from '../lib/ventas'

const etapas: Record<string, string> = {
  pendiente: 'Aceptación registrada', confirmando: 'Verificar confirmación de venta',
  venta_confirmada: 'Venta confirmada; crédito pendiente de incorporación',
  creando_termino: 'Verificar vencimientos', termino_creado: 'Vencimientos preparados',
  facturando: 'Verificar creación de factura', factura_creada: 'Factura en borrador',
  configurando: 'Verificar configuración de factura', factura_lista: 'Factura lista para publicar',
  publicando: 'Verificar publicación de factura', publicada: 'Factura publicada; alta en cartera pendiente',
  completa: 'Crédito incorporado a cartera',
}

export default function Ventas() {
  const [params] = useSearchParams()
  const seleccionId = params.get('cotizacion')
  const [seleccionada, setSeleccionada] = useState<Cotizacion | null>(null)
  const [cotizaciones, setCotizaciones] = useState<Cotizacion[]>([])
  const [viviendas, setViviendas] = useState<ViviendaOdoo[]>([])
  const [responsables, setResponsables] = useState<{ id: number; nombre: string }[]>([])
  const [familia, setFamilia] = useState<ContactoOdoo | null>(null)
  const [productoId, setProductoId] = useState('')
  const [responsableId, setResponsableId] = useState('')
  const [ubicacion, setUbicacion] = useState<'' | 'Buenos Aires' | 'Posadas'>('')
  const [precio, setPrecio] = useState('')
  const [anticipoTipo, setAnticipoTipo] = useState<'porcentaje' | 'monto'>('porcentaje')
  const [anticipo, setAnticipo] = useState('25')
  const [anticipoCuotas, setAnticipoCuotas] = useState(3)
  const [plazo, setPlazo] = useState(24)
  const [tasa, setTasa] = useState('10')
  const [vencimientoAnticipo, setVencimientoAnticipo] = useState('')
  const [vencimientoPrimeraCuota, setVencimientoPrimeraCuota] = useState('')
  const [validez, setValidez] = useState('')
  const [error, setError] = useState('')
  const [mensaje, setMensaje] = useState('')
  const [cargando, setCargando] = useState(true)
  const [ocupado, setOcupado] = useState(false)
  const [revision, setRevision] = useState(0)
  const [confirmacionHabilitada, setConfirmacionHabilitada] = useState(false)
  const [confirmando, setConfirmando] = useState<{ id: number; datos: ResumenConfirmacion } | null>(null)
  const [aceptada, setAceptada] = useState(false)
  const solicitud = useRef<NuevaCotizacion | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    setCargando(true)
    setError('')
    Promise.all([
      listarCotizaciones(controller.signal, { limite: 3 }), listarViviendas(controller.signal), listarResponsables(controller.signal),
      seleccionId && /^\d+$/.test(seleccionId) ? obtenerCotizacion(Number(seleccionId), controller.signal) : Promise.resolve(null),
    ]).then(([lista, modelos, usuarios, seleccion]) => {
      if (controller.signal.aborted) return
      setCotizaciones(lista.cotizaciones)
      setSeleccionada(seleccion?.cotizacion ?? null)
      setConfirmacionHabilitada(lista.confirmacionHabilitada)
      setViviendas(modelos.viviendas)
      setResponsables(usuarios.ejecutivos)
    }).catch((causa: unknown) => {
      if (!controller.signal.aborted) setError(mensajeError(causa))
    }).finally(() => {
      if (!controller.signal.aborted) setCargando(false)
    })
    return () => controller.abort()
  }, [revision, seleccionId])

  useEffect(() => {
    if (!confirmando) return
    const cerrar = (evento: KeyboardEvent) => {
      if (evento.key === 'Escape' && !ocupado) setConfirmando(null)
    }
    document.addEventListener('keydown', cerrar)
    return () => document.removeEventListener('keydown', cerrar)
  }, [confirmando, ocupado])

  const actualizarLista = async () => {
    const [lista, seleccion] = await Promise.all([
      listarCotizaciones(undefined, { limite: 3 }),
      seleccionId && /^\d+$/.test(seleccionId) ? obtenerCotizacion(Number(seleccionId)) : Promise.resolve(null),
    ])
    setCotizaciones(lista.cotizaciones)
    setSeleccionada(seleccion?.cotizacion ?? null)
    setConfirmacionHabilitada(lista.confirmacionHabilitada)
  }

  const guardar = async (evento: React.FormEvent) => {
    evento.preventDefault()
    setError('')
    setMensaje('')
    if (!familia || !productoId || !responsableId || !ubicacion) {
      setError('Seleccioná una familia, una vivienda, un almacén y un responsable de Microcreditos.')
      return
    }
    if (!solicitud.current) {
      solicitud.current = {
        solicitudId: crypto.randomUUID(), partnerId: familia.id, productoId: Number(productoId),
        responsableId: Number(responsableId), ubicacion, precioCentavos: importeEnCentavos(precio),
        anticipoTipo, anticipoValor: anticipoTipo === 'monto' ? importeEnCentavos(anticipo) : anticipo.replace(',', '.'),
        anticipoCuotas, plazo, tasaAnualPct: tasa.replace(',', '.'), vencimientoAnticipo,
        vencimientoPrimeraCuota, validez,
      }
    }
    setOcupado(true)
    try {
      const resultado = await crearCotizacion(solicitud.current)
      setMensaje(`Cotización ${resultado.cotizacion.numero} creada en Odoo. No se confirmó la venta ni se emitieron facturas.`)
      solicitud.current = null
      setFamilia(null)
      setProductoId('')
      setUbicacion('')
      setPrecio('')
      await actualizarLista()
    } catch (causa: unknown) {
      if (causa instanceof ErrorApi && causa.status === 400) solicitud.current = null
      const puedeRequerirVerificacion = !(causa instanceof ErrorApi)
        || causa.status === 409 || causa.status >= 500
      setError(`${mensajeError(causa)}${puedeRequerirVerificacion
        ? ' Consultá el listado y usá «Verificar en Odoo» si la solicitud aparece pendiente.'
        : ''}`)
      try { await actualizarLista() } catch (fallo: unknown) { setError((actual) => `${actual} ${mensajeError(fallo)}`) }
    } finally {
      setOcupado(false)
    }
  }

  const operar = async (accion: () => Promise<void>) => {
    setOcupado(true)
    setError('')
    setMensaje('')
    try { await accion() } catch (causa: unknown) {
      setError(mensajeError(causa))
      try { await actualizarLista() } catch (fallo: unknown) { setError((actual) => `${actual} ${mensajeError(fallo)}`) }
    }
    finally { setOcupado(false) }
  }

  return (
    <div>
      <PageHeader title="Ventas / Cotizaciones" subtitle="Prepará cotizaciones reales de Odoo con las condiciones acordadas con la familia."
        actions={<Button variant="outline" loading={cargando} disabled={ocupado} onClick={() => setRevision((n) => n + 1)}>
          <RefreshCw className="h-4 w-4" /> Actualizar
        </Button>} />
      <div className="mb-5 flex items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 text-sm text-slate-600">
        <span>{cargando ? 'Consultando configuración de ventas…' : confirmacionHabilitada ? 'Cotizaciones y aceptación de ventas' : 'Aceptación bloqueada por configuración. Podés crear cotizaciones y descargar PDF.'}</span>
        <InfoHelp title="Cómo funciona la cotización y su aceptación"><p>{confirmacionHabilitada
          ? 'Al aceptar una cotización se confirma la venta en Odoo y se incorpora el crédito a Microcréditos. Cada pago del anticipo genera un recibo; al cancelarlo se emitirá la factura total. La confirmación puede activar fabricación y entrega según las reglas de Odoo.'
          : 'La confirmación de ventas está bloqueada por configuración. Podés seguir creando cotizaciones y descargando sus PDF.'}</p>
        <p className="mt-1">El importe de la factura total se calcula como anticipo + primera cuota × plazo. Los ajustes ICC corresponden desde la segunda cuota financiada; el anticipo y la primera cuota quedan fijos.</p>
        </InfoHelp>
      </div>
      <Alert message={error} />
      <Alert message={mensaje} tone="success" />
      {cargando && <LoadingState compact text="Consultando Odoo…" />}

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="Nueva cotización" subtitle="Una vivienda por cotización. Familias y modelos se seleccionan desde Odoo." />
          <form onSubmit={guardar} className="space-y-4 p-5">
            <fieldset disabled={ocupado || cargando || solicitud.current !== null} className="space-y-4 disabled:opacity-60">
              <ContactoSelector value={familia} onChange={setFamilia} />
              <Field label="Modelo de vivienda">
                <Select aria-label="Modelo de vivienda" required className={inputClass} value={productoId} onChange={(e) => {
                  setProductoId(e.target.value)
                  const vivienda = viviendas.find((v) => v.id === Number(e.target.value))
                  setPrecio(vivienda ? vivienda.list_price.toFixed(2) : '')
                }}>
                  <option value="">Seleccionar vivienda</option>
                  {viviendas.map((v) => <option key={v.id} value={v.id}>{v.display_name}</option>)}
                </Select>
              </Field>
              <Field label="Precio acordado (ARS, antes de impuestos)" hint="Se propone el precio de catálogo. Odoo calcula los impuestos y el total de la cotización.">
                <input required className={inputClass} inputMode="decimal" value={precio} onChange={(e) => setPrecio(e.target.value)} />
              </Field>
              <Field label="Responsable de Microcreditos">
                <Select aria-label="Responsable de Microcreditos" required className={inputClass} value={responsableId} onChange={(e) => setResponsableId(e.target.value)}>
                  <option value="">Seleccionar responsable</option>
                  {responsables.map((u) => <option key={u.id} value={u.id}>{u.nombre}</option>)}
                </Select>
              </Field>
              <Field label="Almacén" hint="Lugar donde se fabrica la vivienda o desde donde salen los materiales; no es la ubicación donde se construirá. Se mantiene la asignación analítica Buenos Aires o Posadas en Odoo.">
                <Select aria-label="Almacén" required className={inputClass} value={ubicacion}
                  onChange={(e) => {
                    if (e.target.value === 'Buenos Aires' || e.target.value === 'Posadas') setUbicacion(e.target.value)
                    else setUbicacion('')
                  }}>
                  <option value="">Seleccionar almacén</option>
                  <option value="Buenos Aires">Buenos Aires</option>
                  <option value="Posadas">Posadas</option>
                </Select>
              </Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Tipo de anticipo">
                  <Select aria-label="Tipo de anticipo" className={inputClass} value={anticipoTipo} onChange={(e) => {
                    setAnticipoTipo(e.target.value === 'monto' ? 'monto' : 'porcentaje')
                    setAnticipo('')
                  }}>
                    <option value="porcentaje">Porcentaje</option><option value="monto">Importe fijo</option>
                  </Select>
                </Field>
                <Field label={anticipoTipo === 'monto' ? 'Anticipo (ARS)' : 'Anticipo (%)'}>
                  <input required className={inputClass} inputMode="decimal" value={anticipo} onChange={(e) => setAnticipo(e.target.value)} />
                </Field>
                <Field label="Pagos del anticipo">
                  <Select aria-label="Pagos del anticipo" className={inputClass} value={anticipoCuotas} onChange={(e) => setAnticipoCuotas(Number(e.target.value))}>
                    {Array.from({ length: 6 }, (_, i) => i + 1).map((n) => <option key={n}>{n}</option>)}
                  </Select>
                </Field>
                <Field label="Cuotas del saldo">
                  <Select aria-label="Cuotas del saldo" className={inputClass} value={plazo} onChange={(e) => setPlazo(Number(e.target.value))}>
                    {Array.from({ length: 24 }, (_, i) => i + 1).map((n) => <option key={n}>{n}</option>)}
                  </Select>
                </Field>
              </div>
              <Field label="Tasa efectiva anual acordada (%)" hint="Entre 0 y 100 %, sistema francés; las cuotas posteriores se indexan por ICC.">
                <input required className={inputClass} inputMode="decimal" value={tasa} onChange={(e) => setTasa(e.target.value)} />
              </Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Primer pago del anticipo">
                  <input required type="date" className={inputClass} value={vencimientoAnticipo} onChange={(e) => setVencimientoAnticipo(e.target.value)} />
                </Field>
                <Field label="Primera cuota del crédito">
                  <input required type="date" className={inputClass} value={vencimientoPrimeraCuota} onChange={(e) => setVencimientoPrimeraCuota(e.target.value)} />
                </Field>
              </div>
              <div className="flex items-center gap-1 text-xs text-slate-500">Fechas y vencimientos<InfoHelp title="Cómo se determinan los vencimientos">Las fechas pueden ser distintas y el día es libre. Cada plan conserva su día; si un mes no lo tiene, vence el último día de ese mes.</InfoHelp></div>
              <Field label="Validez de la cotización">
                <input required type="date" className={inputClass} value={validez} onChange={(e) => setValidez(e.target.value)} />
              </Field>
            </fieldset>
            <Button type="submit" loading={ocupado} disabled={cargando || !viviendas.length || !responsables.length} className="w-full">
              <FilePlus2 className="h-4 w-4" /> {ocupado ? 'Procesando…' : solicitud.current ? 'Consultar la misma solicitud' : 'Crear cotización en Odoo'}
            </Button>
            {solicitud.current && <p className="text-xs text-amber-700">La solicitud conserva su identificador y sus datos para evitar duplicados. Si requiere revisión, resolvela desde el listado antes de iniciar otra.</p>}
          </form>
        </Card>
        <div className={`${cargando ? '' : 'content-enter'} space-y-3`}>
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-sm font-semibold text-slate-800">Últimas cotizaciones creadas desde la app</h2>
            <Link to="/cotizaciones" className="text-sm font-medium text-brand-700 hover:underline">Ver todas</Link>
          </div>
          {!cargando && !cotizaciones.length && <p className="text-sm text-slate-500">No hay cotizaciones registradas.</p>}
          {(seleccionada ? [seleccionada, ...cotizaciones.filter((c) => c.id !== seleccionada.id)] : cotizaciones).map((c) => <Card key={c.id} className="p-5">
            {seleccionada?.id === c.id && <p className="mb-2 text-xs font-semibold text-brand-700">Cotización seleccionada</p>}
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 className="font-semibold text-slate-800">{c.numero ?? `Solicitud #${c.id}`}</h3>
                <p className="text-sm text-slate-700">{c.datos.familia}</p>
                <p className="text-xs text-slate-500">{c.datos.vivienda}</p>
              </div>
              <Badge>{c.vencida ? 'Vencida' : c.confirmacion ? etapas[c.confirmacion.etapa] ?? 'Requiere revisión' : c.estado === 'cotizacion' ? 'Cotización creada' : c.estado === 'rechazada' ? 'Rechazada por Odoo' : 'Requiere verificación'}</Badge>
            </div>
            <div className="my-3 space-y-1 text-xs text-slate-600">
              <p>Responsable al crear la cotización: {c.responsable.nombre}</p>
              <p>Almacén: {c.datos.entrada.ubicacion ?? 'Sin definir'}</p>
              <p>Anticipo {c.confirmacion ? 'acordado' : 'propuesto'}: {fmtCentavos(c.confirmacion?.anticipoCentavos ?? c.datos.anticipoCentavos)} en {c.datos.entrada.anticipoCuotas} pagos.</p>
              <p>Saldo: {c.datos.entrada.plazo} cuotas · TEA {c.datos.entrada.tasaAnualPct} %.</p>
              <p>Primera cuota: {c.datos.entrada.vencimientoPrimeraCuota}.</p>
              <p>Válida hasta: {c.datos.entrada.validez}.</p>
              {c.vencida && <p className="text-rose-700">Cotización vencida. Generá una nueva para confirmar.</p>}
              {c.totalCentavos !== null && <p className="font-semibold">Total cotizado por Odoo: {fmtCentavos(c.totalCentavos)}</p>}
              {c.confirmacion?.facturaId && <p>Factura: {c.confirmacion.facturaNumero === '/' ? 'Borrador' : c.confirmacion.facturaNumero ?? `#${c.confirmacion.facturaId}`}</p>}
              {c.confirmacion?.creditoId && <p className="font-semibold text-emerald-700">Crédito #{c.confirmacion.creditoId} incorporado a cartera.</p>}
              {c.confirmacion?.error && <Alert inline message={c.confirmacion.error} />}
              {!c.puedeGestionar && <p>Solo quien creó esta cotización o un administrador puede gestionarla.</p>}
            </div>
            <div className="flex flex-wrap gap-2">
              {c.puedeGestionar && c.estado === 'rechazada' && <Button size="sm" variant="outline" disabled={ocupado} onClick={() => void operar(async () => {
                await crearCotizacion(c.datos.entrada)
                await actualizarLista()
                if (solicitud.current?.solicitudId === c.datos.entrada.solicitudId) solicitud.current = null
                setMensaje('Cotización creada tras corregir el rechazo de Odoo.')
              })}>Reintentar solicitud rechazada</Button>}
              {c.puedeGestionar && <Button size="sm" variant="outline" disabled={ocupado} onClick={() => void operar(async () => {
                await verificarCotizacion(c.id)
                await actualizarLista()
                if (solicitud.current?.solicitudId === c.datos.entrada.solicitudId) solicitud.current = null
                setMensaje('Estado verificado en Odoo sin reenviar operaciones. Si quedan pasos pendientes, usá «Continuar confirmación».')
              })}><RefreshCw className="h-3.5 w-3.5" /> Verificar en Odoo</Button>}
              <Button size="sm" variant="outline" disabled={ocupado || !['cotizacion', 'confirmada'].includes(c.estado)} onClick={() => void operar(() => descargarCotizacion(c.id))}>
                <Download className="h-3.5 w-3.5" /> Descargar PDF
              </Button>
              {c.puedeGestionar && c.estado === 'cotizacion' && c.confirmacion?.etapa !== 'completa' &&
                <Button size="sm" disabled={ocupado || !confirmacionHabilitada || c.vencida} onClick={() => void operar(async () => {
                  const datos = await prepararConfirmacion(c.id)
                  setAceptada(false)
                  setConfirmando({ id: c.id, datos })
                })}>{c.confirmacion ? 'Continuar confirmación' : 'Registrar aceptación'}</Button>}
            </div>
          </Card>)}
        </div>
      </div>
      {confirmando && <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/40 p-4">
        <div role="dialog" aria-modal="true" aria-labelledby="titulo-confirmacion-venta"
          className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl bg-white p-6 shadow-2xl">
          <ConfirmacionVenta datos={confirmando.datos} aceptada={aceptada} ocupado={ocupado} error={error}
            onAceptada={setAceptada} onCerrar={() => setConfirmando(null)} onConfirmar={() => void operar(async () => {
              const resultado = await confirmarCotizacion(confirmando.id, confirmando.datos.revision)
              await actualizarLista()
              setConfirmando(null)
              setMensaje(`Venta confirmada. Crédito incorporado a Microcréditos; los cobros del anticipo se registran por separado.`)
            })} />
        </div>
      </div>}
    </div>
  )
}
