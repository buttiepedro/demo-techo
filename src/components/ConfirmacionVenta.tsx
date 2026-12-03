import { fmtCentavos } from '../lib/cobranzas'
import type { ResumenConfirmacion } from '../lib/ventas'
import { Button } from './ui'
import { Alert } from './Feedback'
import { InfoHelp } from './InfoHelp'

export function ConfirmacionVenta({
  datos, aceptada, ocupado, error, onAceptada, onCerrar, onConfirmar,
}: {
  datos: ResumenConfirmacion
  aceptada: boolean
  ocupado: boolean
  error: string
  onAceptada: (valor: boolean) => void
  onCerrar: () => void
  onConfirmar: () => void
}) {
  return <>
    <h2 id="titulo-confirmacion-venta" className="text-lg font-semibold">Aceptar {datos.resumen.numero}</h2>
    <p className="mt-1 text-sm text-slate-600">{datos.resumen.familia}</p>
    <div className="my-4 space-y-2 text-sm text-slate-700">
      <p>Total de la venta: <strong>{fmtCentavos(datos.resumen.totalCentavos)}</strong></p>
      <p>Anticipo: <strong>{fmtCentavos(datos.resumen.anticipoCentavos)}</strong></p>
      <div className="flex items-center gap-1">Fecha: {datos.resumen.fechaFactura}
        <InfoHelp title="Contabilización de la venta">Diario contable: {datos.resumen.diario}. Cada pago del anticipo genera un recibo. Al completar el anticipo se emitirá una sola factura por el total indicado. Esta aceptación no registra cobros.</InfoHelp>
      </div>
      <p>Almacén: {datos.resumen.contabilidad?.ubicacion ?? 'Sin definir'}</p>
      <ul className="space-y-1 rounded-xl bg-slate-50 p-3">
        {datos.resumen.pagosAnticipo.map((pago) =>
          <li key={pago.ref}>{pago.ref} · {pago.vencimiento} · {fmtCentavos(pago.montoCentavos)}</li>)}
      </ul>
      <p>Capital del saldo: {fmtCentavos(datos.resumen.capitalSaldoCentavos)}. Primera cuota base: {fmtCentavos(datos.resumen.primeraCuotaCentavos)}.</p>
      {datos.resumen.precioBaseFacturaCentavos !== undefined && (
        <div className="flex items-center gap-1">Importe base de factura: <strong>{fmtCentavos(datos.resumen.precioBaseFacturaCentavos)}</strong>
          <InfoHelp title="Cómo se calcula el importe base de factura">Anticipo + primera cuota × {datos.resumen.plazo}. El anticipo y la primera cuota son fijos; el ICC se aplica desde la segunda cuota financiada.</InfoHelp>
        </div>
      )}
    </div>
    <p className="rounded-xl bg-amber-50 p-3 text-xs text-amber-800">Se confirmará la venta y se incorporará el crédito a Microcréditos; no se emitirá una factura en este paso. Odoo puede activar fabricación y entrega. Si la operación ya comenzó, se retoman únicamente los pasos pendientes.</p>
    <label className="my-4 flex items-start gap-2 text-sm">
      <input autoFocus type="checkbox" checked={aceptada} disabled={ocupado} onChange={(e) => onAceptada(e.target.checked)} className="mt-1" />
      Confirmo que la familia aceptó estas condiciones y autorizo continuar.
    </label>
    <Alert message={error} />
    <div className="flex justify-end gap-2">
      <Button variant="outline" disabled={ocupado} onClick={onCerrar}>Volver</Button>
      <Button loading={ocupado} disabled={!aceptada} onClick={onConfirmar}>
        {ocupado ? 'Procesando…' : 'Confirmar venta e incorporar crédito'}
      </Button>
    </div>
  </>
}
