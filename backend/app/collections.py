from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import re
from zoneinfo import ZoneInfo

import click
from flask.cli import with_appcontext
from sqlalchemy import select

from app.models import User, db
from app.finance import plan_frances


class CreditoCobranza(db.Model):
    __tablename__ = 'creditos_cobranza'
    __table_args__ = (
        db.CheckConstraint('dia_vencimiento BETWEEN 1 AND 31', name='ck_creditos_cobranza_dia_vencimiento'),
    )

    id = db.Column(db.Integer, primary_key=True)
    familia = db.Column(db.String(120), nullable=False)
    telefono = db.Column(db.String(30))
    barrio = db.Column(db.String(120))
    ejecutivo_id = db.Column(db.ForeignKey('users.id'), nullable=False, index=True)
    dia_vencimiento = db.Column(db.SmallInteger, nullable=False)
    referencia_demo = db.Column(db.String(80), unique=True)

    ejecutivo = db.relationship(User)
    cuotas = db.relationship('CuotaCobranza', order_by='(CuotaCobranza.vencimiento, CuotaCobranza.id)')


class CambioResponsable(db.Model):
    __tablename__ = 'cambios_responsable_cobranza'
    __table_args__ = (db.Index('ix_cambios_responsable_credito_id_id', 'credito_id', 'id'),)

    id = db.Column(db.Integer, primary_key=True)
    credito_id = db.Column(db.ForeignKey('creditos_cobranza.id'), nullable=False)
    anterior_id = db.Column(db.ForeignKey('users.id'), nullable=False)
    anterior_nombre = db.Column(db.String(100), nullable=False)
    nuevo_id = db.Column(db.ForeignKey('users.id'), nullable=False)
    nuevo_nombre = db.Column(db.String(100), nullable=False)
    autor_id = db.Column(db.ForeignKey('users.id'), nullable=False)
    autor_nombre = db.Column(db.String(100), nullable=False)
    creado_at = db.Column(db.DateTime(timezone=True), nullable=False)


class EntradaBitacora(db.Model):
    __tablename__ = 'entradas_bitacora'
    __table_args__ = (
        db.CheckConstraint(
            "(tipo = 'nota' AND fecha_prometida IS NULL) OR "
            "(tipo = 'promesa' AND fecha_prometida IS NOT NULL)"
        ),
        db.Index('ix_entradas_bitacora_credito_id_id', 'credito_id', 'id'),
    )

    id = db.Column(db.Integer, primary_key=True)
    credito_id = db.Column(db.ForeignKey('creditos_cobranza.id'), nullable=False)
    autor_id = db.Column(db.ForeignKey('users.id'), nullable=False)
    autor_nombre = db.Column(db.String(100), nullable=False)
    creado_at = db.Column(db.DateTime(timezone=True), nullable=False)
    tipo = db.Column(db.String(10), nullable=False)
    texto = db.Column(db.String(1000), nullable=False)
    fecha_prometida = db.Column(db.Date)


class SeguimientoMora(db.Model):
    __tablename__ = 'seguimientos_mora'
    __table_args__ = (
        db.CheckConstraint("estado IN ('sin_contacto', 'en_contacto', 'negociacion', 'incumplimiento')"),
        db.Index('ix_seguimientos_mora_credito_id_id', 'credito_id', 'id'),
    )

    id = db.Column(db.Integer, primary_key=True)
    credito_id = db.Column(db.ForeignKey('creditos_cobranza.id'), nullable=False)
    autor_id = db.Column(db.ForeignKey('users.id'), nullable=False)
    autor_nombre = db.Column(db.String(100), nullable=False)
    creado_at = db.Column(db.DateTime(timezone=True), nullable=False)
    estado = db.Column(db.String(20), nullable=False)
    detalle = db.Column(db.String(1000), nullable=False)


class CuotaCobranza(db.Model):
    __tablename__ = 'cuotas_cobranza'
    __table_args__ = (
        db.UniqueConstraint('credito_id', 'ref'),
        db.CheckConstraint('monto_centavos > 0'),
        db.CheckConstraint('pagado_centavos BETWEEN 0 AND monto_centavos'),
    )

    id = db.Column(db.Integer, primary_key=True)
    credito_id = db.Column(db.ForeignKey('creditos_cobranza.id'), nullable=False)
    ref = db.Column(db.String(20), nullable=False)
    vencimiento = db.Column(db.Date, nullable=False)
    monto_centavos = db.Column(db.BigInteger, nullable=False)
    pagado_centavos = db.Column(db.BigInteger, nullable=False, default=0)
    componente = db.relationship('ComponenteCuota', uselist=False, lazy='selectin', viewonly=True)
    fijacion_icc = db.relationship('FijacionICC', uselist=False, lazy='selectin')
    precancelacion = db.relationship(
        'Precancelacion', foreign_keys='Precancelacion.cuota_id', back_populates='cuota', uselist=False, lazy='selectin',
    )

    @property
    def saldo(self):
        return self.monto_centavos - self.pagado_centavos


class DecisionPunitorio(db.Model):
    __tablename__ = 'decisiones_punitorio'
    __table_args__ = (db.Index('ix_decisiones_punitorio_cuota_id_id', 'cuota_id', 'id'),)

    id = db.Column(db.Integer, primary_key=True)
    cuota_id = db.Column(db.ForeignKey('cuotas_cobranza.id'), nullable=False)
    autor_id = db.Column(db.ForeignKey('users.id'), nullable=False)
    autor_nombre = db.Column(db.String(100), nullable=False)
    creado_at = db.Column(db.DateTime(timezone=True), nullable=False)
    habilitado = db.Column(db.Boolean, nullable=False)
    detalle = db.Column(db.String(1000), nullable=False)
    cuota = db.relationship(CuotaCobranza)


class ActivacionPunitorio(db.Model):
    __tablename__ = 'activaciones_punitorio'

    decision_id = db.Column(db.ForeignKey('decisiones_punitorio.id'), primary_key=True)
    tasa_id = db.Column(db.ForeignKey('tasas_punitorio.id'), nullable=False)
    tasa_anual_pct = db.Column(db.Numeric(8, 4), nullable=False)
    decision = db.relationship(DecisionPunitorio)


class PlanFinanciero(db.Model):
    __tablename__ = 'planes_financieros'
    __table_args__ = (
        db.CheckConstraint('capital_centavos > 0'),
        db.CheckConstraint('tasa_anual BETWEEN 0 AND 1'),
        db.CheckConstraint('plazo BETWEEN 1 AND 360'),
    )

    id = db.Column(db.Integer, primary_key=True)
    credito_id = db.Column(db.ForeignKey('creditos_cobranza.id'), nullable=False, unique=True)
    capital_centavos = db.Column(db.BigInteger, nullable=False)
    tasa_anual = db.Column(db.Numeric(12, 10), nullable=False)
    plazo = db.Column(db.SmallInteger, nullable=False)
    creado_at = db.Column(db.DateTime(timezone=True), nullable=False)
    version = db.Column(db.String(40), nullable=False, default='frances-tea-v1')
    componentes = db.relationship('ComponenteCuota', order_by='ComponenteCuota.numero')


class ComponenteCuota(db.Model):
    __tablename__ = 'componentes_cuota'
    __table_args__ = (
        db.UniqueConstraint('plan_id', 'numero'),
        db.CheckConstraint('numero > 0 AND capital_centavos > 0 AND interes_centavos >= 0'),
    )

    cuota_id = db.Column(db.ForeignKey('cuotas_cobranza.id'), primary_key=True)
    plan_id = db.Column(db.ForeignKey('planes_financieros.id'), nullable=False)
    numero = db.Column(db.SmallInteger, nullable=False)
    capital_centavos = db.Column(db.BigInteger, nullable=False)
    interes_centavos = db.Column(db.BigInteger, nullable=False)
    cuota = db.relationship(CuotaCobranza)


class Cobro(db.Model):
    __tablename__ = 'cobros'
    __table_args__ = (
        db.UniqueConstraint('credito_id', 'solicitud_id'),
        db.CheckConstraint('saldo_favor_centavos BETWEEN 0 AND total_centavos'),
    )

    id = db.Column(db.Integer, primary_key=True)
    credito_id = db.Column(db.ForeignKey('creditos_cobranza.id'), nullable=False)
    solicitud_id = db.Column(db.String(36), nullable=False)
    autor_id = db.Column(db.ForeignKey('users.id'), nullable=False)
    autor_nombre = db.Column(db.String(100), nullable=False)
    creado_at = db.Column(db.DateTime(timezone=True), nullable=False)
    nota = db.Column(db.String(500), nullable=False)
    total_centavos = db.Column(db.BigInteger, nullable=False)
    saldo_favor_centavos = db.Column(db.BigInteger, nullable=False)

    medios = db.relationship('MedioCobro', order_by='MedioCobro.id', cascade='all, delete-orphan')
    imputaciones = db.relationship('ImputacionCobro', order_by='ImputacionCobro.id', cascade='all, delete-orphan')
    imputaciones_punitorio = db.relationship('ImputacionPunitorio', order_by='ImputacionPunitorio.id', cascade='all, delete-orphan')
    precancelacion = db.relationship('Precancelacion', uselist=False)
    comprobante = db.relationship('ComprobanteCobro', uselist=False, lazy='selectin', cascade='all, delete-orphan')


class ComprobanteCobro(db.Model):
    __tablename__ = 'comprobantes_cobro'

    cobro_id = db.Column(db.ForeignKey('cobros.id'), primary_key=True)
    datos = db.Column(db.JSON, nullable=False)


class MedioCobro(db.Model):
    __tablename__ = 'medios_cobro'
    __table_args__ = (db.CheckConstraint('monto_centavos > 0'),)

    id = db.Column(db.Integer, primary_key=True)
    cobro_id = db.Column(db.ForeignKey('cobros.id'), nullable=False, index=True)
    medio = db.Column(db.String(20), nullable=False)
    monto_centavos = db.Column(db.BigInteger, nullable=False)
    comprobante_url = db.Column(db.String(2048), nullable=False)


class ImputacionCobro(db.Model):
    __tablename__ = 'imputaciones_cobro'
    __table_args__ = (
        db.UniqueConstraint('cobro_id', 'cuota_id'),
        db.CheckConstraint('monto_centavos > 0'),
    )

    id = db.Column(db.Integer, primary_key=True)
    cobro_id = db.Column(db.ForeignKey('cobros.id'), nullable=False)
    cuota_id = db.Column(db.ForeignKey('cuotas_cobranza.id'), nullable=False)
    monto_centavos = db.Column(db.BigInteger, nullable=False)
    cuota = db.relationship(CuotaCobranza)


class ImputacionPunitorio(db.Model):
    __tablename__ = 'imputaciones_punitorio'
    __table_args__ = (
        db.UniqueConstraint('cobro_id', 'cuota_id'),
        db.CheckConstraint('monto_centavos > 0'),
    )

    id = db.Column(db.Integer, primary_key=True)
    cobro_id = db.Column(db.ForeignKey('cobros.id'), nullable=False)
    cuota_id = db.Column(db.ForeignKey('cuotas_cobranza.id'), nullable=False)
    monto_centavos = db.Column(db.BigInteger, nullable=False)
    cuota = db.relationship(CuotaCobranza)


class Precancelacion(db.Model):
    __tablename__ = 'precancelaciones'
    __table_args__ = (
        db.CheckConstraint('cuotas_pendientes > 0 AND monto_centavos > 0 AND ahorro_centavos >= 0'),
    )

    cobro_id = db.Column(db.ForeignKey('cobros.id'), primary_key=True)
    cuota_id = db.Column(db.ForeignKey('cuotas_cobranza.id'), nullable=False, unique=True)
    cuota_actual_id = db.Column(db.ForeignKey('cuotas_cobranza.id'), nullable=False)
    fecha_cotizacion = db.Column(db.Date, nullable=False)
    cuota_actual_centavos = db.Column(db.BigInteger, nullable=False)
    monto_original_centavos = db.Column(db.BigInteger, nullable=False)
    tasa_anual = db.Column(db.Numeric(12, 10), nullable=False)
    cuotas_pendientes = db.Column(db.SmallInteger, nullable=False)
    monto_centavos = db.Column(db.BigInteger, nullable=False)
    ahorro_centavos = db.Column(db.BigInteger, nullable=False)
    cuota = db.relationship(CuotaCobranza, foreign_keys=[cuota_id], back_populates='precancelacion')
    cuota_actual = db.relationship(CuotaCobranza, foreign_keys=[cuota_actual_id])


def fecha_operativa(instante=None):
    return (instante or datetime.now(timezone.utc)).astimezone(ZoneInfo('America/Argentina/Buenos_Aires')).date()


def fin_de_mes(fecha):
    return fecha.replace(day=monthrange(fecha.year, fecha.month)[1])


def fecha_mensual(fecha, meses):
    mes = fecha.year * 12 + fecha.month - 1 + meses
    anio, indice_mes = divmod(mes, 12)
    mes = indice_mes + 1
    return date(anio, mes, min(fecha.day, monthrange(anio, mes)[1]))


@click.command('seed-cobranzas-demo')
@with_appcontext
def seed_cobranzas_demo():
    """Carga créditos sintéticos sin modificar créditos ni cobros existentes."""
    hoy = fecha_operativa()
    anterior = hoy.replace(day=1) - timedelta(days=1)
    siguiente = fin_de_mes(hoy) + timedelta(days=1)
    ejemplos = (
        ('demo-cobranza-rodrigo', 'Familia Demo Ceibo', 'rodri@techo.org', 10, (hoy, siguiente), 5_000_000),
        ('demo-cobranza-julieta', 'Familia Demo Jacarandá', 'juli@techo.org', 20, (anterior, hoy, siguiente), 5_000_000),
        ('demo-cobranza-rodrigo-2', 'Familia Demo Lapacho', 'rodri@techo.org', 5, (anterior, hoy, siguiente), 6_500_000),
        ('demo-cobranza-julieta-2', 'Familia Demo Ombú', 'juli@techo.org', 10, (hoy, siguiente), 7_250_000),
    )
    insertados = 0
    for codigo, familia, email, dia, meses, monto in ejemplos:
        if db.session.scalar(select(CreditoCobranza.id).filter_by(referencia_demo=codigo)) is not None:
            continue
        responsable = db.session.scalar(select(User).filter_by(email=email, rol='microcreditos', activo=True))
        if responsable is None:
            raise click.ClickException(f'No se encontró el ejecutivo demo activo: {email}')
        db.session.add(CreditoCobranza(
            familia=familia, ejecutivo_id=responsable.id, dia_vencimiento=dia, referencia_demo=codigo,
            cuotas=[
                CuotaCobranza(ref=f'C-{i}', vencimiento=mes.replace(day=dia), monto_centavos=monto)
                for i, mes in enumerate(meses, start=1)
            ],
        ))
        insertados += 1
    db.session.commit()
    click.echo(f'Créditos demo nuevos: {insertados}')


@click.command('crear-credito-prueba')
@click.option('--referencia', required=True, help='Identificador de prueba único; repetirlo no modifica el crédito.')
@click.option('--familia', required=True)
@click.option('--ejecutivo', required=True, help='Email de un ejecutivo activo existente.')
@click.option('--capital', required=True, help='Capital financiado en pesos, sin separador de miles.')
@click.option('--tasa-anual', required=True, help='Tasa efectiva anual en porcentaje; admite hasta 8 decimales.')
@click.option('--plazo', required=True, type=click.IntRange(1, 360))
@click.option('--primer-vencimiento', required=True, help='Fecha YYYY-MM-DD; admite cualquier día del mes.')
@with_appcontext
def crear_credito_prueba(referencia, familia, ejecutivo, capital, tasa_anual, plazo, primer_vencimiento):
    """Crea un crédito sintético con plan francés y aplica los ICC disponibles."""
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,60}', referencia):
        raise click.ClickException('La referencia admite hasta 60 letras, números, guiones y guiones bajos.')
    if not familia.strip() or len(familia.strip()) > 100 or '\x00' in familia:
        raise click.ClickException('Ingresá una familia de prueba de hasta 100 caracteres.')
    if not re.fullmatch(r'\d{1,10}(?:[.,]\d{1,2})?', capital):
        raise click.ClickException('Ingresá el capital en pesos con hasta dos decimales, sin separador de miles.')
    if not re.fullmatch(r'\d{1,3}(?:[.,]\d{1,8})?', tasa_anual):
        raise click.ClickException('Ingresá la tasa anual efectiva en porcentaje con hasta ocho decimales.')
    try:
        capital_centavos = int(Decimal(capital.replace(',', '.')) * 100)
        tasa = Decimal(tasa_anual.replace(',', '.')) / 100
        primera = date.fromisoformat(primer_vencimiento)
        if primera.isoformat() != primer_vencimiento:
            raise ValueError('El primer vencimiento debe tener formato YYYY-MM-DD.')
        calculadas = plan_frances(capital_centavos, tasa, plazo)
        # Validar el último mes antes de persistir cualquier dato.
        fecha_mensual(primera, plazo - 1)
    except (ValueError, InvalidOperation) as error:
        raise click.ClickException(str(error)) from error

    codigo = f'demo-plan-{referencia}'
    if db.session.scalar(select(CreditoCobranza.id).filter_by(referencia_demo=codigo)) is not None:
        raise click.ClickException('La referencia ya existe. No se modificó el crédito ni su plan.')
    responsable = db.session.scalar(select(User).filter_by(email=ejecutivo, rol='microcreditos', activo=True))
    if responsable is None:
        raise click.ClickException('No se encontró un ejecutivo activo con ese email.')

    credito = CreditoCobranza(
        familia=f'Familia Prueba {familia.strip()}', ejecutivo_id=responsable.id,
        dia_vencimiento=primera.day, referencia_demo=codigo,
    )
    db.session.add(credito)
    db.session.flush()
    plan = PlanFinanciero(
        credito_id=credito.id, capital_centavos=capital_centavos, tasa_anual=tasa, plazo=plazo,
        creado_at=datetime.now(timezone.utc),
    )
    for numero, calculada in enumerate(calculadas, start=1):
        cuota = CuotaCobranza(
            ref=f'C-{numero}', vencimiento=fecha_mensual(primera, numero - 1),
            monto_centavos=calculada.monto_centavos,
        )
        credito.cuotas.append(cuota)
        plan.componentes.append(ComponenteCuota(
            cuota=cuota, numero=numero, capital_centavos=calculada.capital_centavos,
            interes_centavos=calculada.interes_centavos,
        ))
    db.session.add(plan)
    db.session.flush()
    from app.icc_store import fijar_cuotas_disponibles
    fijar_cuotas_disponibles([credito.id])
    db.session.commit()
    click.echo(f'Crédito de prueba #{credito.id} creado con {plazo} cuotas. No conectado a Odoo.')
