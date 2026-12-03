from decimal import Decimal

from flask import current_app
from sqlalchemy import select

from app.collections import Cobro, ImputacionPunitorio, fecha_operativa
from app.models import db
from app.odoo import ErrorOdoo
from app.sales_accounting import crear_nota_debito, distribucion_analitica
from app.sales_confirmation import centavos, relacion, unico


class NotaPunitorioOdoo(db.Model):
    __tablename__ = 'notas_punitorio_odoo'

    imputacion_id = db.Column(db.ForeignKey('imputaciones_punitorio.id'), primary_key=True)
    monto_centavos = db.Column(db.BigInteger, nullable=False)
    resumen = db.Column(db.JSON, nullable=False)
    etapa = db.Column(db.String(30), nullable=False, default='pendiente')
    error = db.Column(db.String(500))
    actualizado_at = db.Column(db.DateTime(timezone=True))
    factura_id = db.Column(db.Integer, unique=True)
    factura_numero = db.Column(db.String(100))
    imputacion = db.relationship(ImputacionPunitorio)


def habilitadas():
    return bool(current_app.config.get('ODOO_NOTAS_PUNITORIO_HABILITADAS'))


def preparar_nota(odoo, cuenta, cobro, imputacion):
    venta = cuenta.credito.venta_odoo
    valor = str(current_app.config.get('ODOO_CUENTA_INTERES_ID', ''))
    if not valor.isdecimal() or int(valor) < 1:
        raise ErrorOdoo('Falta configurar la cuenta de ingresos de punitorios.')
    ingreso = unico(odoo.search_read('account.account', [
        ['id', '=', int(valor)], ['active', '=', True],
        ['company_ids', 'in', [venta.resumen['companyId']]],
    ], ['code', 'account_type']), 'No se encontró la cuenta de ingresos de punitorios.')
    if ingreso['code'] != '4.4.1.01.030' or ingreso['account_type'] not in ('income', 'income_other'):
        raise ErrorOdoo('La cuenta de punitorios no coincide con la cuenta de ingresos aprobada.')
    documento = unico(odoo.search_read('l10n_latam.document.type', [
        ['code', '=', '12'], ['country_id.code', '=', 'AR'],
        ['internal_type', '=', 'debit_note'], ['active', '=', True],
    ], ['name']), 'No se encontró el tipo de comprobante Nota de Débito C.')
    return {
        'cuentaId': ingreso['id'], 'documentoId': documento['id'],
        'fecha': fecha_operativa().isoformat(),
        'referencia': f'TECHO-PUN-{cobro.solicitud_id}-{imputacion.cuota.ref}',
    }


def leer_nota(odoo, cuenta, nota, configurada=False, publicada=False):
    venta = cuenta.credito.venta_odoo
    resumen = nota.resumen
    comprobante = unico(odoo.search_read('account.move', [
        ['debit_origin_id', '=', cuenta.factura_id],
        ['ref', '=ilike', '%' + resumen['referencia']],
    ], [
        'name', 'ref', 'state', 'move_type', 'partner_id', 'company_id', 'currency_id',
        'journal_id', 'debit_origin_id', 'invoice_date', 'invoice_date_due',
        'invoice_payment_term_id', 'amount_total', 'l10n_latam_document_type_id',
    ], limit=2), 'No se encontró una única nota de punitorio. No se volvió a emitir.')
    if (
        (nota.factura_id is not None and comprobante['id'] != nota.factura_id)
        or relacion(comprobante['debit_origin_id']) != cuenta.factura_id
        or comprobante['move_type'] != 'out_invoice'
        or relacion(comprobante['partner_id']) != venta.resumen['partnerFacturaId']
        or relacion(comprobante['company_id']) != venta.resumen['companyId']
        or relacion(comprobante['currency_id']) != venta.resumen['currencyId']
        or relacion(comprobante['journal_id']) != venta.resumen['diarioId']
        or comprobante['state'] not in (('posted',) if publicada else ('draft', 'posted'))
    ):
        raise ErrorOdoo('La nota de punitorio no coincide con la factura aprobada.', incierto=True)
    if configurada or publicada:
        if (
            comprobante['ref'] != resumen['referencia']
            or centavos(comprobante['amount_total']) != nota.monto_centavos
            or comprobante['invoice_date'] != resumen['fecha']
            or comprobante['invoice_date_due'] != resumen['fecha']
            or comprobante['invoice_payment_term_id']
            or relacion(comprobante['l10n_latam_document_type_id']) != resumen['documentoId']
        ):
            raise ErrorOdoo('La nota de punitorio difiere del importe o fecha aprobados.', incierto=True)
        linea = unico(odoo.search_read('account.move.line', [
            ['move_id', '=', comprobante['id']], ['display_type', '=', 'product'],
        ], ['name', 'product_id', 'account_id', 'quantity', 'price_unit', 'discount',
            'tax_ids', 'analytic_distribution'], limit=2), 'La nota debe tener una única línea de punitorio.')
        if (
            linea['name'] != 'Punitorio' or linea['product_id']
            or relacion(linea['account_id']) != resumen['cuentaId']
            or linea['quantity'] != 1 or linea['discount'] != 0 or linea['tax_ids']
            or centavos(linea['price_unit']) != nota.monto_centavos
        ):
            raise ErrorOdoo('La línea de punitorio no coincide con el cobro aprobado.', incierto=True)
        distribucion_analitica(odoo, linea['analytic_distribution'], venta.resumen['contabilidad'])
        vencimiento = unico(odoo.search_read('account.move.line', [
            ['move_id', '=', comprobante['id']], ['display_type', '=', 'payment_term'],
        ], ['date_maturity', 'account_id', 'amount_currency'], limit=2),
            'La nota de punitorio debe tener un único vencimiento.')
        if (
            vencimiento['date_maturity'] != resumen['fecha']
            or relacion(vencimiento['account_id']) != venta.resumen['contabilidad']['carteraId']
            or Decimal(str(vencimiento['amount_currency'])) != Decimal(nota.monto_centavos) / 100
        ):
            raise ErrorOdoo('La nota de punitorio no tiene la cartera o vencimiento esperado.', incierto=True)
    nota.factura_id, nota.factura_numero = comprobante['id'], comprobante['name']
    return comprobante


def sincronizar_nota(odoo, cuenta, cobro_id, cuota_id):
    from app.payment_sync import ejecutar_paso, validar_modelo_saldo, verificar_factura_saldo

    if not habilitadas():
        raise ErrorOdoo('Las notas de punitorios están bloqueadas por configuración.')
    if not current_app.config.get('ODOO_PUNITORIO_SIN_IMPUESTOS_VALIDADO'):
        raise ErrorOdoo('Falta validar expresamente que los punitorios se documenten sin impuestos.')
    validar_modelo_saldo(cuenta)
    if cuenta.etapa != 'completa':
        raise ErrorOdoo('La factura total debe estar publicada antes de emitir punitorios.')
    verificar_factura_saldo(odoo, cuenta, configurada=True, publicada=True)
    cobro = db.session.get(Cobro, cobro_id)
    imputacion = db.session.scalar(select(ImputacionPunitorio).where(
        ImputacionPunitorio.cobro_id == cobro_id, ImputacionPunitorio.cuota_id == cuota_id,
    ))
    if (cobro is None or cobro.credito_id != cuenta.credito_id or imputacion is None
            or imputacion.cuota.credito_id != cuenta.credito_id or imputacion.cuota.ref.startswith('A-')
            or imputacion.monto_centavos <= 0):
        raise ErrorOdoo('El punitorio debe corresponder a un cobro de una cuota financiada del crédito.')
    nota = db.session.get(NotaPunitorioOdoo, imputacion.id)
    if nota is None:
        nota = NotaPunitorioOdoo(
            imputacion_id=imputacion.id, monto_centavos=imputacion.monto_centavos,
            resumen=preparar_nota(odoo, cuenta, cobro, imputacion),
        )
        db.session.add(nota)
        db.session.commit()
    if nota.monto_centavos != imputacion.monto_centavos:
        raise ErrorOdoo('El punitorio cobrado cambió después de iniciar la nota. Requiere revisión.')
    venta, resumen = cuenta.credito.venta_odoo, nota.resumen
    try:
        if nota.etapa == 'pendiente':
            if odoo.search_read('account.move', [
                ['ref', '=ilike', '%' + resumen['referencia']],
            ], ['name'], limit=1):
                raise ErrorOdoo('Ya existe una nota de punitorio con esta referencia. Requiere revisión.')
            ejecutar_paso(cuenta, nota, 'creando', 'borrador', lambda: crear_nota_debito(
                odoo, cuenta.factura_id, venta.resumen['diarioId'], resumen['fecha'], resumen['referencia'],
            ), lambda: leer_nota(odoo, cuenta, nota))
        if nota.etapa == 'creando':
            leer_nota(odoo, cuenta, nota)
            nota.etapa, nota.error = 'borrador', None
            db.session.commit()
        if nota.etapa == 'configurando':
            leer_nota(odoo, cuenta, nota, configurada=True)
            nota.etapa, nota.error = 'lista', None
            db.session.commit()
        if nota.etapa == 'borrador':
            if leer_nota(odoo, cuenta, nota)['state'] != 'draft':
                raise ErrorOdoo('La nota de punitorio fue publicada fuera de la app. Requiere revisión.')
            contabilidad = venta.resumen['contabilidad']
            linea = {
                'name': 'Punitorio', 'account_id': resumen['cuentaId'], 'quantity': 1,
                'price_unit': nota.monto_centavos / 100, 'discount': 0, 'tax_ids': [[6, 0, []]],
                'analytic_distribution': {
                    str(contabilidad['ubicacionId']): 100, str(contabilidad['centroId']): 100,
                },
            }
            ejecutar_paso(cuenta, nota, 'configurando', 'lista', lambda: odoo.call(
                'account.move', 'write', {'ids': [nota.factura_id], 'vals': {
                    'ref': resumen['referencia'], 'invoice_date': resumen['fecha'],
                    'invoice_date_due': resumen['fecha'], 'invoice_payment_term_id': False,
                    'l10n_latam_document_type_id': resumen['documentoId'],
                    'invoice_line_ids': [[5, 0, 0], [0, 0, linea]],
                }},
            ), lambda: leer_nota(odoo, cuenta, nota, configurada=True))
        if nota.etapa == 'publicando':
            leer_nota(odoo, cuenta, nota, configurada=True, publicada=True)
            nota.etapa, nota.error = 'completa', None
            db.session.commit()
        if nota.etapa == 'lista':
            if leer_nota(odoo, cuenta, nota, configurada=True)['state'] != 'draft':
                raise ErrorOdoo('La nota de punitorio ya no está en borrador. Requiere verificación.')
            ejecutar_paso(cuenta, nota, 'publicando', 'completa', lambda: odoo.call(
                'account.move', 'action_post', {'ids': [nota.factura_id]},
            ), lambda: leer_nota(odoo, cuenta, nota, configurada=True, publicada=True))
        if nota.etapa != 'completa':
            raise ErrorOdoo('La nota de punitorio tiene una etapa desconocida. Requiere revisión.', incierto=True)
        leer_nota(odoo, cuenta, nota, configurada=True, publicada=True)
        nota.error = None
        return nota
    except ErrorOdoo as error:
        nota.error = str(error)[:500]
        db.session.commit()
        raise
