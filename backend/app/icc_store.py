import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

import requests
import click
from flask import current_app
from flask.cli import with_appcontext
from sqlalchemy import select, text

from app.models import db


class IndiceGuardado(db.Model):
    __tablename__ = 'indices_icc'
    periodo = db.Column(db.String(7), primary_key=True)
    variacion = db.Column(db.Numeric(20, 10), nullable=False)
    provisorio = db.Column(db.Boolean, nullable=False)
    observaciones = db.Column(db.Text)
    actualizado_at = db.Column(db.DateTime(timezone=True), nullable=False)


class RevisionIndice(db.Model):
    __tablename__ = 'revisiones_icc'
    id = db.Column(db.Integer, primary_key=True)
    periodo = db.Column(db.ForeignKey('indices_icc.periodo'), nullable=False, index=True)
    variacion = db.Column(db.Numeric(20, 10), nullable=False)
    provisorio = db.Column(db.Boolean, nullable=False)
    observaciones = db.Column(db.Text)
    registrado_at = db.Column(db.DateTime(timezone=True), nullable=False)


class ActualizacionICC(db.Model):
    __tablename__ = 'actualizaciones_icc'
    id = db.Column(db.Integer, primary_key=True)
    fecha = db.Column(db.DateTime(timezone=True), nullable=False)
    origen = db.Column(db.String(12), nullable=False)
    resultado = db.Column(db.String(12), nullable=False)
    detalle = db.Column(db.String(250), nullable=False)


class FijacionICC(db.Model):
    __tablename__ = 'fijaciones_cuota_icc'
    cuota_id = db.Column(db.ForeignKey('cuotas_cobranza.id'), primary_key=True)
    periodo = db.Column(db.ForeignKey('indices_icc.periodo'), nullable=False)
    variacion = db.Column(db.Numeric(20, 10), nullable=False)
    provisorio = db.Column(db.Boolean, nullable=False)
    monto_anterior_centavos = db.Column(db.BigInteger, nullable=False)
    monto_fijado_centavos = db.Column(db.BigInteger, nullable=False)
    fijado_at = db.Column(db.DateTime(timezone=True), nullable=False)


class FijacionICCAnulada(db.Model):
    __tablename__ = 'fijaciones_cuota_icc_anuladas'
    id = db.Column(db.Integer, primary_key=True)
    cuota_id = db.Column(db.ForeignKey('cuotas_cobranza.id'), nullable=False, index=True)
    periodo = db.Column(db.String(7), nullable=False)
    variacion = db.Column(db.Numeric(20, 10), nullable=False)
    provisorio = db.Column(db.Boolean, nullable=False)
    monto_anterior_centavos = db.Column(db.BigInteger, nullable=False)
    monto_fijado_centavos = db.Column(db.BigInteger, nullable=False)
    fijado_at = db.Column(db.DateTime(timezone=True), nullable=False)
    anulado_at = db.Column(db.DateTime(timezone=True), nullable=False)
    motivo = db.Column(db.String(250), nullable=False)


class ErrorICC(Exception):
    pass


def definitivo_techo(periodo, hoy):
    anio, mes = map(int, periodo.split('-'))
    return hoy.year * 12 + hoy.month - (anio * 12 + mes) >= 2


def sincronizar(anios, origen, hoy=None):
    from app.routes.icc import SERIE, extraer_variaciones

    hoy = hoy or datetime.now(ZoneInfo('America/Argentina/Buenos_Aires')).date()
    url = current_app.config.get('INDEC_API_URL', '').rstrip('/')
    clave = current_app.config.get('INDEC_API_KEY', '')
    from urllib.parse import urlsplit
    try:
        base = urlsplit(url)
        configurado = bool(clave and base.scheme == 'https' and base.hostname
                            and not (base.username or base.password or base.query or base.fragment))
    except ValueError:
        configurado = False

    try:
        try:
            fijar_cuotas_disponibles(hoy=hoy)
            db.session.commit()
        except ValueError as error:
            raise ErrorICC(f'No se pudieron fijar las cuotas: {error}') from error
        if not configurado:
            raise ErrorICC('La consulta ICC no tiene URL HTTPS y clave configuradas.')
        if db.engine.dialect.name == 'postgresql':
            db.session.execute(text('SELECT pg_advisory_xact_lock(58379421)'))
        guardados = {i.periodo: i for i in db.session.scalars(select(IndiceGuardado))}
        cambios = 0
        for anio in sorted(set(anios)):
            for mes in range(1, 13):
                if (anio, mes) > (hoy.year, hoy.month):
                    continue
                periodo = f'{anio:04d}-{mes:02d}'
                actual = guardados.get(periodo)
                if actual is not None and (not actual.provisorio or definitivo_techo(periodo, hoy)):
                    continue
                params = {
                    'anio': f'eq.{anio}', 'mes': f'eq.{mes}',
                    **{campo: f'eq.{valor}' for campo, valor in SERIE.items()},
                }
                try:
                    respuesta = requests.get(
                        f'{url}/icc_precios_construccion', params=params,
                        headers={'Authorization': f'Bearer {clave}', 'Accept': 'application/json'},
                        timeout=(3, 10), allow_redirects=False,
                    )
                except requests.RequestException as error:
                    raise ErrorICC('No se pudo conectar con la API de ICC.') from error
                if respuesta.status_code != 200:
                    raise ErrorICC(f'La API de ICC respondió HTTP {respuesta.status_code}.')
                try:
                    filas = extraer_variaciones(respuesta.json(), anio)
                    if any(fila['periodo'] != periodo for fila in filas):
                        raise ValueError('El proveedor devolvió un período distinto.')
                except (ValueError, OverflowError) as error:
                    raise ErrorICC('La API de ICC devolvió datos inválidos o contradictorios.') from error
                if not filas:
                    continue
                fila = filas[0]
                valor = Decimal(str(fila['variacionPct'])).quantize(Decimal('0.0000000001'), rounding=ROUND_HALF_UP)
                provisorio = fila['estado'] == 'provisorio'
                observaciones = fila['observaciones']
                if actual is not None and (actual.variacion, actual.provisorio, actual.observaciones) == (
                    valor, provisorio, observaciones,
                ):
                    continue
                instante = datetime.now(timezone.utc)
                if actual is None:
                    actual = IndiceGuardado(
                        periodo=periodo, variacion=valor, provisorio=provisorio,
                        observaciones=observaciones, actualizado_at=instante,
                    )
                    db.session.add(actual)
                    db.session.flush()
                    guardados[periodo] = actual
                actual.variacion = valor
                actual.provisorio = provisorio
                actual.observaciones = observaciones
                actual.actualizado_at = instante
                db.session.add(RevisionIndice(
                    periodo=periodo, variacion=valor, provisorio=provisorio,
                    observaciones=observaciones, registrado_at=instante,
                ))
                cambios += 1
        try:
            fijar_cuotas_disponibles(hoy=hoy)
        except ValueError as error:
            raise ErrorICC(f'No se pudieron fijar las cuotas: {error}') from error
        db.session.add(ActualizacionICC(
            fecha=datetime.now(timezone.utc), origen=origen, resultado='ok',
            detalle=f'{cambios} períodos nuevos o revisados.',
        ))
        db.session.commit()
        return cambios
    except ErrorICC as error:
        db.session.rollback()
        db.session.add(ActualizacionICC(
            fecha=datetime.now(timezone.utc), origen=origen, resultado='error', detalle=str(error),
        ))
        db.session.commit()
        current_app.logger.warning('Actualización ICC fallida: %s', error)
        raise


def anios_programados(hoy):
    from app.collections import ComponenteCuota, CuotaCobranza

    abiertos = db.session.scalars(select(IndiceGuardado.periodo).where(IndiceGuardado.provisorio.is_(True)))
    anios = {hoy.year - 1, hoy.year, *(int(periodo[:4]) for periodo in abiertos if not definitivo_techo(periodo, hoy))}
    vencimientos = db.session.scalars(
        select(CuotaCobranza.vencimiento).join(ComponenteCuota)
        .where(ComponenteCuota.numero > 1)
    )
    for vencimiento in vencimientos:
        mes = vencimiento.year * 12 + vencimiento.month - 1 - 2
        anio, indice_mes = divmod(mes, 12)
        if 1900 <= anio <= hoy.year and (anio, indice_mes + 1) <= (hoy.year, hoy.month):
            anios.add(anio)
    return anios


def fijar_cuotas_disponibles(credito_ids=None, hoy=None):
    from app.collections import CreditoCobranza, PlanFinanciero

    hoy = hoy or datetime.now(ZoneInfo('America/Argentina/Buenos_Aires')).date()
    if db.engine.dialect.name == 'postgresql':
        db.session.execute(text('SELECT pg_advisory_xact_lock(58379421)'))
    indices = {i.periodo: i for i in db.session.scalars(select(IndiceGuardado))}
    consulta = select(CreditoCobranza).join(PlanFinanciero).order_by(CreditoCobranza.id).with_for_update()
    if credito_ids is not None:
        consulta = consulta.where(CreditoCobranza.id.in_(credito_ids))
    cantidad = 0
    for credito in db.session.scalars(consulta):
        anterior = None
        base_anterior = None
        for cuota in credito.cuotas:
            componente = cuota.componente
            if componente is None and cuota.ref.startswith('A-'):
                continue
            if componente is None:
                raise ValueError(f'Crédito {credito.id}: falta el componente de la cuota {cuota.ref}.')
            base = componente.capital_centavos + componente.interes_centavos
            if componente.numero == 1 or cuota.fijacion_icc is not None or cuota.pagado_centavos > 0:
                anterior, base_anterior = cuota.monto_centavos, base
                continue
            mes = cuota.vencimiento.year * 12 + cuota.vencimiento.month - 1 - 2
            if mes >= hoy.year * 12 + hoy.month - 1:
                break
            periodo = f'{mes // 12:04d}-{mes % 12 + 1:02d}'
            indice = indices.get(periodo)
            if indice is None or anterior is None or base_anterior is None:
                break
            calculado = int(
                (Decimal(anterior) * base / base_anterior * (1 + indice.variacion / 100))
                .quantize(Decimal(1), rounding=ROUND_HALF_UP)
            )
            if calculado <= 0 or calculado > 9_007_199_254_740_991:
                raise ValueError(f'Crédito {credito.id}: importe ICC inválido para {cuota.ref}.')
            cuota.fijacion_icc = FijacionICC(
                periodo=periodo, variacion=indice.variacion, provisorio=indice.provisorio,
                monto_anterior_centavos=cuota.monto_centavos, monto_fijado_centavos=calculado,
                fijado_at=datetime.now(timezone.utc),
            )
            cuota.monto_centavos = calculado
            cantidad += 1
            anterior, base_anterior = calculado, base
    db.session.flush()
    return cantidad


@click.command('fijar-cuotas-icc')
@with_appcontext
def fijar_cuotas_icc():
    """Fija cuotas pendientes usando los ICC ya guardados."""
    cantidad = fijar_cuotas_disponibles()
    db.session.commit()
    click.echo(f'Cuotas fijadas con ICC: {cantidad}')


def vista_previa(credito, plan):
    indices = {i.periodo: i for i in db.session.scalars(select(IndiceGuardado))}
    por_cuota = {c.cuota_id: c for c in plan.componentes}
    anterior = None
    base_anterior = None
    filas = []
    faltante = None
    for cuota in credito.cuotas:
        componente = por_cuota.get(cuota.id)
        if componente is None and cuota.ref.startswith('A-'):
            continue
        if componente is None:
            break
        if cuota.fijacion_icc is not None or cuota.pagado_centavos > 0:
            calculado = cuota.monto_centavos
        elif componente.numero == 1:
            calculado = cuota.monto_centavos
        else:
            mes = cuota.vencimiento.year * 12 + cuota.vencimiento.month - 1 - 2
            periodo = f'{mes // 12:04d}-{mes % 12 + 1:02d}'
            indice = indices.get(periodo)
            if indice is None or anterior is None or base_anterior is None:
                faltante = periodo
                break
            base_actual = componente.capital_centavos + componente.interes_centavos
            calculado = int(
                (Decimal(anterior) * base_actual / base_anterior * (1 + indice.variacion / 100))
                .quantize(Decimal(1), rounding=ROUND_HALF_UP)
            )
        filas.append({
            'ref': cuota.ref, 'actualCentavos': cuota.monto_centavos,
            'estimadoCentavos': calculado, 'pagadoCentavos': cuota.pagado_centavos,
            'requiereRevision': calculado < cuota.pagado_centavos,
        })
        anterior = calculado
        base_anterior = componente.capital_centavos + componente.interes_centavos
    return {'cuotas': filas, 'periodoFaltante': faltante}


def proxima_medianoche(ahora):
    zona = ZoneInfo('America/Argentina/Buenos_Aires')
    local = ahora.astimezone(zona)
    return datetime.combine(local.date() + timedelta(days=1), datetime.min.time(), tzinfo=zona)


def ejecutar_programador():
    from app import create_app

    app = create_app()
    zona = ZoneInfo('America/Argentina/Buenos_Aires')
    with app.app_context():
        while True:
            ahora = datetime.now(zona)
            fijar_cuotas_disponibles(hoy=ahora.date())
            db.session.commit()
            ultima = db.session.scalar(
                select(ActualizacionICC.fecha).where(ActualizacionICC.origen == 'programada')
                .order_by(ActualizacionICC.id.desc()).limit(1)
            )
            if ultima is None or ultima.replace(tzinfo=ultima.tzinfo or timezone.utc).astimezone(zona).date() < ahora.date():
                try:
                    sincronizar(anios_programados(ahora.date()), 'programada', ahora.date())
                except ErrorICC:
                    pass
            db.session.remove()
            espera = (proxima_medianoche(datetime.now(zona)) - datetime.now(zona)).total_seconds()
            time.sleep(max(1, espera))
