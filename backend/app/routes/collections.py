from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit
from uuid import UUID

from flask import Blueprint, abort, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import select
from sqlalchemy.orm import joinedload, selectinload
from werkzeug.exceptions import HTTPException

from app.collections import (
    Cobro, CreditoCobranza, EntradaBitacora, ImputacionCobro, MedioCobro, fecha_operativa, fin_de_mes,
)
from app.models import User, db


cobranzas_bp = Blueprint('cobranzas', __name__, url_prefix='/api/cobranzas')
MEDIOS = ('transferencia', 'deposito', 'efectivo', 'mercadopago')


@cobranzas_bp.errorhandler(HTTPException)
def error_cobranza(error):
    return {'error': error.description}, error.code


def usuario_activo():
    usuario = db.session.get(User, int(get_jwt_identity()))
    if usuario is None or not usuario.activo or usuario.rol not in ('admin', 'ejecutivo'):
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


def cuota_dict(cuota, hoy):
    return {
        'ref': cuota.ref, 'vencimiento': cuota.vencimiento.isoformat(),
        'montoCentavos': cuota.monto_centavos, 'pagadoCentavos': cuota.pagado_centavos,
        'saldoCentavos': cuota.saldo, 'diasAtraso': max(0, (hoy - cuota.vencimiento).days) if cuota.saldo else 0,
    }


def credito_dict(credito, hoy):
    corte = fin_de_mes(hoy)
    impagas = [cuota for cuota in credito.cuotas if cuota.saldo > 0]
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
        'pendiente': cuota_dict(pendiente, hoy) if pendiente else None,
        'proximoVencimiento': primera.vencimiento.isoformat() if primera else None,
        'cuotasPagadas': len(credito.cuotas) - len(impagas),
        'cantidadCuotas': len(credito.cuotas),
        'saldoTotalCentavos': sum(cuota.saldo for cuota in impagas),
        'estado': estado,
    }


def resumen_cartera(creditos, hoy):
    mes = hoy.replace(day=1)
    meses = {}
    for _ in range(6):
        periodo = mes.isoformat()[:7]
        meses[periodo] = {'periodo': periodo, 'esperadoCentavos': 0, 'cobradoCentavos': 0}
        mes = (mes - timedelta(days=1)).replace(day=1)

    cuotas_en_mora = 0
    monto_en_mora = 0
    for credito in creditos:
        for cuota in credito.cuotas:
            periodo = meses.get(cuota.vencimiento.isoformat()[:7])
            if periodo is not None:
                periodo['esperadoCentavos'] += cuota.monto_centavos
                periodo['cobradoCentavos'] += cuota.pagado_centavos
            if cuota.saldo > 0 and (hoy - cuota.vencimiento).days > 30:
                cuotas_en_mora += 1
                monto_en_mora += cuota.saldo

    return {
        'serie': list(reversed(meses.values())),
        'cuotasEnMora': cuotas_en_mora,
        'montoEnMoraCentavos': monto_en_mora,
    }


def medio_dict(medio):
    return {'medio': medio.medio, 'montoCentavos': medio.monto_centavos, 'comprobanteUrl': medio.comprobante_url}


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
    }


@cobranzas_bp.get('')
@jwt_required()
def listar_cartera():
    usuario = usuario_activo()
    hoy = fecha_operativa()
    query = cartera(usuario).options(selectinload(CreditoCobranza.cuotas), joinedload(CreditoCobranza.ejecutivo))
    creditos = db.session.scalars(query.order_by(CreditoCobranza.familia, CreditoCobranza.id)).all()
    return {
        'periodo': hoy.isoformat()[:7], 'esAdmin': usuario.rol == 'admin',
        'creditos': [credito_dict(credito, hoy) for credito in creditos],
        'resumen': resumen_cartera(creditos, hoy),
    }


@cobranzas_bp.get('/<int:credito_id>')
@jwt_required()
def detalle_credito(credito_id):
    credito = credito_visible(usuario_activo(), credito_id)
    hoy = fecha_operativa()
    return {
        'credito': credito_dict(credito, hoy),
        'cuotas': [cuota_dict(cuota, hoy) for cuota in credito.cuotas],
        'cobros': cobros_del_credito(credito.id),
    }


@cobranzas_bp.get('/<int:credito_id>/cobros')
@jwt_required()
def historial_cobros(credito_id):
    credito_visible(usuario_activo(), credito_id)
    return {'cobros': cobros_del_credito(credito_id)}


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


def cobros_del_credito(credito_id):
    query = select(Cobro).filter_by(credito_id=credito_id).options(
        selectinload(Cobro.medios), selectinload(Cobro.imputaciones).joinedload(ImputacionCobro.cuota),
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
        normalizados.append({'medio': medio['medio'], 'montoCentavos': monto, 'comprobanteUrl': url})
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
        if existente.autor_id != usuario.id or existente.nota != nota or medios_originales != medios:
            abort(409, 'El identificador ya corresponde a otro cobro. Revisá el historial antes de reintentar.')
        return {'cobro': cobro_dict(existente)}, 200

    instante = datetime.now(timezone.utc)
    corte = fin_de_mes(fecha_operativa(instante))
    total = sum(m['montoCentavos'] for m in medios)
    remanente = total
    imputaciones = []
    for cuota in credito.cuotas:
        if cuota.vencimiento > corte or not remanente:
            break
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
    )
    db.session.add(cobro)
    db.session.flush()
    resultado = cobro_dict(cobro)
    db.session.commit()
    return {'cobro': resultado}, 201
