import time
from flask import Flask, current_app
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from app.config import Config
from app.models import db, User

jwt = JWTManager()

def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Extensiones
    CORS(app)
    db.init_app(app)
    jwt.init_app(app)

    # Blueprints
    from app.routes.auth import auth_bp
    from app.routes.users import users_bp
    from app.routes.collections import cobranzas_bp
    from app.routes.icc import icc_bp
    from app import icc_store
    from app.collections import crear_credito_prueba, seed_cobranzas_demo

    app.register_blueprint(auth_bp)
    app.register_blueprint(users_bp)
    app.register_blueprint(cobranzas_bp)
    app.register_blueprint(icc_bp)
    app.cli.add_command(seed_cobranzas_demo)
    app.cli.add_command(crear_credito_prueba)
    app.cli.add_command(icc_store.fijar_cuotas_icc)

    # Health check
    @app.route('/api/health', methods=['GET'])
    def health():
        return {'status': 'ok', 'app': 'TECHO Microcréditos API'}, 200

    # Inicializar base de datos con reintentos y compatibilidad de esquema
    with app.app_context():
        init_db_with_retries()

    return app

def init_db_with_retries(max_retries=10, delay=2):
    """Espera a que la base de datos esté lista e inicializa las tablas."""
    for attempt in range(1, max_retries + 1):
        try:
            db.create_all()
            # create_all no agrega columnas a tablas existentes.
            if db.engine.dialect.name == 'postgresql':
                with db.engine.begin() as conn:
                    conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"))
                    conn.execute(text("""
                        ALTER TABLE creditos_cobranza
                            ADD COLUMN IF NOT EXISTS telefono VARCHAR(30),
                            ADD COLUMN IF NOT EXISTS barrio VARCHAR(120)
                    """))
            if current_app.testing or current_app.config.get('SEED_DEMO_USERS'):
                seed_initial_users()
            print(">> Base de datos inicializada correctamente.")
            return
        except OperationalError as e:
            if attempt == max_retries:
                print(f">> Error fatal conectando a la base de datos tras {max_retries} intentos: {e}")
                raise e
            print(f">> Esperando conexión con la base de datos (intento {attempt}/{max_retries})...")
            time.sleep(delay)

def seed_initial_users():
    """Crea usuarios ejecutivos iniciales si la tabla de usuarios está vacía."""
    if User.query.count() == 0:
        usuarios_iniciales = [
            {'nombre': 'Rodrigo (Ejecutivo)', 'email': 'rodri@techo.org', 'password': 'techo123', 'rol': 'ejecutivo'},
            {'nombre': 'Julieta (Ejecutiva)', 'email': 'juli@techo.org', 'password': 'techo123', 'rol': 'ejecutivo'},
            {'nombre': 'Administrador TECHO', 'email': 'admin@techo.org', 'password': 'admin123', 'rol': 'admin'},
        ]
        for u in usuarios_iniciales:
            user = User(nombre=u['nombre'], email=u['email'], rol=u['rol'])
            user.set_password(u['password'])
            db.session.add(user)
        db.session.commit()
        print('>> Base de datos inicializada con usuarios demo (rodri@techo.org, juli@techo.org, admin@techo.org).')
