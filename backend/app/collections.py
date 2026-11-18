from calendar import monthrange
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import click
from flask.cli import with_appcontext
from sqlalchemy import select

from app.models import User, db


class CreditoCobranza(db.Model):
    __tablename__ = 'creditos_cobranza'
    __table_args__ = (db.CheckConstraint('dia_vencimiento IN (5, 10, 20)'),)

    id = db.Column(db.Integer, primary_key=True)
    familia = db.Column(db.String(120), nullable=False)
    telefono = db.Column(db.String(30))
    barrio = db.Column(db.String(120))
    ejecutivo_id = db.Column(db.ForeignKey('users.id'), nullable=False, index=True)
    dia_vencimiento = db.Column(db.SmallInteger, nullable=False)
    referencia_demo = db.Column(db.String(80), unique=True)

    ejecutivo = db.relationship(User)
    cuotas = db.relationship('CuotaCobranza', order_by='(CuotaCobranza.vencimiento, CuotaCobranza.id)')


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

    @property
    def saldo(self):
        return self.monto_centavos - self.pagado_centavos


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


def fecha_operativa(instante=None):
    return (instante or datetime.now(timezone.utc)).astimezone(ZoneInfo('America/Argentina/Buenos_Aires')).date()


def fin_de_mes(fecha):
    return fecha.replace(day=monthrange(fecha.year, fecha.month)[1])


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
        responsable = db.session.scalar(select(User).filter_by(email=email, rol='ejecutivo', activo=True))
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
