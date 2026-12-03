from datetime import date
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from flask_jwt_extended import create_access_token
import requests
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url

from app import create_app, init_db_with_retries
from app.collections import Cobro, CreditoCobranza, PlanFinanciero
from app.models import User, db
from app.odoo import ErrorOdoo, Odoo
from app.sales import ConfirmacionVenta, Cotizacion
from app.sales_confirmation import vencimientos
from app.sales_sync import sincronizar_cotizacion


class VentasTest(unittest.TestCase):
    def setUp(self):
        test_url = os.environ.get('TECHO_TEST_DATABASE_URL')
        if test_url:
            url = make_url(test_url)
            schema = f'ventas_test_{uuid4().hex}'
            engine = create_engine(url)
            with engine.begin() as conn:
                conn.execute(text(f'CREATE SCHEMA {schema}'))
            self.addCleanup(engine.dispose)
            self.addCleanup(self.borrar_schema, engine, schema)
            db_url = url.update_query_dict({'options': f'-csearch_path={schema}'})
        else:
            tmp = TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            db_url = f'sqlite:///{(Path(tmp.name) / "ventas.db").as_posix()}'
        config = type('TestConfig', (), {
            'TESTING': True, 'JWT_SECRET_KEY': uuid4().hex + uuid4().hex,
            'SQLALCHEMY_DATABASE_URI': db_url,
            'ODOO_URL': 'https://odoo.example.test/odoo/sales', 'ODOO_API_KEY': 'test-key',
        })
        self.app = create_app(config)
        self.client = self.app.test_client()
        with self.app.app_context():
            self.addCleanup(db.engine.dispose)
            responsable = db.session.scalar(select(User).where(User.rol == 'microcreditos'))
            self.responsable_id = responsable.id
            self.auth = {}
            for rol in ('ventas', 'admin', 'microcreditos'):
                usuario = User(nombre=rol, email=f'{rol}@example.test', rol=rol, activo=True, password_hash='')
                db.session.add(usuario)
                db.session.flush()
                self.auth[rol] = {'Authorization': f'Bearer {create_access_token(identity=str(usuario.id), additional_claims={"rol": "admin"})}'}
            db.session.commit()
        self.datos = {
            'solicitudId': str(uuid4()), 'partnerId': 10, 'productoId': 20,
            'responsableId': self.responsable_id, 'ubicacion': 'Buenos Aires', 'precioCentavos': 100_000_000,
            'anticipoTipo': 'porcentaje', 'anticipoValor': '25', 'anticipoCuotas': 3,
            'plazo': 24, 'tasaAnualPct': '10', 'vencimientoAnticipo': '2027-01-10',
            'vencimientoPrimeraCuota': '2027-04-10', 'validez': '2026-12-30',
        }
        self.odoo = Mock(spec=Odoo)
        self.pedido = {
            'id': 100, 'name': 'S00100', 'state': 'draft', 'amount_total': 1_000_000,
            'partner_id': [10, 'Familia de prueba'], 'currency_id': [1, 'ARS'],
        }
        self.odoo.categorias_vivienda.return_value = [3]
        self.odoo.call.return_value = [100]
        self.odoo.search_read.side_effect = self.filas
        self.parche = patch('app.routes.sales.Odoo', return_value=self.odoo)
        self.parche.start()
        self.addCleanup(self.parche.stop)

    @staticmethod
    def borrar_schema(engine, schema):
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))

    def filas(self, model, domain, fields, **kwargs):
        if model == 'res.partner':
            return [{
                'id': 10, 'name': 'Familia de prueba', 'phone': False,
                'property_product_pricelist': [7, 'ARS'],
                'property_account_receivable_id': [88, 'Cartera microcréditos'],
            }]
        if model == 'product.product':
            return [{'id': 20, 'display_name': 'Vivienda de prueba'}]
        if model == 'product.pricelist':
            return [{'id': 7, 'currency_id': [1, 'ARS']}]
        if model == 'sale.order':
            return [self.pedido]
        raise AssertionError(model)

    def crear(self, datos=None, rol='ventas'):
        return self.client.post('/api/ventas/cotizaciones', json=datos or self.datos, headers=self.auth[rol])

    def test_cotizacion_idempotente_y_condiciones_sin_crear_credito(self):
        res = self.crear()
        self.assertEqual(res.status_code, 201, res.json)
        fila = res.json['cotizacion']
        self.assertEqual(fila['datos']['anticipoCentavos'], 25_000_000)
        self.assertEqual(fila['totalCentavos'], 100_000_000)
        self.assertEqual(fila['responsable']['id'], self.responsable_id)
        self.assertEqual(self.crear().status_code, 200)
        self.odoo.call.assert_called_once()
        model, method, body = self.odoo.call.call_args.args
        self.assertEqual((model, method), ('sale.order', 'create'))
        pedido = body['vals_list'][0]
        self.assertEqual(pedido['pricelist_id'], 7)
        self.assertEqual(pedido['order_line'][0][2]['product_id'], 20)
        self.assertIn('TEA 10 %', pedido['note'])
        with self.app.app_context():
            self.assertEqual(db.session.query(CreditoCobranza).count(), 0)
            self.assertEqual(db.session.query(Cotizacion).count(), 1)
        alterados = {**self.datos, 'precioCentavos': 90_000_000}
        self.assertEqual(self.crear(alterados).status_code, 409)

    def test_ubicacion_es_obligatoria_y_se_guarda_en_cotizacion(self):
        sin_ubicacion = {k: v for k, v in self.datos.items() if k != 'ubicacion'}
        self.assertEqual(self.crear(sin_ubicacion).status_code, 400)
        res = self.crear({**self.datos, 'ubicacion': 'Posadas'})
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cotizacion']['datos']['entrada']['ubicacion'], 'Posadas')
        self.assertIn('Ubicación: Posadas', self.odoo.call.call_args.args[2]['vals_list'][0]['note'])

    def test_anticipo_fijo_y_validaciones_antes_de_contactar_odoo(self):
        for cambio in (
            {'anticipoValor': '100'}, {'plazo': 25}, {'anticipoCuotas': 7},
            {'vencimientoPrimeraCuota': '2027-03-10'},
            {'tasaAnualPct': '101'}, {'precioCentavos': True}, {'responsableId': 9999},
            {'ubicacion': 'Otra'},
        ):
            with self.subTest(cambio=cambio):
                self.assertEqual(self.crear({**self.datos, **cambio}).status_code, 400)
        self.odoo.call.assert_not_called()
        res = self.crear({**self.datos, 'anticipoTipo': 'monto', 'anticipoValor': 20_000_000})
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cotizacion']['datos']['anticipoCentavos'], 20_000_000)

    def test_cotizacion_admite_dias_independientes_y_vencimientos_a_fin_de_mes(self):
        datos = {
            **self.datos,
            'vencimientoAnticipo': '2027-01-31',
            'vencimientoPrimeraCuota': '2027-04-29',
        }
        res = self.crear(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(
            [fecha.isoformat() for fecha in vencimientos('2027-01-31', 4)],
            ['2027-01-31', '2027-02-28', '2027-03-31', '2027-04-30'],
        )
        self.assertEqual(
            [fecha.isoformat() for fecha in vencimientos('2028-01-31', 2)],
            ['2028-01-31', '2028-02-29'],
        )

    def test_permisos_usan_rol_actual_no_claim_admin(self):
        self.assertEqual(self.crear(rol='microcreditos').status_code, 403)
        for ruta in ('/api/cobranzas', '/api/icc/historial', '/api/icc/tasas-punitorio', '/api/users'):
            res = self.client.get(ruta, headers=self.auth['ventas'])
            self.assertEqual(res.status_code, 403, (ruta, res.json))
        res = self.crear()
        self.assertEqual(res.status_code, 201)
        with self.app.app_context():
            otro = User(nombre='Otra venta', email='otra@example.test', rol='ventas', activo=True, password_hash='')
            db.session.add(otro)
            db.session.commit()
            headers = {'Authorization': f'Bearer {create_access_token(identity=str(otro.id))}'}
        ruta = f'/api/ventas/cotizaciones/{res.json["cotizacion"]["id"]}'
        detalle = self.client.get(ruta, headers=headers)
        self.assertEqual(detalle.status_code, 200)
        self.assertFalse(detalle.json['cotizacion']['puedeGestionar'])
        self.odoo.pdf.return_value = b'%PDF-1.7\nprueba'
        self.assertEqual(self.client.get(ruta + '/pdf', headers=headers).status_code, 200)
        self.assertEqual(self.client.post(ruta + '/verificar', headers=headers).status_code, 404)
        self.assertEqual(self.client.get(ruta + '/preparar', headers=headers).status_code, 404)
        self.assertEqual(self.client.post(ruta + '/confirmar', json={'revision': 'otra'}, headers=headers).status_code, 404)
        self.assertEqual(len(self.client.get('/api/ventas/cotizaciones', headers=headers).json['cotizaciones']), 1)
        self.assertEqual(self.crear(rol='admin').status_code, 200)
        self.assertEqual(self.client.post('/api/ventas/cotizaciones', json=self.datos, headers=headers).status_code, 409)

    def test_listado_paginado_filtrado_y_detalle_compartidos(self):
        with self.app.app_context():
            vendedor = db.session.scalar(select(User).where(User.email == 'ventas@example.test'))
            admin = db.session.scalar(select(User).where(User.email == 'admin@example.test'))
            otro = User(nombre='Otro vendedor', email='otro@example.test', rol='ventas', activo=True, password_hash='')
            db.session.add(otro)
            db.session.flush()
            for i in range(105):
                db.session.add(Cotizacion(
                    solicitud_id=str(uuid4()), autor_id=vendedor.id, responsable_id=self.responsable_id,
                    datos={'entrada': self.datos, 'familia': f'Familia {i}', 'vivienda': 'Casa azul'},
                    estado='confirmada' if i == 0 else 'revision' if i == 1 else 'cotizacion',
                    odoo_nombre=f'S{i:04d}',
                ))
            db.session.add(Cotizacion(
                solicitud_id=str(uuid4()), autor_id=otro.id, responsable_id=self.responsable_id,
                datos={'entrada': self.datos, 'familia': 'Familia ajena', 'vivienda': 'Casa azul'},
                estado='cotizacion', odoo_nombre='AJENA',
            ))
            db.session.add(Cotizacion(
                solicitud_id=str(uuid4()), autor_id=admin.id, responsable_id=self.responsable_id,
                datos={'entrada': self.datos, 'familia': 'Confirmada admin', 'vivienda': 'Casa azul'},
                estado='confirmada', odoo_nombre='ADMIN',
            ))
            db.session.commit()
        ruta = '/api/ventas/cotizaciones'
        primera = self.client.get(ruta + '?grupo=pendientes&limite=100', headers=self.auth['ventas'])
        self.assertEqual(primera.status_code, 200, primera.json)
        self.assertEqual(len(primera.json['cotizaciones']), 100)
        cursor = primera.json['siguienteAntes']
        segunda = self.client.get(f'{ruta}?grupo=pendientes&limite=100&antes={cursor}', headers=self.auth['ventas'])
        self.assertEqual(len(segunda.json['cotizaciones']), 5)
        self.assertIsNone(segunda.json['siguienteAntes'])
        self.assertTrue(all(c['estado'] != 'confirmada' for c in primera.json['cotizaciones']))
        self.assertIn('revision', [c['estado'] for c in segunda.json['cotizaciones']])
        confirmadas = self.client.get(ruta + '?grupo=confirmadas', headers=self.auth['ventas']).json['cotizaciones']
        self.assertEqual(len(confirmadas), 2)
        admin_confirmada = next(c for c in confirmadas if c['numero'] == 'ADMIN')
        self.assertFalse(admin_confirmada['puedeGestionar'])
        detalle = self.client.get(f'{ruta}/{admin_confirmada["id"]}', headers=self.auth['ventas'])
        self.assertEqual(detalle.status_code, 200)
        self.assertIn('creadoAt', detalle.json['cotizacion'])
        self.assertFalse(detalle.json['cotizacion']['puedeGestionar'])
        buscar = self.client.get(ruta + '?q=familia%20104', headers=self.auth['ventas'])
        self.assertEqual([c['datos']['familia'] for c in buscar.json['cotizaciones']], ['Familia 104'])
        self.assertEqual(self.client.get(ruta + '?q=%25', headers=self.auth['ventas']).json['cotizaciones'], [])
        ajena = self.client.get(ruta + '?q=AJENA', headers=self.auth['ventas']).json['cotizaciones'][0]
        self.assertFalse(ajena['puedeGestionar'])
        admin_view = self.client.get(f'{ruta}/{ajena["id"]}', headers=self.auth['admin']).json['cotizacion']
        self.assertTrue(admin_view['puedeGestionar'])
        self.assertEqual(self.client.get(f'{ruta}/{ajena["id"]}', headers=self.auth['ventas']).status_code, 200)
        self.assertEqual(self.client.get(f'{ruta}/{ajena["id"]}', headers=self.auth['microcreditos']).status_code, 403)
        self.assertEqual(self.client.get(ruta + '?grupo=invalido', headers=self.auth['ventas']).status_code, 400)
        self.assertEqual(self.client.get(ruta + '?antes=0', headers=self.auth['ventas']).status_code, 400)

    def test_error_incierto_no_reenvia_create_y_verificacion_recupera(self):
        self.odoo.call.side_effect = ErrorOdoo('Odoo no responde.', incierto=True)
        res = self.crear()
        self.assertEqual(res.status_code, 502, res.json)
        self.assertEqual(self.crear().status_code, 409)
        self.odoo.call.assert_called_once()
        lista = self.client.get('/api/ventas/cotizaciones', headers=self.auth['ventas']).json['cotizaciones']
        self.assertEqual(lista[0]['estado'], 'revision')
        self.odoo.call.side_effect = None
        recuperada = self.client.post(f'/api/ventas/cotizaciones/{lista[0]["id"]}/verificar', headers=self.auth['ventas'])
        self.assertEqual(recuperada.status_code, 200, recuperada.json)
        self.assertEqual(self.crear().status_code, 200)
        self.odoo.call.assert_called_once()
        self.odoo.pdf.return_value = b'%PDF-1.7\nprueba'
        pdf = self.client.get(f'/api/ventas/cotizaciones/{lista[0]["id"]}/pdf', headers=self.auth['ventas'])
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf.mimetype, 'application/pdf')
        self.assertTrue(pdf.data.startswith(b'%PDF-'))

    def test_verificacion_sin_resultado_no_reenvia(self):
        self.odoo.call.side_effect = ErrorOdoo('Odoo no responde.', incierto=True)
        self.crear()
        self.odoo.search_read.side_effect = lambda *args, **kwargs: []
        lista = self.client.get('/api/ventas/cotizaciones', headers=self.auth['ventas']).json['cotizaciones']
        res = self.client.post(f'/api/ventas/cotizaciones/{lista[0]["id"]}/verificar', headers=self.auth['ventas'])
        self.assertEqual(res.status_code, 409)
        self.odoo.call.assert_called_once()

    def test_sincroniza_cancelacion_externa_y_verificacion_no_la_revierte(self):
        resultado = self.crear()
        cotizacion_id = resultado.json['cotizacion']['id']
        self.pedido.update(state='cancel', validity_date=self.datos['validez'], invoice_ids=[])
        self.odoo.call.reset_mock()
        with self.app.app_context():
            sincronizar_cotizacion(cotizacion_id, self.odoo)
        ruta = f'/api/ventas/cotizaciones/{cotizacion_id}'
        self.assertEqual(self.client.get(ruta, headers=self.auth['ventas']).json['cotizacion']['estado'], 'cancelada')
        self.assertEqual(self.client.post(ruta + '/verificar', headers=self.auth['ventas']).json['cotizacion']['estado'], 'cancelada')
        self.odoo.call.assert_not_called()

    def test_vencimiento_cancela_solo_despues_del_ultimo_dia(self):
        cotizacion_id = self.crear().json['cotizacion']['id']
        self.pedido.update(validity_date=self.datos['validez'], invoice_ids=[])
        self.odoo.call.reset_mock()

        def cancelar(model, method, datos):
            self.assertEqual((model, method, datos), ('sale.order', 'action_cancel', {'ids': [100]}))
            self.pedido['state'] = 'cancel'
            return True

        self.odoo.call.side_effect = cancelar
        with self.app.app_context():
            with patch('app.sales_confirmation.fecha_operativa', return_value=date(2026, 12, 30)):
                sincronizar_cotizacion(cotizacion_id, self.odoo)
                self.odoo.call.assert_not_called()
            with patch('app.sales_confirmation.fecha_operativa', return_value=date(2026, 12, 31)):
                sincronizar_cotizacion(cotizacion_id, self.odoo)
                sincronizar_cotizacion(cotizacion_id, self.odoo)
            self.assertEqual(db.session.get(Cotizacion, cotizacion_id).estado, 'vencida')
        self.odoo.call.assert_called_once()

    def test_no_cancela_si_hay_facturas_validez_distinta_o_venta_confirmada(self):
        cotizacion_id = self.crear().json['cotizacion']['id']
        self.odoo.call.reset_mock()
        with self.app.app_context(), patch('app.sales_confirmation.fecha_operativa', return_value=date(2026, 12, 31)):
            for cambio in (
                {'state': 'draft', 'validity_date': self.datos['validez'], 'invoice_ids': [1]},
                {'state': 'draft', 'validity_date': '2027-01-30', 'invoice_ids': []},
                {'state': 'sale', 'validity_date': self.datos['validez'], 'invoice_ids': []},
            ):
                self.pedido.update(cambio)
                sincronizar_cotizacion(cotizacion_id, self.odoo)
                self.assertTrue(db.session.get(Cotizacion, cotizacion_id).error_sincronizacion)
            self.assertEqual(db.session.get(Cotizacion, cotizacion_id).estado, 'revision')
        self.odoo.call.assert_not_called()

    def test_cancelacion_incierta_no_se_reenvia_y_se_recupera_por_lectura(self):
        cotizacion_id = self.crear().json['cotizacion']['id']
        self.pedido.update(validity_date=self.datos['validez'], invoice_ids=[])
        self.odoo.call.reset_mock()
        self.odoo.call.side_effect = ErrorOdoo('Respuesta perdida.', incierto=True)
        with self.app.app_context(), patch('app.sales_confirmation.fecha_operativa', return_value=date(2026, 12, 31)):
            sincronizar_cotizacion(cotizacion_id, self.odoo)
            self.assertEqual(db.session.get(Cotizacion, cotizacion_id).estado, 'cancelando')
            sincronizar_cotizacion(cotizacion_id, self.odoo)
            self.assertEqual(db.session.get(Cotizacion, cotizacion_id).estado, 'cancelando')
            self.pedido['state'] = 'cancel'
            sincronizar_cotizacion(cotizacion_id, self.odoo)
            self.assertEqual(db.session.get(Cotizacion, cotizacion_id).estado, 'vencida')
        self.odoo.call.assert_called_once()

    def test_programador_no_interfiere_con_confirmacion_en_curso(self):
        self.habilitar_confirmacion()
        self.perder_respuesta = ('sale.order', 'action_confirm')
        self.assertEqual(self.confirmar().status_code, 502)
        self.odoo.call.reset_mock()
        self.odoo.search_read.reset_mock()
        with self.app.app_context(), patch('app.sales_confirmation.fecha_operativa', return_value=date(2026, 12, 31)):
            cotizacion_id = db.session.scalar(select(Cotizacion.id))
            sincronizar_cotizacion(cotizacion_id, self.odoo)
        self.odoo.call.assert_not_called()
        self.odoo.search_read.assert_not_called()

    def test_confirmacion_no_puede_iniciarse_durante_cancelacion(self):
        self.habilitar_confirmacion()
        self.pedido.update(validity_date=self.datos['validez'], invoice_ids=[])
        iniciada, continuar = Event(), Event()

        def cancelar(model, method, datos):
            self.assertEqual((model, method), ('sale.order', 'action_cancel'))
            iniciada.set()
            if not continuar.wait(10):
                raise AssertionError('No se liberó la cancelación.')
            self.pedido['state'] = 'cancel'
            return True

        self.odoo.call.side_effect = cancelar
        cotizacion_id = int(self.ruta.rsplit('/', 1)[-1])

        def sincronizar():
            with self.app.app_context():
                sincronizar_cotizacion(cotizacion_id, self.odoo)

        with patch('app.sales_confirmation.fecha_operativa', return_value=date(2026, 12, 31)):
            with ThreadPoolExecutor(max_workers=1) as ejecutor:
                tarea = ejecutor.submit(sincronizar)
                try:
                    self.assertTrue(iniciada.wait(5))
                    self.assertEqual(self.confirmar().status_code, 409)
                finally:
                    continuar.set()
                tarea.result(timeout=10)
        self.assertEqual(self.client.get(self.ruta, headers=self.auth['ventas']).json['cotizacion']['estado'], 'vencida')

    def test_rechazo_explicito_permite_reintento_sin_duplicar_solicitud(self):
        self.odoo.call.side_effect = ErrorOdoo('Odoo rechazó el acceso.')
        self.assertEqual(self.crear().status_code, 502)
        lista = self.client.get('/api/ventas/cotizaciones', headers=self.auth['ventas']).json['cotizaciones']
        self.assertEqual(lista[0]['estado'], 'rechazada')
        self.odoo.call.side_effect = None
        res = self.crear(rol='admin')
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cotizacion']['id'], lista[0]['id'])
        self.assertEqual(self.odoo.call.call_count, 2)
        with self.app.app_context():
            self.assertEqual(db.session.query(Cotizacion).count(), 1)

    def test_migracion_conserva_asignaciones(self):
        with self.app.app_context():
            user = db.session.get(User, self.responsable_id)
            user.rol = 'ejecutivo'
            credito = CreditoCobranza(familia='Preexistente', ejecutivo_id=user.id, dia_vencimiento=10)
            db.session.add(credito)
            db.session.commit()
            credito_id = credito.id
            init_db_with_retries()
            db.session.expire_all()
            self.assertEqual(db.session.get(User, user.id).rol, 'microcreditos')
            self.assertEqual(db.session.get(CreditoCobranza, credito_id).ejecutivo_id, user.id)

    def test_cliente_json2_y_pdf_no_reenvian_credenciales_por_redirect(self):
        with self.app.app_context(), patch('app.odoo.requests.post') as post, patch('app.odoo.requests.get') as get:
            post.return_value = Mock(status_code=200)
            post.return_value.json.return_value = 3
            odoo = Odoo()
            self.assertEqual(odoo.call('res.partner', 'search_count', {'domain': []}), 3)
            self.assertEqual(post.call_args.args[0], 'https://odoo.example.test/json/2/res.partner/search_count')
            self.assertFalse(post.call_args.kwargs['allow_redirects'])
            post.side_effect = requests.Timeout()
            with self.assertRaises(ErrorOdoo) as resultado:
                odoo.call('sale.order', 'create', {})
            self.assertTrue(resultado.exception.incierto)
            post.side_effect = None
            post.return_value.json.return_value = '/my/orders/100?access_token=test&report_type=pdf&download=true'
            get.return_value = Mock(status_code=200, content=b'%PDF-1.7')
            self.assertEqual(odoo.pdf(100), b'%PDF-1.7')
            self.assertNotIn('headers', get.call_args.kwargs)
            self.assertFalse(get.call_args.kwargs['allow_redirects'])
            post.return_value.json.return_value = 'https://other.example.test/leak'
            with self.assertRaises(ErrorOdoo):
                odoo.pdf(100)

    def habilitar_confirmacion(self, total=1_000_000):
        self.app.config.update(ODOO_CONFIRMACION_HABILITADA=True, ODOO_DIARIO_ANTICIPO_ID='21')
        self.pedido.update(
            partner_invoice_id=[10, 'Familia de prueba'], company_id=[1, 'TECHO'],
            invoice_ids=[], client_order_ref=f'TECHO-{self.datos["solicitudId"]}', validity_date='2099-12-30',
            amount_total=total,
        )
        self.factura = None
        self.termino = None
        self.analitica_factura = {'17': 100}
        self.perder_respuesta = None
        filas_original = self.filas
        fecha = patch('app.sales_confirmation.fecha_operativa', return_value=date(2026, 11, 30))
        fecha.start()
        self.addCleanup(fecha.stop)

        def filas(model, domain, fields, **kwargs):
            if model == 'account.analytic.plan':
                nombre = domain[0][2]
                return [{'id': {'Ubicación': 2, 'Centro de costo': 4}[nombre], 'name': nombre}]
            if model == 'account.analytic.account':
                if domain[0][0] == 'name':
                    nombre = domain[0][2]
                    id_ = {'Buenos Aires': 8, 'Posadas': 9, 'MNS': 17}[nombre]
                    return [{'id': id_, 'name': nombre, 'root_plan_id': [2 if id_ in (8, 9) else 4, 'Plan'], 'company_id': [1, 'TECHO']}]
                return [{'id': id_, 'root_plan_id': [2 if id_ in (8, 9) else 4, 'Plan']}
                        for id_ in domain[0][2]]
            if model == 'account.account':
                codigo = domain[0][2]
                return [{'id': {'4.1.1.01.020': 99, '1.1.5.05.010': 88}[codigo],
                         'code': codigo, 'account_type': 'income' if codigo.startswith('4') else 'asset_receivable'}]
            if model == 'sale.order.line':
                if ['is_downpayment', '=', True] in domain:
                    return [{'id': 801, 'invoice_lines': [601]}] if self.factura else []
                return [{'id': 800, 'product_id': [20, 'Vivienda'], 'product_uom_qty': 1,
                         'price_unit': self.datos['precioCentavos'] / 100, 'discount': 0, 'tax_ids': []}]
            if model == 'account.journal':
                return [{'id': 21, 'name': 'Ventas Preimpreso', 'company_id': [1, 'TECHO'], 'l10n_latam_use_documents': True}]
            if model == 'l10n_latam.document.type':
                return [{'id': 11, 'name': 'Factura C'}]
            if model == 'account.payment.term':
                return [{'id': 300, 'name': self.termino['name']}] if self.termino else []
            if model == 'account.payment.term.line':
                return [dict(id=i, **linea[2]) for i, linea in enumerate(self.termino['line_ids'])]
            if model == 'account.move':
                return [self.factura] if self.factura else []
            if model == 'account.move.line':
                if ['display_type', '=', 'product'] in domain:
                    return [{'id': 601, 'account_id': [99, 'Capital'], 'analytic_distribution': self.analitica_factura}]
                return [
                    {'date_maturity': '2027-01-10', 'amount_currency': 83333.33, 'account_id': [88, 'Cartera']},
                    {'date_maturity': '2027-02-10', 'amount_currency': 83333.33, 'account_id': [88, 'Cartera']},
                    {'date_maturity': '2027-03-10', 'amount_currency': 83333.34, 'account_id': [88, 'Cartera']},
                ]
            return filas_original(model, domain, fields, **kwargs)

        def call(model, method, body):
            if (model, method) == ('sale.order', 'action_confirm'):
                self.pedido['state'] = 'sale'
            elif (model, method) == ('account.payment.term', 'create'):
                self.termino = body['vals_list'][0]
                return [300]
            elif (model, method) == ('sale.advance.payment.inv', 'create'):
                return [400]
            elif (model, method) == ('sale.advance.payment.inv', 'create_invoices'):
                self.pedido['invoice_ids'] = [500]
                self.factura = {
                    'id': 500, 'name': '/', 'state': 'draft', 'move_type': 'out_invoice',
                    'amount_total': 250000, 'partner_id': [10, 'Familia'], 'currency_id': [1, 'ARS'],
                    'company_id': [1, 'TECHO'], 'journal_id': [21, 'Ventas'], 'invoice_date': False,
                    'invoice_payment_term_id': False, 'ref': False, 'l10n_latam_document_type_id': False,
                }
            elif (model, method) == ('account.move', 'write'):
                self.factura.update(body['vals'])
                for comando in body['vals'].get('invoice_line_ids', []):
                    if comando[0] == 1 and comando[1] == 601:
                        self.analitica_factura = comando[2]['analytic_distribution']
                for campo in ('journal_id', 'invoice_payment_term_id', 'l10n_latam_document_type_id'):
                    self.factura[campo] = [self.factura[campo], 'Nombre']
            elif (model, method) == ('account.move', 'action_post'):
                self.factura.update(state='posted', name='C 0001-00000001')
            elif (model, method) == ('sale.order', 'create'):
                return [100]
            else:
                raise AssertionError((model, method, body))
            if self.perder_respuesta == (model, method):
                raise ErrorOdoo('Respuesta perdida.', incierto=True)
            return True

        self.odoo.search_read.side_effect = filas
        self.odoo.call.side_effect = call
        res = self.crear()
        self.assertEqual(res.status_code, 201, res.json)
        self.ruta = f'/api/ventas/cotizaciones/{res.json["cotizacion"]["id"]}'
        vista = self.client.get(self.ruta + '/preparar', headers=self.auth['ventas'])
        self.assertEqual(vista.status_code, 200, vista.json)
        self.revision = vista.json['revision']
        self.odoo.call.reset_mock()

    def confirmar(self, rol='ventas'):
        return self.client.post(self.ruta + '/confirmar', json={'revision': self.revision}, headers=self.auth[rol])

    def test_precio_base_de_factura_usa_exactamente_anticipo_mas_primera_cuota_por_plazo(self):
        self.habilitar_confirmacion()
        respuesta = self.client.get(self.ruta + '/preparar', headers=self.auth['ventas'])
        self.assertEqual(respuesta.status_code, 200, respuesta.json)
        resumen = respuesta.json['resumen']
        self.assertEqual(resumen['anticipoCentavos'], 25_000_000)
        self.assertEqual(resumen['primeraCuotaCentavos'], 3_445_968)
        self.assertEqual(resumen['plazo'], 24)
        self.assertEqual(resumen['precioBaseFacturaCentavos'], 107_703_232)
        self.odoo.call.assert_not_called()

    def test_precio_base_de_factura_sin_tasa_usa_multiplicacion_exacta(self):
        self.datos['tasaAnualPct'] = '0'
        self.habilitar_confirmacion()
        respuesta = self.client.get(self.ruta + '/preparar', headers=self.auth['ventas'])
        self.assertEqual(respuesta.status_code, 200, respuesta.json)
        resumen = respuesta.json['resumen']
        self.assertEqual(resumen['primeraCuotaCentavos'], 3_125_000)
        self.assertEqual(resumen['precioBaseFacturaCentavos'], 100_000_000)
        self.odoo.call.assert_not_called()

    def test_vigencia_hasta_el_ultimo_dia_y_bloqueo_al_vencer(self):
        self.habilitar_confirmacion()
        with patch('app.sales_confirmation.fecha_operativa', return_value=date(2026, 12, 30)):
            detalle = self.client.get(self.ruta, headers=self.auth['ventas'])
            self.assertFalse(detalle.json['cotizacion']['vencida'])
            self.assertEqual(self.client.get(self.ruta + '/preparar', headers=self.auth['ventas']).status_code, 200)
        with patch('app.sales_confirmation.fecha_operativa', return_value=date(2026, 12, 31)):
            detalle = self.client.get(self.ruta, headers=self.auth['ventas'])
            self.assertTrue(detalle.json['cotizacion']['vencida'])
            listado = self.client.get('/api/ventas/cotizaciones?grupo=pendientes', headers=self.auth['ventas'])
            self.assertTrue(listado.json['cotizaciones'][0]['vencida'])
            self.assertEqual(self.client.get(self.ruta + '/preparar', headers=self.auth['ventas']).status_code, 409)
            respuesta = self.confirmar()
            self.assertEqual(respuesta.status_code, 409)
            self.assertIn('vencida', respuesta.json['error'])
            self.odoo.call.assert_not_called()
            with self.app.app_context():
                self.assertEqual(db.session.query(ConfirmacionVenta).count(), 0)

    def test_aceptacion_en_curso_puede_recuperarse_despues_del_vencimiento(self):
        self.habilitar_confirmacion()
        self.perder_respuesta = ('sale.order', 'action_confirm')
        self.assertEqual(self.confirmar().status_code, 502)
        with patch('app.sales_confirmation.fecha_operativa', return_value=date(2026, 12, 31)):
            detalle = self.client.get(self.ruta, headers=self.auth['ventas'])
            self.assertFalse(detalle.json['cotizacion']['vencida'])
            self.assertIsNotNone(detalle.json['cotizacion']['confirmacion'])
            self.perder_respuesta = None
            verificada = self.client.post(self.ruta + '/verificar', headers=self.auth['ventas'])
            self.assertEqual(verificada.status_code, 200, verificada.json)
            self.assertEqual(self.confirmar().status_code, 200)

    def test_ubicacion_se_conserva_y_la_aceptacion_no_emite_factura(self):
        self.datos['ubicacion'] = 'Posadas'
        self.habilitar_confirmacion()
        res = self.confirmar()
        self.assertEqual(res.status_code, 200, res.json)
        self.assertIsNone(self.factura)
        self.assertEqual(self.pedido['invoice_ids'], [])
        with self.app.app_context():
            venta = db.session.scalar(select(ConfirmacionVenta))
            self.assertEqual(venta.resumen['contabilidad']['ubicacion'], 'Posadas')

    def test_confirmacion_no_emite_facturas_ni_registra_recibos(self):
        self.habilitar_confirmacion()
        res = self.confirmar()
        self.assertEqual(res.status_code, 200, res.json)
        self.assertIsNone(self.factura)
        self.assertEqual(self.pedido['invoice_ids'], [])
        self.assertFalse(any(c.args[0] in ('account.move', 'account.payment') for c in self.odoo.call.call_args_list))
        with self.app.app_context():
            self.assertEqual(db.session.query(CreditoCobranza).count(), 1)
            self.assertEqual(db.session.query(Cobro).count(), 0)

    def test_cuenta_cartera_del_contacto_se_valida_antes_de_confirmar(self):
        self.habilitar_confirmacion()
        filas = self.odoo.search_read.side_effect

        def cuenta_incorrecta(model, domain, fields, **kwargs):
            resultado = filas(model, domain, fields, **kwargs)
            if model == 'res.partner':
                resultado[0]['property_account_receivable_id'] = [123, 'Cuenta por cobrar general']
            return resultado

        self.odoo.search_read.side_effect = cuenta_incorrecta
        respuesta = self.confirmar()
        self.assertEqual(respuesta.status_code, 409, respuesta.json)
        self.assertIn('contacto de la familia', respuesta.json['error'])
        self.odoo.call.assert_not_called()
        with self.app.app_context():
            self.assertEqual(db.session.query(CreditoCobranza).count(), 0)

    def test_confirmacion_crea_plan_completo_sin_factura_y_solo_una_vez(self):
        self.datos['vencimientoPrimeraCuota'] = '2027-04-15'
        self.habilitar_confirmacion()
        res = self.confirmar()
        self.assertEqual(res.status_code, 200, res.json)
        self.assertEqual(res.json['cotizacion']['estado'], 'confirmada')
        self.assertEqual(res.json['cotizacion']['confirmacion']['etapa'], 'completa')
        with self.app.app_context():
            credito = db.session.scalar(select(CreditoCobranza))
            self.assertEqual(credito.ejecutivo_id, self.responsable_id)
            self.assertEqual(credito.dia_vencimiento, 15)
            self.assertEqual(len(credito.cuotas), 27)
            anticipos = [cuota for cuota in credito.cuotas if cuota.ref.startswith('A-')]
            self.assertEqual([c.monto_centavos for c in anticipos], [8333333, 8333333, 8333334])
            self.assertEqual([c.vencimiento.isoformat() for c in anticipos], ['2027-01-10', '2027-02-10', '2027-03-10'])
            financiadas = [cuota for cuota in credito.cuotas if cuota.ref.startswith('C-')]
            self.assertEqual(financiadas[0].vencimiento.isoformat(), '2027-04-15')
            self.assertEqual(len({c.monto_centavos for c in financiadas}), 1)
            self.assertEqual(
                sum(c.monto_centavos for c in anticipos + financiadas),
                107_703_232,
            )
            plan = db.session.scalar(select(PlanFinanciero))
            self.assertEqual(plan.capital_centavos, 75000000)
            self.assertEqual(sum(c.capital_centavos for c in plan.componentes), 75000000)
            self.assertEqual(db.session.query(Cobro).count(), 0)
        llamadas = self.odoo.call.call_count
        self.assertEqual(self.confirmar().status_code, 200)
        self.assertEqual(self.client.post(self.ruta + '/verificar', headers=self.auth['ventas']).status_code, 200)
        self.assertEqual(self.crear().status_code, 200)
        self.assertEqual(self.odoo.call.call_count, llamadas)
        with self.app.app_context():
            self.assertEqual(db.session.query(CreditoCobranza).count(), 1)

    def test_confirmacion_incierta_se_recupera_sin_duplicar(self):
        self.habilitar_confirmacion()
        self.perder_respuesta = ('sale.order', 'action_confirm')
        self.assertEqual(self.confirmar().status_code, 502)
        self.assertEqual(self.confirmar().status_code, 409)
        llamadas = self.odoo.call.call_count
        res = self.client.post(self.ruta + '/verificar', headers=self.auth['ventas'])
        self.assertEqual(res.status_code, 200, res.json)
        self.assertEqual(res.json['cotizacion']['confirmacion']['etapa'], 'venta_confirmada')
        self.assertEqual(self.odoo.call.call_count, llamadas)
        self.perder_respuesta = None
        self.assertEqual(self.confirmar().status_code, 200)
        confirmaciones = [c for c in self.odoo.call.call_args_list if c.args[:2] == ('sale.order', 'action_confirm')]
        self.assertEqual(len(confirmaciones), 1)
        self.assertEqual(self.pedido['invoice_ids'], [])

    def test_venta_confirmada_incierta_no_incorpora_hasta_verificar(self):
        self.habilitar_confirmacion()
        self.perder_respuesta = ('sale.order', 'action_confirm')
        self.assertEqual(self.confirmar().status_code, 502)
        with self.app.app_context():
            self.assertEqual(db.session.query(CreditoCobranza).count(), 0)
        llamadas = self.odoo.call.call_count
        res = self.client.post(self.ruta + '/verificar', headers=self.auth['ventas'])
        self.assertEqual(res.status_code, 200, res.json)
        self.assertEqual(res.json['cotizacion']['confirmacion']['etapa'], 'venta_confirmada')
        self.assertEqual(self.odoo.call.call_count, llamadas)
        with self.app.app_context():
            self.assertEqual(db.session.query(CreditoCobranza).count(), 0)
        self.assertEqual(self.confirmar().status_code, 200)
        with self.app.app_context():
            self.assertEqual(db.session.query(CreditoCobranza).count(), 1)

    def test_ausencia_de_evidencia_nunca_reenvia_operaciones_inciertas(self):
        self.habilitar_confirmacion()
        call = self.odoo.call.side_effect

        def fallo(model, method, body):
            if method == 'action_confirm':
                raise ErrorOdoo('Sin respuesta.', incierto=True)
            return call(model, method, body)

        self.odoo.call.side_effect = fallo
        self.assertEqual(self.confirmar().status_code, 502)
        llamadas = self.odoo.call.call_count
        self.assertEqual(self.client.post(self.ruta + '/verificar', headers=self.auth['ventas']).status_code, 502)
        self.assertEqual(self.confirmar().status_code, 409)
        self.assertEqual(self.odoo.call.call_count, llamadas)

    def test_configuracion_revision_y_roles_impiden_mutaciones(self):
        self.habilitar_confirmacion()
        self.assertEqual(self.confirmar(rol='microcreditos').status_code, 403)
        self.assertEqual(self.client.post(self.ruta + '/confirmar', json={'revision': 'otra'}, headers=self.auth['ventas']).status_code, 409)
        self.app.config['ODOO_CONFIRMACION_HABILITADA'] = False
        self.assertEqual(self.confirmar().status_code, 409)
        self.odoo.call.assert_not_called()
        with self.app.app_context():
            self.assertEqual(db.session.query(ConfirmacionVenta).count(), 0)

    def test_porcentaje_se_aplica_al_total_real_con_impuestos(self):
        self.habilitar_confirmacion(total=1_210_000)
        res = self.client.get(self.ruta + '/preparar', headers=self.auth['ventas'])
        self.assertEqual(res.status_code, 200, res.json)
        self.assertEqual(res.json['resumen']['anticipoCentavos'], 30250000)
        self.assertEqual(res.json['resumen']['capitalSaldoCentavos'], 90750000)
        self.odoo.call.assert_not_called()

    def test_anticipo_fijo_no_se_incrementa_por_impuestos(self):
        self.datos.update(anticipoTipo='monto', anticipoValor=20000000)
        self.habilitar_confirmacion(total=1_210_000)
        res = self.client.get(self.ruta + '/preparar', headers=self.auth['ventas'])
        self.assertEqual(res.json['resumen']['anticipoCentavos'], 20000000)
        self.assertEqual(res.json['resumen']['capitalSaldoCentavos'], 101000000)

    def test_confirmacion_no_consulta_vencimientos_de_factura(self):
        self.habilitar_confirmacion()
        self.assertEqual(self.confirmar().status_code, 200)
        self.assertFalse(any(c.args[0] in ('account.move', 'account.payment.term') for c in self.odoo.search_read.call_args_list))

    def test_factura_total_no_se_crea_antes_de_cobrar_el_anticipo(self):
        self.habilitar_confirmacion()
        self.assertEqual(self.confirmar().status_code, 200)
        self.assertFalse(any(c.args[0] in ('sale.advance.payment.inv', 'account.move', 'account.payment')
                             for c in self.odoo.call.call_args_list))
        with self.app.app_context():
            credito = db.session.scalar(select(CreditoCobranza))
            self.assertEqual(len([c for c in credito.cuotas if c.ref.startswith('A-')]), 3)

    def test_rechazo_explicito_al_confirmar_reintenta_sin_facturar(self):
        self.habilitar_confirmacion()
        call = self.odoo.call.side_effect

        def rechazo(model, method, body):
            if (model, method) == ('sale.order', 'action_confirm'):
                raise ErrorOdoo('Odoo rechazó la confirmación.')
            return call(model, method, body)

        self.odoo.call.side_effect = rechazo
        self.assertEqual(self.confirmar().status_code, 502)
        with self.app.app_context():
            self.assertEqual(db.session.scalar(select(ConfirmacionVenta)).etapa, 'pendiente')
        self.odoo.call.side_effect = call
        self.assertEqual(self.confirmar().status_code, 200)
        self.assertEqual(sum(c.args[:2] == ('sale.order', 'action_confirm') for c in self.odoo.call.call_args_list), 2)
        self.assertEqual(self.pedido['invoice_ids'], [])

    def test_confirmaciones_simultaneas_no_duplican_venta_ni_credito(self):
        self.habilitar_confirmacion()
        iniciada, continuar = Event(), Event()
        call = self.odoo.call.side_effect

        def lenta(model, method, body):
            if method == 'action_confirm':
                iniciada.set()
                if not continuar.wait(10):
                    raise AssertionError('No se liberó la operación de prueba.')
            return call(model, method, body)

        self.odoo.call.side_effect = lenta
        with ThreadPoolExecutor(max_workers=1) as ejecutor:
            primera = ejecutor.submit(self.confirmar)
            try:
                self.assertTrue(iniciada.wait(5))
                self.assertEqual(self.confirmar().status_code, 409)
            finally:
                continuar.set()
            res = primera.result(timeout=10)
            self.assertEqual(res.status_code, 200, res.json)
        self.assertEqual(sum(c.args[:2] == ('sale.order', 'action_confirm') for c in self.odoo.call.call_args_list), 1)
        with self.app.app_context():
            self.assertEqual(db.session.query(CreditoCobranza).count(), 1)

    def test_icc_del_saldo_no_indexa_anticipos_ni_interrumpe_el_plan(self):
        from app.icc_store import IndiceGuardado, fijar_cuotas_disponibles, vista_previa
        from datetime import datetime, timezone
        from decimal import Decimal

        self.habilitar_confirmacion()
        self.assertEqual(self.confirmar().status_code, 200)
        with self.app.app_context():
            credito = db.session.scalar(select(CreditoCobranza))
            plan = db.session.scalar(select(PlanFinanciero))
            anticipos = [(c.id, c.monto_centavos) for c in credito.cuotas if c.ref.startswith('A-')]
            segunda = next(c for c in credito.cuotas if c.ref == 'C-2')
            monto = segunda.monto_centavos
            db.session.add(IndiceGuardado(
                periodo='2027-03', variacion=Decimal('2'), provisorio=False,
                observaciones=None, actualizado_at=datetime.now(timezone.utc),
            ))
            db.session.flush()
            self.assertEqual(fijar_cuotas_disponibles([credito.id], hoy=date(2027, 5, 1)), 1)
            self.assertGreater(segunda.monto_centavos, monto)
            self.assertEqual(anticipos, [(c.id, c.monto_centavos) for c in credito.cuotas if c.ref.startswith('A-')])
            self.assertTrue(all(c.fijacion_icc is None for c in credito.cuotas if c.ref.startswith('A-')))
            self.assertEqual([c['ref'] for c in vista_previa(credito, plan)['cuotas']], ['C-1', 'C-2'])
