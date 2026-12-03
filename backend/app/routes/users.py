import re
from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
from app.models import db, User, RefreshToken, ROLES

users_bp = Blueprint('users', __name__, url_prefix='/api/users')
EMAIL_REGEX = r'^[\w\.-]+@[\w\.-]+\.\w+$'

def is_admin():
    user = db.session.get(User, int(get_jwt_identity()))
    return user is not None and user.activo and user.rol == 'admin'

# ==========================================
# RUTAS PARA EL PROPIO USUARIO (Cualquier rol)
# ==========================================

@users_bp.route('/profile', methods=['PUT'])
@jwt_required()
def update_own_profile():
    """Permite al usuario logueado editar su propio nombre y/o email."""
    user_id = int(get_jwt_identity())
    user = User.query.get(user_id)
    if not user or not user.activo:
        return jsonify({'error': 'Usuario no encontrado o inactivo'}), 404

    data = request.get_json() or {}
    nombre = data.get('nombre', '').strip()
    email = data.get('email', '').strip().lower()

    if not nombre:
        return jsonify({'error': 'El nombre es obligatorio'}), 400

    if email and not re.match(EMAIL_REGEX, email):
        return jsonify({'error': 'Formato de correo inválido'}), 400

    # Si cambió el email, verificar que no esté ocupado
    if email and email != user.email:
        if User.query.filter_by(email=email).first():
            return jsonify({'error': 'El email ya está en uso por otra cuenta'}), 409
        user.email = email

    user.nombre = nombre
    db.session.commit()

    return jsonify({
        'message': 'Perfil actualizado con éxito',
        'user': user.to_dict()
    }), 200

# ==========================================
# RUTAS DE ADMINISTRACIÓN (Solo rol 'admin')
# ==========================================

@users_bp.route('', methods=['GET'])
@jwt_required()
def get_all_users():
    """Listado completo de usuarios (activos e inactivos). Solo Admin."""
    if not is_admin():
        return jsonify({'error': 'Acceso no autorizado'}), 403

    users = User.query.order_by(User.id.asc()).all()
    return jsonify({'users': [u.to_dict() for u in users]}), 200

@users_bp.route('', methods=['POST'])
@jwt_required()
def create_user():
    """Creación de nuevo usuario por parte del Admin."""
    if not is_admin():
        return jsonify({'error': 'Acceso no autorizado'}), 403

    data = request.get_json() or {}
    nombre = data.get('nombre', '').strip()
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')
    rol = data.get('rol', 'microcreditos').strip().lower()

    if not nombre or not email or not password:
        return jsonify({'error': 'Nombre, email y contraseña son obligatorios'}), 400

    if not re.match(EMAIL_REGEX, email):
        return jsonify({'error': 'Formato de correo inválido'}), 400

    if len(password) < 6:
        return jsonify({'error': 'La contraseña debe tener al menos 6 caracteres'}), 400

    if rol not in ROLES:
        return jsonify({'error': 'Rol inválido'}), 400

    if User.query.filter_by(email=email).first():
        return jsonify({'error': 'El email ya está registrado'}), 409

    new_user = User(nombre=nombre, email=email, rol=rol, activo=True)
    new_user.set_password(password)
    db.session.add(new_user)
    db.session.commit()

    return jsonify({
        'message': 'Usuario creado exitosamente',
        'user': new_user.to_dict()
    }), 201

@users_bp.route('/<int:user_id>', methods=['PUT'])
@jwt_required()
def update_user_by_admin(user_id):
    """Editar datos de cualquier usuario (nombre, email, rol, reset password). Solo Admin."""
    if not is_admin():
        return jsonify({'error': 'Acceso no autorizado'}), 403

    user = User.query.get(user_id)
    if not user:
        return jsonify({'error': 'Usuario no encontrado'}), 404

    data = request.get_json() or {}
    nombre = data.get('nombre', '').strip()
    email = data.get('email', '').strip().lower()
    rol = data.get('rol', '').strip().lower()
    password = data.get('password')

    if nombre:
        user.nombre = nombre

    if email and email != user.email:
        if not re.match(EMAIL_REGEX, email):
            return jsonify({'error': 'Formato de correo inválido'}), 400
        if User.query.filter_by(email=email).first():
            return jsonify({'error': 'El email ya está registrado'}), 409
        user.email = email

    if rol and rol not in ROLES:
        return jsonify({'error': 'Rol inválido'}), 400
    if rol:
        user.rol = rol

    if password:
        if len(password) < 6:
            return jsonify({'error': 'La contraseña debe tener al menos 6 caracteres'}), 400
        user.set_password(password)
        # Revocar sesiones del usuario modificado
        RefreshToken.query.filter_by(user_id=user.id, revoked=False).update({'revoked': True})

    db.session.commit()

    return jsonify({
        'message': 'Usuario actualizado exitosamente',
        'user': user.to_dict()
    }), 200

@users_bp.route('/<int:user_id>/toggle-status', methods=['PATCH'])
@jwt_required()
def toggle_user_status(user_id):
    """Activar o desactivar usuario. Solo Admin."""
    if not is_admin():
        return jsonify({'error': 'Acceso no autorizado'}), 403

    current_user_id = int(get_jwt_identity())
    if current_user_id == user_id:
        return jsonify({'error': 'No podés desactivar tu propia cuenta en sesión'}), 400

    user = User.query.get(user_id)
    if not user:
        return jsonify({'error': 'Usuario no encontrado'}), 404

    user.activo = not user.activo
    if not user.activo:
        # Revocar sesiones si fue desactivado
        RefreshToken.query.filter_by(user_id=user.id, revoked=False).update({'revoked': True})

    db.session.commit()

    return jsonify({
        'message': f"Usuario {'activado' if user.activo else 'desactivado'} con éxito",
        'user': user.to_dict()
    }), 200

# ==========================================
# RUTAS PÚBLICAS / UTILIDAD OPERATIVA
# ==========================================

@users_bp.route('/ejecutivos', methods=['GET'])
@jwt_required()
def get_ejecutivos():
    """Listado de ejecutivos activos para asignar a cobranzas."""
    user = db.session.get(User, int(get_jwt_identity()))
    if not user or not user.activo or user.rol not in ROLES:
        return jsonify({'error': 'Acceso no autorizado'}), 403
    ejecutivos = User.query.filter_by(activo=True, rol='microcreditos').all()
    return jsonify({
        'ejecutivos': [{'id': u.id, 'nombre': u.nombre, 'email': u.email, 'rol': u.rol} for u in ejecutivos]
    }), 200
