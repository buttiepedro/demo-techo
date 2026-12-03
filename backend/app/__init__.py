import time
from flask import Flask, current_app
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from sqlalchemy import inspect, text, update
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
    from app.routes.auth import auth_bp, crear_admin_inicial
    from app.routes.users import users_bp
    from app.routes.collections import cobranzas_bp
    from app.routes.icc import icc_bp
    from app.routes.sales import ventas_bp
    from app import icc_store
    from app.payment_sync import devengar_intereses_odoo
    from app.sales_sync import sincronizar_cotizaciones_odoo
    from app.collections import crear_credito_prueba, seed_cobranzas_demo

    app.register_blueprint(auth_bp)
    app.register_blueprint(users_bp)
    app.register_blueprint(cobranzas_bp)
    app.register_blueprint(icc_bp)
    app.register_blueprint(ventas_bp)
    app.cli.add_command(seed_cobranzas_demo)
    app.cli.add_command(crear_admin_inicial)
    app.cli.add_command(crear_credito_prueba)
    app.cli.add_command(icc_store.fijar_cuotas_icc)
    app.cli.add_command(devengar_intereses_odoo)
    app.cli.add_command(sincronizar_cotizaciones_odoo)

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
            with db.engine.begin() as conn:
                columnas_ventas = {c['name'] for c in inspect(conn).get_columns('cotizaciones')}
                if 'error_sincronizacion' not in columnas_ventas:
                    condicional = 'IF NOT EXISTS ' if db.engine.dialect.name == 'postgresql' else ''
                    conn.execute(text(
                        f'ALTER TABLE cotizaciones ADD COLUMN {condicional}error_sincronizacion VARCHAR(500)'
                    ))
                columnas_cuenta = {c['name'] for c in inspect(conn).get_columns('cuentas_credito_odoo')}
                if 'error_devengamiento' not in columnas_cuenta:
                    condicional = 'IF NOT EXISTS ' if db.engine.dialect.name == 'postgresql' else ''
                    conn.execute(text(
                        f'ALTER TABLE cuentas_credito_odoo ADD COLUMN {condicional}error_devengamiento VARCHAR(500)'
                    ))
                if 'error_icc' not in columnas_cuenta:
                    condicional = 'IF NOT EXISTS ' if db.engine.dialect.name == 'postgresql' else ''
                    conn.execute(text(
                        f'ALTER TABLE cuentas_credito_odoo ADD COLUMN {condicional}error_icc VARCHAR(500)'
                    ))
                columnas = {c['name'] for c in inspect(conn).get_columns('aplicaciones_pago_odoo')}
                if 'concepto' not in columnas:
                    condicional = 'IF NOT EXISTS ' if db.engine.dialect.name == 'postgresql' else ''
                    conn.execute(text(
                        f"ALTER TABLE aplicaciones_pago_odoo ADD COLUMN {condicional}concepto VARCHAR(15) NOT NULL DEFAULT 'anticipo'"
                    ))
                conn.execute(text(
                    'CREATE UNIQUE INDEX IF NOT EXISTS uq_aplicacion_odoo_componente '
                    'ON aplicaciones_pago_odoo (medio_id, cuota_id, concepto)'
                ))
            db.session.execute(update(User).where(User.rol == 'ejecutivo').values(rol='microcreditos'))
            db.session.commit()
            # create_all no agrega columnas a tablas existentes.
            if db.engine.dialect.name == 'postgresql':
                with db.engine.begin() as conn:
                    conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"))
                    conn.execute(text("""
                        ALTER TABLE creditos_cobranza
                            ADD COLUMN IF NOT EXISTS telefono VARCHAR(30),
                            ADD COLUMN IF NOT EXISTS barrio VARCHAR(120)
                    """))
                    checks = inspect(conn).get_check_constraints('creditos_cobranza')
                    if not any(
                        'dia_vencimiento' in (check.get('sqltext') or '').lower()
                        and 'between 1 and 31' in (check.get('sqltext') or '').lower()
                        for check in checks
                    ):
                        preparador = conn.dialect.identifier_preparer
                        for check in checks:
                            if 'dia_vencimiento' in (check.get('sqltext') or '').lower():
                                nombre = preparador.quote(check['name'])
                                conn.execute(text(f'ALTER TABLE creditos_cobranza DROP CONSTRAINT {nombre}'))
                        conn.execute(text(
                            'ALTER TABLE creditos_cobranza ADD CONSTRAINT '
                            'ck_creditos_cobranza_dia_vencimiento '
                            'CHECK (dia_vencimiento BETWEEN 1 AND 31)'
                        ))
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
            {'nombre': 'Rodrigo (Ejecutivo)', 'email': 'rodri@techo.org', 'password': 'techo123', 'rol': 'microcreditos'},
            {'nombre': 'Julieta (Ejecutiva)', 'email': 'juli@techo.org', 'password': 'techo123', 'rol': 'microcreditos'},
            {'nombre': 'Administrador TECHO', 'email': 'admin@techo.org', 'password': 'admin123', 'rol': 'admin'},
        ]
        for u in usuarios_iniciales:
            user = User(nombre=u['nombre'], email=u['email'], rol=u['rol'])
            user.set_password(u['password'])
            db.session.add(user)
        db.session.commit()
        print('>> Base de datos inicializada con usuarios demo (rodri@techo.org, juli@techo.org, admin@techo.org).')
