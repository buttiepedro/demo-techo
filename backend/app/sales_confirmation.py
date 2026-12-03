from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from hashlib import sha256
import json

from flask import abort, current_app
from sqlalchemy import select

from app.collections import (
    ComponenteCuota, CreditoCobranza, CuotaCobranza, PlanFinanciero, fecha_mensual, fecha_operativa,
)
from app.finance import CuotaFrancesa, plan_frances
from app.models import User, db
from app.odoo import ErrorOdoo
from app.sales import ConfirmacionVenta
from app.sales_accounting import configuracion_contable, lineas_factura


ETAPAS_EN_CURSO = {'confirmando', 'creando_termino', 'facturando', 'configurando', 'publicando'}
MODELO_FACTURACION = 'recibos-anticipo-factura-total-v1'
CAMPOS_VENTA = [
    'name', 'state', 'amount_total', 'partner_id', 'partner_invoice_id', 'currency_id',
    'company_id', 'invoice_ids', 'client_order_ref', 'validity_date',
]
CAMPOS_FACTURA = [
    'name', 'state', 'move_type', 'amount_total', 'partner_id', 'currency_id', 'company_id',
    'journal_id', 'invoice_date', 'invoice_payment_term_id', 'ref', 'l10n_latam_document_type_id',
]


def habilitada():
    return bool(current_app.config.get('ODOO_CONFIRMACION_HABILITADA'))


def centavos(valor):
    try:
        numero = Decimal(str(valor))
        if not numero.is_finite() or not 0 <= numero <= Decimal('9999999999.99'):
            raise ValueError()
        return int((numero * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    except (ValueError, InvalidOperation):
        raise ErrorOdoo('Odoo devolvió un importe inválido. Requiere revisión.', incierto=True)


def centavos_con_signo(valor):
    try:
        numero = Decimal(str(valor))
        if not numero.is_finite():
            raise ValueError()
    except (ValueError, InvalidOperation):
        raise ErrorOdoo('Odoo devolvió un importe inválido. Requiere revisión.', incierto=True)
    return centavos(abs(numero)) * (-1 if numero < 0 else 1)


def relacion(valor):
    if not isinstance(valor, list) or len(valor) != 2 or type(valor[0]) is not int:
        raise ErrorOdoo('Odoo devolvió una relación inválida. Requiere revisión.', incierto=True)
    return valor[0]


def unico(filas, mensaje):
    if len(filas) != 1:
        raise ErrorOdoo(mensaje, incierto=True)
    return filas[0]


def revision(resumen):
    return sha256(json.dumps(resumen, sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def vencimientos(primero, cantidad):
    fecha = date.fromisoformat(primero)
    for numero in range(cantidad):
        yield fecha_mensual(fecha, numero)


def cuotas_financiadas(capital_centavos, tasa_anual, plazo):
    cuotas = plan_frances(capital_centavos, tasa_anual, plazo)
    diferencia = cuotas[0].monto_centavos * len(cuotas) - sum(c.monto_centavos for c in cuotas)
    ultima = cuotas[-1]
    interes_final = ultima.interes_centavos + diferencia
    if interes_final < 0:
        raise ValueError('El plan no permite conservar la cuota inicial exacta hasta el final.')
    return [*cuotas[:-1], CuotaFrancesa(ultima.capital_centavos, interes_final)]


def leer_venta(odoo, fila):
    pedido = unico(odoo.search_read('sale.order', [['id', '=', fila.odoo_id]], CAMPOS_VENTA),
                   'No se encontró la venta en Odoo.')
    entrada = fila.datos['entrada']
    if not entrada.get('ubicacion'):
        abort(409, 'La cotización no tiene ubicación. Requiere revisión antes de facturar.')
    moneda = pedido.get('currency_id')
    relacion(moneda)
    if (
        pedido.get('client_order_ref') != f'TECHO-{fila.solicitud_id}'
        or relacion(pedido.get('partner_id')) != entrada['partnerId']
        or moneda[1] != 'ARS'
        or centavos(pedido.get('amount_total')) != fila.total_centavos
    ):
        raise ErrorOdoo('La cotización cambió en Odoo. Revisá sus datos antes de continuar.', incierto=True)
    lineas = odoo.search_read('sale.order.line', [
        ['order_id', '=', fila.odoo_id], ['display_type', '=', False], ['is_downpayment', '=', False],
    ], ['product_id', 'product_uom_qty', 'price_unit', 'discount', 'tax_ids'], limit=2)
    linea = unico(lineas, 'La venta debe conservar una única vivienda, sin líneas adicionales.')
    if (
        relacion(linea.get('product_id')) != entrada['productoId']
        or linea.get('product_uom_qty') != 1 or linea.get('discount') != 0
        or centavos(linea.get('price_unit')) != entrada['precioCentavos']
    ):
        raise ErrorOdoo('Las condiciones de la vivienda cambiaron en Odoo. Requieren revisión.', incierto=True)
    return pedido


def preparar(odoo, fila):
    if not habilitada():
        abort(409, 'La confirmación está bloqueada hasta validar contabilidad y fabricación en Odoo.')
    if fila.estado != 'cotizacion' or fila.odoo_id is None:
        abort(409, 'Primero verificá la cotización en Odoo.')
    responsable = db.session.get(User, fila.responsable_id)
    if responsable is None or not responsable.activo or responsable.rol != 'microcreditos':
        abort(409, 'El responsable de Microcreditos ya no está activo. Requiere revisión.')
    pedido = leer_venta(odoo, fila)
    if pedido['state'] not in ('draft', 'sent') or pedido['invoice_ids']:
        abort(409, 'La venta ya fue confirmada o facturada fuera de este circuito. Requiere revisión manual.')
    entrada = fila.datos['entrada']
    hoy = fecha_operativa()
    if date.fromisoformat(pedido['validity_date'] or entrada['validez']) < hoy:
        abort(409, 'La cotización está vencida. Generá una nueva con condiciones vigentes.')
    if date.fromisoformat(entrada['vencimientoAnticipo']) < hoy:
        abort(409, 'El primer anticipo ya venció. Revisá las condiciones antes de confirmar.')
    try:
        diario_id = int(
            current_app.config.get('ODOO_DIARIO_VENTAS_ID')
            or current_app.config.get('ODOO_DIARIO_ANTICIPO_ID', '')
        )
    except (ValueError, TypeError):
        abort(409, 'Falta configurar el diario validado para la factura total.')
    diario = unico(odoo.search_read('account.journal', [
        ['id', '=', diario_id], ['type', '=', 'sale'],
    ], ['name', 'company_id', 'l10n_latam_use_documents']), 'El diario de anticipos no está disponible.')
    if relacion(diario['company_id']) != relacion(pedido['company_id']) or not diario['l10n_latam_use_documents']:
        abort(409, 'El diario debe pertenecer a la compañía de la venta y utilizar documentos fiscales.')
    documento = unico(odoo.search_read('l10n_latam.document.type', [
        ['code', '=', '11'], ['country_id.code', '=', 'AR'], ['internal_type', '=', 'invoice'],
    ], ['name']), 'No se encontró el tipo de comprobante Factura C.')
    contacto = unico(odoo.search_read('res.partner', [['id', '=', entrada['partnerId']]],
                                    ['name', 'phone', 'property_account_receivable_id']),
                     'No se encontró la familia en Odoo.')
    if not isinstance(contacto.get('name'), str) or not 1 <= len(contacto['name']) <= 120:
        abort(409, 'El nombre de la familia debe tener entre 1 y 120 caracteres.')
    telefono = contacto.get('phone') or None
    if telefono is not None and (not isinstance(telefono, str) or len(telefono) > 30):
        abort(409, 'El teléfono de la familia supera el límite de la cartera. Revisalo en Odoo.')
    anticipo = (
        int((Decimal(fila.total_centavos) * Decimal(entrada['anticipoValor']) / 100)
            .quantize(Decimal(1), rounding=ROUND_HALF_UP))
        if entrada['anticipoTipo'] == 'porcentaje' else entrada['anticipoValor']
    )
    if not entrada['anticipoCuotas'] <= anticipo < fila.total_centavos:
        abort(409, 'El anticipo no es válido para el total real cotizado por Odoo.')
    try:
        calculadas = cuotas_financiadas(
            fila.total_centavos - anticipo, Decimal(entrada['tasaAnualPct']) / 100, entrada['plazo'],
        )
    except ValueError as error:
        abort(409, f'El total de Odoo no permite generar el plan acordado: {error}')
    base, resto = divmod(anticipo, entrada['anticipoCuotas'])
    pagos = [
        {'ref': f'A-{i + 1}', 'vencimiento': fecha.isoformat(), 'montoCentavos': base + (resto if i == entrada['anticipoCuotas'] - 1 else 0)}
        for i, fecha in enumerate(vencimientos(entrada['vencimientoAnticipo'], entrada['anticipoCuotas']))
    ]
    contabilidad = configuracion_contable(odoo, entrada['ubicacion'], relacion(pedido['company_id']))
    cartera_contacto = contacto.get('property_account_receivable_id')
    if (
        not isinstance(cartera_contacto, list) or len(cartera_contacto) != 2
        or type(cartera_contacto[0]) is not int
        or cartera_contacto[0] != contabilidad['carteraId']
    ):
        abort(409, 'Configurá en el contacto de la familia la cuenta por cobrar de Microcréditos antes de confirmar.')
    return {
        'pedidoId': fila.odoo_id, 'numero': pedido['name'], 'familia': contacto['name'], 'telefono': telefono,
        'partnerId': entrada['partnerId'], 'partnerFacturaId': relacion(pedido['partner_invoice_id']),
        'companyId': relacion(pedido['company_id']), 'currencyId': relacion(pedido['currency_id']),
        'diarioId': diario_id, 'diario': diario['name'], 'documentoId': documento['id'],
        'contabilidad': contabilidad,
        'modeloFacturacion': MODELO_FACTURACION,
        'fechaFactura': hoy.isoformat(), 'totalCentavos': fila.total_centavos, 'anticipoCentavos': anticipo,
        'capitalSaldoCentavos': fila.total_centavos - anticipo,
        'primeraCuotaCentavos': calculadas[0].monto_centavos, 'plazo': len(calculadas), 'pagosAnticipo': pagos,
        'precioBaseFacturaCentavos': anticipo + calculadas[0].monto_centavos * len(calculadas),
    }


def confirmacion_dict(op):
    if op is None:
        return None
    return {
        'etapa': op.etapa, 'error': op.error, 'facturaId': op.factura_id,
        'facturaNumero': op.factura_numero, 'creditoId': op.credito_id,
        'anticipoCentavos': op.resumen['anticipoCentavos'],
        'autorId': op.autor_id, 'fecha': op.creado_at.isoformat(),
    }


def lineas_termino(op):
    return lineas_vencimientos(op.resumen['pagosAnticipo'], op.resumen['fechaFactura'])


def lineas_vencimientos(pagos, fecha_factura):
    fecha = date.fromisoformat(fecha_factura)
    return [{
        'value': 'percent' if i == len(pagos) - 1 else 'fixed',
        'value_amount': 100 if i == len(pagos) - 1 else pago['montoCentavos'] / 100,
        'delay_type': 'days_after', 'nb_days': (date.fromisoformat(pago['vencimiento']) - fecha).days,
    } for i, pago in enumerate(pagos)]


def leer_termino(odoo, op):
    termino = unico(odoo.search_read('account.payment.term', [
        ['name', '=', f'TECHO-ANT-{op.cotizacion.solicitud_id}'],
        ['company_id', '=', op.resumen['companyId']],
    ], ['name']), 'No se encontró un único término del anticipo. No se volvió a crearlo.')
    lineas = odoo.search_read('account.payment.term.line', [['payment_id', '=', termino['id']]],
                              ['value', 'value_amount', 'delay_type', 'nb_days'], limit=10)
    esperadas = lineas_termino(op)
    if len(lineas) != len(esperadas) or any(
        any(linea.get(k) != valor for k, valor in esperada.items())
        for linea, esperada in zip(lineas, esperadas)
    ):
        raise ErrorOdoo('Los vencimientos del término no coinciden con el anticipo.', incierto=True)
    return termino['id']


def leer_factura(odoo, op, configurada=False, publicada=False):
    pedido = leer_venta(odoo, op.cotizacion)
    validar_compania_contacto(pedido, op)
    if pedido['state'] != 'sale':
        raise ErrorOdoo('La venta no está confirmada en Odoo.', incierto=True)
    ids = pedido['invoice_ids']
    if op.etapa == 'completa':
        if op.factura_id not in ids:
            raise ErrorOdoo('La factura del anticipo ya no está vinculada a la venta.', incierto=True)
        ids = [op.factura_id]
    factura = unico(odoo.search_read('account.move', [['id', 'in', ids]],
                                    CAMPOS_FACTURA, limit=2),
                     'No hay una única factura vinculada a la venta. No se creó otra.')
    resumen = op.resumen
    anticipos = odoo.search_read('sale.order.line', [
        ['order_id', '=', op.cotizacion.odoo_id], ['is_downpayment', '=', True],
        ['display_type', '=', False],
    ], ['invoice_lines'], limit=10)
    lineas = odoo.search_read('account.move.line', [
        ['move_id', '=', factura['id']], ['display_type', '=', 'product'],
    ], ['id'], limit=20)
    vinculadas = {linea_id for anticipo in anticipos for linea_id in anticipo['invoice_lines']}
    if (
        not lineas or any(linea['id'] not in vinculadas for linea in lineas)
        or (op.factura_id is not None and factura['id'] != op.factura_id)
        or factura['move_type'] != 'out_invoice'
        or centavos(factura['amount_total']) != resumen['anticipoCentavos']
        or relacion(factura['partner_id']) != resumen['partnerFacturaId']
        or relacion(factura['company_id']) != resumen['companyId']
        or relacion(factura['currency_id']) != resumen['currencyId']
        or factura['state'] not in (('posted',) if publicada else ('draft', 'posted'))
    ):
        raise ErrorOdoo('La factura no coincide con el anticipo aprobado. Requiere revisión.', incierto=True)
    if configurada or publicada:
        contabilidad = resumen.get('contabilidad')
        if not contabilidad:
            raise ErrorOdoo('La confirmación no tiene configuración analítica. Requiere revisión.')
        lineas_factura(odoo, factura['id'], contabilidad, {contabilidad['capitalId']})
        if (
            factura['ref'] != f'TECHO-ANT-{op.cotizacion.solicitud_id}'
            or relacion(factura['journal_id']) != resumen['diarioId']
            or relacion(factura['invoice_payment_term_id']) != op.termino_id
            or relacion(factura['l10n_latam_document_type_id']) != resumen['documentoId']
            or factura['invoice_date'] != resumen['fechaFactura']
        ):
            raise ErrorOdoo('La configuración de la factura difiere de lo aprobado.', incierto=True)
        vencidas = odoo.search_read('account.move.line', [
            ['move_id', '=', factura['id']], ['display_type', '=', 'payment_term'],
        ], ['date_maturity', 'amount_currency', 'account_id'], limit=10)
        actual = sorted((linea['date_maturity'], centavos(linea['amount_currency'])) for linea in vencidas)
        esperado = sorted((p['vencimiento'], p['montoCentavos']) for p in resumen['pagosAnticipo'])
        if actual != esperado or any(relacion(linea['account_id']) != contabilidad['carteraId'] for linea in vencidas):
            raise ErrorOdoo('Los vencimientos contables no coinciden con los pagos del anticipo.', incierto=True)
    return factura


def validar_compania_contacto(pedido, op):
    if (
        relacion(pedido['company_id']) != op.resumen['companyId']
        or relacion(pedido['partner_invoice_id']) != op.resumen['partnerFacturaId']
        or relacion(pedido['currency_id']) != op.resumen['currencyId']
    ):
        raise ErrorOdoo('La compañía, la moneda o el contacto de facturación cambió en Odoo.', incierto=True)


def incorporar(op):
    fila = op.cotizacion
    entrada, resumen = fila.datos['entrada'], op.resumen
    responsable = db.session.get(User, fila.responsable_id)
    if responsable is None or not responsable.activo or responsable.rol != 'microcreditos':
        abort(409, 'La venta está confirmada, pero el responsable ya no está activo. Requiere revisión.')
    credito = CreditoCobranza(
        familia=resumen['familia'], telefono=resumen['telefono'], ejecutivo_id=fila.responsable_id,
        dia_vencimiento=date.fromisoformat(entrada['vencimientoPrimeraCuota']).day,
    )
    for pago in resumen['pagosAnticipo']:
        credito.cuotas.append(CuotaCobranza(
            ref=pago['ref'], vencimiento=date.fromisoformat(pago['vencimiento']), monto_centavos=pago['montoCentavos'],
        ))
    db.session.add(credito)
    db.session.flush()
    tasa = Decimal(entrada['tasaAnualPct']) / 100
    plan = PlanFinanciero(
        credito_id=credito.id, capital_centavos=resumen['capitalSaldoCentavos'], tasa_anual=tasa,
        plazo=entrada['plazo'], creado_at=datetime.now(timezone.utc),
    )
    for numero, (fecha, calculada) in enumerate(zip(
        vencimientos(entrada['vencimientoPrimeraCuota'], entrada['plazo']),
        cuotas_financiadas(resumen['capitalSaldoCentavos'], tasa, entrada['plazo']),
    ), start=1):
        cuota = CuotaCobranza(ref=f'C-{numero}', vencimiento=fecha, monto_centavos=calculada.monto_centavos)
        credito.cuotas.append(cuota)
        plan.componentes.append(ComponenteCuota(
            cuota=cuota, numero=numero, capital_centavos=calculada.capital_centavos,
            interes_centavos=calculada.interes_centavos,
        ))
    db.session.add(plan)
    db.session.flush()
    from app.icc_store import fijar_cuotas_disponibles
    fijar_cuotas_disponibles([credito.id])
    op.credito_id, op.etapa, op.error = credito.id, 'completa', None
    op.actualizado_at = datetime.now(timezone.utc)
    fila.estado = 'confirmada'
    db.session.commit()


def bloquear(op):
    return db.session.scalar(select(ConfirmacionVenta).where(
        ConfirmacionVenta.cotizacion_id == op.cotizacion_id,
    ).with_for_update().execution_options(populate_existing=True))


def verificar_paso(odoo, op):
    if op.etapa == 'confirmando':
        pedido = leer_venta(odoo, op.cotizacion)
        validar_compania_contacto(pedido, op)
        if pedido['state'] != 'sale':
            raise ErrorOdoo('Odoo no muestra la venta confirmada. No se reenvió la confirmación.', incierto=True)
        op.etapa = 'venta_confirmada'
    elif op.etapa == 'creando_termino':
        op.termino_id = leer_termino(odoo, op)
        op.etapa = 'termino_creado'
    elif op.etapa in ('facturando', 'configurando', 'publicando'):
        factura = leer_factura(odoo, op, configurada=op.etapa != 'facturando', publicada=op.etapa == 'publicando')
        op.factura_id, op.factura_numero = factura['id'], factura['name']
        op.etapa = {'facturando': 'factura_creada', 'configurando': 'factura_lista', 'publicando': 'publicada'}[op.etapa]
    op.error = None
    op.actualizado_at = datetime.now(timezone.utc)
    db.session.commit()


def recuperar(odoo, op):
    op = bloquear(op)
    if op.etapa in ETAPAS_EN_CURSO:
        actualizado = op.actualizado_at
        if actualizado.tzinfo is None:
            actualizado = actualizado.replace(tzinfo=timezone.utc)
        if not op.error and (datetime.now(timezone.utc) - actualizado).total_seconds() < 120:
            abort(409, 'La operación sigue en curso. Esperá antes de verificarla.')
        verificar_paso(odoo, op)
    if op.etapa == 'publicada':
        leer_factura(odoo, op, configurada=True, publicada=True)
        incorporar(op)
    return op


def avanzar(odoo, op):
    if not op.resumen.get('contabilidad'):
        abort(409, 'La confirmación no tiene ubicación y cuentas validadas. Requiere revisión.')
    while True:
        op = bloquear(op)
        anterior = op.etapa
        if anterior == 'completa':
            return op
        if anterior in ETAPAS_EN_CURSO:
            abort(409, 'Esta operación requiere verificación en Odoo antes de continuar.')
        if anterior == 'publicada':
            leer_factura(odoo, op, configurada=True, publicada=True)
            incorporar(op)
            return op
        if anterior == 'venta_confirmada' and op.resumen.get('modeloFacturacion') == MODELO_FACTURACION:
            pedido = leer_venta(odoo, op.cotizacion)
            validar_compania_contacto(pedido, op)
            if pedido['state'] != 'sale' or pedido['invoice_ids']:
                abort(409, 'La venta debe estar confirmada y sin facturas para iniciar el plan de recibos.')
            incorporar(op)
            return op
        pedido = leer_venta(odoo, op.cotizacion)
        validar_compania_contacto(pedido, op)
        if anterior == 'pendiente':
            if pedido['state'] not in ('draft', 'sent') or pedido['invoice_ids']:
                abort(409, 'La venta cambió fuera de la app. Verificá su estado antes de continuar.')
            etapa = 'confirmando'
        elif anterior == 'venta_confirmada':
            etapa = 'creando_termino'
        elif anterior == 'termino_creado':
            if pedido['state'] != 'sale' or pedido['invoice_ids']:
                abort(409, 'La venta ya tiene facturas o no está confirmada. Requiere revisión.')
            etapa = 'facturando'
        elif anterior == 'factura_creada':
            if leer_factura(odoo, op)['state'] != 'draft':
                abort(409, 'La factura fue publicada fuera de la app. Requiere revisión.')
            etapa = 'configurando'
        elif anterior == 'factura_lista':
            if leer_factura(odoo, op, configurada=True)['state'] != 'draft':
                abort(409, 'La factura ya no está en borrador. Requiere verificación.')
            etapa = 'publicando'
        else:
            abort(409, 'La confirmación tiene una etapa desconocida. Requiere revisión.')
        op.etapa, op.error, op.actualizado_at = etapa, None, datetime.now(timezone.utc)
        db.session.commit()
        try:
            if etapa == 'confirmando':
                odoo.call('sale.order', 'action_confirm', {'ids': [op.cotizacion.odoo_id]})
            elif etapa == 'creando_termino':
                odoo.call('account.payment.term', 'create', {'vals_list': [{
                    'name': f'TECHO-ANT-{op.cotizacion.solicitud_id}', 'company_id': op.resumen['companyId'],
                    'line_ids': [[0, 0, linea] for linea in lineas_termino(op)],
                }]})
            elif etapa == 'facturando':
                # Repetir un wizard vacío es inocuo; crear sus facturas no lo es.
                wizard = odoo.call('sale.advance.payment.inv', 'create', {'vals_list': [{
                    'sale_order_ids': [[6, 0, [op.cotizacion.odoo_id]]], 'advance_payment_method': 'fixed',
                    'fixed_amount': op.resumen['anticipoCentavos'] / 100,
                }]})
                if not isinstance(wizard, list) or len(wizard) != 1 or type(wizard[0]) is not int:
                    raise ErrorOdoo('Odoo no devolvió el asistente de anticipo.', incierto=True)
                odoo.call('sale.advance.payment.inv', 'create_invoices', {'ids': wizard})
            elif etapa == 'configurando':
                contabilidad = op.resumen['contabilidad']
                lineas = lineas_factura(odoo, op.factura_id, contabilidad,
                                        {contabilidad['capitalId']}, completar=True)
                odoo.call('account.move', 'write', {'ids': [op.factura_id], 'vals': {
                    'journal_id': op.resumen['diarioId'], 'invoice_date': op.resumen['fechaFactura'],
                    'invoice_payment_term_id': op.termino_id,
                    'l10n_latam_document_type_id': op.resumen['documentoId'],
                    'ref': f'TECHO-ANT-{op.cotizacion.solicitud_id}',
                    'invoice_line_ids': lineas,
                }})
            elif etapa == 'publicando':
                odoo.call('account.move', 'action_post', {'ids': [op.factura_id]})
        except ErrorOdoo as error:
            op.error = str(error)[:500]
            if not error.incierto:
                op.etapa = anterior
            db.session.commit()
            raise
        try:
            verificar_paso(odoo, op)
        except ErrorOdoo as error:
            op.error = str(error)[:500]
            db.session.commit()
            raise
