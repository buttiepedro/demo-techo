from datetime import datetime, timezone

from app.models import db


class Cotizacion(db.Model):
    __tablename__ = 'cotizaciones'

    id = db.Column(db.Integer, primary_key=True)
    solicitud_id = db.Column(db.String(36), nullable=False, unique=True)
    autor_id = db.Column(db.ForeignKey('users.id'), nullable=False)
    responsable_id = db.Column(db.ForeignKey('users.id'), nullable=False)
    creado_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    datos = db.Column(db.JSON, nullable=False)
    estado = db.Column(db.String(20), nullable=False, default='creando')
    odoo_id = db.Column(db.Integer, unique=True)
    odoo_nombre = db.Column(db.String(80))
    total_centavos = db.Column(db.BigInteger)
    error_sincronizacion = db.Column(db.String(500))

    responsable = db.relationship('User', foreign_keys=[responsable_id])
    confirmacion = db.relationship('ConfirmacionVenta', uselist=False, back_populates='cotizacion')


class ConfirmacionVenta(db.Model):
    __tablename__ = 'confirmaciones_venta'

    cotizacion_id = db.Column(db.ForeignKey('cotizaciones.id'), primary_key=True)
    autor_id = db.Column(db.ForeignKey('users.id'), nullable=False)
    creado_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    actualizado_at = db.Column(db.DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    etapa = db.Column(db.String(30), nullable=False, default='pendiente')
    error = db.Column(db.String(500))
    resumen = db.Column(db.JSON, nullable=False)
    termino_id = db.Column(db.Integer, unique=True)
    factura_id = db.Column(db.Integer, unique=True)
    factura_numero = db.Column(db.String(100))
    credito_id = db.Column(db.ForeignKey('creditos_cobranza.id'), unique=True)
    cotizacion = db.relationship(Cotizacion, back_populates='confirmacion')
    credito = db.relationship('CreditoCobranza', backref=db.backref('venta_odoo', uselist=False))
