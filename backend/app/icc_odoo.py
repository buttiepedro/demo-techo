from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select

from app.collections import CuotaCobranza, fecha_operativa
from app.models import db
from app.odoo import ErrorOdoo
from app.sales_accounting import crear_nota_credito, crear_nota_debito, distribucion_analitica
from app.sales_confirmation import centavos, centavos_con_signo, relacion, unico


class AjusteICCOdoo(db.Model):
    __tablename__ = 'ajustes_icc_odoo'

    cuota_id = db.Column(db.ForeignKey('cuotas_cobranza.id'), primary_key=True)
    monto_centavos = db.Column(db.BigInteger, nullable=False)
    etapa = db.Column(db.String(30), nullable=False, default='pendiente')
    error = db.Column(db.String(500))
    actualizado_at = db.Column(db.DateTime(timezone=True))
    resumen = db.Column(db.JSON, nullable=False)
    factura_id = db.Column(db.Integer, unique=True)
    factura_numero = db.Column(db.String(100))
    debito_id = db.Column(db.Integer)
    credito_id = db.Column(db.Integer)
    parcial_id = db.Column(db.Integer, unique=True)
    cuota = db.relationship(CuotaCobranza)


def referencia(cuenta, ajuste):
    return ajuste.resumen.get('referencia') or (
        f'TECHO-ICC-{cuenta.credito.venta_odoo.cotizacion.solicitud_id}-{ajuste.cuota.ref}'
    )


def lineas_ajuste(ajuste):
    return ajuste.resumen.get('lineas', [{
        'name': 'Ajuste ICC', 'account_id': ajuste.resumen['cuentaId'],
        'price_unit': abs(ajuste.monto_centavos) / 100,
    }])


def vencimiento_ajuste(ajuste):
    return ajuste.resumen.get('vencimiento', ajuste.cuota.vencimiento.isoformat())


def leer_nota(odoo, cuenta, ajuste, configurada=False, publicada=False):
    venta = cuenta.credito.venta_odoo
    positivo = ajuste.monto_centavos > 0
    origen = 'debit_origin_id' if positivo else 'reversed_entry_id'
    notas = odoo.search_read('account.move', [
        [origen, '=', cuenta.factura_id], ['ref', '=ilike', '%' + referencia(cuenta, ajuste)],
    ], [
        'name', 'ref', 'state', 'move_type', 'partner_id', 'company_id', 'currency_id',
        'journal_id', 'invoice_date', 'invoice_date_due', 'invoice_payment_term_id', 'auto_post',
        'amount_total', 'l10n_latam_document_type_id',
        origen,
    ], limit=2)
    nota = unico(notas, 'No se encontró una única nota de ajuste. No se volvió a emitir.')
    if (
        (ajuste.factura_id is not None and nota['id'] != ajuste.factura_id)
        or relacion(nota[origen]) != cuenta.factura_id
        or nota['move_type'] != ('out_invoice' if positivo else 'out_refund')
        or relacion(nota['partner_id']) != venta.resumen['partnerFacturaId']
        or relacion(nota['company_id']) != venta.resumen['companyId']
        or relacion(nota['currency_id']) != venta.resumen['currencyId']
        or relacion(nota['journal_id']) != venta.resumen['diarioId']
        or nota['state'] not in (('posted',) if publicada else ('draft', 'posted'))
    ):
        raise ErrorOdoo('La nota de ajuste no coincide con la factura y compañía aprobadas.', incierto=True)
    if configurada or publicada:
        resumen = ajuste.resumen
        if (
            nota['ref'] != referencia(cuenta, ajuste)
            or centavos(nota['amount_total']) != abs(ajuste.monto_centavos)
            or nota['invoice_date'] != resumen['fecha']
            or nota['invoice_date_due'] != vencimiento_ajuste(ajuste)
            or nota['invoice_payment_term_id']
            or nota['auto_post'] != 'no'
            or relacion(nota['l10n_latam_document_type_id']) != resumen['documentoId']
        ):
            raise ErrorOdoo('La nota difiere del ajuste o del vencimiento aprobado.', incierto=True)
        lineas = odoo.search_read('account.move.line', [
            ['move_id', '=', nota['id']], ['display_type', '=', 'product'],
        ], ['name', 'product_id', 'account_id', 'quantity', 'price_unit', 'discount',
            'tax_ids', 'analytic_distribution'], limit=10)
        esperadas = sorted((l['name'], l['account_id'], centavos_con_signo(l['price_unit'])) for l in lineas_ajuste(ajuste))
        actuales = sorted((l['name'], relacion(l['account_id']), centavos_con_signo(l['price_unit'])) for l in lineas)
        if actuales != esperadas or any(
            l['product_id'] or l['quantity'] != 1 or l['discount'] != 0 or l['tax_ids'] for l in lineas
        ):
            raise ErrorOdoo('Las líneas de la nota no coinciden con el ajuste aprobado.', incierto=True)
        for linea in lineas:
            distribucion_analitica(odoo, linea['analytic_distribution'], venta.resumen['contabilidad'])
        vencimientos = odoo.search_read('account.move.line', [
            ['move_id', '=', nota['id']], ['display_type', '=', 'payment_term'],
        ], ['date_maturity', 'account_id', 'amount_currency', 'amount_residual_currency'], limit=2)
        linea_cartera = unico(vencimientos, 'La nota de ajuste debe tener un único vencimiento contable.')
        valor = Decimal(str(linea_cartera['amount_currency']))
        esperado = Decimal(ajuste.monto_centavos) / 100
        if (
            linea_cartera['date_maturity'] != vencimiento_ajuste(ajuste)
            or relacion(linea_cartera['account_id']) != venta.resumen['contabilidad']['carteraId']
            or valor != esperado
        ):
            raise ErrorOdoo('La nota de ajuste no tiene la cuenta o vencimiento contable esperado.', incierto=True)
    ajuste.factura_id = nota['id']
    ajuste.factura_numero = nota['name'] if isinstance(nota['name'], str) and nota['name'] != '/' else None
    return nota


def preparar_ajuste(odoo, cuenta, cuota, diferencia):
    from flask import current_app

    venta = cuenta.credito.venta_odoo
    valor = str(current_app.config.get('ODOO_CUENTA_INTERES_ID', ''))
    if not valor.isdecimal() or int(valor) < 1:
        raise ErrorOdoo('Falta configurar la cuenta de ingresos para el ajuste ICC.')
    cuenta_ingreso = unico(odoo.search_read('account.account', [
        ['id', '=', int(valor)], ['active', '=', True],
        ['company_ids', 'in', [venta.resumen['companyId']]],
    ], ['code', 'account_type']), 'No se encontró la cuenta de ingresos del ICC.')
    if cuenta_ingreso['code'] != '4.4.1.01.030' or cuenta_ingreso['account_type'] not in ('income', 'income_other'):
        raise ErrorOdoo('La cuenta de ingresos del ICC no coincide con la cuenta aprobada.')
    codigo = '12' if diferencia > 0 else '13'
    tipo = 'debit_note' if diferencia > 0 else 'credit_note'
    documento = unico(odoo.search_read('l10n_latam.document.type', [
        ['code', '=', codigo], ['country_id.code', '=', 'AR'], ['internal_type', '=', tipo],
        ['active', '=', True],
    ], ['name']), 'No se encontró el tipo de comprobante C para el ajuste ICC.')
    return {
        'cuentaId': cuenta_ingreso['id'], 'documentoId': documento['id'],
        'fecha': fecha_operativa().isoformat(),
    }


def verificar_conciliacion(odoo, ajuste):
    if 'aplicacionesCredito' in ajuste.resumen:
        from app.prepayment_odoo import verificar_credito
        verificar_credito(odoo, ajuste)
        return
    parcial = unico(odoo.search_read('account.partial.reconcile', [
        ['debit_move_id', '=', ajuste.debito_id], ['credit_move_id', '=', ajuste.credito_id],
    ], ['amount', 'debit_amount_currency', 'credit_amount_currency'], limit=2),
        'No se encontró una única aplicación de la nota de crédito. No se repitió.')
    if (ajuste.parcial_id is not None and ajuste.parcial_id != parcial['id']) or any(
           centavos(parcial[c]) != -ajuste.monto_centavos
           for c in ('amount', 'debit_amount_currency', 'credit_amount_currency')):
        raise ErrorOdoo('La aplicación de la nota de crédito tiene un importe inesperado.', incierto=True)
    ajuste.parcial_id = parcial['id']


def verificar_desconciliacion(odoo, ajuste):
    ids = [p['id'] for p in ajuste.resumen['conciliacionesAutomaticas']]
    if odoo.search_read('account.partial.reconcile', [['id', 'in', ids]], ['amount'], limit=len(ids) + 1):
        raise ErrorOdoo('No se pudo verificar la liberación de la nota de crédito. No se repitió.', incierto=True)


def liberar_nota(odoo, cuenta, ajuste, original, credito):
    from app.payment_sync import ejecutar_paso

    parciales = odoo.search_read('account.partial.reconcile', [
        ['credit_move_id', '=', credito['id']],
    ], ['debit_move_id', 'credit_move_id', 'amount', 'debit_amount_currency', 'credit_amount_currency',
        'create_uid', 'create_date'], limit=100)
    if not parciales:
        return False
    ids_debito = sorted({relacion(p['debit_move_id']) for p in parciales})
    debitos = odoo.search_read('account.move.line', [['id', 'in', ids_debito]],
                               ['move_id', 'account_id'], limit=len(ids_debito) + 1)
    importe = -ajuste.monto_centavos
    if (
        len(parciales) == 100
        or {l['id'] for l in debitos} != set(ids_debito)
        or any(relacion(l['move_id']) != cuenta.factura_id
               or relacion(l['account_id']) != relacion(original['account_id']) for l in debitos)
        or any(relacion(p['credit_move_id']) != credito['id']
               or centavos(p['amount']) <= 0
               or any(centavos(p[c]) != centavos(p['amount'])
                      for c in ('debit_amount_currency', 'credit_amount_currency')) for p in parciales)
        or sum(centavos(p['amount']) for p in parciales) != importe
        or centavos(credito['amount_residual_currency']) != 0
    ):
        raise ErrorOdoo('La nota tiene aplicaciones ajenas o incompatibles. Requiere revisión; no se modificaron.')
    ajuste.debito_id, ajuste.credito_id = original['id'], credito['id']
    if len(parciales) == 1 and relacion(parciales[0]['debit_move_id']) == original['id']:
        ajuste.parcial_id = parciales[0]['id']
        verificar_conciliacion(odoo, ajuste)
        ajuste.etapa, ajuste.error = 'completa', None
        db.session.commit()
        return True
    nota = unico(odoo.search_read('account.move', [['id', '=', ajuste.factura_id]],
                                  ['write_uid']), 'No se encontró el autor de publicación de la nota.')
    inicio = ajuste.actualizado_at
    if inicio is None:
        raise ErrorOdoo('No hay evidencia temporal de la aplicación automática. Requiere revisión.')
    inicio = inicio.replace(tzinfo=timezone.utc, microsecond=0)
    try:
        fechas = [datetime.fromisoformat(p['create_date']).replace(tzinfo=timezone.utc) for p in parciales]
    except (ValueError, TypeError):
        raise ErrorOdoo('No se pudo verificar la fecha de aplicación de la nota. Requiere revisión.')
    if any(relacion(p['create_uid']) != relacion(nota['write_uid']) for p in parciales) or any(
        fecha < inicio for fecha in fechas
    ):
        raise ErrorOdoo('La nota tiene aplicaciones previas o de otro usuario. Requiere revisión; no se modificaron.')
    if ajuste.resumen.get('conciliacionesAutomaticas'):
        raise ErrorOdoo('La nota volvió a conciliarse fuera del circuito esperado. Requiere revisión.')
    ajuste.resumen = {**ajuste.resumen, 'conciliacionesAutomaticas': [{
        'id': p['id'], 'debitoId': relacion(p['debit_move_id']),
        'creditoId': credito['id'], 'montoCentavos': centavos(p['amount']),
    } for p in parciales]}
    ejecutar_paso(cuenta, ajuste, 'desconciliando', 'nota_publicada', lambda: odoo.call(
        'account.partial.reconcile', 'unlink', {'ids': [p['id'] for p in parciales]},
    ), lambda: verificar_desconciliacion(odoo, ajuste))
    return True


def conciliar_credito(odoo, cuenta, ajuste):
    from app.payment_sync import AplicacionPagoOdoo, ejecutar_paso

    if 'aplicacionesCredito' in ajuste.resumen:
        from app.prepayment_odoo import conciliar_precancelacion
        conciliar_precancelacion(odoo, cuenta, ajuste)
        return
    if ajuste.etapa == 'conciliando':
        verificar_conciliacion(odoo, ajuste)
        ajuste.etapa, ajuste.error = 'completa', None
        db.session.commit()
        return
    if ajuste.etapa == 'desconciliando':
        verificar_desconciliacion(odoo, ajuste)
        ajuste.etapa, ajuste.error = 'nota_publicada', None
        db.session.commit()
    original = unico(odoo.search_read('account.move.line', [
        ['move_id', '=', cuenta.factura_id], ['display_type', '=', 'payment_term'],
        ['date_maturity', '=', ajuste.cuota.vencimiento.isoformat()],
    ], ['account_id', 'amount_residual_currency'], limit=2),
        'No se encontró el vencimiento original de la cuota para aplicar la nota de crédito.')
    credito = unico(odoo.search_read('account.move.line', [
        ['move_id', '=', ajuste.factura_id], ['display_type', '=', 'payment_term'],
    ], ['account_id', 'amount_residual_currency'], limit=2),
        'No se encontró la cuenta por cobrar de la nota de crédito.')
    pagado = db.session.scalar(select(func.coalesce(func.sum(AplicacionPagoOdoo.monto_centavos), 0)).where(
        AplicacionPagoOdoo.cuota_id == ajuste.cuota_id, AplicacionPagoOdoo.concepto == 'cuota',
        AplicacionPagoOdoo.etapa == 'completa',
    ))
    base = ajuste.cuota.componente.capital_centavos + ajuste.cuota.componente.interes_centavos
    if Decimal(str(credito['amount_residual_currency'])) == 0:
        if liberar_nota(odoo, cuenta, ajuste, original, credito):
            if ajuste.etapa != 'completa':
                conciliar_credito(odoo, cuenta, ajuste)
            return
    if (
        relacion(original['account_id']) != relacion(credito['account_id'])
        or centavos(original['amount_residual_currency']) != base - pagado
        or Decimal(str(credito['amount_residual_currency'])) != Decimal(ajuste.monto_centavos) / 100
        or base - pagado < -ajuste.monto_centavos
    ):
        raise ErrorOdoo('La cuota o la nota de crédito tienen aplicaciones incompatibles. Requiere revisión.')
    ajuste.debito_id, ajuste.credito_id = original['id'], credito['id']
    monto = -ajuste.monto_centavos / 100
    ejecutar_paso(cuenta, ajuste, 'conciliando', 'completa', lambda: odoo.call(
        'account.partial.reconcile', 'create', {'vals_list': [{
            'debit_move_id': ajuste.debito_id, 'credit_move_id': ajuste.credito_id,
            'amount': monto, 'debit_amount_currency': monto, 'credit_amount_currency': monto,
        }]},
    ), lambda: verificar_conciliacion(odoo, ajuste))


def sincronizar_ajuste(odoo, cuenta, ajuste):
    from app.payment_sync import ejecutar_paso

    venta = cuenta.credito.venta_odoo
    positivo = ajuste.monto_centavos > 0
    if ajuste.etapa == 'pendiente':
        origen = 'debit_origin_id' if positivo else 'reversed_entry_id'
        if odoo.search_read('account.move', [
            [origen, '=', cuenta.factura_id], ['ref', '=ilike', '%' + referencia(cuenta, ajuste)],
        ], ['name'], limit=1):
            nombre = 'nota de precancelación' if ajuste.resumen.get('referencia') else 'nota ICC'
            raise ErrorOdoo(f'Ya existe una {nombre} con esta referencia. Requiere revisión antes de emitir.')

        def crear_nota():
            if positivo:
                crear_nota_debito(odoo, cuenta.factura_id, venta.resumen['diarioId'],
                                  ajuste.resumen['fecha'], referencia(cuenta, ajuste))
                return
            crear_nota_credito(odoo, cuenta.factura_id, venta.resumen['diarioId'], venta.resumen['companyId'],
                               ajuste.resumen['fecha'], referencia(cuenta, ajuste))

        ejecutar_paso(cuenta, ajuste, 'creando', 'borrador', crear_nota,
                      lambda: leer_nota(odoo, cuenta, ajuste))
    if ajuste.etapa == 'creando':
        leer_nota(odoo, cuenta, ajuste)
        ajuste.etapa, ajuste.error = 'borrador', None
        db.session.commit()
    if ajuste.etapa == 'configurando':
        leer_nota(odoo, cuenta, ajuste, configurada=True)
        ajuste.etapa, ajuste.error = 'lista', None
        db.session.commit()
    if ajuste.etapa == 'borrador':
        if leer_nota(odoo, cuenta, ajuste)['state'] != 'draft':
            raise ErrorOdoo('La nota de ajuste fue publicada fuera de la app. Requiere revisión.')
        contabilidad = venta.resumen['contabilidad']
        lineas = [{
            **linea, 'quantity': 1, 'discount': 0, 'tax_ids': [[6, 0, []]],
            'analytic_distribution': {
                str(contabilidad['ubicacionId']): 100, str(contabilidad['centroId']): 100,
            },
        } for linea in lineas_ajuste(ajuste)]
        ejecutar_paso(cuenta, ajuste, 'configurando', 'lista', lambda: odoo.call(
            'account.move', 'write', {'ids': [ajuste.factura_id], 'vals': {
                'ref': referencia(cuenta, ajuste), 'invoice_date': ajuste.resumen['fecha'], 'auto_post': 'no',
                'invoice_payment_term_id': False, 'invoice_date_due': vencimiento_ajuste(ajuste),
                'l10n_latam_document_type_id': ajuste.resumen['documentoId'],
                'invoice_line_ids': [[5, 0, 0], *[[0, 0, linea] for linea in lineas]],
            }},
        ), lambda: leer_nota(odoo, cuenta, ajuste, configurada=True))
    if ajuste.etapa == 'publicando':
        leer_nota(odoo, cuenta, ajuste, configurada=True, publicada=True)
        ajuste.etapa, ajuste.error = 'nota_publicada', None
        db.session.commit()
    if ajuste.etapa == 'lista':
        if leer_nota(odoo, cuenta, ajuste, configurada=True)['state'] != 'draft':
            raise ErrorOdoo('La nota de ajuste ya no está en borrador. Requiere verificación.')
        ejecutar_paso(cuenta, ajuste, 'publicando', 'nota_publicada', lambda: odoo.call(
            'account.move', 'action_post', {'ids': [ajuste.factura_id]},
        ), lambda: leer_nota(odoo, cuenta, ajuste, configurada=True, publicada=True))
    if ajuste.etapa == 'nota_publicada':
        if positivo:
            ajuste.etapa, ajuste.error = 'completa', None
            db.session.commit()
        else:
            conciliar_credito(odoo, cuenta, ajuste)
    if ajuste.etapa in ('conciliando', 'desconciliando'):
        conciliar_credito(odoo, cuenta, ajuste)
    if ajuste.etapa != 'completa':
        raise ErrorOdoo('La nota de ajuste tiene una etapa desconocida. Requiere revisión.', incierto=True)
    leer_nota(odoo, cuenta, ajuste, configurada=True, publicada=True)
    if not positivo:
        verificar_conciliacion(odoo, ajuste)
    if ajuste.error:
        ajuste.error = None
        db.session.commit()


def sincronizar_ajustes(odoo, cuenta):
    from app.payment_sync import verificar_factura_saldo

    if cuenta.etapa != 'completa':
        return
    verificar_factura_saldo(odoo, cuenta, configurada=True, publicada=True)
    venta = cuenta.credito.venta_odoo
    compania = unico(odoo.search_read('res.company', [['id', '=', venta.resumen['companyId']]],
                                     ['currency_id']), 'No se encontró la compañía de la venta.')
    if relacion(compania['currency_id']) != venta.resumen['currencyId']:
        raise ErrorOdoo('Los ajustes ICC requieren la moneda de la compañía.')
    for cuota in cuenta.credito.cuotas:
        if cuota.fijacion_icc is None or cuota.componente is None:
            continue
        if cuota.precancelacion is not None:
            continue
        if cuota.fijacion_icc.monto_fijado_centavos != cuota.monto_centavos:
            raise ErrorOdoo('La fijación ICC no coincide con la cuota. Requiere revisión.')
        base = cuota.componente.capital_centavos + cuota.componente.interes_centavos
        diferencia = cuota.fijacion_icc.monto_fijado_centavos - base
        ajuste = db.session.get(AjusteICCOdoo, cuota.id)
        if not diferencia:
            if ajuste:
                raise ErrorOdoo('El ajuste ICC guardado no coincide con la cuota. Requiere revisión.')
            continue
        if ajuste is None:
            ajuste = AjusteICCOdoo(cuota_id=cuota.id, monto_centavos=diferencia,
                                   resumen=preparar_ajuste(odoo, cuenta, cuota, diferencia))
            db.session.add(ajuste)
            db.session.commit()
        if ajuste.monto_centavos != diferencia:
            raise ErrorOdoo('El importe ICC cambió después de iniciar la nota. Requiere revisión.')
        try:
            sincronizar_ajuste(odoo, cuenta, ajuste)
        except ErrorOdoo as error:
            ajuste.error = str(error)[:500]
            db.session.commit()
            raise
