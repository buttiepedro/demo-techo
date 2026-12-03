from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
import bcrypt

db = SQLAlchemy()
ROLES = ('admin', 'ventas', 'microcreditos')

class User(db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    rol = db.Column(db.String(50), default='microcreditos', nullable=False)
    activo = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def set_password(self, password: str):
        salt = bcrypt.gensalt(rounds=12)
        self.password_hash = bcrypt.hashpw(password.encode('utf-8'), salt).decode('utf-8')

    def check_password(self, password: str) -> bool:
        if not self.password_hash:
            return False
        return bcrypt.checkpw(password.encode('utf-8'), self.password_hash.encode('utf-8'))

    def to_dict(self):
        return {
            'id': self.id,
            'nombre': self.nombre,
            'email': self.email,
            'rol': self.rol,
            'activo': self.activo,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }

class RefreshToken(db.Model):
    __tablename__ = 'refresh_tokens'

    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(500), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    revoked = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('refresh_tokens', lazy=True))


class TasaPunitorio(db.Model):
    __tablename__ = 'tasas_punitorio'
    __table_args__ = (
        db.CheckConstraint('tasa_anual_pct >= 0 AND tasa_anual_pct < 10000'),
        db.Index('ix_tasas_punitorio_vigencia_id', 'vigencia_desde', 'id'),
    )

    id = db.Column(db.Integer, primary_key=True)
    tasa_anual_pct = db.Column(db.Numeric(8, 4), nullable=False)
    vigencia_desde = db.Column(db.Date, nullable=False)
    autor_id = db.Column(db.ForeignKey('users.id'), nullable=False)
    autor_nombre = db.Column(db.String(100), nullable=False)
    creado_at = db.Column(db.DateTime(timezone=True), nullable=False)
