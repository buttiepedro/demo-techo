import re
from math import isfinite
from urllib.parse import urlsplit

import requests
from flask import Blueprint, current_app, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.models import User, db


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
        if type(valor) not in (int, float) or not isfinite(valor) or valor <= -100:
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


@icc_bp.get('/indec')
@jwt_required()
def consultar_indec():
    usuario = db.session.get(User, int(get_jwt_identity()))
    if usuario is None or not usuario.activo:
        return {'error': 'No tenés acceso a la consulta del ICC.'}, 403
    anio = request.args.get('anio', '')
    if not re.fullmatch(r'(19|20)[0-9]{2}', anio):
        return {'error': 'Ingresá un año entre 1900 y 2099.'}, 400

    url = current_app.config.get('INDEC_API_URL', '').rstrip('/')
    clave = current_app.config.get('INDEC_API_KEY', '')
    try:
        base = urlsplit(url)
        configurado = bool(clave and base.scheme == 'https' and base.hostname
                            and not (base.username or base.password or base.query or base.fragment))
    except ValueError:
        configurado = False
    if not configurado:
        return {'error': 'La consulta ICC no tiene URL HTTPS y clave configuradas en el backend.'}, 503

    try:
        respuesta = requests.get(
            f'{url}/icc_precios_construccion',
            params={'anio': f'eq.{anio}', **{campo: f'eq.{valor}' for campo, valor in SERIE.items()}},
            headers={'Authorization': f'Bearer {clave}', 'Accept': 'application/json'},
            timeout=(3, 10),
            allow_redirects=False,
        )
    except requests.RequestException:
        current_app.logger.warning('No se pudo conectar al proveedor de ICC.')
        return {'error': 'No se pudo conectar con la API de ICC.'}, 502

    if respuesta.status_code != 200:
        current_app.logger.warning('El proveedor de ICC respondió HTTP %s.', respuesta.status_code)
        return {'error': f'La API de ICC respondió HTTP {respuesta.status_code}.'}, 502
    try:
        indices = extraer_variaciones(respuesta.json(), int(anio))
    except (ValueError, OverflowError):
        current_app.logger.warning('El proveedor de ICC devolvió datos que no se pudieron interpretar.')
        return {'error': 'La API de ICC devolvió datos inválidos o contradictorios.'}, 502
    return {'anio': int(anio), 'indices': indices}
