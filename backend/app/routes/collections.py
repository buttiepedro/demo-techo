from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit
from uuid import UUID

from flask import Blueprint, Response, abort, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import select
from sqlalchemy.orm import joinedload, selectinload
from werkzeug.exceptions import HTTPException

from app.collections import (
    ActivacionPunitorio, CambioResponsable, Cobro, ComponenteCuota, CreditoCobranza, CuotaCobranza, DecisionPunitorio, EntradaBitacora,
    ComprobanteCobro, ImputacionCobro, ImputacionPunitorio, MedioCobro, PlanFinanciero, Precancelacion, SeguimientoMora,
    fecha_operativa, fin_de_mes,
)
from app.finance import importe_precancelacion
from app.models import TasaPunitorio, User, db
from app.punitorios import ErrorPunitorio, calcular_punitorios
from app.odoo import ErrorOdoo
from app import payment_sync
from app.receipts import guardar_comprobante, numero_comprobante, renderizar_pdf


cobranzas_bp = Blueprint('cobranzas', __name__, url_prefix='/api/cobranzas')
MEDIOS = ('transferencia', 'deposito', 'efectivo', 'mercadopago')


@cobranzas_bp.errorhandler(HTTPException)
def error_cobranza(error):
    return {'error': error.description}, error.code


@cobranzas_bp.errorhandler(ErrorPunitorio)
def error_punitorio(error):
    return {'error': str(error)}, 409


@cobranzas_bp.errorhandler(ErrorOdoo)
def error_odoo(error):
    return {'error': str(error)}, 502


def usuario_activo():
    usuario = db.session.get(User, int(get_jwt_identity()))
    if usuario is None or not usuario.activo or usuario.rol not in ('admin', 'microcreditos'):
        abort(403, 'No tenés acceso a cobranzas.')
    return usuario


def cartera(usuario):
    query = select(CreditoCobranza)
    if usuario.rol != 'admin':
        query = query.where(CreditoCobranza.ejecutivo_id == usuario.id)
    return query


def credito_visible(usuario, credito_id, bloquear=False):
    query = cartera(usuario).where(CreditoCobranza.id == credito_id)
    if bloquear:
        # Los cobros adquieren este lock antes de leer y modificar saldos.
        query = query.with_for_update()
    credito = db.session.scalar(query)
    if credito is None:
        abort(404, 'Crédito no encontrado.')
    return credito


def importe_fijado(cuota):
    componente = cuota.componente
    return componente is None or componente.numero == 1 or cuota.fijacion_icc is not None or cuota.pagado_centavos > 0


def cuota_dict(cuota, hoy, punitorios):
    fijacion = cuota.fijacion_icc
    punitorio = punitorios.get(cuota.id)
    saldo_punitorio = punitorio['saldoCentavos'] if punitorio else 0
    return {
        'ref': cuota.ref, 'vencimiento': cuota.vencimiento.isoformat(),
        'montoCentavos': cuota.monto_centavos, 'pagadoCentavos': cuota.pagado_centavos,
        'saldoCentavos': cuota.saldo, 'saldoTotalCentavos': cuota.saldo + saldo_punitorio,
        'punitorios': punitorio,
        'diasAtraso': max(0, (hoy - cuota.vencimiento).days) if cuota.saldo + saldo_punitorio else 0,
        'importeFijado': importe_fijado(cuota),
        'precancelada': cuota.precancelacion is not None,
        'iccAplicado': {
            'periodo': fijacion.periodo, 'variacionPct': str(fijacion.variacion),
            'provisorio': fijacion.provisorio, 'fecha': fijacion.fijado_at.isoformat(),
        } if fijacion else None,
    }


def credito_dict(credito, hoy, punitorios):
    corte = fin_de_mes(hoy)
    impagas = [cuota for cuota in credito.cuotas if cuota.saldo + punitorios.get(cuota.id, {}).get('saldoCentavos', 0) > 0]
    primera = impagas[0] if impagas else None
    pendiente = primera if primera is not None and primera.vencimiento <= corte else None
    if not credito.cuotas:
        estado = 'sin_plan'
    elif not impagas:
        estado = 'finalizado'
    elif (hoy - impagas[0].vencimiento).days > 30:
        estado = 'mora'
    elif impagas[0].ref.startswith('A-'):
        estado = 'adelanto'
    else:
        estado = 'en_curso'
    return {
        'id': credito.id, 'familia': credito.familia, 'diaVencimiento': credito.dia_vencimiento,
        'telefono': credito.telefono, 'barrio': credito.barrio,
        'ejecutivo': {'id': credito.ejecutivo_id, 'nombre': credito.ejecutivo.nombre},
        'pendiente': cuota_dict(pendiente, hoy, punitorios) if pendiente else None,
        'proximoVencimiento': primera.vencimiento.isoformat() if primera else None,
        'cuotasPagadas': len(credito.cuotas) - len(impagas),
        'cantidadCuotas': len(credito.cuotas),
        'saldoTotalCentavos': sum(cuota.saldo + punitorios.get(cuota.id, {}).get('saldoCentavos', 0) for cuota in impagas),
        'tieneCuotasSinICC': any(not importe_fijado(cuota) for cuota in impagas),
        'estado': estado,
        'vinculadoOdoo': credito.venta_odoo is not None,
    }


def resumen_cartera(creditos, hoy, punitorios_por_credito):
    mes = hoy.replace(day=1)
    meses = {}
    for _ in range(6):
        periodo = mes.isoformat()[:7]
        meses[periodo] = {'periodo': periodo, 'esperadoCentavos': 0, 'cobradoCentavos': 0}
        mes = (mes - timedelta(days=1)).replace(day=1)

    cuotas_en_mora = 0
    monto_en_mora = 0
    for credito in creditos:
        punitorios = punitorios_por_credito[credito.id]
        for cuota in credito.cuotas:
            periodo = meses.get(cuota.vencimiento.isoformat()[:7])
            if periodo is not None:
                periodo['esperadoCentavos'] += cuota.monto_centavos
                periodo['cobradoCentavos'] += cuota.pagado_centavos
            saldo = cuota.saldo + punitorios.get(cuota.id, {}).get('saldoCentavos', 0)
            if saldo > 0 and (hoy - cuota.vencimiento).days > 30:
                cuotas_en_mora += 1
                monto_en_mora += saldo

    return {
        'serie': list(reversed(meses.values())),
        'cuotasEnMora': cuotas_en_mora,
        'montoEnMoraCentavos': monto_en_mora,
    }


def medio_dict(medio):
    resultado = {'medio': medio.medio, 'montoCentavos': medio.monto_centavos, 'comprobanteUrl': medio.comprobante_url}
    if medio.envio_odoo is not None:
        resultado['diarioOdooId'] = medio.envio_odoo.diario_id
    return resultado


def cobro_dict(cobro):
    fecha = cobro.creado_at
    return {
        'id': cobro.id, 'autor': {'id': cobro.autor_id, 'nombre': cobro.autor_nombre},
        'fecha': (fecha if fecha.tzinfo else fecha.replace(tzinfo=timezone.utc)).isoformat(),
        'nota': cobro.nota, 'totalCentavos': cobro.total_centavos,
        'saldoFavorCentavos': cobro.saldo_favor_centavos, 'medios': [medio_dict(m) for m in cobro.medios],
        'imputaciones': [
            {'cuotaRef': i.cuota.ref, 'montoCentavos': i.monto_centavos} for i in cobro.imputaciones
        ],
        'imputacionesPunitorio': [
            {'cuotaRef': i.cuota.ref, 'montoCentavos': i.monto_centavos} for i in cobro.imputaciones_punitorio
        ],
        'precancelacion': cotizacion_guardada(cobro.precancelacion) if cobro.precancelacion else None,
        'comprobante': {'numero': numero_comprobante(cobro.id)} if cobro.comprobante else None,
        'odoo': payment_sync.estado_cobro(cobro),
    }


@cobranzas_bp.get('')
@jwt_required()
def listar_cartera():
    usuario = usuario_activo()
    hoy = fecha_operativa()
    query = cartera(usuario).options(selectinload(CreditoCobranza.cuotas), joinedload(CreditoCobranza.ejecutivo))
    creditos = db.session.scalars(query.order_by(CreditoCobranza.familia, CreditoCobranza.id)).all()
    punitorios = {credito.id: calcular_punitorios(credito, hoy) for credito in creditos}
    return {
        'periodo': hoy.isoformat()[:7], 'esAdmin': usuario.rol == 'admin',
        'creditos': [credito_dict(credito, hoy, punitorios[credito.id]) for credito in creditos],
        'resumen': resumen_cartera(creditos, hoy, punitorios),
    }


@cobranzas_bp.get('/<int:credito_id>')
@jwt_required()
def detalle_credito(credito_id):
    from app.icc_store import vista_previa

    credito = credito_visible(usuario_activo(), credito_id)
    plan = db.session.scalar(
        select(PlanFinanciero).filter_by(credito_id=credito.id).options(
            selectinload(PlanFinanciero.componentes).joinedload(ComponenteCuota.cuota),
        )
    )
    hoy = fecha_operativa()
    punitorios = calcular_punitorios(credito, hoy)
    return {
        'credito': credito_dict(credito, hoy, punitorios),
        'cambiosResponsable': [
            {
                'id': cambio.id,
                'anterior': {'id': cambio.anterior_id, 'nombre': cambio.anterior_nombre},
                'nuevo': {'id': cambio.nuevo_id, 'nombre': cambio.nuevo_nombre},
                'autor': {'id': cambio.autor_id, 'nombre': cambio.autor_nombre},
                'fecha': fecha_auditoria(cambio.creado_at),
            }
            for cambio in db.session.scalars(
                select(CambioResponsable).filter_by(credito_id=credito.id).order_by(CambioResponsable.id.desc())
            )
        ],
        'cuotas': [cuota_dict(cuota, hoy, punitorios) for cuota in credito.cuotas],
        'cobros': cobros_del_credito(credito.id),
        'vistaPreviaICC': vista_previa(credito, plan) if plan is not None else None,
        'integracionOdoo': payment_sync.estado_credito(credito),
        'planFinanciero': {
            'capitalCentavos': plan.capital_centavos,
            'tasaAnualEfectivaPct': str(plan.tasa_anual * 100),
            'plazo': plan.plazo,
            'version': plan.version,
            'interesTotalCentavos': sum(c.interes_centavos for c in plan.componentes),
            'totalBaseCentavos': sum(c.capital_centavos + c.interes_centavos for c in plan.componentes),
            'cuotas': [
                {'ref': c.cuota.ref, 'capitalCentavos': c.capital_centavos, 'interesCentavos': c.interes_centavos}
                for c in plan.componentes
            ],
        } if plan is not None else None,
    }


@cobranzas_bp.put('/<int:credito_id>/responsable')
@jwt_required()
def reasignar_responsable(credito_id):
    usuario = usuario_activo()
    if usuario.rol != 'admin':
        abort(403, 'Solo un administrador puede cambiar el responsable.')
    datos = request.get_json(silent=True)
    if (not isinstance(datos, dict) or set(datos) != {'responsableId', 'responsableAnteriorId'}
            or type(datos['responsableId']) is not int or datos['responsableId'] < 1
            or type(datos['responsableAnteriorId']) is not int or datos['responsableAnteriorId'] < 1):
        abort(400, 'Seleccioná un responsable válido de Microcreditos.')
    credito = credito_visible(usuario, credito_id, bloquear=True)
    responsable = db.session.scalar(select(User).where(User.id == datos['responsableId']).with_for_update())
    if responsable is None or not responsable.activo or responsable.rol != 'microcreditos':
        abort(400, 'Seleccioná un responsable activo de Microcreditos.')
    if credito.ejecutivo_id == datos['responsableId']:
        return {'responsable': {'id': credito.ejecutivo_id, 'nombre': credito.ejecutivo.nombre}}
    if credito.ejecutivo_id != datos['responsableAnteriorId']:
        abort(409, 'El responsable cambió. Actualizá el proyecto antes de volver a asignarlo.')
    db.session.add(CambioResponsable(
        credito_id=credito.id, anterior_id=credito.ejecutivo_id, anterior_nombre=credito.ejecutivo.nombre,
        nuevo_id=responsable.id, nuevo_nombre=responsable.nombre,
        autor_id=usuario.id, autor_nombre=usuario.nombre, creado_at=datetime.now(timezone.utc),
    ))
    credito.ejecutivo = responsable
    db.session.commit()
    return {'responsable': {'id': responsable.id, 'nombre': responsable.nombre}}


@cobranzas_bp.get('/<int:credito_id>/odoo/diarios')
@jwt_required()
def diarios_odoo(credito_id):
    credito = credito_visible(usuario_activo(), credito_id)
    return {'diarios': payment_sync.listar_diarios(credito)}


@cobranzas_bp.post('/<int:credito_id>/odoo/sincronizar')
@jwt_required()
def sincronizar_odoo(credito_id):
    credito = credito_visible(usuario_activo(), credito_id)
    correcto = payment_sync.sincronizar_credito(credito)
    estado = payment_sync.estado_credito(credito)
    if not correcto:
        return {'error': estado['error'] or 'La sincronización sigue pendiente.', 'integracionOdoo': estado}, 502
    return {'integracionOdoo': estado}


@cobranzas_bp.get('/<int:credito_id>/cobros')
@jwt_required()
def historial_cobros(credito_id):
    credito_visible(usuario_activo(), credito_id)
    return {'cobros': cobros_del_credito(credito_id)}


@cobranzas_bp.get('/<int:credito_id>/cobros/<int:cobro_id>/comprobante')
@jwt_required()
def descargar_comprobante(credito_id, cobro_id):
    credito_visible(usuario_activo(), credito_id)
    comprobante = db.session.scalar(
        select(ComprobanteCobro).join(Cobro, ComprobanteCobro.cobro_id == Cobro.id)
        .where(Cobro.credito_id == credito_id, Cobro.id == cobro_id)
    )
    if comprobante is None:
        abort(404, 'Este cobro no tiene un comprobante generado por la app.')
    return Response(renderizar_pdf(comprobante.datos), mimetype='application/pdf', headers={
        'Content-Disposition': f'attachment; filename="comprobante-{numero_comprobante(cobro_id)}.pdf"',
        'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff',
    })


def entrada_dict(entrada):
    fecha = entrada.creado_at
    return {
        'id': entrada.id, 'tipo': entrada.tipo, 'texto': entrada.texto,
        'autor': {'id': entrada.autor_id, 'nombre': entrada.autor_nombre},
        'fecha': (fecha if fecha.tzinfo else fecha.replace(tzinfo=timezone.utc)).isoformat(),
        'fechaPrometida': entrada.fecha_prometida.isoformat() if entrada.fecha_prometida else None,
    }


@cobranzas_bp.get('/<int:credito_id>/bitacora')
@jwt_required()
def listar_bitacora(credito_id):
    credito = credito_visible(usuario_activo(), credito_id)
    query = select(EntradaBitacora).filter_by(credito_id=credito.id).order_by(EntradaBitacora.id.desc())
    return {'entradas': [entrada_dict(entrada) for entrada in db.session.scalars(query)]}


@cobranzas_bp.post('/<int:credito_id>/bitacora')
@jwt_required()
def registrar_entrada(credito_id):
    usuario = usuario_activo()
    credito = credito_visible(usuario, credito_id)
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        abort(400, 'La entrada de bitácora no es válida.')

    tipo = datos.get('tipo')
    if tipo not in ('nota', 'promesa'):
        abort(400, 'Seleccioná nota o promesa de pago.')
    texto = datos.get('texto')
    if not isinstance(texto, str) or not texto.strip() or len(texto.strip()) > 1000 or '\0' in texto:
        abort(400, 'Ingresá un texto de 1 a 1000 caracteres.')

    fecha_prometida = None
    fecha = datos.get('fechaPrometida')
    if tipo == 'promesa':
        try:
            fecha_prometida = date.fromisoformat(fecha) if isinstance(fecha, str) else None
        except ValueError:
            abort(400, 'Ingresá una fecha válida para la promesa de pago.')
        if fecha_prometida is None or fecha_prometida.isoformat() != fecha:
            abort(400, 'Ingresá una fecha válida para la promesa de pago.')
    elif fecha is not None:
        abort(400, 'La fecha prometida solo corresponde a una promesa de pago.')

    entrada = EntradaBitacora(
        credito_id=credito.id, tipo=tipo, texto=texto.strip(), fecha_prometida=fecha_prometida,
        autor_id=usuario.id, autor_nombre=usuario.nombre, creado_at=datetime.now(timezone.utc),
    )
    db.session.add(entrada)
    db.session.commit()
    return {'entrada': entrada_dict(entrada)}, 201


def fecha_auditoria(fecha):
    return (fecha if fecha.tzinfo else fecha.replace(tzinfo=timezone.utc)).isoformat()


def detalle_seguimiento(datos):
    detalle = datos.get('detalle')
    if not isinstance(detalle, str) or not detalle.strip() or len(detalle.strip()) > 1000 or '\0' in detalle:
        abort(400, 'Ingresá un motivo de 1 a 1000 caracteres.')
    return detalle.strip()


def seguimiento_dict(evento):
    return {
        'estado': evento.estado, 'detalle': evento.detalle,
        'autor': {'id': evento.autor_id, 'nombre': evento.autor_nombre},
        'fecha': fecha_auditoria(evento.creado_at),
    }


def decision_dict(evento):
    activacion = db.session.get(ActivacionPunitorio, evento.id)
    return {
        'cuotaRef': evento.cuota.ref, 'habilitado': evento.habilitado, 'detalle': evento.detalle,
        'autor': {'id': evento.autor_id, 'nombre': evento.autor_nombre},
        'fecha': fecha_auditoria(evento.creado_at),
        'tasaAnualPct': str(activacion.tasa_anual_pct) if activacion else None,
    }


@cobranzas_bp.get('/<int:credito_id>/seguimiento-mora')
@jwt_required()
def obtener_seguimiento_mora(credito_id):
    credito_visible(usuario_activo(), credito_id)
    seguimientos = db.session.scalars(
        select(SeguimientoMora).filter_by(credito_id=credito_id).order_by(SeguimientoMora.id.desc())
    ).all()
    decisiones = db.session.scalars(
        select(DecisionPunitorio).join(CuotaCobranza).where(CuotaCobranza.credito_id == credito_id)
        .options(joinedload(DecisionPunitorio.cuota)).order_by(DecisionPunitorio.id.desc())
    ).all()
    estados = {}
    for decision in decisiones:
        estados.setdefault(decision.cuota.ref, decision.habilitado)
    return {
        'estado': seguimientos[0].estado if seguimientos else 'sin_seguimiento',
        'historial': [seguimiento_dict(evento) for evento in seguimientos],
        'punitorios': estados,
        'historialPunitorios': [decision_dict(evento) for evento in decisiones],
    }


@cobranzas_bp.post('/<int:credito_id>/seguimiento-mora')
@jwt_required()
def registrar_seguimiento_mora(credito_id):
    usuario = usuario_activo()
    credito = credito_visible(usuario, credito_id, bloquear=True)
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        abort(400, 'El seguimiento debe enviarse como JSON.')
    estado = datos.get('estado')
    if estado not in ('sin_contacto', 'en_contacto', 'negociacion', 'incumplimiento'):
        abort(400, 'Seleccioná un estado de seguimiento válido.')
    detalle = detalle_seguimiento(datos)
    anterior = db.session.scalar(
        select(SeguimientoMora).filter_by(credito_id=credito.id).order_by(SeguimientoMora.id.desc()).limit(1)
    )
    estado_actual = anterior.estado if anterior else 'sin_seguimiento'
    if datos.get('estadoAnterior') != estado_actual:
        abort(409, 'El seguimiento cambió. Actualizá la ficha antes de guardar.')
    evento = SeguimientoMora(
        credito_id=credito.id, estado=estado, detalle=detalle, autor_id=usuario.id,
        autor_nombre=usuario.nombre, creado_at=datetime.now(timezone.utc),
    )
    db.session.add(evento)
    db.session.flush()
    resultado = seguimiento_dict(evento)
    db.session.commit()
    return {'seguimiento': resultado}, 201


@cobranzas_bp.post('/<int:credito_id>/cuotas/<string:ref>/punitorios')
@jwt_required()
def registrar_decision_punitorio(credito_id, ref):
    usuario = usuario_activo()
    credito = credito_visible(usuario, credito_id, bloquear=True)
    cuota = next((cuota for cuota in credito.cuotas if cuota.ref == ref), None)
    if cuota is None:
        abort(404, 'Cuota no encontrada.')
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict) or type(datos.get('habilitado')) is not bool or type(datos.get('estadoAnterior')) is not bool:
        abort(400, 'La decisión sobre punitorios no es válida.')
    if cuota.ref.startswith('A-') and datos['habilitado']:
        abort(409, 'El anticipo no admite punitorios; solo aplican a cuotas financiadas.')
    detalle = detalle_seguimiento(datos)
    anterior = db.session.scalar(
        select(DecisionPunitorio).filter_by(cuota_id=cuota.id).order_by(DecisionPunitorio.id.desc()).limit(1)
    )
    estado_actual = anterior.habilitado if anterior else False
    if datos['estadoAnterior'] != estado_actual:
        abort(409, 'La decisión cambió. Actualizá la ficha antes de guardar.')
    requiere_confirmacion = anterior is not None and anterior.habilitado and db.session.get(ActivacionPunitorio, anterior.id) is None
    if datos['habilitado'] == estado_actual and not (datos['habilitado'] and requiere_confirmacion):
        abort(409, 'La cuota ya tiene ese estado de punitorios.')
    if datos['habilitado'] and cuota.saldo <= 0:
        abort(409, 'Solo se pueden habilitar punitorios para cuotas con saldo pendiente.')
    instante = datetime.now(timezone.utc)
    hoy = fecha_operativa(instante)
    tasa = None
    if datos['habilitado']:
        if cuota.vencimiento < hoy and not importe_fijado(cuota):
            abort(409, 'No se pueden habilitar punitorios: falta fijar el importe de la cuota con ICC.')
        tasa = db.session.scalar(
            select(TasaPunitorio).where(TasaPunitorio.vigencia_desde <= hoy)
            .order_by(TasaPunitorio.vigencia_desde.desc(), TasaPunitorio.id.desc()).limit(1)
        )
        if tasa is None:
            abort(409, 'No hay una tasa de punitorios vigente. Cargala en Índices ICC antes de habilitarlos.')
    calcular_punitorios(credito, hoy)
    evento = DecisionPunitorio(
        cuota=cuota, habilitado=datos['habilitado'], detalle=detalle, autor_id=usuario.id,
        autor_nombre=usuario.nombre, creado_at=instante,
    )
    db.session.add(evento)
    db.session.flush()
    if tasa is not None:
        db.session.add(ActivacionPunitorio(
            decision_id=evento.id, tasa_id=tasa.id, tasa_anual_pct=tasa.tasa_anual_pct,
        ))
        db.session.flush()
    resultado = decision_dict(evento)
    db.session.commit()
    return {'decision': resultado}, 201


def cobros_del_credito(credito_id):
    query = select(Cobro).filter_by(credito_id=credito_id).options(
        selectinload(Cobro.medios), selectinload(Cobro.imputaciones).joinedload(ImputacionCobro.cuota),
        selectinload(Cobro.imputaciones_punitorio).joinedload(ImputacionPunitorio.cuota),
    ).order_by(Cobro.id.desc())
    return [cobro_dict(c) for c in db.session.scalars(query)]


def validar_cobro(datos):
    if not isinstance(datos, dict):
        abort(400, 'El cobro debe enviarse como JSON.')
    try:
        solicitud_id = str(UUID(datos.get('solicitudId', '')))
    except (ValueError, TypeError, AttributeError):
        abort(400, 'Identificador de solicitud inválido.')
    nota = datos.get('nota', '')
    if not isinstance(nota, str) or len(nota) > 500 or '\x00' in nota:
        abort(400, 'Ingresá una nota válida de hasta 500 caracteres.')
    medios = datos.get('medios')
    if not isinstance(medios, list) or not 1 <= len(medios) <= 10:
        abort(400, 'Ingresá entre 1 y 10 medios de pago.')
    normalizados = []
    for medio in medios:
        if not isinstance(medio, dict) or medio.get('medio') not in MEDIOS:
            abort(400, 'Medio de pago inválido.')
        monto = medio.get('montoCentavos')
        if type(monto) is not int or not 1 <= monto <= 999_999_999_999:
            abort(400, 'Cada medio requiere un importe válido en centavos.')
        url = medio.get('comprobanteUrl', '')
        if not isinstance(url, str) or len(url) > 2048 or any(c.isspace() or ord(c) < 32 or c == '\\' for c in url):
            abort(400, 'El comprobante debe ser un enlace HTTP o HTTPS válido.')
        if url:
            try:
                enlace = urlsplit(url)
                if enlace.scheme not in ('https', 'http') or not enlace.hostname or '@' in enlace.netloc:
                    abort(400, 'El comprobante debe ser un enlace HTTP o HTTPS válido.')
                _ = enlace.port
            except ValueError:
                abort(400, 'El comprobante debe ser un enlace HTTP o HTTPS válido.')
        normalizado = {'medio': medio['medio'], 'montoCentavos': monto, 'comprobanteUrl': url}
        if 'diarioOdooId' in medio:
            if type(medio['diarioOdooId']) is not int or medio['diarioOdooId'] < 1:
                abort(400, 'La cuenta de destino Odoo no es válida.')
            normalizado['diarioOdooId'] = medio['diarioOdooId']
        normalizados.append(normalizado)
    return solicitud_id, nota.strip(), normalizados


@cobranzas_bp.post('/<int:credito_id>/cobros')
@jwt_required()
def registrar_cobro(credito_id):
    usuario = usuario_activo()
    solicitud_id, nota, medios = validar_cobro(request.get_json(silent=True))
    credito = credito_visible(usuario, credito_id, bloquear=True)
    existente = db.session.scalar(select(Cobro).filter_by(credito_id=credito.id, solicitud_id=solicitud_id))
    if existente:
        medios_originales = [medio_dict(m) for m in existente.medios]
        if existente.precancelacion or existente.autor_id != usuario.id or existente.nota != nota or medios_originales != medios:
            abort(409, 'El identificador ya corresponde a otro cobro. Revisá el historial antes de reintentar.')
        return {'cobro': cobro_dict(existente)}, 200

    diarios = payment_sync.validar_destinos(credito, medios)
    instante = datetime.now(timezone.utc)
    hoy = fecha_operativa(instante)
    corte = fin_de_mes(hoy)
    punitorios = calcular_punitorios(credito, hoy)
    total = sum(m['montoCentavos'] for m in medios)
    remanente = total
    imputaciones = []
    imputaciones_punitorio = []
    for cuota in credito.cuotas:
        if cuota.vencimiento > corte or not remanente:
            break
        if cuota.saldo and not importe_fijado(cuota):
            abort(409, f'No se puede imputar a {cuota.ref}: falta fijar su importe con el ICC correspondiente.')
        interes = min(punitorios.get(cuota.id, {}).get('saldoCentavos', 0), remanente)
        if interes:
            remanente -= interes
            imputaciones_punitorio.append(ImputacionPunitorio(cuota=cuota, monto_centavos=interes))
        importe = min(cuota.saldo, remanente)
        if importe:
            cuota.pagado_centavos += importe
            remanente -= importe
            imputaciones.append(ImputacionCobro(cuota=cuota, monto_centavos=importe))

    cobro = Cobro(
        credito_id=credito.id, solicitud_id=solicitud_id, autor_id=usuario.id, autor_nombre=usuario.nombre,
        creado_at=instante, nota=nota, total_centavos=total, saldo_favor_centavos=remanente,
        medios=[
            MedioCobro(medio=m['medio'], monto_centavos=m['montoCentavos'], comprobante_url=m['comprobanteUrl'])
            for m in medios
        ],
        imputaciones=imputaciones,
        imputaciones_punitorio=imputaciones_punitorio,
    )
    db.session.add(cobro)
    db.session.flush()
    guardar_comprobante(cobro, credito, punitorios)
    payment_sync.encolar(cobro, medios, diarios)
    db.session.commit()
    if diarios is not None:
        payment_sync.sincronizar_credito(credito, automatico=True)
    return {'cobro': cobro_dict(cobro)}, 201


def cotizacion_guardada(precancelacion):
    return {
        'fecha': precancelacion.fecha_cotizacion.isoformat(),
        'cuotaActualRef': precancelacion.cuota_actual.ref,
        'cuotaDestinoRef': precancelacion.cuota.ref,
        'vencimientoDestino': precancelacion.cuota.vencimiento.isoformat(),
        'cuotaActualCentavos': precancelacion.cuota_actual_centavos,
        'montoOriginalCentavos': precancelacion.monto_original_centavos,
        'tasaAnualPct': str(precancelacion.tasa_anual * 100),
        'cuotasPendientes': precancelacion.cuotas_pendientes,
        'montoCentavos': precancelacion.monto_centavos,
        'ahorroCentavos': precancelacion.ahorro_centavos,
    }


def cotizar_precancelacion(credito, hoy):
    plan = db.session.scalar(select(PlanFinanciero).filter_by(credito_id=credito.id))
    if plan is None:
        abort(409, 'Este crédito no tiene un plan financiero con tasa contractual.')
    actuales = [
        c for c in credito.cuotas
        if c.componente is not None and c.vencimiento.replace(day=1) == hoy.replace(day=1)
    ]
    if len(actuales) != 1:
        abort(409, 'El plan debe tener una única cuota correspondiente al mes actual.')
    actual = actuales[0]
    if actual.componente is None or (actual.componente.numero != 1 and actual.fijacion_icc is None):
        abort(409, 'Falta fijar el importe de la cuota actual con su ICC.')
    punitorios = calcular_punitorios(credito, hoy)
    if any(c.saldo or punitorios.get(c.id, {}).get('saldoCentavos', 0) for c in credito.cuotas if c.vencimiento <= fin_de_mes(hoy)):
        abort(409, 'Debés pagar la cuota del mes y todas las anteriores, incluidos sus punitorios.')
    futuras = [c for c in credito.cuotas if c.vencimiento > fin_de_mes(hoy) and c.saldo > 0]
    if not futuras:
        abort(409, 'No hay cuotas futuras pendientes para precancelar.')
    if any(c.pagado_centavos > 0 for c in futuras):
        abort(409, 'No se puede precancelar mientras haya cuotas futuras parcialmente pagadas.')
    mes_actual = hoy.year * 12 + hoy.month
    if any(c.vencimiento.year * 12 + c.vencimiento.month != mes_actual + i for i, c in enumerate(futuras, 1)):
        abort(409, 'Las cuotas futuras pendientes no son consecutivas. Revisá el plan antes de precancelar.')
    destino = futuras[-1]
    if any(punitorios.get(c.id, {}).get('saldoCentavos', 0) for c in futuras):
        abort(409, 'No se puede precancelar mientras haya punitorios pendientes en cuotas futuras.')
    monto = importe_precancelacion(actual.monto_centavos, plan.tasa_anual, len(futuras))
    if not 0 < monto <= 999_999_999_999:
        abort(409, 'El importe calculado para la precancelación no es válido.')
    return {
        'fecha': hoy.isoformat(), 'cuotaActualRef': actual.ref,
        'cuotaDestinoRef': destino.ref, 'vencimientoDestino': destino.vencimiento.isoformat(),
        'cuotaActualCentavos': actual.monto_centavos, 'montoOriginalCentavos': destino.monto_centavos,
        'tasaAnualPct': str(plan.tasa_anual * 100), 'cuotasPendientes': len(futuras),
        'montoCentavos': monto, 'ahorroCentavos': actual.monto_centavos - monto,
    }, actual, destino, plan


@cobranzas_bp.get('/<int:credito_id>/precancelacion')
@jwt_required()
def vista_precancelacion(credito_id):
    credito = credito_visible(usuario_activo(), credito_id)
    cotizacion, _, _, _ = cotizar_precancelacion(credito, fecha_operativa())
    return {'cotizacion': cotizacion}


@cobranzas_bp.post('/<int:credito_id>/precancelacion')
@jwt_required()
def registrar_precancelacion(credito_id):
    usuario = usuario_activo()
    datos = request.get_json(silent=True)
    solicitud_id, nota, medios = validar_cobro(datos)
    cotizacion_solicitada = datos.get('cotizacion')
    if not isinstance(cotizacion_solicitada, dict):
        abort(400, 'Debés enviar la cotización de la precancelación.')
    with payment_sync.exclusion_credito(credito_id) as libre:
        if not libre:
            abort(409, 'La sincronización de este crédito sigue en curso.')
        cobro, credito, diarios, creada = guardar_precancelacion(
            usuario, credito_id, solicitud_id, nota, medios, cotizacion_solicitada,
        )
    if creada and diarios is not None:
        payment_sync.sincronizar_credito(credito, automatico=True)
    return {'cobro': cobro_dict(cobro)}, 201 if creada else 200


def guardar_precancelacion(usuario, credito_id, solicitud_id, nota, medios, cotizacion_solicitada):
    credito = credito_visible(usuario, credito_id, bloquear=True)
    existente = db.session.scalar(select(Cobro).filter_by(credito_id=credito.id, solicitud_id=solicitud_id))
    if existente:
        if (existente.precancelacion is None or existente.autor_id != usuario.id or existente.nota != nota
                or [medio_dict(m) for m in existente.medios] != medios
                or cotizacion_guardada(existente.precancelacion) != cotizacion_solicitada):
            abort(409, 'El identificador ya corresponde a otro cobro. Revisá el historial antes de reintentar.')
        return existente, credito, None, False

    diarios = payment_sync.validar_destinos(credito, medios)
    instante = datetime.now(timezone.utc)
    cotizacion, actual, destino, plan = cotizar_precancelacion(credito, fecha_operativa(instante))
    if cotizacion != cotizacion_solicitada:
        abort(409, 'La cotización cambió. Revisá el historial y volvé a calcular antes de confirmar.')
    if sum(m['montoCentavos'] for m in medios) != cotizacion['montoCentavos']:
        abort(400, 'Los medios de pago deben sumar exactamente el importe de la precancelación.')
    destino.monto_centavos = cotizacion['montoCentavos']
    destino.pagado_centavos = cotizacion['montoCentavos']
    cobro = Cobro(
        credito_id=credito.id, solicitud_id=solicitud_id, autor_id=usuario.id, autor_nombre=usuario.nombre,
        creado_at=instante, nota=nota, total_centavos=cotizacion['montoCentavos'], saldo_favor_centavos=0,
        medios=[MedioCobro(medio=m['medio'], monto_centavos=m['montoCentavos'], comprobante_url=m['comprobanteUrl']) for m in medios],
        imputaciones=[ImputacionCobro(cuota=destino, monto_centavos=cotizacion['montoCentavos'])],
        precancelacion=Precancelacion(
            cuota=destino, cuota_actual=actual, fecha_cotizacion=fecha_operativa(instante),
            cuota_actual_centavos=actual.monto_centavos, monto_original_centavos=cotizacion['montoOriginalCentavos'],
            tasa_anual=plan.tasa_anual, cuotas_pendientes=cotizacion['cuotasPendientes'],
            monto_centavos=cotizacion['montoCentavos'], ahorro_centavos=cotizacion['ahorroCentavos'],
        ),
    )
    db.session.add(cobro)
    db.session.flush()
    guardar_comprobante(cobro, credito, {})
    payment_sync.encolar(cobro, medios, diarios)
    db.session.commit()
    return cobro, credito, diarios, True
