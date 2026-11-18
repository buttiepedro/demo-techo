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
