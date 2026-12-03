import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from sqlalchemy import select

from app import create_app
from app.models import User, db


class AdminInicialTest(unittest.TestCase):
    def setUp(self):
        temporal = TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        config = type('Config', (), {
            'TESTING': False,
            'SECRET_KEY': uuid4().hex,
            'JWT_SECRET_KEY': uuid4().hex + uuid4().hex,
            'SQLALCHEMY_DATABASE_URI': f'sqlite:///{(Path(temporal.name) / "test.db").as_posix()}',
        })
        self.app = create_app(config)
        with self.app.app_context():
            self.addCleanup(db.engine.dispose)
        self.runner = self.app.test_cli_runner()

    def test_crea_admin_y_no_permite_crear_otro_por_fuera_de_la_app(self):
        entrada = 'Administradora\nADMIN@ejemplo.org\nclave-segura-123\nclave-segura-123\n'
        resultado = self.runner.invoke(args=['crear-admin-inicial'], input=entrada)
        self.assertEqual(resultado.exit_code, 0, resultado.output)
        self.assertNotIn('clave-segura-123', resultado.output)
        with self.app.app_context():
            usuario = db.session.scalar(select(User))
            self.assertEqual((usuario.nombre, usuario.email, usuario.rol), ('Administradora', 'admin@ejemplo.org', 'admin'))
            self.assertTrue(usuario.check_password('clave-segura-123'))
        res = self.app.test_client().post('/api/auth/login', json={
            'email': 'admin@ejemplo.org', 'password': 'clave-segura-123',
        })
        self.assertEqual(res.status_code, 200)
        duplicado = self.runner.invoke(args=['crear-admin-inicial'], input=entrada)
        self.assertNotEqual(duplicado.exit_code, 0)
        self.assertIn('ya tiene usuarios', duplicado.output)
        with self.app.app_context():
            self.assertEqual(db.session.query(User).count(), 1)

    def test_no_crea_admin_con_credenciales_invalidas(self):
        resultado = self.runner.invoke(args=['crear-admin-inicial'], input='Nombre\nincorrecto\n123456\n123456\n')
        self.assertNotEqual(resultado.exit_code, 0)
        self.assertIn('Email inválido', resultado.output)
        with self.app.app_context():
            self.assertEqual(db.session.query(User).count(), 0)
