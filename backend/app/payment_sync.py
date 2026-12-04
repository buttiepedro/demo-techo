from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
import time

import click
from flask import abort, current_app
from flask.cli import with_appcontext
from sqlalchemy import func, select, text

from app.collections import (
    Cobro, CuotaCobranza, ImputacionCobro, ImputacionPunitorio, MedioCobro, PlanFinanciero, fecha_operativa,
)
from app.models import db
from app.icc_odoo import AjusteICCOdoo, sincronizar_ajustes
from app.punitorios_odoo import NotaPunitorioOdoo, habilitadas as notas_punitorio_habilitadas, sincronizar_nota
from app.prepayment_odoo import (
    AjustePrecancelacionOdoo, habilitadas as precancelaciones_habilitadas,
    documento_id, documentos_precancelacion, intereses_vigentes, modelo_vigente, sincronizar_precancelacion,
)
from app.odoo import ErrorOdoo, Odoo
from app.sales_confirmation import (
    CAMPOS_FACTURA, MODELO_FACTURACION, centavos, leer_factura, leer_venta, lineas_vencimientos, relacion,
    unico, validar_compania_contacto,
)
from app.sales_accounting import lineas_factura


class CuentaCreditoOdoo(db.Model):
    __tablename__ = 'cuentas_credito_odoo'

    credito_id = db.Column(db.ForeignKey('creditos_cobranza.id'), primary_key=True)
    ocupado_at = db.Column(db.DateTime(timezone=True))
    error = db.Column(db.String(500))
    error_devengamiento = db.Column(db.String(500))
    error_icc = db.Column(db.String(500))
    etapa = db.Column(db.String(30), nullable=False, default='pendiente')
    resumen_saldo = db.Column(db.JSON)
    termino_id = db.Column(db.Integer, unique=True)
    factura_id = db.Column(db.Integer, unique=True)
    factura_numero = db.Column(db.String(100))
    credito = db.relationship('CreditoCobranza', backref=db.backref('cuenta_odoo', uselist=False))


class PagoOdoo(db.Model):
    __tablename__ = 'pagos_odoo'

    medio_id = db.Column(db.ForeignKey('medios_cobro.id'), primary_key=True)
    cobro_id = db.Column(db.ForeignKey('cobros.id'), nullable=False, index=True)
    referencia = db.Column(db.String(100), nullable=False, unique=True)
    diario_id = db.Column(db.Integer, nullable=False)
    metodo_id = db.Column(db.Integer, nullable=False)
    etapa = db.Column(db.String(30), nullable=False, default='pendiente')
    error = db.Column(db.String(500))
    actualizado_at = db.Column(db.DateTime(timezone=True))
    pago_id = db.Column(db.Integer, unique=True)
    linea_id = db.Column(db.Integer, unique=True)
    cuenta_id = db.Column(db.Integer)
    pendiente_comprobantes = db.Column(db.BigInteger, nullable=False, default=0)
    medio = db.relationship(MedioCobro, backref=db.backref('envio_odoo', uselist=False))
    aplicaciones = db.relationship('AplicacionPagoOdoo', order_by='AplicacionPagoOdoo.id')


class AplicacionPagoOdoo(db.Model):
    __tablename__ = 'aplicaciones_pago_odoo'
    __table_args__ = (
        db.Index('uq_aplicacion_odoo_componente', 'medio_id', 'cuota_id', 'concepto', unique=True),
    )

    id = db.Column(db.Integer, primary_key=True)
    medio_id = db.Column(db.ForeignKey('pagos_odoo.medio_id'), nullable=False)
    cuota_id = db.Column(db.ForeignKey('cuotas_cobranza.id'), nullable=False)
    monto_centavos = db.Column(db.BigInteger, nullable=False)
    concepto = db.Column(db.String(15), nullable=False, default='anticipo', server_default='anticipo')
    etapa = db.Column(db.String(30), nullable=False, default='pendiente')
    error = db.Column(db.String(500))
    actualizado_at = db.Column(db.DateTime(timezone=True))
    debito_id = db.Column(db.Integer)
    parcial_id = db.Column(db.Integer, unique=True)
    cuota = db.relationship(CuotaCobranza)


class NotaInteresOdoo(db.Model):
    __tablename__ = 'notas_interes_odoo'

    cuota_id = db.Column(db.ForeignKey('cuotas_cobranza.id'), primary_key=True)
    cobro_id = db.Column(db.ForeignKey('cobros.id'), nullable=False)
    monto_centavos = db.Column(db.BigInteger, nullable=False)
    etapa = db.Column(db.String(30), nullable=False, default='pendiente')
    error = db.Column(db.String(500))
    actualizado_at = db.Column(db.DateTime(timezone=True))
    resumen = db.Column(db.JSON)
    factura_id = db.Column(db.Integer, unique=True)
    factura_numero = db.Column(db.String(100))
    cuota = db.relationship(CuotaCobranza)


class DevengamientoInteresOdoo(db.Model):
    __tablename__ = 'devengamientos_interes_odoo'

    cuota_id = db.Column(db.ForeignKey('cuotas_cobranza.id'), primary_key=True)
    monto_centavos = db.Column(db.BigInteger, nullable=False)
    etapa = db.Column(db.String(30), nullable=False, default='pendiente')
    error = db.Column(db.String(500))
    actualizado_at = db.Column(db.DateTime(timezone=True))
    resumen = db.Column(db.JSON, nullable=False)
    asiento_id = db.Column(db.Integer, unique=True)
    asiento_numero = db.Column(db.String(100))
    cuota = db.relationship(CuotaCobranza)


MODELO_INTERESES = 'diferidos-sin-producto-v2'
MODELO_FACTURA_TOTAL = MODELO_FACTURACION


def habilitados():
    return bool(current_app.config.get('ODOO_COBROS_HABILITADOS'))


def intereses_habilitados():
    return bool(current_app.config.get('ODOO_INTERESES_HABILITADOS'))


def notas_icc_habilitadas():
    return bool(current_app.config.get('ODOO_NOTAS_ICC_HABILITADAS'))


def aplicaciones_financiadas_habilitadas(cuenta):
    resumen = cuenta.resumen_saldo
    return intereses_habilitados() or bool(
        resumen and resumen.get('modeloIntereses') in (MODELO_INTERESES, MODELO_FACTURA_TOTAL)
        and resumen['interesCentavos'] == 0
    )


def aplicacion_habilitada(aplicacion, cuenta):
    if aplicacion.concepto in ('precancelacion', 'icc_previo', 'ajuste_pre'):
        return precancelaciones_habilitadas()
    if aplicacion.concepto == 'punitorio':
        return notas_punitorio_habilitadas()
    return aplicacion.concepto == 'anticipo' or aplicaciones_financiadas_habilitadas(cuenta)


def listar_diarios(credito, odoo=None):
    venta = credito.venta_odoo
    if venta is None:
        abort(409, 'El crédito no proviene de una venta integrada con Odoo.')
    odoo = odoo or Odoo()
    company = venta.resumen['companyId']
    compania = unico(odoo.search_read('res.company', [['id', '=', company]], ['currency_id']),
                    'No se encontró la compañía de la venta.')
    if relacion(compania['currency_id']) != venta.resumen['currencyId']:
        abort(409, 'Esta integración de cobros requiere moneda de compañía ARS.')
    diarios = odoo.search_read('account.journal', [
        ['company_id', '=', company], ['type', 'in', ['bank', 'cash']], ['active', '=', True],
    ], ['name', 'type', 'currency_id', 'inbound_payment_method_line_ids'], limit=200)
    resultado = []
    for diario in diarios:
        if diario['currency_id'] and relacion(diario['currency_id']) != venta.resumen['currencyId']:
            continue
        metodos = odoo.search_read('account.payment.method.line', [
            ['id', 'in', diario['inbound_payment_method_line_ids']], ['payment_method_id.code', '=', 'manual'],
        ], ['name', 'payment_account_id'], limit=2)
        if len(metodos) == 1 and metodos[0]['payment_account_id']:
            resultado.append({
                'id': diario['id'], 'nombre': diario['name'], 'tipo': diario['type'],
                'metodoId': metodos[0]['id'],
            })
    return resultado


def validar_destinos(credito, medios):
    if credito.venta_odoo is None:
        if any('diarioOdooId' in m for m in medios):
            abort(400, 'Este crédito no está vinculado a Odoo.')
        return None
    if not habilitados():
        abort(409, 'La integración de cobros de este crédito está bloqueada por configuración.')
    diarios = {d['id']: d for d in listar_diarios(credito)}
    for medio in medios:
        diario = diarios.get(medio.get('diarioOdooId'))
        if diario is None:
            abort(400, 'Elegí una cuenta de destino disponible en Odoo para cada medio.')
        tipo = 'cash' if medio['medio'] == 'efectivo' else 'bank'
        if diario['tipo'] != tipo or (medio['medio'] == 'mercadopago' and 'mercado pago' not in diario['nombre'].lower()):
            abort(400, 'La cuenta de destino no corresponde al medio de pago seleccionado.')
    return diarios


def eventos_cobro(cobro):
    eventos = []
    por_cuota = {i.cuota_id: i for i in cobro.imputaciones}
    punitorios = {i.cuota_id: i for i in cobro.imputaciones_punitorio}
    cuotas = {i.cuota_id: i.cuota for i in [*cobro.imputaciones, *cobro.imputaciones_punitorio]}
    for cuota in sorted(cuotas.values(), key=lambda c: (c.vencimiento, c.id)):
        if cuota.id in punitorios:
            if cuota.ref.startswith('A-'):
                raise ErrorOdoo('Hay un cobro histórico de punitorios sobre el anticipo. Requiere revisión contable.')
            eventos.append([cuota, punitorios[cuota.id].monto_centavos, True, 'punitorio'])
        if cuota.id in por_cuota:
            monto = por_cuota[cuota.id].monto_centavos
            componente = cuota.componente
            if cobro.precancelacion is not None and componente is not None:
                eventos.extend([cuota, d['cobroCentavos'], True, d['concepto']]
                               for d in documentos_precancelacion(cuota) if d['cobroCentavos'])
            elif cobro.precancelacion is None and cuota.ref.startswith('A-'):
                eventos.append([cuota, monto, False, 'anticipo'])
            elif (cobro.precancelacion is None and componente is not None
                  and cuota.monto_centavos == componente.capital_centavos + componente.interes_centavos):
                eventos.append([cuota, monto, True, 'cuota'])
            elif cobro.precancelacion is None and componente is not None and cuota.fijacion_icc is not None:
                base = componente.capital_centavos + componente.interes_centavos
                anterior = db.session.scalar(select(func.coalesce(func.sum(ImputacionCobro.monto_centavos), 0)).where(
                    ImputacionCobro.cuota_id == cuota.id, ImputacionCobro.cobro_id < cobro.id,
                ))
                monto_base = min(monto, max(0, base - anterior))
                if monto_base:
                    eventos.append([cuota, monto_base, True, 'cuota'])
                if monto > monto_base:
                    eventos.append([cuota, monto - monto_base, True, 'icc'])
            else:
                eventos.append([None, monto, True, None])
    eventos.append([None, cobro.saldo_favor_centavos, False, None])
    return eventos


def preparar_aplicaciones(cobro, envios):
    eventos = eventos_cobro(cobro)
    posicion = 0
    for medio, envio in zip(cobro.medios, envios):
        restante = medio.monto_centavos
        pendientes = 0
        anteriores = [a for a in envio.aplicaciones if a.concepto in ('capital', 'interes')]
        if any(a.etapa != 'pendiente' or a.debito_id is not None or a.parcial_id is not None for a in anteriores):
            raise ErrorOdoo('Hay aplicaciones del esquema anterior de intereses. Requieren revisión contable; no se modificaron.')
        for anterior in anteriores:
            envio.aplicaciones.remove(anterior)
            db.session.delete(anterior)
        existentes = {(a.cuota_id, a.concepto): a for a in envio.aplicaciones}
        while restante:
            cuota, pendiente, requiere_comprobante, concepto = eventos[posicion]
            usado = min(restante, pendiente)
            if cuota is not None and usado:
                existente = existentes.get((cuota.id, concepto))
                if existente is not None:
                    if existente.monto_centavos != usado:
                        raise ErrorOdoo('El desglose del cobro cambió. Requiere revisión antes de aplicar.')
                else:
                    envio.aplicaciones.append(AplicacionPagoOdoo(
                        cuota_id=cuota.id, concepto=concepto, monto_centavos=usado,
                    ))
            if requiere_comprobante:
                pendientes += usado
            restante -= usado
            eventos[posicion][1] -= usado
            if not eventos[posicion][1]:
                posicion += 1
        envio.pendiente_comprobantes = pendientes


def encolar(cobro, medios, diarios):
    if diarios is None:
        return
    if db.session.get(CuentaCreditoOdoo, cobro.credito_id) is None:
        db.session.add(CuentaCreditoOdoo(credito_id=cobro.credito_id))
    envios = []
    for medio, entrada in zip(cobro.medios, medios):
        envio = PagoOdoo(
            medio_id=medio.id, cobro_id=cobro.id, referencia=f'TECHO-COBRO-{cobro.solicitud_id}-{medio.id}',
            diario_id=entrada['diarioOdooId'], metodo_id=diarios[entrada['diarioOdooId']]['metodoId'],
        )
        db.session.add(envio)
        envios.append(envio)
    preparar_aplicaciones(cobro, envios)


def estado_cobro(cobro):
    envios = [m.envio_odoo for m in cobro.medios if m.envio_odoo is not None]
    if not envios:
        return None
    pendientes = sum(e.pendiente_comprobantes - sum(
        a.monto_centavos for a in e.aplicaciones if a.concepto != 'anticipo' and a.etapa == 'completa'
    ) for e in envios)
    completo = all(e.etapa == 'completa' for e in envios)
    recibos_emitidos = all(e.etapa in ('publicado', 'completa') for e in envios)
    cuenta = db.session.get(CuentaCreditoOdoo, cobro.credito_id)
    factura_total_pendiente = (
        recibos_emitidos and cuenta is not None and cuenta.factura_id is None
        and cuenta.credito.venta_odoo is not None
        and cuenta.credito.venta_odoo.resumen.get('modeloFacturacion') == MODELO_FACTURA_TOTAL
    )
    return {
        'estado': 'pendiente_factura_total' if factura_total_pendiente
        else 'pendiente_comprobantes' if completo and pendientes else 'sincronizado' if completo else 'pendiente',
        'error': next((e.error for e in envios if e.error), None)
        or (cuenta.error if factura_total_pendiente else None),
        'pendienteComprobantesCentavos': pendientes,
        'pagos': [{'id': e.pago_id, 'etapa': e.etapa, 'diarioId': e.diario_id} for e in envios],
    }


def estado_credito(credito):
    if credito.venta_odoo is None:
        return None
    cuenta = credito.cuenta_odoo
    notas = db.session.scalars(select(NotaInteresOdoo).join(CuotaCobranza).where(
        CuotaCobranza.credito_id == credito.id,
    ).order_by(CuotaCobranza.vencimiento, CuotaCobranza.id)).all()
    devengamientos = db.session.scalars(select(DevengamientoInteresOdoo).join(CuotaCobranza).where(
        CuotaCobranza.credito_id == credito.id,
    ).order_by(CuotaCobranza.vencimiento, CuotaCobranza.id)).all()
    ajustes_icc = db.session.scalars(select(AjusteICCOdoo).join(CuotaCobranza).where(
        CuotaCobranza.credito_id == credito.id,
    ).order_by(CuotaCobranza.vencimiento, CuotaCobranza.id)).all()
    notas_punitorio = db.session.scalars(select(NotaPunitorioOdoo).join(
        NotaPunitorioOdoo.imputacion,
    ).join(Cobro, Cobro.id == ImputacionPunitorio.cobro_id).where(
        Cobro.credito_id == credito.id,
    ).order_by(Cobro.id, NotaPunitorioOdoo.imputacion_id)).all()
    precancelaciones = db.session.scalars(select(AjustePrecancelacionOdoo).join(CuotaCobranza).where(
        CuotaCobranza.credito_id == credito.id,
    ).order_by(AjustePrecancelacionOdoo.cobro_id)).all()
    anterior = bool(cuenta and cuenta.resumen_saldo
                    and cuenta.resumen_saldo.get('modeloIntereses') not in (
                        MODELO_INTERESES, MODELO_FACTURA_TOTAL,
                    ))
    return {
        'habilitado': habilitados(), 'facturaAnticipo': credito.venta_odoo.factura_numero,
        'facturaSaldo': cuenta.factura_numero if cuenta else None,
        'etapaSaldo': cuenta.etapa if cuenta else 'pendiente',
        'error': cuenta.error if cuenta else None,
        'errorDevengamiento': cuenta.error_devengamiento if cuenta else None,
        'errorIcc': cuenta.error_icc if cuenta else None,
        'notasIccHabilitadas': notas_icc_habilitadas(),
        'notasPunitorioHabilitadas': notas_punitorio_habilitadas(),
        'precancelacionesHabilitadas': precancelaciones_habilitadas(),
        'interesesHabilitados': intereses_habilitados(),
        'requiereRevisionContable': anterior or any(n.etapa != 'pendiente' or n.factura_id for n in notas)
        or any(not modelo_vigente(n) for n in precancelaciones),
        'devengamientos': [{
            'cuotaRef': d.cuota.ref, 'montoCentavos': d.monto_centavos, 'etapa': d.etapa,
            'numero': d.asiento_numero, 'error': d.error,
        } for d in devengamientos],
        'notasInteres': [{
            'cuotaRef': n.cuota.ref, 'montoCentavos': n.monto_centavos, 'etapa': n.etapa,
            'numero': n.factura_numero, 'error': n.error,
        } for n in notas],
        'notasIcc': [{
            'cuotaRef': n.cuota.ref, 'montoCentavos': n.monto_centavos, 'etapa': n.etapa,
            'numero': n.factura_numero, 'error': n.error,
        } for n in ajustes_icc],
        'notasPunitorio': [{
            'cobroId': n.imputacion.cobro_id, 'cuotaRef': n.imputacion.cuota.ref,
            'montoCentavos': n.monto_centavos, 'etapa': n.etapa,
            'numero': n.factura_numero, 'error': n.error,
        } for n in notas_punitorio],
        'ajustesPrecancelacion': [{
            'cobroId': n.cobro_id, 'cuotaRef': n.cuota.ref, 'montoCentavos': n.monto_centavos,
            'etapa': n.etapa, 'numero': n.factura_numero, 'error': n.error,
            'interesBonificadoCentavos': n.resumen['interesBonificadoCentavos'],
            'repartoVigente': modelo_vigente(n),
            'iccComplementarioCentavos': n.resumen.get('iccComplementarioCentavos', 0),
            'redondeoCentavos': n.resumen.get('redondeoCentavos', 0),
            'tipoDocumento': ('nota' if n.monto_centavos else 'asiento'
                              if n.resumen['interesBonificadoCentavos'] else 'sin_ajuste'),
        } for n in precancelaciones],
        'advertencia': (
            ('Los recibos del anticipo se aplican cuando se emite la factura total. ' if credito.venta_odoo.resumen.get(
                'modeloFacturacion'
            ) == MODELO_FACTURA_TOTAL else '')
            + 'Los intereses se incluyen como diferidos en la factura total y se devengan al vencimiento, no al cobrar. '
            + ('La factura del saldo pertenece al esquema anterior: requiere revisión contable, sin modificarla. ' if anterior else '')
            + ('' if intereses_habilitados() else 'Facturación de intereses y devengamiento bloqueados por configuración. ')
            + ('' if notas_icc_habilitadas() else 'Notas ICC bloqueadas por configuración. ')
            + ('Los punitorios se documentan al cobrarlos. ' if notas_punitorio_habilitadas()
               else 'Notas de punitorios bloqueadas; esos importes quedan pendientes de aplicación. ')
            + ('Las precancelaciones ajustan la deuda y aplican el recibo a la cuota adelantada.'
               if precancelaciones_habilitadas()
               else 'Comprobantes de precancelación bloqueados; esos cobros quedan pendientes de aplicación.')
        ),
    }


def actividad(cuenta):
    cuenta.ocupado_at = datetime.now(timezone.utc)


def ejecutar_paso(cuenta, registro, etapa, siguiente, accion, verificar):
    anterior = registro.etapa
    registro.etapa, registro.error = etapa, None
    if hasattr(registro, 'actualizado_at'):
        registro.actualizado_at = datetime.now(timezone.utc)
    actividad(cuenta)
    db.session.commit()
    try:
        accion()
    except ErrorOdoo as error:
        registro.error = str(error)[:500]
        if not error.incierto:
            registro.etapa = anterior
        db.session.commit()
        raise
    try:
        verificar()
    except ErrorOdoo as error:
        registro.error = str(error)[:500]
        db.session.commit()
        raise
    registro.etapa, registro.error = siguiente, None
    actividad(cuenta)
    db.session.commit()


def cuenta_anticipo(odoo, venta):
    leer_factura(odoo, venta, configurada=True, publicada=True)
    lineas = odoo.search_read('account.move.line', [
        ['move_id', '=', venta.factura_id], ['display_type', '=', 'payment_term'],
    ], ['account_id', 'currency_id', 'date_maturity', 'amount_currency', 'amount_residual_currency'], limit=10)
    esperadas = venta.resumen['pagosAnticipo']
    if sorted((l['date_maturity'], centavos(l['amount_currency'])) for l in lineas) != sorted(
        (p['vencimiento'], p['montoCentavos']) for p in esperadas
    ) or len({relacion(l['account_id']) for l in lineas}) != 1:
        raise ErrorOdoo('La cuenta o los vencimientos del anticipo cambiaron en Odoo.', incierto=True)
    return lineas


def verificar_pago(odoo, envio, venta, publicado=False):
    pago = unico(odoo.search_read('account.payment', [['memo', '=', envio.referencia]], [
        'name', 'state', 'amount', 'currency_id', 'company_id', 'partner_id', 'journal_id',
        'payment_method_line_id', 'date', 'payment_type', 'partner_type', 'destination_account_id', 'move_id',
    ], limit=2), 'No se encontró un único pago con la referencia del cobro. No se creó otro.')
    cobro = db.session.get(Cobro, envio.cobro_id)
    if (
        (envio.pago_id is not None and pago['id'] != envio.pago_id)
        or centavos(pago['amount']) != envio.medio.monto_centavos
        or relacion(pago['partner_id']) != venta.resumen['partnerFacturaId']
        or relacion(pago['company_id']) != venta.resumen['companyId']
        or relacion(pago['currency_id']) != venta.resumen['currencyId']
        or relacion(pago['journal_id']) != envio.diario_id
        or relacion(pago['payment_method_line_id']) != envio.metodo_id
        or relacion(pago['destination_account_id']) != envio.cuenta_id
        or pago['date'] != fecha_operativa(cobro.creado_at.replace(tzinfo=timezone.utc) if cobro.creado_at.tzinfo is None else cobro.creado_at).isoformat()
        or pago['payment_type'] != 'inbound' or pago['partner_type'] != 'customer'
        or pago['state'] not in (('paid', 'reconciled') if publicado else ('draft', 'paid', 'reconciled'))
    ):
        raise ErrorOdoo('El pago de Odoo no coincide con el dinero registrado en la app.', incierto=True)
    if publicado:
        asiento = relacion(pago['move_id'])
        move = unico(odoo.search_read('account.move', [['id', '=', asiento]], ['state']),
                     'No se encontró el asiento del pago.')
        if move['state'] != 'posted':
            raise ErrorOdoo('El asiento del pago no está publicado.', incierto=True)
        linea = unico(odoo.search_read('account.move.line', [
            ['move_id', '=', asiento], ['account_id', '=', envio.cuenta_id],
        ], ['amount_currency', 'currency_id'], limit=2), 'El pago no tiene una única contrapartida por cobrar.')
        if Decimal(str(linea['amount_currency'])) != -Decimal(envio.medio.monto_centavos) / 100:
            raise ErrorOdoo('La contrapartida del pago tiene un importe inesperado.', incierto=True)
        envio.linea_id = linea['id']
    envio.pago_id = pago['id']


def verificar_aplicacion(odoo, aplicacion, envio):
    parcial = unico(odoo.search_read('account.partial.reconcile', [
        ['debit_move_id', '=', aplicacion.debito_id], ['credit_move_id', '=', envio.linea_id],
    ], ['amount', 'debit_amount_currency', 'credit_amount_currency'], limit=2),
        'Odoo no muestra una única aplicación del pago. No se volvió a aplicar.')
    if any(centavos(parcial[c]) != aplicacion.monto_centavos for c in ('amount', 'debit_amount_currency', 'credit_amount_currency')):
        raise ErrorOdoo('El importe conciliado no coincide con la imputación FIFO.', incierto=True)
    aplicacion.parcial_id = parcial['id']


def configuracion_interes(odoo, cuenta):
    venta = cuenta.credito.venta_odoo
    ids = []
    for nombre in ('ODOO_CUENTA_INTERES_ID', 'ODOO_CUENTA_INTERES_DIFERIDO_ID',
                   'ODOO_DIARIO_DEVENGAMIENTO_ID'):
        valor = str(current_app.config.get(nombre, ''))
        if not valor.isdecimal() or int(valor) < 1:
            raise ErrorOdoo('Falta validar y configurar las cuentas de intereses y el diario de devengamiento.')
        ids.append(int(valor))
    cuenta_id, diferido_id, diario_id = ids
    if not current_app.config.get('ODOO_INTERES_SIN_IMPUESTOS_VALIDADO'):
        raise ErrorOdoo('Falta validar expresamente que los intereses se facturen sin impuestos.')
    contable = unico(odoo.search_read('account.account', [
        ['id', '=', cuenta_id], ['active', '=', True], ['company_ids', 'in', [venta.resumen['companyId']]],
    ], ['account_type', 'code']), 'No se encontró la cuenta de intereses en la compañía de la venta.')
    if contable['account_type'] not in ('income', 'income_other') or contable['code'] != '4.4.1.01.030':
        raise ErrorOdoo('La cuenta de intereses configurada no es de ingresos.')
    diferida = unico(odoo.search_read('account.account', [
        ['id', '=', diferido_id], ['active', '=', True], ['company_ids', 'in', [venta.resumen['companyId']]],
    ], ['account_type', 'code']), 'No se encontró la cuenta de intereses a devengar en la compañía.')
    if diferida['account_type'] not in ('asset_current', 'asset_non_current', 'liability_current', 'liability_non_current') or diferida['code'] != '1.1.5.05.090':
        raise ErrorOdoo('Intereses a devengar debe ser una cuenta de balance validada por contabilidad, no de ingresos o gastos.')
    diario = unico(odoo.search_read('account.journal', [
        ['id', '=', diario_id], ['active', '=', True], ['type', '=', 'general'],
        ['company_id', '=', venta.resumen['companyId']],
    ], ['type', 'company_id', 'currency_id']), 'No se encontró el diario de devengamiento validado.')
    if (diario['type'] != 'general' or relacion(diario['company_id']) != venta.resumen['companyId']
            or (diario['currency_id'] and relacion(diario['currency_id']) != venta.resumen['currencyId'])):
        raise ErrorOdoo('El diario de devengamiento debe ser general, de la compañía y en su moneda.')
    return {
        'cuentaId': cuenta_id, 'impuestosIds': [],
        'cuentaDiferidaId': diferido_id, 'diarioId': diario_id,
    }


def verificar_asiento_interes(odoo, cuenta, resumen, monto_centavos, asiento_id, publicado=False):
    venta = cuenta.credito.venta_odoo
    asiento = unico(odoo.search_read('account.move', [
        ['ref', '=', resumen['referencia']], ['company_id', '=', venta.resumen['companyId']],
    ], ['name', 'move_type', 'state', 'date', 'journal_id', 'company_id', 'currency_id'], limit=2),
        'No se encontró un único asiento de devengamiento. No se creó otro.')
    if (
        (asiento_id is not None and asiento['id'] != asiento_id)
        or asiento['move_type'] != 'entry' or asiento['date'] != resumen['fecha']
        or relacion(asiento['company_id']) != venta.resumen['companyId']
        or relacion(asiento['currency_id']) != venta.resumen['currencyId']
        or relacion(asiento['journal_id']) != resumen['diarioId']
        or asiento['state'] not in (('posted',) if publicado else ('draft', 'posted'))
    ):
        raise ErrorOdoo('El asiento de devengamiento no coincide con la cuota.', incierto=True)
    lineas = odoo.search_read('account.move.line', [['move_id', '=', asiento['id']]], [
        'account_id', 'partner_id', 'debit', 'credit', 'currency_id', 'amount_currency',
    ], limit=3)
    esperadas = sorted([
        (resumen['cuentaDiferidaId'], monto_centavos, 0, Decimal(monto_centavos) / 100),
        (resumen['cuentaId'], 0, monto_centavos, -Decimal(monto_centavos) / 100),
    ])
    actuales = sorted((relacion(l['account_id']), centavos(l['debit']), centavos(l['credit']),
                       Decimal(str(l['amount_currency']))) for l in lineas)
    if actuales != esperadas or any(
        relacion(l['partner_id']) != venta.resumen['partnerFacturaId']
        or relacion(l['currency_id']) != venta.resumen['currencyId'] for l in lineas
    ):
        raise ErrorOdoo('El devengamiento debe debitar intereses diferidos y acreditar ingresos por el interés exacto de la cuota.', incierto=True)
    return asiento


def verificar_devengamiento(odoo, cuenta, devengo, publicado=False):
    asiento = verificar_asiento_interes(
        odoo, cuenta, devengo.resumen, devengo.monto_centavos, devengo.asiento_id, publicado,
    )
    devengo.asiento_id, devengo.asiento_numero = asiento['id'], asiento['name']


def crear_asiento_interes(odoo, cuenta, config, monto_centavos, nombre):
    venta = cuenta.credito.venta_odoo
    importe = monto_centavos / 100
    return odoo.call('account.move', 'create', {'vals_list': [{
        'move_type': 'entry', 'journal_id': config['diarioId'],
        'company_id': venta.resumen['companyId'], 'date': config['fecha'],
        'ref': config['referencia'],
        'line_ids': [[0, 0, {
            'name': nombre, 'account_id': cuenta_id, 'partner_id': venta.resumen['partnerFacturaId'],
            'currency_id': venta.resumen['currencyId'], 'amount_currency': signo * importe,
            'debit': importe if signo == 1 else 0, 'credit': importe if signo == -1 else 0,
        }] for cuenta_id, signo in ((config['cuentaDiferidaId'], 1), (config['cuentaId'], -1))],
    }]})


def sincronizar_devengamientos(odoo, cuenta):
    resumen = cuenta.resumen_saldo
    if cuenta.etapa != 'completa' or not resumen or resumen.get('modeloIntereses') not in (
        MODELO_INTERESES, MODELO_FACTURA_TOTAL,
    ):
        return
    if not resumen['interesCentavos']:
        return
    if not intereses_habilitados():
        raise ErrorOdoo('El devengamiento de intereses está bloqueado por configuración.')
    verificar_factura_saldo(odoo, cuenta, configurada=True, publicada=True)
    intereses = intereses_vigentes(cuenta)
    for cuota in cuenta.credito.cuotas:
        if cuota.precancelacion is not None:
            ajuste = db.session.get(AjustePrecancelacionOdoo, cuota.id)
            if ajuste is None or ajuste.etapa != 'completa':
                raise ErrorOdoo('Hay una precancelación pendiente de documentar. '
                                'No se devengan intereses hasta completar su comprobante.')
    venta = cuenta.credito.venta_odoo
    for pago in resumen['pagos']:
        cuota = db.session.get(CuotaCobranza, pago['cuotaId'])
        referencia = f'TECHO-DEV-{venta.cotizacion.solicitud_id}-{cuota.ref}'
        pago = {**pago, 'interesCentavos': intereses[pago['cuotaId']]}
        if pago['vencimiento'] > fecha_operativa().isoformat() or not pago['interesCentavos']:
            continue
        devengo = db.session.get(DevengamientoInteresOdoo, cuota.id)
        if devengo is None:
            devengo = DevengamientoInteresOdoo(
                cuota_id=cuota.id, monto_centavos=pago['interesCentavos'],
                resumen={**resumen['configuracionInteres'], 'fecha': pago['vencimiento'],
                         'referencia': referencia},
            )
            db.session.add(devengo)
            db.session.commit()
        if (devengo.monto_centavos != pago['interesCentavos']
                or devengo.resumen != {**resumen['configuracionInteres'],
                                      'fecha': pago['vencimiento'], 'referencia': referencia}):
            raise ErrorOdoo('El devengamiento guardado no coincide con los intereses vigentes de la cuota.')
        try:
            if devengo.etapa == 'pendiente':
                ejecutar_paso(cuenta, devengo, 'creando', 'borrador', lambda: crear_asiento_interes(
                    odoo, cuenta, devengo.resumen, devengo.monto_centavos, f'Devengamiento {cuota.ref}',
                ), lambda: verificar_devengamiento(odoo, cuenta, devengo))
            elif devengo.etapa == 'creando':
                verificar_devengamiento(odoo, cuenta, devengo)
                devengo.etapa, devengo.error = 'borrador', None
                db.session.commit()
            if devengo.etapa == 'publicando':
                verificar_devengamiento(odoo, cuenta, devengo, publicado=True)
                devengo.etapa, devengo.error = 'completa', None
                db.session.commit()
            if devengo.etapa == 'borrador':
                verificar_devengamiento(odoo, cuenta, devengo)
                ejecutar_paso(cuenta, devengo, 'publicando', 'completa',
                              lambda: odoo.call('account.move', 'action_post', {'ids': [devengo.asiento_id]}),
                              lambda: verificar_devengamiento(odoo, cuenta, devengo, publicado=True))
            if devengo.etapa != 'completa':
                raise ErrorOdoo('El devengamiento tiene una etapa desconocida.', incierto=True)
            verificar_devengamiento(odoo, cuenta, devengo, publicado=True)
            devengo.error = None
        except ErrorOdoo as error:
            devengo.error = str(error)[:500]
            raise


def sincronizar_pago(odoo, cuenta, envio):
    venta = cuenta.credito.venta_odoo
    if envio.etapa == 'completa' and not any(
        a.etapa != 'completa' and aplicacion_habilitada(a, cuenta) for a in envio.aplicaciones
    ):
        return
    if envio.etapa == 'creando':
        verificar_pago(odoo, envio, venta)
        envio.etapa, envio.error = 'borrador', None
        db.session.commit()
    if envio.etapa == 'pendiente':
        if venta.resumen.get('modeloFacturacion') == MODELO_FACTURA_TOTAL:
            envio.cuenta_id = venta.resumen['contabilidad']['carteraId']
        else:
            lineas = cuenta_anticipo(odoo, venta)
            envio.cuenta_id = relacion(lineas[0]['account_id'])
        fecha = db.session.get(Cobro, envio.cobro_id).creado_at
        if fecha.tzinfo is None:
            fecha = fecha.replace(tzinfo=timezone.utc)
        ejecutar_paso(cuenta, envio, 'creando', 'borrador', lambda: odoo.call('account.payment', 'create', {'vals_list': [{
            'payment_type': 'inbound', 'partner_type': 'customer', 'partner_id': venta.resumen['partnerFacturaId'],
            'journal_id': envio.diario_id, 'payment_method_line_id': envio.metodo_id,
            'currency_id': venta.resumen['currencyId'], 'destination_account_id': envio.cuenta_id,
            'amount': envio.medio.monto_centavos / 100, 'date': fecha_operativa(fecha).isoformat(), 'memo': envio.referencia,
        }]}), lambda: verificar_pago(odoo, envio, venta))
    if envio.etapa == 'publicando':
        verificar_pago(odoo, envio, venta, publicado=True)
        envio.etapa, envio.error = 'publicado', None
        db.session.commit()
    if envio.etapa == 'borrador':
        verificar_pago(odoo, envio, venta)
        ejecutar_paso(cuenta, envio, 'publicando', 'publicado',
                      lambda: odoo.call('account.payment', 'action_post', {'ids': [envio.pago_id]}),
                      lambda: verificar_pago(odoo, envio, venta, publicado=True))
    if envio.etapa not in ('publicado', 'completa'):
        raise ErrorOdoo('El envío del pago tiene una etapa desconocida.', incierto=True)
    if venta.resumen.get('modeloFacturacion') == MODELO_FACTURA_TOTAL and cuenta.etapa != 'completa':
        return
    for aplicacion in envio.aplicaciones:
        if aplicacion.etapa == 'completa':
            continue
        if not aplicacion_habilitada(aplicacion, cuenta):
            continue
        if (aplicacion.concepto not in ('punitorio', 'precancelacion', 'icc_previo', 'ajuste_pre')
                and aplicacion.cuota.fijacion_icc is not None
                and aplicacion.cuota.monto_centavos != (
                    aplicacion.cuota.componente.capital_centavos + aplicacion.cuota.componente.interes_centavos
                )):
            if not notas_icc_habilitadas():
                continue
            facturar_saldo(odoo, cuenta)
            sincronizar_ajustes(odoo, cuenta)
            ajuste = db.session.get(AjusteICCOdoo, aplicacion.cuota_id)
            if ajuste is None or ajuste.etapa != 'completa':
                raise ErrorOdoo('El ajuste ICC debe estar completo antes de aplicar el cobro.')
        if aplicacion.etapa == 'conciliando':
            verificar_aplicacion(odoo, aplicacion, envio)
            aplicacion.etapa, aplicacion.error = 'completa', None
            db.session.commit()
            continue
        vencimiento = aplicacion.cuota.vencimiento.isoformat()
        if aplicacion.concepto in ('precancelacion', 'icc_previo', 'ajuste_pre'):
            ajuste = sincronizar_precancelacion(odoo, cuenta, aplicacion.cuota)
            factura_id = documento_id(cuenta, ajuste, aplicacion.concepto)
            monto_documento = unico([
                d for d in documentos_precancelacion(aplicacion.cuota) if d['concepto'] == aplicacion.concepto
            ], 'No se encontró el documento de aplicación de la precancelación.')['cobroCentavos']
            lineas = odoo.search_read('account.move.line', [
                ['move_id', '=', factura_id], ['display_type', '=', 'payment_term'],
            ], ['date_maturity', 'amount_residual_currency'], limit=100)
        elif aplicacion.concepto == 'punitorio':
            nota = sincronizar_nota(odoo, cuenta, envio.cobro_id, aplicacion.cuota_id)
            monto_documento = nota.monto_centavos
            vencimiento = nota.resumen['fecha']
            lineas = odoo.search_read('account.move.line', [
                ['move_id', '=', nota.factura_id], ['display_type', '=', 'payment_term'],
            ], ['date_maturity', 'amount_residual_currency'], limit=2)
        elif aplicacion.concepto == 'anticipo':
            monto_documento = aplicacion.cuota.monto_centavos
            if venta.resumen.get('modeloFacturacion') == MODELO_FACTURA_TOTAL:
                validar_modelo_saldo(cuenta)
                verificar_factura_saldo(odoo, cuenta, configurada=True, publicada=True)
                lineas = odoo.search_read('account.move.line', [
                    ['move_id', '=', cuenta.factura_id], ['display_type', '=', 'payment_term'],
                ], ['date_maturity', 'amount_residual_currency'], limit=100)
            else:
                lineas = cuenta_anticipo(odoo, venta)
        else:
            facturar_saldo(odoo, cuenta)
            if cuenta.etapa != 'completa':
                raise ErrorOdoo('La factura del capital debe estar publicada antes de aplicar cuotas financiadas.')
            validar_modelo_saldo(cuenta)
            if aplicacion.concepto not in ('cuota', 'icc'):
                raise ErrorOdoo('La aplicación pertenece al esquema anterior de intereses. Requiere revisión contable.')
            verificar_factura_saldo(odoo, cuenta, configurada=True, publicada=True)
            ajuste = db.session.get(AjusteICCOdoo, aplicacion.cuota_id) if aplicacion.cuota.fijacion_icc else None
            if aplicacion.concepto == 'icc':
                if ajuste is None or ajuste.monto_centavos <= 0 or ajuste.etapa != 'completa':
                    raise ErrorOdoo('Falta una nota de débito ICC completa para aplicar el cobro.')
                factura_id, monto_documento = ajuste.factura_id, ajuste.monto_centavos
            else:
                factura_id = cuenta.factura_id
                monto_documento = aplicacion.cuota.componente.capital_centavos + aplicacion.cuota.componente.interes_centavos
                if ajuste and ajuste.monto_centavos < 0:
                    monto_documento += ajuste.monto_centavos
            lineas = odoo.search_read('account.move.line', [
                ['move_id', '=', factura_id], ['display_type', '=', 'payment_term'],
            ], ['date_maturity', 'amount_residual_currency'], limit=30)
        debito = unico([l for l in lineas if l['date_maturity'] == vencimiento],
                       'No se encontró un único vencimiento del comprobante a aplicar.')
        consulta_aplicado = select(func.coalesce(func.sum(AplicacionPagoOdoo.monto_centavos), 0)).where(
            AplicacionPagoOdoo.cuota_id == aplicacion.cuota_id, AplicacionPagoOdoo.etapa == 'completa',
            AplicacionPagoOdoo.concepto == aplicacion.concepto,
        )
        if aplicacion.concepto == 'punitorio':
            consulta_aplicado = consulta_aplicado.join(PagoOdoo).where(PagoOdoo.cobro_id == envio.cobro_id)
        aplicado = db.session.scalar(consulta_aplicado)
        if centavos(debito['amount_residual_currency']) != monto_documento - aplicado:
            raise ErrorOdoo('El vencimiento tiene aplicaciones externas a la app. Requiere revisión antes de conciliar.')
        credito = unico(odoo.search_read('account.move.line', [['id', '=', envio.linea_id]],
                                       ['amount_residual_currency']),
                        'No se encontró la contrapartida del pago antes de aplicar.')
        aplicado_medio = sum(a.monto_centavos for a in envio.aplicaciones if a.etapa == 'completa')
        if Decimal(str(credito['amount_residual_currency'])) != Decimal(aplicado_medio - envio.medio.monto_centavos) / 100:
            raise ErrorOdoo('El pago tiene aplicaciones externas a la app. Requiere revisión antes de conciliar.')
        aplicacion.debito_id = debito['id']
        ejecutar_paso(cuenta, aplicacion, 'conciliando', 'completa', lambda: odoo.call(
            'account.partial.reconcile', 'create', {'vals_list': [{
                'debit_move_id': aplicacion.debito_id, 'credit_move_id': envio.linea_id,
                'amount': aplicacion.monto_centavos / 100,
                'debit_amount_currency': aplicacion.monto_centavos / 100,
                'credit_amount_currency': aplicacion.monto_centavos / 100,
            }]},
        ), lambda: verificar_aplicacion(odoo, aplicacion, envio))
    envio.etapa, envio.error = 'completa', None
    db.session.commit()


def resumen_saldo(cuenta, odoo):
    venta = cuenta.credito.venta_odoo
    if not venta.resumen.get('contabilidad'):
        raise ErrorOdoo('La venta no tiene ubicación y cuentas validadas. Requiere revisión.')
    plan = db.session.scalar(select(PlanFinanciero).where(PlanFinanciero.credito_id == cuenta.credito_id))
    if plan is None or sum(c.capital_centavos for c in plan.componentes) != venta.resumen['capitalSaldoCentavos']:
        raise ErrorOdoo('El plan financiero no coincide con el capital restante.')
    if any(c.cuota.precancelacion is not None for c in plan.componentes):
        raise ErrorOdoo('El plan tiene precancelaciones: requiere revisión contable antes de facturar el saldo.')
    interes = sum(c.interes_centavos for c in plan.componentes)
    if interes and not intereses_habilitados():
        raise ErrorOdoo('La factura del saldo incluye intereses diferidos y está bloqueada hasta validar su configuración contable.')
    return {
        'modeloIntereses': MODELO_INTERESES,
        'fechaFactura': fecha_operativa().isoformat(),
        'capitalCentavos': venta.resumen['capitalSaldoCentavos'],
        'interesCentavos': interes,
        'configuracionInteres': configuracion_interes(odoo, cuenta) if interes else None,
        'pagos': [{'cuotaId': c.cuota_id, 'vencimiento': c.cuota.vencimiento.isoformat(),
                   'montoCentavos': c.capital_centavos + c.interes_centavos, 'interesCentavos': c.interes_centavos}
                  for c in plan.componentes],
    }


def resumen_factura_total(cuenta, odoo):
    venta = cuenta.credito.venta_odoo
    plan = db.session.scalar(select(PlanFinanciero).where(PlanFinanciero.credito_id == cuenta.credito_id))
    anticipos = sorted(
        (c for c in cuenta.credito.cuotas if c.ref.startswith('A-')),
        key=lambda c: (c.vencimiento, c.id),
    )
    if plan is None or not anticipos or sum(c.capital_centavos for c in plan.componentes) != venta.resumen[
        'capitalSaldoCentavos'
    ]:
        raise ErrorOdoo('El plan financiero no coincide con el saldo de la venta.')
    if any(c.cuota.precancelacion is not None for c in plan.componentes):
        raise ErrorOdoo('El plan tiene precancelaciones: requiere revisión contable antes de facturar.')
    financiadas = sorted(plan.componentes, key=lambda c: c.numero)
    if not financiadas or any(c.saldo for c in anticipos):
        raise ErrorOdoo('El anticipo debe estar completamente pagado antes de facturar el total.')
    cuota_inicial = financiadas[0].capital_centavos + financiadas[0].interes_centavos
    if any(c.capital_centavos + c.interes_centavos != cuota_inicial for c in financiadas):
        raise ErrorOdoo('Las cuotas financiadas no conservan el importe fijo aprobado.')
    interes = sum(c.interes_centavos for c in financiadas)
    capital = venta.resumen['totalCentavos']
    importe_factura = capital + interes
    if (
        importe_factura != venta.resumen['precioBaseFacturaCentavos']
        or importe_factura != venta.resumen['anticipoCentavos'] + cuota_inicial * len(financiadas)
    ):
        raise ErrorOdoo('El total de la factura no coincide con el importe contractual exacto.')
    if interes and not intereses_habilitados():
        raise ErrorOdoo('La factura total con intereses diferidos está bloqueada hasta validar su configuración.')
    pagos = [{
        'cuotaId': c.id, 'vencimiento': c.vencimiento.isoformat(),
        'montoCentavos': c.monto_centavos, 'interesCentavos': 0,
    } for c in anticipos]
    pagos.extend({
        'cuotaId': c.cuota_id, 'vencimiento': c.cuota.vencimiento.isoformat(),
        'montoCentavos': c.capital_centavos + c.interes_centavos,
        'interesCentavos': c.interes_centavos,
    } for c in financiadas)
    return {
        'modeloIntereses': MODELO_FACTURA_TOTAL,
        'fechaFactura': fecha_operativa().isoformat(),
        'capitalCentavos': capital,
        'interesCentavos': interes,
        'configuracionInteres': configuracion_interes(odoo, cuenta) if interes else None,
        'pagos': pagos,
    }


def validar_modelo_saldo(cuenta):
    if not cuenta.resumen_saldo or cuenta.resumen_saldo.get('modeloIntereses') not in (
        MODELO_INTERESES, MODELO_FACTURA_TOTAL,
    ):
        raise ErrorOdoo('La factura del saldo pertenece al esquema anterior. Requiere revisión contable; no se modificó ni se emitió otra.')


def verificar_termino_saldo(odoo, cuenta):
    venta = cuenta.credito.venta_odoo
    prefijo = 'TECHO-TOT' if cuenta.resumen_saldo['modeloIntereses'] == MODELO_FACTURA_TOTAL else 'TECHO-SAL'
    termino = unico(odoo.search_read('account.payment.term', [
        ['name', '=', f'{prefijo}-{venta.cotizacion.solicitud_id}'],
        ['company_id', '=', venta.resumen['companyId']],
    ], ['name'], limit=2), 'No se encontró un único término del saldo. No se creó otro.')
    lineas = odoo.search_read('account.payment.term.line', [['payment_id', '=', termino['id']]],
                              ['value', 'value_amount', 'delay_type', 'nb_days'], limit=30)
    esperadas = lineas_vencimientos(cuenta.resumen_saldo['pagos'], cuenta.resumen_saldo['fechaFactura'])
    if len(lineas) != len(esperadas) or any(
        any(l.get(k) != v for k, v in e.items()) for l, e in zip(lineas, esperadas)
    ):
        raise ErrorOdoo('Los vencimientos del saldo no coinciden con el capital e interés del plan.', incierto=True)
    cuenta.termino_id = termino['id']


def verificar_factura_saldo(odoo, cuenta, configurada=False, publicada=False):
    validar_modelo_saldo(cuenta)
    venta = cuenta.credito.venta_odoo
    factura_total = cuenta.resumen_saldo['modeloIntereses'] == MODELO_FACTURA_TOTAL
    prefijo = 'TECHO-TOT' if factura_total else 'TECHO-SAL'
    pedido = leer_venta(odoo, venta.cotizacion)
    validar_compania_contacto(pedido, venta)
    ids = [i for i in pedido['invoice_ids'] if i != venta.factura_id]
    if cuenta.etapa == 'completa':
        if cuenta.factura_id not in ids:
            raise ErrorOdoo('La factura del capital ya no está vinculada a la venta.', incierto=True)
        ids = [cuenta.factura_id]
    factura = unico(odoo.search_read('account.move', [['id', 'in', ids]], CAMPOS_FACTURA, limit=2),
                     'No hay una única factura del saldo. No se creó otra.')
    if (
        pedido['state'] != 'sale' or factura['move_type'] != 'out_invoice'
        or (cuenta.factura_id is not None and cuenta.factura_id != factura['id'])
        or centavos(factura['amount_total']) != cuenta.resumen_saldo['capitalCentavos'] + (
            cuenta.resumen_saldo['interesCentavos'] if configurada or publicada else 0
        )
        or relacion(factura['partner_id']) != venta.resumen['partnerFacturaId']
        or relacion(factura['currency_id']) != venta.resumen['currencyId']
        or relacion(factura['company_id']) != venta.resumen['companyId']
        or factura['state'] not in (('posted',) if publicada else ('draft', 'posted'))
    ):
        raise ErrorOdoo('La factura del saldo no coincide con el capital y los intereses previstos.', incierto=True)
    if configurada or publicada:
        config = cuenta.resumen_saldo['configuracionInteres']
        contabilidad = venta.resumen.get('contabilidad')
        if not contabilidad:
            raise ErrorOdoo('La venta no tiene ubicación y cuentas validadas. Requiere revisión.')
        permitidas = {contabilidad['capitalId']}
        if config is not None:
            permitidas.add(config['cuentaDiferidaId'])
        lineas_factura(
            odoo, factura['id'], contabilidad, permitidas,
            cuenta_forzada=contabilidad['capitalId'] if factura_total else None,
        )
        if factura_total:
            productos = odoo.search_read('account.move.line', [
                ['move_id', '=', factura['id']], ['display_type', '=', 'product'],
            ], ['product_id', 'account_id', 'quantity', 'price_unit', 'discount'], limit=100)
            linea_capital = unico(
                [l for l in productos if l.get('product_id') and
                 relacion(l['product_id']) == venta.cotizacion.datos['entrada']['productoId']],
                'La factura total debe conservar una única línea del producto de vivienda.',
            )
            if (
                relacion(linea_capital['account_id']) != contabilidad['capitalId']
                or linea_capital['quantity'] != 1 or linea_capital['discount'] != 0
                or centavos(linea_capital['price_unit']) != venta.cotizacion.datos['entrada']['precioCentavos']
            ):
                raise ErrorOdoo('La línea de capital de la factura total no coincide con la vivienda aprobada.', incierto=True)
        if config is not None:
            linea = unico(odoo.search_read('account.move.line', [
                ['move_id', '=', factura['id']], ['display_type', '=', 'product'],
                ['name', '=', 'Intereses de financiación a devengar'],
            ], ['product_id', 'account_id', 'quantity', 'price_unit', 'discount', 'tax_ids'], limit=2),
                'La factura debe contener una única línea de intereses diferidos.')
            if (
                linea['product_id']
                or relacion(linea['account_id']) != config['cuentaDiferidaId']
                or linea['quantity'] != 1 or linea['discount'] != 0
                or centavos(linea['price_unit']) != cuenta.resumen_saldo['interesCentavos']
                or sorted(linea['tax_ids']) != sorted(config['impuestosIds'])
            ):
                raise ErrorOdoo('La línea de intereses diferidos cambió en Odoo.', incierto=True)
        if (
            factura['ref'] != f'{prefijo}-{venta.cotizacion.solicitud_id}'
            or relacion(factura['journal_id']) != venta.resumen['diarioId']
            or relacion(factura['l10n_latam_document_type_id']) != venta.resumen['documentoId']
            or relacion(factura['invoice_payment_term_id']) != cuenta.termino_id
            or factura['invoice_date'] != cuenta.resumen_saldo['fechaFactura']
        ):
            raise ErrorOdoo('La configuración de la factura restante difiere de lo acordado.', incierto=True)
        lineas = odoo.search_read('account.move.line', [
            ['move_id', '=', factura['id']], ['display_type', '=', 'payment_term'],
        ], ['date_maturity', 'amount_currency', 'account_id'], limit=30)
        esperado = sorted((p['vencimiento'], p['montoCentavos']) for p in cuenta.resumen_saldo['pagos'])
        cuenta_id = venta.resumen['contabilidad']['carteraId'] if factura_total else relacion(
            cuenta_anticipo(odoo, venta)[0]['account_id']
        )
        if sorted((l['date_maturity'], centavos(l['amount_currency'])) for l in lineas) != esperado or any(
            relacion(l['account_id']) != cuenta_id for l in lineas
        ):
            raise ErrorOdoo('El saldo no conserva los vencimientos y la cuenta por cobrar del crédito.', incierto=True)
    cuenta.factura_id, cuenta.factura_numero = factura['id'], factura['name']


def facturar_saldo(odoo, cuenta):
    if cuenta.etapa == 'completa':
        return
    venta = cuenta.credito.venta_odoo
    factura_total = venta.resumen.get('modeloFacturacion') == MODELO_FACTURA_TOTAL
    anticipos = [c for c in cuenta.credito.cuotas if c.ref.startswith('A-')]
    if not anticipos or any(c.saldo for c in anticipos):
        return
    if factura_total:
        envios = db.session.scalars(select(PagoOdoo).join(Cobro).where(
            Cobro.credito_id == cuenta.credito_id,
        )).all()
        if any(e.etapa not in ('publicado', 'completa') for e in envios):
            return
        recibos_anticipo = sum(
            a.monto_centavos for e in envios for a in e.aplicaciones if a.concepto == 'anticipo'
        )
        if recibos_anticipo < venta.resumen['anticipoCentavos']:
            raise ErrorOdoo('El anticipo está cancelado en la app, pero faltan recibos del anticipo en Odoo.')
    else:
        lineas = cuenta_anticipo(odoo, venta)
        if any(centavos(l['amount_residual_currency']) for l in lineas):
            raise ErrorOdoo('El anticipo está pagado en la app, pero aún tiene saldo en Odoo. No se facturó el restante.')
    if (cuenta.resumen_saldo and cuenta.resumen_saldo.get('interesCentavos')
            and not intereses_habilitados()):
        raise ErrorOdoo('La facturación de intereses está bloqueada por configuración.')
    if cuenta.etapa == 'pendiente':
        cuenta.resumen_saldo = resumen_factura_total(cuenta, odoo) if factura_total else resumen_saldo(cuenta, odoo)
        db.session.commit()
        ejecutar_paso(cuenta, cuenta, 'creando_termino', 'termino_creado', lambda: odoo.call(
            'account.payment.term', 'create', {'vals_list': [{
                'name': f'{"TECHO-TOT" if factura_total else "TECHO-SAL"}-{venta.cotizacion.solicitud_id}',
                'company_id': venta.resumen['companyId'],
                'line_ids': [[0, 0, l] for l in lineas_vencimientos(
                    cuenta.resumen_saldo['pagos'], cuenta.resumen_saldo['fechaFactura'],
                )],
            }]},
        ), lambda: verificar_termino_saldo(odoo, cuenta))
    elif cuenta.etapa == 'creando_termino':
        validar_modelo_saldo(cuenta)
        verificar_termino_saldo(odoo, cuenta)
        cuenta.etapa = 'termino_creado'
        db.session.commit()
    if cuenta.etapa == 'facturando':
        verificar_factura_saldo(odoo, cuenta)
        cuenta.etapa = 'factura_creada'
        db.session.commit()
    if cuenta.etapa == 'termino_creado':
        validar_modelo_saldo(cuenta)
        pedido = leer_venta(odoo, venta.cotizacion)
        facturas_esperadas = [] if factura_total else [venta.factura_id]
        if pedido['invoice_ids'] != facturas_esperadas:
            raise ErrorOdoo('Ya existen otras facturas en la venta. No se emitió otra.')

        def crear_factura():
            wizard = odoo.call('sale.advance.payment.inv', 'create', {'vals_list': [{
                'sale_order_ids': [[6, 0, [venta.cotizacion.odoo_id]]],
                'advance_payment_method': 'delivered', 'deduct_down_payments': not factura_total,
            }]})
            if not isinstance(wizard, list) or len(wizard) != 1 or type(wizard[0]) is not int:
                raise ErrorOdoo('Odoo no devolvió el asistente de facturación del saldo.', incierto=True)
            odoo.call('sale.advance.payment.inv', 'create_invoices', {'ids': wizard})

        ejecutar_paso(cuenta, cuenta, 'facturando', 'factura_creada', crear_factura,
                      lambda: verificar_factura_saldo(odoo, cuenta))
    if cuenta.etapa == 'configurando':
        verificar_factura_saldo(odoo, cuenta, configurada=True)
        cuenta.etapa = 'factura_lista'
        db.session.commit()
    if cuenta.etapa == 'factura_creada':
        validar_modelo_saldo(cuenta)
        config = cuenta.resumen_saldo['configuracionInteres']
        contabilidad = venta.resumen.get('contabilidad')
        if not contabilidad:
            raise ErrorOdoo('La venta no tiene ubicación y cuentas validadas. Requiere revisión.')
        lineas = lineas_factura(odoo, cuenta.factura_id, contabilidad,
                                {contabilidad['capitalId']}, completar=True,
                                cuenta_forzada=contabilidad['capitalId'] if factura_total else None)
        if config is not None:
            if not intereses_habilitados():
                raise ErrorOdoo('La facturación de intereses está bloqueada por configuración.')
            if configuracion_interes(odoo, cuenta) != config:
                raise ErrorOdoo('La configuración de intereses cambió. Requiere revisión antes de facturar.')
            lineas.append([0, 0, {
                'account_id': config['cuentaDiferidaId'],
                'name': 'Intereses de financiación a devengar', 'quantity': 1,
                'price_unit': cuenta.resumen_saldo['interesCentavos'] / 100, 'discount': 0,
                'tax_ids': [[6, 0, config['impuestosIds']]],
                'analytic_distribution': {
                    str(contabilidad['ubicacionId']): 100,
                    str(contabilidad['centroId']): 100,
                },
            }])
        ejecutar_paso(cuenta, cuenta, 'configurando', 'factura_lista', lambda: odoo.call(
            'account.move', 'write', {'ids': [cuenta.factura_id], 'vals': {
                'journal_id': venta.resumen['diarioId'], 'l10n_latam_document_type_id': venta.resumen['documentoId'],
                'invoice_date': cuenta.resumen_saldo['fechaFactura'], 'invoice_payment_term_id': cuenta.termino_id,
                'ref': f'{("TECHO-TOT" if factura_total else "TECHO-SAL")}-{venta.cotizacion.solicitud_id}',
                'invoice_line_ids': lineas,
            }},
        ), lambda: verificar_factura_saldo(odoo, cuenta, configurada=True))
    if cuenta.etapa == 'publicando':
        verificar_factura_saldo(odoo, cuenta, configurada=True, publicada=True)
        cuenta.etapa = 'completa'
        db.session.commit()
    if cuenta.etapa == 'factura_lista':
        verificar_factura_saldo(odoo, cuenta, configurada=True)
        ejecutar_paso(cuenta, cuenta, 'publicando', 'completa',
                      lambda: odoo.call('account.move', 'action_post', {'ids': [cuenta.factura_id]}),
                      lambda: verificar_factura_saldo(odoo, cuenta, configurada=True, publicada=True))


@contextmanager
def exclusion_credito(credito_id):
    if db.engine.dialect.name != 'postgresql':
        yield True
        return
    with db.engine.connect() as conn:
        parametros = {'credito': credito_id}
        libre = conn.scalar(text("SELECT pg_try_advisory_lock(hashtext('techo-cobros:' || current_schema()), :credito)"), parametros)
        conn.commit()
        try:
            yield libre
        finally:
            if libre:
                conn.execute(text("SELECT pg_advisory_unlock(hashtext('techo-cobros:' || current_schema()), :credito)"), parametros)
                conn.commit()


def sincronizar_credito(credito, automatico=False):
    if credito.venta_odoo is None:
        return True
    if not habilitados():
        abort(409, 'La sincronización con Odoo está bloqueada por configuración.')
    with exclusion_credito(credito.id) as libre:
        if not libre:
            if automatico:
                db.session.rollback()
                return False
            abort(409, 'La sincronización de este crédito sigue en curso.')
        return sincronizar_exclusivo(credito, automatico)


def sincronizar_exclusivo(credito, automatico):
    cuenta = db.session.scalar(select(CuentaCreditoOdoo).where(
        CuentaCreditoOdoo.credito_id == credito.id,
    ).with_for_update().execution_options(populate_existing=True))
    if cuenta is None:
        abort(409, 'El crédito no tiene cobros encolados para Odoo.')
    if cuenta.ocupado_at:
        instante = cuenta.ocupado_at
        if instante.tzinfo is None:
            instante = instante.replace(tzinfo=timezone.utc)
        if (datetime.now(timezone.utc) - instante).total_seconds() < 120:
            if automatico:
                db.session.rollback()
                return False
            abort(409, 'La sincronización de este crédito sigue en curso.')
    actividad(cuenta)
    cuenta.error = None
    db.session.commit()
    try:
        odoo = Odoo()
        envios = db.session.scalars(select(PagoOdoo).join(Cobro).where(
            Cobro.credito_id == credito.id,
        ).order_by(Cobro.id, PagoOdoo.medio_id)).all()
        sin_destino = db.session.scalar(select(MedioCobro.id).join(Cobro).outerjoin(PagoOdoo).where(
            Cobro.credito_id == credito.id, PagoOdoo.medio_id.is_(None),
        ).limit(1))
        if sin_destino is not None:
            raise ErrorOdoo('Hay cobros previos sin cuenta de destino Odoo. Requieren revisión manual.')
        for cobro_id in dict.fromkeys(e.cobro_id for e in envios):
            preparar_aplicaciones(db.session.get(Cobro, cobro_id), [e for e in envios if e.cobro_id == cobro_id])
        db.session.commit()
        for envio in envios:
            try:
                sincronizar_pago(odoo, cuenta, envio)
            except ErrorOdoo as error:
                envio.error = str(error)[:500]
                raise
        facturar_saldo(odoo, cuenta)
        for envio in envios:
            try:
                sincronizar_pago(odoo, cuenta, envio)
            except ErrorOdoo as error:
                envio.error = str(error)[:500]
                raise
        if notas_icc_habilitadas():
            sincronizar_ajustes(odoo, cuenta)
            cuenta.error_icc = None
        sincronizar_devengamientos(odoo, cuenta)
        cuenta.error_devengamiento = None
        cuenta.error = None
        return True
    except ErrorOdoo as error:
        cuenta.error = str(error)[:500]
        current_app.logger.warning('Crédito %s: sincronización Odoo pendiente: %s', credito.id, error)
        return False
    finally:
        cuenta.ocupado_at = None
        db.session.commit()


def devengar_cartera():
    if not habilitados() or not (intereses_habilitados() or notas_icc_habilitadas()):
        raise ErrorOdoo('El devengamiento automático está bloqueado por configuración.')
    cuentas = db.session.scalars(select(CuentaCreditoOdoo).where(CuentaCreditoOdoo.etapa == 'completa')).all()
    fallos = 0
    for cuenta in cuentas:
        if not cuenta.resumen_saldo or cuenta.resumen_saldo.get('modeloIntereses') not in (
            MODELO_INTERESES, MODELO_FACTURA_TOTAL,
        ):
            continue
        with exclusion_credito(cuenta.credito_id) as libre:
            if not libre:
                current_app.logger.info('Crédito %s: devengamiento pospuesto por sincronización en curso.', cuenta.credito_id)
                continue
            db.session.refresh(cuenta)
            if cuenta.ocupado_at:
                instante = cuenta.ocupado_at.replace(tzinfo=cuenta.ocupado_at.tzinfo or timezone.utc)
                if (datetime.now(timezone.utc) - instante).total_seconds() < 120:
                    current_app.logger.info('Crédito %s: devengamiento pospuesto por lease activo.', cuenta.credito_id)
                    continue
            actividad(cuenta)
            db.session.commit()
            try:
                odoo = Odoo()
                if notas_icc_habilitadas():
                    try:
                        sincronizar_ajustes(odoo, cuenta)
                        cuenta.error_icc = None
                    except ErrorOdoo as error:
                        fallos += 1
                        cuenta.error_icc = str(error)[:500]
                        current_app.logger.warning('Crédito %s: notas ICC pendientes: %s', cuenta.credito_id, error)
                if intereses_habilitados():
                    sincronizar_devengamientos(odoo, cuenta)
                cuenta.error_devengamiento = None
            except ErrorOdoo as error:
                fallos += 1
                cuenta.error_devengamiento = str(error)[:500]
                current_app.logger.warning('Crédito %s: devengamiento pendiente: %s', cuenta.credito_id, error)
            finally:
                cuenta.ocupado_at = None
                db.session.commit()
    return fallos


@click.command('devengar-intereses-odoo')
@click.option('--continuo', is_flag=True, help='Revisar vencimientos cada hora, sin registrar cobros.')
@with_appcontext
def devengar_intereses_odoo(continuo):
    """Revisa devengamientos y, si están habilitadas, notas ICC."""
    while True:
        try:
            fallos = devengar_cartera()
            if fallos:
                raise ErrorOdoo(f'{fallos} créditos con operaciones contables pendientes. Revisá sus fichas.')
            if not continuo:
                click.echo('Devengamientos verificados.')
                return
        except ErrorOdoo as error:
            if not continuo:
                raise click.ClickException(str(error)) from error
            current_app.logger.warning('Programador de intereses: %s', error)
        if continuo:
            db.session.remove()
            time.sleep(3600)
