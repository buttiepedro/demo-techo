from datetime import datetime, timezone

from flask import current_app
from sqlalchemy import select

from app.collections import fecha_operativa, fin_de_mes
from app.finance import importe_precancelacion
from app.icc_odoo import (
    AjusteICCOdoo, preparar_ajuste, sincronizar_ajuste, verificar_desconciliacion,
)
from app.models import db
from app.odoo import ErrorOdoo
from app.sales_confirmation import centavos, centavos_con_signo, relacion, unico


MODELO_ANTERIOR = 'intereses-futuros-v2'
MODELO_PRECANCELACION = 'intereses-contractuales-icc-v3'


class AjustePrecancelacionOdoo(db.Model):
    __tablename__ = 'ajustes_precancelacion_odoo'

    cuota_id = db.Column(db.ForeignKey('cuotas_cobranza.id'), primary_key=True)
    cobro_id = db.Column(db.ForeignKey('precancelaciones.cobro_id'), nullable=False, unique=True)
    monto_centavos = db.Column(db.BigInteger, nullable=False)
    resumen = db.Column(db.JSON, nullable=False)
    etapa = db.Column(db.String(30), nullable=False, default='pendiente')
    error = db.Column(db.String(500))
    actualizado_at = db.Column(db.DateTime(timezone=True))
    factura_id = db.Column(db.Integer, unique=True)
    factura_numero = db.Column(db.String(100))
    debito_id = db.Column(db.Integer)
    credito_id = db.Column(db.Integer)
    parcial_id = db.Column(db.Integer, unique=True)
    cuota = db.relationship('CuotaCobranza')


def habilitadas():
    return bool(current_app.config.get('ODOO_PRECANCELACIONES_HABILITADAS'))


def modelo_vigente(ajuste):
    modelo = ajuste.resumen.get('modeloContable')
    if modelo == MODELO_PRECANCELACION:
        return True
    actual = ajuste.cuota.precancelacion.cuota_actual
    return (modelo == MODELO_ANTERIOR and actual.componente is not None
            and ajuste.cuota.precancelacion.cuota_actual_centavos
            == actual.componente.capital_centavos + actual.componente.interes_centavos)


def documentos_precancelacion(cuota):
    base = cuota.componente.capital_centavos + cuota.componente.interes_centavos
    previo = db.session.get(AjusteICCOdoo, cuota.id)
    icc = previo.monto_centavos if previo else 0
    diferencia = cuota.precancelacion.monto_centavos - base - icc
    credito = max(-diferencia, 0)
    documentos = []
    for concepto, monto in (
        ('precancelacion', base + min(icc, 0)),
        ('icc_previo', max(icc, 0)),
        ('ajuste_pre', max(diferencia, 0)),
    ):
        aplicado = min(credito, monto)
        if monto:
            documentos.append({
                'concepto': concepto, 'inicialCentavos': monto,
                'creditoCentavos': aplicado, 'cobroCentavos': monto - aplicado,
            })
        credito -= aplicado
    if credito or sum(d['cobroCentavos'] for d in documentos) != cuota.precancelacion.monto_centavos:
        raise ErrorOdoo('El desglose de documentos no coincide con el cobro de precancelación.')
    return documentos


def documento_id(cuenta, ajuste, concepto):
    if concepto == 'precancelacion':
        return cuenta.factura_id
    if concepto == 'icc_previo':
        previo = db.session.get(AjusteICCOdoo, ajuste.cuota_id)
        if previo is None or previo.etapa != 'completa' or previo.monto_centavos <= 0:
            raise ErrorOdoo('Falta la nota ICC previa publicada para aplicar la precancelación.')
        return previo.factura_id
    if concepto == 'ajuste_pre' and ajuste.monto_centavos > 0:
        return ajuste.factura_id
    raise ErrorOdoo('El documento de aplicación de la precancelación no es válido.')


def intereses_vigentes(cuenta):
    from app.collections import CuotaCobranza

    pagos = {p['cuotaId']: p for p in cuenta.resumen_saldo['pagos']}
    intereses = {id_: p['interesCentavos'] for id_, p in pagos.items()}
    ajustes = db.session.scalars(select(AjustePrecancelacionOdoo).join(CuotaCobranza).where(
        CuotaCobranza.credito_id == cuenta.credito_id,
    ).order_by(AjustePrecancelacionOdoo.cobro_id)).all()
    for ajuste in ajustes:
        if not modelo_vigente(ajuste):
            raise ErrorOdoo('Hay una precancelación con el reparto contable anterior. '
                            'Requiere regularización; no se modificaron sus comprobantes.')
        bonificaciones = ajuste.resumen.get('bonificacionesInteres')
        if not isinstance(bonificaciones, list):
            raise ErrorOdoo('Falta la distribución de intereses de la precancelación.')
        ids = set()
        total = 0
        for bonificacion in bonificaciones:
            if not isinstance(bonificacion, dict):
                raise ErrorOdoo('La distribución de intereses de la precancelación no es válida.')
            cuota_id, monto = bonificacion.get('cuotaId'), bonificacion.get('montoCentavos')
            if (type(cuota_id) is not int or cuota_id not in intereses or cuota_id in ids
                    or type(monto) is not int or not 0 < monto <= intereses[cuota_id]
                    or pagos[cuota_id]['vencimiento'] <= fin_de_mes(
                        ajuste.cuota.precancelacion.fecha_cotizacion,
                    ).isoformat()):
                raise ErrorOdoo('La bonificación no coincide con los intereses futuros disponibles del plan.')
            ids.add(cuota_id)
            intereses[cuota_id] -= monto
            total += monto
        if (total != ajuste.resumen.get('interesBonificadoCentavos')
                or ajuste.resumen['modeloContable'] == MODELO_ANTERIOR
                and total != max(-ajuste.monto_centavos, 0)):
            raise ErrorOdoo('La distribución de intereses no coincide con el descuento de la nota.')
    return intereses


def preparar(odoo, cuenta, cuota):
    from app.payment_sync import DevengamientoInteresOdoo, configuracion_interes

    precancelacion, componente = cuota.precancelacion, cuota.componente
    if precancelacion is None or componente is None or cuota.ref.startswith('A-'):
        raise ErrorOdoo('La precancelación debe corresponder a una cuota financiada del crédito.')
    base = componente.capital_centavos + componente.interes_centavos
    pago_facturado = unico([
        p for p in cuenta.resumen_saldo['pagos'] if p['cuotaId'] == cuota.id
    ], 'No se encontró la cuota en el resumen de la factura.')
    if pago_facturado['montoCentavos'] != base or pago_facturado['interesCentavos'] != componente.interes_centavos:
        raise ErrorOdoo('El componente financiero cambió respecto de la factura. Requiere revisión.')
    fijado = cuota.fijacion_icc.monto_fijado_centavos if cuota.fijacion_icc else base
    previo = db.session.get(AjusteICCOdoo, cuota.id)
    icc_previo = previo.monto_centavos if previo else 0
    if previo is not None and (previo.etapa != 'completa' or icc_previo != fijado - base):
        raise ErrorOdoo('La nota ICC previa no coincide con la fijación de la cuota.')
    if precancelacion.monto_original_centavos != fijado:
        raise ErrorOdoo('El importe de la cuota cambió respecto de la cotización registrada.')
    if db.session.get(DevengamientoInteresOdoo, cuota.id) is not None:
        raise ErrorOdoo('La cuota ya tiene un devengamiento previo. Requiere revisión antes de precancelar en Odoo.')
    if cuota.monto_centavos != precancelacion.monto_centavos or cuota.saldo:
        raise ErrorOdoo('La cuota no coincide con la precancelación registrada.')
    if precancelacion.monto_centavos != importe_precancelacion(
        precancelacion.cuota_actual_centavos, precancelacion.tasa_anual, precancelacion.cuotas_pendientes,
    ):
        raise ErrorOdoo('El cobro de precancelación no coincide con la fórmula contractual.')
    original = unico(odoo.search_read('account.move.line', [
        ['move_id', '=', cuenta.factura_id], ['display_type', '=', 'payment_term'],
        ['date_maturity', '=', cuota.vencimiento.isoformat()],
    ], ['account_id', 'amount_residual_currency'], limit=2),
        'No se encontró el vencimiento facturado de la cuota a precancelar.')
    if (centavos(original['amount_residual_currency']) != base + min(icc_previo, 0)
            or relacion(original['account_id']) != cuenta.credito.venta_odoo.resumen['contabilidad']['carteraId']):
        raise ErrorOdoo('La cuota tiene aplicaciones externas a la app. Requiere revisión antes de precancelar.')
    documentos = documentos_precancelacion(cuota)
    for documento in documentos:
        if documento['concepto'] != 'icc_previo':
            continue
        linea = unico(odoo.search_read('account.move.line', [
            ['move_id', '=', previo.factura_id], ['display_type', '=', 'payment_term'],
        ], ['amount_residual_currency'], limit=2), 'No se encontró el vencimiento de la nota ICC previa.')
        if centavos(linea['amount_residual_currency']) != documento['inicialCentavos']:
            raise ErrorOdoo('La nota ICC previa tiene aplicaciones externas a la app.')
    diferencia = precancelacion.monto_centavos - base - icc_previo
    actual = precancelacion.cuota_actual.componente
    if actual is None:
        raise ErrorOdoo('Falta el componente contractual de la cuota usada para cotizar.')
    importe_base = importe_precancelacion(
        actual.capital_centavos + actual.interes_centavos,
        precancelacion.tasa_anual, precancelacion.cuotas_pendientes,
    )
    descuento_contractual = max(base - importe_base, 0)
    intereses = intereses_vigentes(cuenta)
    corte = fin_de_mes(precancelacion.fecha_cotizacion).isoformat()
    disponibles = [
        p for p in cuenta.resumen_saldo['pagos']
        if p['vencimiento'] > corte
        and db.session.get(DevengamientoInteresOdoo, p['cuotaId']) is None
    ]
    interes_bonificado = min(descuento_contractual, sum(intereses[p['cuotaId']] for p in disponibles))
    redondeo = descuento_contractual - interes_bonificado
    if redondeo > len(cuenta.resumen_saldo['pagos']):
        raise ErrorOdoo('El interés contractual disponible no coincide con el descuento calculado.')
    restante, bonificaciones = interes_bonificado, []
    # La bonificación toma intereses del plan, desde el final, no capital del destino.
    for pago in sorted(disponibles,
                       key=lambda p: (p['vencimiento'], p['cuotaId']), reverse=True):
        if not restante:
            break
        monto = min(restante, intereses[pago['cuotaId']])
        if monto:
            bonificaciones.append({'cuotaId': pago['cuotaId'], 'montoCentavos': monto})
            restante -= monto
    config = cuenta.resumen_saldo['configuracionInteres']
    if (componente.interes_centavos or interes_bonificado) and configuracion_interes(odoo, cuenta) != config:
        raise ErrorOdoo('La configuración de intereses cambió respecto de la factura. Requiere revisión.')
    icc_complementario = diferencia + interes_bonificado
    signo = 1 if diferencia > 0 else -1
    lineas = []
    if interes_bonificado:
        lineas.append({
            'name': 'Intereses bonificados por precancelación', 'account_id': config['cuentaDiferidaId'],
            'price_unit': -signo * interes_bonificado / 100,
        })
    tipo_id = None
    cuenta_id = config['cuentaDiferidaId'] if config else None
    if icc_complementario:
        ingreso = preparar_ajuste(odoo, cuenta, cuota, diferencia or icc_complementario)
        tipo_id, cuenta_id = ingreso['documentoId'], ingreso['cuentaId']
        lineas.append({
            'name': 'Ajuste ICC y redondeo por precancelación', 'account_id': cuenta_id,
            'price_unit': signo * icc_complementario / 100,
        })
    elif diferencia:
        tipo_id = unico(odoo.search_read('l10n_latam.document.type', [
            ['code', '=', '13'], ['country_id.code', '=', 'AR'],
            ['internal_type', '=', 'credit_note'], ['active', '=', True],
        ], ['name']), 'No se encontró el tipo de comprobante Nota de Crédito C.')['id']
    return diferencia, {
        'modeloContable': MODELO_PRECANCELACION, 'bonificacionesInteres': bonificaciones,
        'cuentaId': cuenta_id, 'documentoId': tipo_id, 'lineas': lineas,
        'documentos': documentos, 'iccPrevioCentavos': icc_previo,
        'iccComplementarioCentavos': icc_complementario,
        'redondeoCentavos': redondeo,
        'configuracionInteres': config,
        'aplicacionesCredito': [
            {**d, 'etapa': 'pendiente', 'parcialId': None}
            for d in documentos if d['creditoCentavos']
        ],
        'fecha': fecha_operativa().isoformat(), 'vencimiento': cuota.vencimiento.isoformat(),
        'referencia': f'TECHO-PRE-{precancelacion.cobro_id}-{cuenta.credito.venta_odoo.cotizacion.solicitud_id}',
        'importeCentavos': precancelacion.monto_centavos, 'baseCentavos': base,
        'interesBonificadoCentavos': interes_bonificado,
    }


def guardar_aplicacion(ajuste, indice, **datos):
    aplicaciones = [dict(a) for a in ajuste.resumen['aplicacionesCredito']]
    aplicaciones[indice].update(datos)
    ajuste.resumen = {**ajuste.resumen, 'aplicacionesCredito': aplicaciones}


def verificar_aplicacion_credito(odoo, ajuste, indice):
    aplicacion = ajuste.resumen['aplicacionesCredito'][indice]
    parcial = unico(odoo.search_read('account.partial.reconcile', [
        ['debit_move_id', '=', aplicacion['debitoId']], ['credit_move_id', '=', ajuste.credito_id],
    ], ['amount', 'debit_amount_currency', 'credit_amount_currency'], limit=2),
        'No se encontró una única aplicación de la nota de precancelación. No se repitió.')
    if ((aplicacion['parcialId'] is not None and aplicacion['parcialId'] != parcial['id'])
            or any(centavos(parcial[c]) != aplicacion['creditoCentavos']
                   for c in ('amount', 'debit_amount_currency', 'credit_amount_currency'))):
        raise ErrorOdoo('La conciliación de precancelación no coincide con el importe previsto.', incierto=True)
    guardar_aplicacion(ajuste, indice, parcialId=parcial['id'], etapa='completa')


def verificar_credito(odoo, ajuste):
    aplicaciones = ajuste.resumen['aplicacionesCredito']
    if any(a['etapa'] != 'completa' for a in aplicaciones):
        raise ErrorOdoo('La nota de precancelación tiene aplicaciones pendientes.', incierto=True)
    parciales = odoo.search_read('account.partial.reconcile', [
        ['credit_move_id', '=', ajuste.credito_id],
    ], ['debit_move_id', 'amount', 'debit_amount_currency', 'credit_amount_currency'], limit=100)
    esperadas = sorted((a['parcialId'], a['debitoId'], a['creditoCentavos']) for a in aplicaciones)
    actuales = sorted((p['id'], relacion(p['debit_move_id']), centavos(p['amount'])) for p in parciales)
    if (len(parciales) == 100 or actuales != esperadas
            or sum(a['creditoCentavos'] for a in aplicaciones) != -ajuste.monto_centavos
            or any(centavos(p[c]) != centavos(p['amount'])
                   for p in parciales for c in ('debit_amount_currency', 'credit_amount_currency'))):
        raise ErrorOdoo('Las aplicaciones de la nota de precancelación cambiaron fuera de la app.', incierto=True)


def conciliar_precancelacion(odoo, cuenta, ajuste):
    from app.payment_sync import ejecutar_paso

    credito = unico(odoo.search_read('account.move.line', [
        ['move_id', '=', ajuste.factura_id], ['display_type', '=', 'payment_term'],
    ], ['account_id', 'amount_residual_currency'], limit=2), 'No se encontró la cartera de la nota.')
    cartera_id = cuenta.credito.venta_odoo.resumen['contabilidad']['carteraId']
    if relacion(credito['account_id']) != cartera_id:
        raise ErrorOdoo('La nota de precancelación no tiene la cuenta por cobrar esperada.')
    ajuste.credito_id = credito['id']
    if ajuste.etapa == 'desconciliando':
        verificar_desconciliacion(odoo, ajuste)
        ajuste.etapa = 'nota_publicada'
        ajuste.resumen = {**ajuste.resumen, 'autoConciliacionRevisada': True}
        db.session.commit()
    if not ajuste.resumen.get('autoConciliacionRevisada'):
        parciales = odoo.search_read('account.partial.reconcile', [
            ['credit_move_id', '=', credito['id']],
        ], ['debit_move_id', 'credit_move_id', 'amount', 'debit_amount_currency',
            'credit_amount_currency', 'create_uid', 'create_date'], limit=100)
        if parciales:
            ids = sorted({relacion(p['debit_move_id']) for p in parciales})
            debitos = odoo.search_read('account.move.line', [['id', 'in', ids]],
                                      ['move_id', 'account_id'], limit=len(ids) + 1)
            permitidos = {documento_id(cuenta, ajuste, a['concepto'])
                          for a in ajuste.resumen['aplicacionesCredito']}
            permitidos.add(cuenta.factura_id)
            nota = unico(odoo.search_read('account.move', [['id', '=', ajuste.factura_id]],
                                         ['write_uid']), 'No se encontró el autor de la nota.')
            inicio = ajuste.actualizado_at
            try:
                fechas = [datetime.fromisoformat(p['create_date']).replace(tzinfo=timezone.utc) for p in parciales]
            except (ValueError, TypeError):
                raise ErrorOdoo('No se pudo verificar la fecha de conciliación automática.')
            total = sum(centavos(p['amount']) for p in parciales)
            if (len(parciales) == 100 or {d['id'] for d in debitos} != set(ids)
                    or inicio is None or total > -ajuste.monto_centavos
                    or centavos_con_signo(credito['amount_residual_currency']) != ajuste.monto_centavos + total
                    or any(relacion(d['move_id']) not in permitidos
                           or relacion(d['account_id']) != cartera_id for d in debitos)
                    or any(relacion(p['create_uid']) != relacion(nota['write_uid'])
                           or relacion(p['credit_move_id']) != credito['id'] or centavos(p['amount']) <= 0
                           or any(centavos(p[c]) != centavos(p['amount'])
                                  for c in ('debit_amount_currency', 'credit_amount_currency')) for p in parciales)
                    or any(f < inicio.replace(tzinfo=timezone.utc, microsecond=0) for f in fechas)
                    or ajuste.resumen.get('conciliacionesAutomaticas')):
                raise ErrorOdoo('La nota tiene aplicaciones previas, de otro usuario o incompatibles. No se modificaron.')
            ajuste.resumen = {**ajuste.resumen, 'conciliacionesAutomaticas': [
                {'id': p['id'], 'debitoId': relacion(p['debit_move_id']),
                 'creditoId': credito['id'], 'montoCentavos': centavos(p['amount'])}
                for p in parciales
            ]}
            ejecutar_paso(cuenta, ajuste, 'desconciliando', 'nota_publicada', lambda: odoo.call(
                'account.partial.reconcile', 'unlink', {'ids': [p['id'] for p in parciales]},
            ), lambda: verificar_desconciliacion(odoo, ajuste))
        ajuste.resumen = {**ajuste.resumen, 'autoConciliacionRevisada': True}
        db.session.commit()
    for indice, aplicacion in enumerate(ajuste.resumen['aplicacionesCredito']):
        if aplicacion['etapa'] in ('completa', 'conciliando'):
            verificar_aplicacion_credito(odoo, ajuste, indice)
            ajuste.etapa = 'nota_publicada'
            db.session.commit()
            continue
        debito = unico(odoo.search_read('account.move.line', [
            ['move_id', '=', documento_id(cuenta, ajuste, aplicacion['concepto'])],
            ['display_type', '=', 'payment_term'], ['date_maturity', '=', ajuste.cuota.vencimiento.isoformat()],
        ], ['account_id', 'amount_residual_currency'], limit=2),
            'No se encontró el vencimiento para aplicar la nota de precancelación.')
        credito_actual = unico(odoo.search_read('account.move.line', [['id', '=', ajuste.credito_id]],
                                                ['amount_residual_currency']), 'No se encontró la cartera de la nota.')
        aplicado = sum(a['creditoCentavos'] for a in ajuste.resumen['aplicacionesCredito'] if a['etapa'] == 'completa')
        if (relacion(debito['account_id']) != cartera_id
                or centavos(debito['amount_residual_currency']) != aplicacion['inicialCentavos']
                or centavos_con_signo(credito_actual['amount_residual_currency']) != ajuste.monto_centavos + aplicado):
            raise ErrorOdoo('Los documentos tienen aplicaciones externas a la precancelación.')
        guardar_aplicacion(ajuste, indice, debitoId=debito['id'], etapa='conciliando')
        if indice == 0:
            ajuste.debito_id = debito['id']
        try:
            ejecutar_paso(cuenta, ajuste, 'conciliando', 'nota_publicada', lambda: odoo.call(
                'account.partial.reconcile', 'create', {'vals_list': [{
                    'debit_move_id': debito['id'], 'credit_move_id': ajuste.credito_id,
                    'amount': aplicacion['creditoCentavos'] / 100,
                    'debit_amount_currency': aplicacion['creditoCentavos'] / 100,
                    'credit_amount_currency': aplicacion['creditoCentavos'] / 100,
                }]},
            ), lambda: verificar_aplicacion_credito(odoo, ajuste, indice))
        except ErrorOdoo as error:
            if not error.incierto:
                guardar_aplicacion(ajuste, indice, etapa='pendiente')
                db.session.commit()
            raise
    verificar_credito(odoo, ajuste)
    ajuste.etapa = 'completa'
    db.session.commit()


def sincronizar_compensacion(odoo, cuenta, ajuste):
    from app.payment_sync import crear_asiento_interes, ejecutar_paso, verificar_asiento_interes

    config = {**ajuste.resumen['configuracionInteres'],
              'fecha': ajuste.resumen['fecha'], 'referencia': ajuste.resumen['referencia']}
    importe = ajuste.resumen['interesBonificadoCentavos']

    def verificar(publicado=False):
        asiento = verificar_asiento_interes(odoo, cuenta, config, importe, ajuste.factura_id, publicado)
        ajuste.factura_id, ajuste.factura_numero = asiento['id'], asiento['name']

    if ajuste.etapa == 'pendiente':
        ejecutar_paso(cuenta, ajuste, 'creando', 'borrador', lambda: crear_asiento_interes(
            odoo, cuenta, config, importe, f'Compensación ICC / intereses {ajuste.cuota.ref}',
        ), verificar)
    if ajuste.etapa == 'creando':
        verificar()
        ajuste.etapa = 'borrador'
        db.session.commit()
    if ajuste.etapa == 'publicando':
        verificar(True)
        ajuste.etapa = 'completa'
        db.session.commit()
    if ajuste.etapa == 'borrador':
        verificar()
        ejecutar_paso(cuenta, ajuste, 'publicando', 'completa', lambda: odoo.call(
            'account.move', 'action_post', {'ids': [ajuste.factura_id]},
        ), lambda: verificar(True))
    if ajuste.etapa != 'completa':
        raise ErrorOdoo('La compensación ICC / intereses tiene una etapa desconocida.', incierto=True)
    verificar(True)


def sincronizar_precancelacion(odoo, cuenta, cuota):
    from app.payment_sync import validar_modelo_saldo, verificar_factura_saldo

    if not habilitadas():
        raise ErrorOdoo('Los comprobantes de precancelación están bloqueados por configuración.')
    validar_modelo_saldo(cuenta)
    if cuenta.etapa != 'completa':
        raise ErrorOdoo('La factura debe estar publicada antes de documentar la precancelación.')
    verificar_factura_saldo(odoo, cuenta, configurada=True, publicada=True)
    if cuota.credito_id != cuenta.credito_id or cuota.precancelacion is None:
        raise ErrorOdoo('La precancelación no pertenece a este crédito.')
    if cuota.componente is None:
        raise ErrorOdoo('Falta el componente contractual de la cuota a precancelar.')
    intereses_vigentes(cuenta)
    fijado = (cuota.fijacion_icc.monto_fijado_centavos if cuota.fijacion_icc
              else cuota.componente.capital_centavos + cuota.componente.interes_centavos)
    if cuota.precancelacion.monto_original_centavos != fijado:
        raise ErrorOdoo('El importe de la cuota cambió respecto de la cotización registrada.')
    previo = db.session.get(AjusteICCOdoo, cuota.id)
    if previo is not None:
        if (cuota.fijacion_icc is None or previo.monto_centavos != cuota.fijacion_icc.monto_fijado_centavos
                - cuota.componente.capital_centavos - cuota.componente.interes_centavos):
            raise ErrorOdoo('La nota ICC previa no coincide con la fijación de la cuota.')
        if previo.etapa != 'completa' and not current_app.config.get('ODOO_NOTAS_ICC_HABILITADAS'):
            raise ErrorOdoo('La nota ICC previa está pendiente y su emisión está bloqueada por configuración.')
        sincronizar_ajuste(odoo, cuenta, previo)
    ajuste = db.session.get(AjustePrecancelacionOdoo, cuota.id)
    if ajuste is None:
        monto, resumen = preparar(odoo, cuenta, cuota)
        ajuste = AjustePrecancelacionOdoo(
            cuota_id=cuota.id, cobro_id=cuota.precancelacion.cobro_id,
            monto_centavos=monto, resumen=resumen,
        )
        db.session.add(ajuste)
        db.session.commit()
    if (ajuste.cobro_id != cuota.precancelacion.cobro_id
            or ajuste.resumen['importeCentavos'] != cuota.precancelacion.monto_centavos
            or ajuste.resumen['baseCentavos'] != cuota.componente.capital_centavos + cuota.componente.interes_centavos
            or cuota.monto_centavos != ajuste.resumen['importeCentavos'] or cuota.saldo):
        raise ErrorOdoo('La precancelación cambió después de iniciar el comprobante. Requiere revisión.')
    if ajuste.resumen['modeloContable'] == MODELO_PRECANCELACION and (
        ajuste.resumen['documentos'] != documentos_precancelacion(cuota)
        or ajuste.monto_centavos != cuota.precancelacion.monto_centavos
        - ajuste.resumen['baseCentavos'] - ajuste.resumen['iccPrevioCentavos']
        or ajuste.resumen['iccComplementarioCentavos']
        != ajuste.monto_centavos + ajuste.resumen['interesBonificadoCentavos']
    ):
        raise ErrorOdoo('El desglose ICC / intereses cambió después de iniciar el comprobante.')
    try:
        if ajuste.monto_centavos:
            if ajuste.etapa == 'pendiente' and odoo.search_read('account.move', [
                ['ref', '=ilike', '%' + ajuste.resumen['referencia']],
            ], ['name'], limit=1):
                raise ErrorOdoo('Ya existe una nota de precancelación. Requiere revisión; no se volvió a emitir.')
            sincronizar_ajuste(odoo, cuenta, ajuste)
        elif ajuste.resumen['interesBonificadoCentavos']:
            sincronizar_compensacion(odoo, cuenta, ajuste)
        else:
            ajuste.etapa = 'completa'
        ajuste.error = None
        db.session.commit()
        return ajuste
    except ErrorOdoo as error:
        ajuste.error = str(error)[:500]
        db.session.commit()
        raise
