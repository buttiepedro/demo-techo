from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re
from uuid import UUID

from flask import Blueprint, abort, request, Response
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import HTTPException

from app.finance import plan_frances
from app.models import User, db
from app.odoo import ErrorOdoo, Odoo
from app.sales import Cotizacion
from app.sales import ConfirmacionVenta
from app.collections import fecha_mensual
from app import sales_confirmation
from app.sales_accounting import UBICACIONES


ventas_bp = Blueprint('ventas', __name__, url_prefix='/api/ventas')
CAMPOS_PEDIDO = ['name', 'state', 'amount_total', 'partner_id', 'currency_id']


@ventas_bp.errorhandler(HTTPException)
def error_http(error):
    return {'error': error.description}, error.code


@ventas_bp.errorhandler(ErrorOdoo)
def error_odoo(error):
    return {'error': str(error)}, 502


def usuario_ventas():
    usuario = db.session.get(User, int(get_jwt_identity()))
    if usuario is None or not usuario.activo or usuario.rol not in ('ventas', 'admin'):
        abort(403, 'No tenés acceso a Ventas.')
    return usuario


def visible(usuario, cotizacion_id, bloquear=False, solo_autor=True):
    query = select(Cotizacion).where(Cotizacion.id == cotizacion_id)
    if solo_autor and usuario.rol != 'admin':
        query = query.where(Cotizacion.autor_id == usuario.id)
    if bloquear:
        query = query.with_for_update()
    fila = db.session.scalar(query)
    if fila is None:
        abort(404, 'Cotización no encontrada.')
    return fila


def vencida(fila):
    return (
        fila.estado == 'vencida' or (
            fila.estado == 'cotizacion' and fila.confirmacion is None
            and date.fromisoformat(fila.datos['entrada']['validez']) < sales_confirmation.fecha_operativa()
        )
    )


def cotizacion_dict(fila, usuario):
    return {
        'id': fila.id, 'estado': fila.estado, 'odooId': fila.odoo_id,
        'numero': fila.odoo_nombre, 'totalCentavos': fila.total_centavos,
        'vencida': vencida(fila),
        'errorSincronizacion': fila.error_sincronizacion,
        'puedeGestionar': usuario.rol == 'admin' or fila.autor_id == usuario.id,
        'creadoAt': fila.creado_at.isoformat(),
        'responsable': {'id': fila.responsable_id, 'nombre': fila.responsable.nombre},
        'datos': fila.datos,
        'confirmacion': sales_confirmation.confirmacion_dict(fila.confirmacion),
    }


def importe(valor, nombre):
    if type(valor) is not int or not 1 <= valor <= 999_999_999_999:
        abort(400, f'{nombre}: ingresá un importe positivo dentro del límite permitido.')
    return valor


def validar(datos):
    if not isinstance(datos, dict):
        abort(400, 'Ingresá los datos de la cotización.')
    campos = {
        'solicitudId', 'partnerId', 'productoId', 'responsableId', 'precioCentavos',
        'anticipoTipo', 'anticipoValor', 'anticipoCuotas', 'plazo', 'tasaAnualPct',
        'vencimientoAnticipo', 'vencimientoPrimeraCuota', 'validez', 'ubicacion',
    }
    if set(datos) != campos:
        abort(400, 'La cotización contiene campos faltantes o no permitidos.')
    if datos['ubicacion'] not in UBICACIONES:
        abort(400, 'Seleccioná una ubicación válida para la factura.')
    try:
        if str(UUID(datos['solicitudId'])) != datos['solicitudId']:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        abort(400, 'Identificador de solicitud inválido.')
    for clave in ('partnerId', 'productoId', 'responsableId'):
        if type(datos[clave]) is not int or datos[clave] < 1:
            abort(400, 'Seleccioná una familia, una vivienda y un responsable válidos.')
    precio = importe(datos['precioCentavos'], 'Precio')
    for clave, maximo in (('anticipoCuotas', 6), ('plazo', 24)):
        if type(datos[clave]) is not int or not 1 <= datos[clave] <= maximo:
            abort(400, f'{clave}: elegí entre 1 y {maximo} cuotas.')
    if datos['anticipoTipo'] == 'monto':
        anticipo = importe(datos['anticipoValor'], 'Anticipo')
    elif datos['anticipoTipo'] == 'porcentaje':
        texto = datos['anticipoValor']
        if not isinstance(texto, str) or not re.fullmatch(r'\d{1,3}(?:\.\d{1,4})?', texto):
            abort(400, 'Ingresá un porcentaje de anticipo válido.')
        porcentaje = Decimal(texto)
        if not 0 < porcentaje < 100:
            abort(400, 'El anticipo debe ser mayor a 0 y menor al 100 %.')
        anticipo = int((precio * porcentaje / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    else:
        abort(400, 'Elegí anticipo por importe o porcentaje.')
    if not datos['anticipoCuotas'] <= anticipo < precio:
        abort(400, 'El anticipo debe permitir al menos un centavo por pago y ser menor al precio.')
    tasa = datos['tasaAnualPct']
    if not isinstance(tasa, str) or not re.fullmatch(r'\d{1,3}(?:\.\d{1,8})?', tasa):
        abort(400, 'Ingresá una tasa efectiva anual entre 0 y 100 %.')
    fechas = {}
    try:
        calculadas = plan_frances(precio - anticipo, Decimal(tasa) / 100, datos['plazo'])
        for clave in ('vencimientoAnticipo', 'vencimientoPrimeraCuota', 'validez'):
            valor = datos[clave]
            if not isinstance(valor, str):
                raise ValueError('Ingresá fechas válidas.')
            fecha = date.fromisoformat(valor)
            if fecha.isoformat() != valor:
                raise ValueError('Ingresá fechas en formato YYYY-MM-DD.')
            fechas[clave] = fecha
        primera = fechas['vencimientoPrimeraCuota']
        adelanto = fechas['vencimientoAnticipo']
        ultimo_anticipo = fecha_mensual(adelanto, datos['anticipoCuotas'] - 1)
        if primera <= ultimo_anticipo:
            raise ValueError('La primera cuota del crédito debe ser posterior al último pago del anticipo.')
        fecha_mensual(primera, datos['plazo'] - 1)
    except (ValueError, InvalidOperation) as error:
        abort(400, str(error))
    return anticipo, calculadas


def buscar_pedido(odoo, fila):
    pedidos = odoo.search_read(
        'sale.order', [['client_order_ref', '=', f'TECHO-{fila.solicitud_id}']], CAMPOS_PEDIDO, limit=2,
    )
    if len(pedidos) > 1:
        raise ErrorOdoo('Hay más de una cotización en Odoo para esta solicitud. Requiere revisión manual.')
    return pedidos[0] if pedidos else None


def guardar_pedido(fila, pedido):
    try:
        moneda = pedido['currency_id']
        if not isinstance(moneda, list) or len(moneda) != 2 or moneda[1] != 'ARS':
            raise ValueError()
        if type(pedido['id']) is not int or pedido['id'] < 1 or not isinstance(pedido['name'], str) or not 1 <= len(pedido['name']) <= 80:
            raise ValueError()
        total = Decimal(str(pedido['amount_total']))
        if not total.is_finite() or not 0 < total <= Decimal('9999999999.99'):
            raise ValueError()
        fila.odoo_id = pedido['id']
        fila.odoo_nombre = pedido['name']
        fila.total_centavos = int((total * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        estado = pedido['state']
        if estado not in ('draft', 'sent', 'cancel', 'sale'):
            raise ValueError()
        if fila.estado in ('cancelando', 'vencida'):
            fila.estado = 'vencida' if estado == 'cancel' else 'cancelando'
        else:
            fila.estado = {'draft': 'cotizacion', 'sent': 'cotizacion', 'cancel': 'cancelada', 'sale': 'revision'}[estado]
        fila.error_sincronizacion = (
            'La cancelación está pendiente de verificación en Odoo; no se reenvió.'
            if fila.estado == 'cancelando' else
            'La venta fue confirmada fuera de la app. Requiere revisión manual.'
            if estado == 'sale' else None
        )
    except (KeyError, TypeError, ValueError, InvalidOperation) as error:
        raise ErrorOdoo('La cotización de Odoo tiene datos o moneda inesperados. Requiere revisión.', incierto=True) from error
    db.session.commit()


@ventas_bp.get('/contactos')
@jwt_required()
def contactos():
    usuario_ventas()
    q = request.args.get('q', '').strip()
    if len(q) > 120:
        abort(400, 'La búsqueda admite hasta 120 caracteres.')
    domain = [['active', '=', True], ['type', '=', 'contact']]
    if q:
        domain += ['|', ['name', 'ilike', q], ['vat', 'ilike', q]]
    return {'contactos': Odoo().search_read('res.partner', domain, ['name', 'vat', 'phone'], limit=50)}


@ventas_bp.get('/viviendas')
@jwt_required()
def viviendas():
    usuario_ventas()
    odoo = Odoo()
    return {'viviendas': odoo.search_read('product.product', [
        ['active', '=', True], ['sale_ok', '=', True], ['categ_id', 'child_of', odoo.categorias_vivienda()],
    ], ['display_name', 'list_price'], limit=200)}


@ventas_bp.get('/cotizaciones')
@jwt_required()
def listar():
    usuario = usuario_ventas()
    grupo = request.args.get('grupo', 'todos')
    if grupo not in ('todos', 'confirmadas', 'pendientes'):
        abort(400, 'Filtro de cotizaciones inválido.')
    busqueda = request.args.get('q', '').strip()
    if len(busqueda) > 120:
        abort(400, 'La búsqueda admite hasta 120 caracteres.')
    try:
        limite = int(request.args.get('limite', '100'))
        antes = int(request.args['antes']) if 'antes' in request.args else None
        if not 1 <= limite <= 100 or (antes is not None and antes < 1):
            raise ValueError()
    except ValueError:
        abort(400, 'Paginación de cotizaciones inválida.')
    query = select(Cotizacion).order_by(Cotizacion.id.desc())
    if grupo == 'confirmadas':
        query = query.where(Cotizacion.estado == 'confirmada')
    elif grupo == 'pendientes':
        query = query.where(Cotizacion.estado != 'confirmada')
    if busqueda:
        query = query.where(or_(
            Cotizacion.odoo_nombre.icontains(busqueda, autoescape=True),
            Cotizacion.datos['familia'].as_string().icontains(busqueda, autoescape=True),
            Cotizacion.datos['vivienda'].as_string().icontains(busqueda, autoescape=True),
        ))
    if antes is not None:
        query = query.where(Cotizacion.id < antes)
    filas = db.session.scalars(query.limit(limite + 1)).all()
    return {
        'cotizaciones': [cotizacion_dict(fila, usuario) for fila in filas[:limite]],
        'siguienteAntes': filas[limite - 1].id if len(filas) > limite else None,
        'confirmacionHabilitada': sales_confirmation.habilitada(),
    }


@ventas_bp.get('/cotizaciones/<int:cotizacion_id>')
@jwt_required()
def detalle(cotizacion_id):
    usuario = usuario_ventas()
    fila = visible(usuario, cotizacion_id, solo_autor=False)
    return {'cotizacion': cotizacion_dict(fila, usuario)}


@ventas_bp.post('/cotizaciones')
@jwt_required()
def crear():
    usuario = usuario_ventas()
    datos = request.get_json(silent=True)
    anticipo, calculadas = validar(datos)
    existente = db.session.scalar(
        select(Cotizacion).where(Cotizacion.solicitud_id == datos['solicitudId']).with_for_update()
    )
    if existente is not None:
        if (existente.autor_id != usuario.id and usuario.rol != 'admin') or existente.datos.get('entrada') != datos:
            abort(409, 'El identificador ya se usó para otra cotización.')
        if existente.estado in ('cotizacion', 'confirmada'):
            return {'cotizacion': cotizacion_dict(existente, usuario)}, 200
        if existente.estado != 'rechazada':
            abort(409, 'Esta solicitud ya fue enviada. Verificá su estado en Odoo antes de volver a crearla.')
    responsable = db.session.get(User, datos['responsableId'])
    if responsable is None or not responsable.activo or responsable.rol != 'microcreditos':
        abort(400, 'Seleccioná un responsable activo de Microcreditos.')
    odoo = Odoo()
    contactos = odoo.search_read('res.partner', [
        ['id', '=', datos['partnerId']], ['active', '=', True], ['type', '=', 'contact'],
    ], ['name', 'phone', 'property_product_pricelist'])
    productos = odoo.search_read('product.product', [
        ['id', '=', datos['productoId']], ['active', '=', True], ['sale_ok', '=', True],
        ['categ_id', 'child_of', odoo.categorias_vivienda()],
    ], ['display_name'])
    if len(contactos) != 1 or len(productos) != 1:
        abort(400, 'La familia o la vivienda ya no está disponible en Odoo. Volvé a seleccionarlas.')
    lista = contactos[0].get('property_product_pricelist')
    if not isinstance(lista, list) or len(lista) != 2:
        raise ErrorOdoo('El contacto de Odoo no tiene una lista de precios disponible.')
    listas = odoo.search_read('product.pricelist', [['id', '=', lista[0]]], ['currency_id'])
    if len(listas) != 1 or not isinstance(listas[0].get('currency_id'), list) or len(listas[0]['currency_id']) != 2 or listas[0]['currency_id'][1] != 'ARS':
        raise ErrorOdoo('La lista de precios de la familia en Odoo debe estar expresada en ARS.')
    fila = existente if existente is not None else Cotizacion(
        solicitud_id=datos['solicitudId'], autor_id=usuario.id, responsable_id=responsable.id,
    )
    fila.estado = 'creando'
    fila.datos = {
            'entrada': datos, 'familia': contactos[0]['name'], 'vivienda': productos[0]['display_name'],
            'anticipoCentavos': anticipo, 'primeraCuotaCentavos': calculadas[0].monto_centavos,
    }
    db.session.add(fila)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        abort(409, 'Esta solicitud ya está en proceso. Consultá el listado antes de reintentar.')
    nota = (
        f'Condiciones propuestas TECHO. Anticipo: ARS {Decimal(anticipo) / 100:.2f} en {datos["anticipoCuotas"]} pagos. '
        f'Primer anticipo: {datos["vencimientoAnticipo"]}. Saldo: {datos["plazo"]} cuotas, '
        f'TEA {datos["tasaAnualPct"]} %, indexadas por ICC. Primera cuota: {datos["vencimientoPrimeraCuota"]}. '
        f'Responsable Microcreditos: {responsable.nombre}. Ubicación: {datos["ubicacion"]}.'
    )
    try:
        ids = odoo.call('sale.order', 'create', {'vals_list': [{
            'partner_id': datos['partnerId'], 'validity_date': datos['validez'],
            'client_order_ref': f'TECHO-{fila.solicitud_id}', 'note': nota,
            'pricelist_id': lista[0],
            'order_line': [[0, 0, {
                'product_id': datos['productoId'], 'product_uom_qty': 1,
                'price_unit': float(Decimal(datos['precioCentavos']) / 100),
            }]],
        }]})
    except ErrorOdoo as error:
        fila.estado = 'revision' if error.incierto else 'rechazada'
        db.session.commit()
        raise
    try:
        if not isinstance(ids, list) or len(ids) != 1 or type(ids[0]) is not int:
            raise ErrorOdoo('Odoo no confirmó el identificador de la cotización.', incierto=True)
        pedido = buscar_pedido(odoo, fila)
        if pedido is None or pedido['id'] != ids[0]:
            raise ErrorOdoo('No se pudo verificar la cotización recién creada en Odoo.', incierto=True)
        guardar_pedido(fila, pedido)
    except ErrorOdoo:
        # Incluso un fallo posterior al create puede dejar un pedido válido en Odoo.
        fila.estado = 'revision'
        db.session.commit()
        raise
    return {'cotizacion': cotizacion_dict(fila, usuario)}, 201


@ventas_bp.post('/cotizaciones/<int:cotizacion_id>/verificar')
@jwt_required()
def verificar(cotizacion_id):
    usuario = usuario_ventas()
    fila = visible(usuario, cotizacion_id, bloquear=True)
    if fila.confirmacion is not None:
        sales_confirmation.recuperar(Odoo(), fila.confirmacion)
        return {'cotizacion': cotizacion_dict(fila, usuario)}
    pedido = buscar_pedido(Odoo(), fila)
    if pedido is None:
        abort(409, 'Odoo todavía no muestra esta solicitud. No se reenvió: revisala en Odoo para evitar duplicados.')
    guardar_pedido(fila, pedido)
    return {'cotizacion': cotizacion_dict(fila, usuario)}


@ventas_bp.get('/cotizaciones/<int:cotizacion_id>/preparar')
@jwt_required()
def preparar_confirmacion(cotizacion_id):
    fila = visible(usuario_ventas(), cotizacion_id)
    if vencida(fila):
        abort(409, 'La cotización está vencida. Generá una nueva con condiciones vigentes.')
    resumen = fila.confirmacion.resumen if fila.confirmacion else sales_confirmation.preparar(Odoo(), fila)
    return {'resumen': resumen, 'revision': sales_confirmation.revision(resumen)}


@ventas_bp.post('/cotizaciones/<int:cotizacion_id>/confirmar')
@jwt_required()
def confirmar(cotizacion_id):
    usuario = usuario_ventas()
    fila = visible(usuario, cotizacion_id, bloquear=True)
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict) or set(datos) != {'revision'} or not isinstance(datos['revision'], str):
        abort(400, 'Revisá el resumen antes de confirmar la aceptación de la familia.')
    if vencida(fila):
        abort(409, 'La cotización está vencida. Generá una nueva con condiciones vigentes.')
    if not sales_confirmation.habilitada():
        abort(409, 'La confirmación está bloqueada por configuración.')
    odoo = Odoo()
    op = fila.confirmacion
    resumen = op.resumen if op else sales_confirmation.preparar(odoo, fila)
    if datos['revision'] != sales_confirmation.revision(resumen):
        abort(409, 'El resumen cambió. Revisalo nuevamente antes de confirmar.')
    if op is None:
        op = ConfirmacionVenta(cotizacion_id=fila.id, autor_id=usuario.id, resumen=resumen)
        db.session.add(op)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            abort(409, 'La confirmación ya está en proceso. Consultá su estado.')
    sales_confirmation.avanzar(odoo, op)
    return {'cotizacion': cotizacion_dict(fila, usuario)}


@ventas_bp.get('/cotizaciones/<int:cotizacion_id>/pdf')
@jwt_required()
def pdf(cotizacion_id):
    fila = visible(usuario_ventas(), cotizacion_id, solo_autor=False)
    if fila.estado not in ('cotizacion', 'confirmada') or fila.odoo_id is None:
        abort(409, 'Primero verificá que la cotización exista en Odoo.')
    contenido = Odoo().pdf(fila.odoo_id)
    return Response(contenido, mimetype='application/pdf', headers={
        'Content-Disposition': f'attachment; filename="cotizacion-{fila.odoo_id}.pdf"',
        'Cache-Control': 'no-store',
    })
