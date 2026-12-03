import re
import click
from datetime import datetime, timedelta
from flask import Blueprint, request, jsonify
from flask.cli import with_appcontext
from flask_jwt_extended import (
    create_access_token,
    create_refresh_token,
    jwt_required,
    get_jwt_identity,
    get_jwt
)
from app.models import db, User, RefreshToken, ROLES

auth_bp = Blueprint('auth', __name__, url_prefix='/api/auth')

EMAIL_REGEX = r'^[\w\.-]+@[\w\.-]+\.\w+$'

def validar_credenciales(email: str, password: str):
    if not email or not re.match(EMAIL_REGEX, email):
        return 'Email inválido o no provisto'
    if not password or len(password) < 6:
        return 'La contraseña debe tener al menos 6 caracteres'
    return None


@click.command('crear-admin-inicial')
@click.option('--nombre', prompt='Nombre')
@click.option('--email', prompt='Correo')
@click.password_option(prompt='Contraseña', confirmation_prompt='Repetí la contraseña')
@with_appcontext
def crear_admin_inicial(nombre, email, password):
    """Crea el primer administrador en una base sin usuarios."""
    nombre, email = nombre.strip(), email.strip().lower()
    if User.query.first() is not None:
        raise click.ClickException('La base ya tiene usuarios. Usá la gestión de usuarios de la app.')
    if not nombre or len(nombre) > 100 or len(email) > 120:
        raise click.ClickException('Nombre o correo inválido.')
    error = validar_credenciales(email, password)
    if error:
        raise click.ClickException(error)
    if len(password.encode('utf-8')) > 72:
        raise click.ClickException('La contraseña no puede superar 72 bytes.')
    usuario = User(nombre=nombre, email=email, rol='admin', activo=True)
    usuario.set_password(password)
    db.session.add(usuario)
    db.session.commit()
    click.echo('Administrador inicial creado.')

@auth_bp.route('/register', methods=['POST'])
@jwt_required()
def register():
    """Solo administradores pueden crear nuevos usuarios en producción."""
    admin = db.session.get(User, int(get_jwt_identity()))
    if admin is None or not admin.activo or admin.rol != 'admin':
        return jsonify({'error': 'Solo administradores pueden dar de alta nuevos usuarios'}), 403

    data = request.get_json() or {}
    nombre = data.get('nombre', '').strip()
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')
    rol = data.get('rol', 'microcreditos').strip().lower()

    if not nombre:
        return jsonify({'error': 'El nombre es obligatorio'}), 400

    error_val = validar_credenciales(email, password)
    if error_val:
        return jsonify({'error': error_val}), 400

    if rol not in ROLES:
        return jsonify({'error': 'Rol no permitido'}), 400

    if User.query.filter_by(email=email).first():
        return jsonify({'error': 'El email ya se encuentra registrado en el sistema'}), 409

    user = User(nombre=nombre, email=email, rol=rol)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()

    return jsonify({
        'message': 'Usuario creado exitosamente',
        'user': user.to_dict()
    }), 201

@auth_bp.route('/login', methods=['POST'])
def login():
    data = request.get_json() or {}
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')

    if not email or not password:
        return jsonify({'error': 'Credenciales incompletas'}), 400

    user = User.query.filter_by(email=email).first()
    if not user or not user.check_password(password):
        # Mensaje genérico para prevenir enumeración de usuarios
        return jsonify({'error': 'Credenciales inválidas'}), 401

    if not user.activo:
        return jsonify({'error': 'Cuenta suspendida o inactiva. Contacte al administrador'}), 403

    # Token de acceso corto (1 hora) y Refresh Token largo (7 días)
    access_token = create_access_token(
        identity=str(user.id),
        expires_delta=timedelta(hours=1),
        additional_claims={'rol': user.rol, 'nombre': user.nombre}
    )
    refresh_token = create_refresh_token(
        identity=str(user.id),
        expires_delta=timedelta(days=7)
    )

    # Registrar refresh token en BD
    rt = RefreshToken(
        token=refresh_token,
        user_id=user.id,
        expires_at=datetime.utcnow() + timedelta(days=7)
    )
    db.session.add(rt)
    db.session.commit()

    return jsonify({
        'token': access_token,
        'refreshToken': refresh_token,
        'user': user.to_dict()
    }), 200

@auth_bp.route('/refresh', methods=['POST'])
@jwt_required(refresh=True)
def refresh():
    """Renueva el access token a partir del refresh token válido y no revocado."""
    user_id = int(get_jwt_identity())
    raw_jwt = get_jwt()

    user = User.query.get(user_id)
    if not user or not user.activo:
        return jsonify({'error': 'Usuario no válido o inactivo'}), 401

    new_access_token = create_access_token(
        identity=str(user.id),
        expires_delta=timedelta(hours=1),
        additional_claims={'rol': user.rol, 'nombre': user.nombre}
    )

    return jsonify({'token': new_access_token}), 200

@auth_bp.route('/logout', methods=['POST'])
@jwt_required()
def logout():
    """Cierra la sesión y revoca los refresh tokens activos del usuario."""
    user_id = int(get_jwt_identity())
    RefreshToken.query.filter_by(user_id=user_id, revoked=False).update({'revoked': True})
    db.session.commit()
    return jsonify({'message': 'Sesión cerrada exitosamente'}), 200

@auth_bp.route('/me', methods=['GET'])
@jwt_required()
def me():
    user_id = int(get_jwt_identity())
    user = User.query.get(user_id)
    if not user or not user.activo:
        return jsonify({'error': 'Usuario no encontrado o inactivo'}), 404
    return jsonify({'user': user.to_dict()}), 200

@auth_bp.route('/change-password', methods=['POST'])
@jwt_required()
def change_password():
    user_id = int(get_jwt_identity())
    data = request.get_json() or {}
    current_pass = data.get('currentPassword', '')
    new_pass = data.get('newPassword', '')

    if not current_pass or not new_pass:
        return jsonify({'error': 'Todos los campos son obligatorios'}), 400

    if len(new_pass) < 6:
        return jsonify({'error': 'La nueva contraseña debe tener al menos 6 caracteres'}), 400

    user = User.query.get(user_id)
    if not user or not user.check_password(current_pass):
        return jsonify({'error': 'La contraseña actual es incorrecta'}), 400

    user.set_password(new_pass)
    # Revocar sesiones previas por seguridad
    RefreshToken.query.filter_by(user_id=user.id, revoked=False).update({'revoked': True})
    db.session.commit()

    return jsonify({'message': 'Contraseña actualizada con éxito'}), 200
