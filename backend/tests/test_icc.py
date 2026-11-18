import unittest
from unittest.mock import patch
from uuid import uuid4

from flask_jwt_extended import create_access_token
from sqlalchemy import select

from app import create_app
from app.models import User, db


def fila_mensual(**cambios):
    return {
        'indicador': 'ICC', 'codigo_apertura': '0', 'clasificador': 'ICC 93',
        'nivel': 'Nivel general', 'region': 'GBA', 'tipo_de_indicador': 'v_m',
        'unidad_de_medida': 'Porcentaje', 'periodo': '202604', 'anio': 2026,
        'mes': 4, 'valor': 3.9, 'observaciones': None,
        **cambios,
    }


class ConsultaICCTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config = type('ConfigICCPruebas', (), {
            'TESTING': True,
            'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
            'JWT_SECRET_KEY': uuid4().hex + uuid4().hex,
            'INDEC_API_URL': 'https://icc.example.invalid/base/',
            'INDEC_API_KEY': 'token-sintetico',
        })
        cls.app = create_app(config)
        with cls.app.app_context():
            usuario = db.session.scalar(select(User).filter_by(email='rodri@techo.org'))
            token = create_access_token(identity=str(usuario.id))
        cls.auth = {'Authorization': f'Bearer {token}'}

    def test_solo_variacion_mensual_del_nivel_general_gba(self):
        filas = [
            fila_mensual(tipo_de_indicador='Indice', valor=1590.9181, unidad_de_medida='Unidad'),
            fila_mensual(tipo_de_indicador='v_acum', valor=10.7),
            fila_mensual(tipo_de_indicador='v_ia', valor=31.0),
            fila_mensual(codigo_apertura='03', nivel='Capitulo', valor=3.8),
            fila_mensual(region='Otra', valor=20),
            fila_mensual(),
            fila_mensual(periodo='202605', mes=5, valor=-0.1, observaciones='* Dato provisorio'),
            fila_mensual(periodo='202606', mes=6, valor=None),
        ]
        with patch('app.routes.icc.requests.get') as proveedor:
            proveedor.return_value.status_code = 200
            proveedor.return_value.json.return_value = filas
            res = self.app.test_client().get('/api/icc/indec?anio=2026', headers=self.auth)
        self.assertEqual(res.status_code, 200, res.json)
        self.assertEqual(res.json, {'anio': 2026, 'indices': [
            {'periodo': '2026-05', 'variacionPct': -0.1, 'estado': 'provisorio', 'observaciones': '* Dato provisorio'},
            {'periodo': '2026-04', 'variacionPct': 3.9, 'estado': 'sin_marca', 'observaciones': None},
        ]})
        args, kwargs = proveedor.call_args
        self.assertEqual(args, ('https://icc.example.invalid/base/icc_precios_construccion',))
        self.assertEqual(kwargs['params']['anio'], 'eq.2026')
        self.assertEqual(kwargs['params']['tipo_de_indicador'], 'eq.v_m')
        self.assertEqual(kwargs['headers']['Authorization'], 'Bearer token-sintetico')
        self.assertFalse(kwargs['allow_redirects'])

    @patch('app.routes.icc.requests.get')
    def test_rechaza_acceso_anonimo_y_filtro_anio_invalido(self, proveedor):
        cliente = self.app.test_client()
        self.assertEqual(cliente.get('/api/icc/indec?anio=2026').status_code, 401)
        self.assertEqual(cliente.get('/api/icc/indec?anio=eq.2026', headers=self.auth).status_code, 400)
        proveedor.assert_not_called()

    @patch('app.routes.icc.requests.get')
    def test_no_publica_payload_de_error_ni_datos_contradictorios(self, proveedor):
        cliente = self.app.test_client()
        proveedor.return_value.status_code = 401
        proveedor.return_value.text = 'Detalle interno del proveedor'
        prohibido = cliente.get('/api/icc/indec?anio=2026', headers=self.auth)
        self.assertEqual(prohibido.status_code, 502)
        self.assertNotIn('Detalle interno', prohibido.json['error'])
        proveedor.return_value.status_code = 200
        proveedor.return_value.json.return_value = [fila_mensual(), fila_mensual(valor=7)]
        duplicado = cliente.get('/api/icc/indec?anio=2026', headers=self.auth)
        self.assertEqual(duplicado.status_code, 502)
        self.assertNotIn('indices', duplicado.json)
