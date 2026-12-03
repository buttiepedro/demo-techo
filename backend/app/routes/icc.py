import re
from datetime import date, datetime, timezone
from decimal import Decimal
from math import isfinite
from flask import Blueprint, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import select

from app.collections import fecha_operativa
from app.models import TasaPunitorio, User, db


icc_bp = Blueprint('icc', __name__, url_prefix='/api/icc')
SERIE = {
    'indicador': 'ICC',
    'codigo_apertura': '0',
    'clasificador': 'ICC 93',
    'nivel': 'Nivel general',
    'region': 'GBA',
    'tipo_de_indicador': 'v_m',
    'unidad_de_medida': 'Porcentaje',
}


def extraer_variaciones(filas: object, anio: int) -> list[dict]:
    if not isinstance(filas, list):
        raise ValueError('Respuesta ICC sin lista de filas')
    por_periodo = {}
    for fila in filas:
        if not isinstance(fila, dict):
            raise ValueError('Fila ICC inválida')
        if not all(fila.get(campo) == valor for campo, valor in SERIE.items()):
            continue
        periodo = fila.get('periodo')
        if not isinstance(periodo, str) or not re.fullmatch(rf'{anio}(0[1-9]|1[0-2])', periodo):
            raise ValueError('Período ICC inválido')
        if fila.get('anio') != anio or fila.get('mes') != int(periodo[-2:]):
            raise ValueError('Período ICC inconsistente')
        valor = fila.get('valor')
        if valor is None:
            continue
        if type(valor) not in (int, float) or not isfinite(valor) or not -100 < valor < 10_000_000_000:
            raise ValueError('Variación mensual ICC inválida')
        observacion = fila.get('observaciones')
        if observacion is not None and not isinstance(observacion, str):
            raise ValueError('Observación ICC inválida')
        observacion = observacion.strip() if observacion else ''
        clave = f'{periodo[:4]}-{periodo[4:]}'
        indice = {
            'periodo': clave,
            'variacionPct': valor,
            'estado': (
                'provisorio' if re.search(r'provisori[oa]|provisional', observacion, re.IGNORECASE)
                else 'observado' if observacion else 'sin_marca'
            ),
            'observaciones': observacion or None,
        }
        if clave in por_periodo and por_periodo[clave] != indice:
            raise ValueError('Variaciones ICC contradictorias')
        por_periodo[clave] = indice
    return [por_periodo[clave] for clave in sorted(por_periodo, reverse=True)]


def usuario_icc():
    usuario = db.session.get(User, int(get_jwt_identity()))
    if usuario is None or not usuario.activo or usuario.rol not in ('admin', 'microcreditos'):
        return None
    return usuario


def tasa_dict(tasa):
    creado = tasa.creado_at
    return {
        'id': tasa.id,
        'tasaAnualPct': str(tasa.tasa_anual_pct),
        'vigenciaDesde': tasa.vigencia_desde.isoformat(),
        'autor': {'id': tasa.autor_id, 'nombre': tasa.autor_nombre},
        'fechaRegistro': (creado if creado.tzinfo else creado.replace(tzinfo=timezone.utc)).isoformat(),
    }


@icc_bp.get('/tasas-punitorio')
@jwt_required()
def historial_tasas():
    usuario = usuario_icc()
    if usuario is None or usuario.rol not in ('admin', 'microcreditos'):
        return {'error': 'No tenés acceso a las tasas de punitorios.'}, 403
    tasas = db.session.scalars(
        select(TasaPunitorio).order_by(TasaPunitorio.vigencia_desde.desc(), TasaPunitorio.id.desc())
    ).all()
    hoy = fecha_operativa()
    vigente = next((tasa for tasa in tasas if tasa.vigencia_desde <= hoy), None)
    return {'tasas': [tasa_dict(tasa) for tasa in tasas], 'vigente': tasa_dict(vigente) if vigente else None}


@icc_bp.post('/tasas-punitorio')
@jwt_required()
def registrar_tasa():
    usuario = usuario_icc()
    if usuario is None or usuario.rol not in ('admin', 'microcreditos'):
        return {'error': 'No tenés acceso a las tasas de punitorios.'}, 403
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        return {'error': 'Ingresá la tasa anual y su fecha de vigencia.'}, 400
    porcentaje = datos.get('tasaAnualPct')
    if not isinstance(porcentaje, str) or not re.fullmatch(r'[0-9]{1,4}(?:\.[0-9]{1,4})?', porcentaje):
        return {'error': 'Ingresá una tasa entre 0 y 9999,9999 % con hasta 4 decimales.'}, 400
    vigencia = datos.get('vigenciaDesde')
    if not isinstance(vigencia, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', vigencia):
        return {'error': 'Ingresá una fecha de vigencia válida.'}, 400
    try:
        fecha = date.fromisoformat(vigencia)
    except ValueError:
        return {'error': 'Ingresá una fecha de vigencia válida.'}, 400
    tasa = TasaPunitorio(
        tasa_anual_pct=Decimal(porcentaje), vigencia_desde=fecha,
        autor_id=usuario.id, autor_nombre=usuario.nombre, creado_at=datetime.now(timezone.utc),
    )
    db.session.add(tasa)
    db.session.commit()
    return {'tasa': tasa_dict(tasa)}, 201


@icc_bp.get('/indec')
@icc_bp.get('/historial')
@jwt_required()
def historial():
    from app.icc_store import ActualizacionICC, IndiceGuardado, RevisionIndice, definitivo_techo

    if usuario_icc() is None:
        return {'error': 'No tenés acceso a la consulta del ICC.'}, 403
    anio = request.args.get('anio')
    if anio is not None and not re.fullmatch(r'(19|20)[0-9]{2}', anio):
        return {'error': 'Ingresá un año entre 1900 y 2099.'}, 400
    consulta_indices = select(IndiceGuardado)
    consulta_revisiones = select(RevisionIndice)
    if anio is not None:
        consulta_indices = consulta_indices.where(IndiceGuardado.periodo.like(f'{anio}-%'))
        consulta_revisiones = consulta_revisiones.where(RevisionIndice.periodo.like(f'{anio}-%'))
    indices = db.session.scalars(
        consulta_indices.order_by(IndiceGuardado.periodo.desc())
    ).all()
    revisiones = db.session.scalars(
        consulta_revisiones.order_by(RevisionIndice.registrado_at.desc(), RevisionIndice.id.desc())
    ).all()
    ultima = db.session.scalar(select(ActualizacionICC).order_by(ActualizacionICC.id.desc()).limit(1))
    programada = db.session.scalar(
        select(ActualizacionICC).where(ActualizacionICC.origen == 'programada')
        .order_by(ActualizacionICC.id.desc()).limit(1)
    )
    hoy = fecha_operativa()
    def estado_actualizacion(actualizacion):
        return {
            'fecha': actualizacion.fecha.isoformat(), 'resultado': actualizacion.resultado,
            'detalle': actualizacion.detalle, 'origen': actualizacion.origen,
        } if actualizacion else None
    return {
        'anio': int(anio) if anio is not None else None,
        'indices': [{
            'periodo': i.periodo, 'variacionPct': float(i.variacion),
            'estado': 'provisorio' if i.provisorio and not definitivo_techo(i.periodo, hoy) else 'definitivo',
            'provisorioIndec': i.provisorio,
            'observaciones': i.observaciones, 'actualizado': i.actualizado_at.isoformat(),
        } for i in indices],
        'revisiones': [{
            'periodo': r.periodo, 'variacionPct': float(r.variacion),
            'estado': 'provisorio' if r.provisorio else 'definitivo',
            'observaciones': r.observaciones, 'fecha': r.registrado_at.isoformat(),
        } for r in revisiones],
        'ultimaActualizacion': estado_actualizacion(ultima),
        'ultimaProgramada': estado_actualizacion(programada),
    }


@icc_bp.post('/sincronizar')
@jwt_required()
def actualizar():
    from app.icc_store import ErrorICC, sincronizar

    if usuario_icc() is None:
        return {'error': 'No tenés acceso a la consulta del ICC.'}, 403
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict) or type(datos.get('anio')) is not int or not 1900 <= datos['anio'] <= 2099:
        return {'error': 'Ingresá un año entre 1900 y 2099.'}, 400
    try:
        cambios = sincronizar([datos['anio']], 'manual')
    except ErrorICC as error:
        return {'error': str(error)}, 502
    return {'cambios': cambios}
