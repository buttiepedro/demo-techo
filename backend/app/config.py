import os

db_url = os.environ.get('DATABASE_URL', '')

# Compatibilidad con URLs de postgres
if db_url.startswith('postgres://'):
    db_url = db_url.replace('postgres://', 'postgresql+psycopg2://', 1)
elif db_url.startswith('postgresql://') and not db_url.startswith('postgresql+'):
    db_url = db_url.replace('postgresql://', 'postgresql+psycopg2://', 1)
elif db_url.startswith('sqlite:///'):
    db_path = db_url.replace('sqlite:///', '')
    db_dir = os.path.dirname(db_path)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY')
    JWT_SECRET_KEY = os.environ.get('JWT_SECRET_KEY')
    SQLALCHEMY_DATABASE_URI = db_url or None
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SEED_DEMO_USERS = os.environ.get('SEED_DEMO_USERS') == '1'
    INDEC_API_URL = os.environ.get('INDEC_API_URL', '')
    INDEC_API_KEY = os.environ.get('INDEC_API_KEY', '')
    ODOO_URL = os.environ.get('ODOO_URL', '')
    ODOO_API_KEY = os.environ.get('ODOO_API_KEY', '')
    ODOO_DB = os.environ.get('ODOO_DB', '')
    ODOO_CONFIRMACION_HABILITADA = os.environ.get('ODOO_CONFIRMACION_HABILITADA') == '1'
    ODOO_DIARIO_VENTAS_ID = os.environ.get(
        'ODOO_DIARIO_VENTAS_ID', os.environ.get('ODOO_DIARIO_ANTICIPO_ID', ''),
    )
    ODOO_COBROS_HABILITADOS = os.environ.get('ODOO_COBROS_HABILITADOS') == '1'
    ODOO_INTERESES_HABILITADOS = os.environ.get('ODOO_INTERESES_HABILITADOS') == '1'
    ODOO_NOTAS_ICC_HABILITADAS = os.environ.get('ODOO_NOTAS_ICC_HABILITADAS') == '1'
    ODOO_NOTAS_PUNITORIO_HABILITADAS = os.environ.get('ODOO_NOTAS_PUNITORIO_HABILITADAS') == '1'
    ODOO_PUNITORIO_SIN_IMPUESTOS_VALIDADO = os.environ.get('ODOO_PUNITORIO_SIN_IMPUESTOS_VALIDADO') == '1'
    ODOO_PRECANCELACIONES_HABILITADAS = os.environ.get('ODOO_PRECANCELACIONES_HABILITADAS') == '1'
    ODOO_INTERES_SIN_IMPUESTOS_VALIDADO = os.environ.get('ODOO_INTERES_SIN_IMPUESTOS_VALIDADO') == '1'
    ODOO_CUENTA_INTERES_ID = os.environ.get('ODOO_CUENTA_INTERES_ID', '')
    ODOO_CUENTA_INTERES_DIFERIDO_ID = os.environ.get('ODOO_CUENTA_INTERES_DIFERIDO_ID', '')
    ODOO_DIARIO_DEVENGAMIENTO_ID = os.environ.get('ODOO_DIARIO_DEVENGAMIENTO_ID', '')
