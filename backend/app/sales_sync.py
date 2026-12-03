import time
from datetime import date

import click
from flask import current_app
from flask.cli import with_appcontext
from sqlalchemy import select

from app import sales_confirmation
from app.models import db
from app.odoo import ErrorOdoo, Odoo
from app.sales import Cotizacion


def sincronizar_cotizacion(cotizacion_id, odoo):
    fila = db.session.scalar(select(Cotizacion).where(
        Cotizacion.id == cotizacion_id,
    ).with_for_update().execution_options(populate_existing=True))
    if fila is None or fila.estado not in ('cotizacion', 'cancelando') or fila.confirmacion is not None:
        db.session.rollback()
        return
    try:
        pedidos = odoo.search_read('sale.order', [
            ['client_order_ref', '=', f'TECHO-{fila.solicitud_id}'],
        ], ['state', 'validity_date', 'invoice_ids'], limit=2)
        if len(pedidos) != 1 or pedidos[0].get('id') != fila.odoo_id:
            raise ErrorOdoo('La cotización no coincide con Odoo. Requiere revisión manual.')
        pedido = pedidos[0]
        estado = pedido.get('state')
        if estado == 'cancel':
            fila.estado = 'vencida' if fila.estado == 'cancelando' else 'cancelada'
            fila.error_sincronizacion = None
        elif fila.estado == 'cancelando':
            raise ErrorOdoo('La cancelación está pendiente de verificación en Odoo; no se reenvió.', incierto=True)
        elif estado == 'sale':
            fila.estado = 'revision'
            fila.error_sincronizacion = 'La venta fue confirmada fuera de la app. Requiere revisión manual.'
        elif estado not in ('draft', 'sent'):
            raise ErrorOdoo('El estado de la cotización en Odoo es desconocido. Requiere revisión manual.')
        elif date.fromisoformat(fila.datos['entrada']['validez']) < sales_confirmation.fecha_operativa():
            if pedido.get('validity_date') != fila.datos['entrada']['validez']:
                raise ErrorOdoo('La validez cambió en Odoo. No se canceló la cotización; requiere revisión.')
            if pedido.get('invoice_ids') != []:
                raise ErrorOdoo('La cotización tiene facturas o datos inválidos. No se canceló; requiere revisión.')
            fila.estado = 'cancelando'
            fila.error_sincronizacion = 'La cancelación está pendiente de verificación en Odoo; no se reenvió.'
            db.session.commit()
            try:
                odoo.call('sale.order', 'action_cancel', {'ids': [fila.odoo_id]})
            except ErrorOdoo as error:
                if not error.incierto:
                    fila.estado = 'cotizacion'
                raise
            pedido = odoo.search_read('sale.order', [['id', '=', fila.odoo_id]], ['state'], limit=2)
            if len(pedido) != 1 or pedido[0].get('id') != fila.odoo_id or pedido[0].get('state') != 'cancel':
                raise ErrorOdoo('Odoo no confirmó la cancelación. No se reenviará; requiere revisión.', incierto=True)
            fila.estado = 'vencida'
            fila.error_sincronizacion = None
        else:
            fila.error_sincronizacion = None
    except ErrorOdoo as error:
        fila.error_sincronizacion = str(error)[:500]
        current_app.logger.warning('Cotización %s: sincronización pendiente: %s', fila.id, error)
    db.session.commit()


def sincronizar_cartera():
    ids = db.session.scalars(select(Cotizacion.id).where(
        Cotizacion.estado.in_(('cotizacion', 'cancelando')),
        Cotizacion.odoo_id.is_not(None),
    ).order_by(Cotizacion.id)).all()
    odoo = Odoo()
    for cotizacion_id in ids:
        sincronizar_cotizacion(cotizacion_id, odoo)
    return len(ids)


@click.command('sincronizar-cotizaciones-odoo')
@click.option('--continuo', is_flag=True, help='Revisar estados y vencimientos cada cinco minutos.')
@with_appcontext
def sincronizar_cotizaciones_odoo(continuo):
    while True:
        try:
            cantidad = sincronizar_cartera()
            if not continuo:
                click.echo(f'{cantidad} cotizaciones revisadas. Consultá sus estados y errores.')
                return
        except ErrorOdoo as error:
            if not continuo:
                raise click.ClickException(str(error)) from error
            current_app.logger.warning('Programador de cotizaciones: %s', error)
        db.session.remove()
        time.sleep(300)
