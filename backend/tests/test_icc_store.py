import os
import unittest
from datetime import date, datetime, timezone
from unittest.mock import Mock, patch
from uuid import uuid4

from flask_jwt_extended import create_access_token
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url

from app import create_app
from app.icc_store import ActualizacionICC, ErrorICC, IndiceGuardado, RevisionIndice, proxima_medianoche, sincronizar
from app.models import User, db
from test_icc import fila_mensual


class HistorialICCTest(unittest.TestCase):
    def setUp(self):
        test_url = os.environ.get('TECHO_TEST_DATABASE_URL')
        if test_url:
            url = make_url(test_url)
            schema = f'icc_test_{uuid4().hex}'
            engine = create_engine(url)
            with engine.begin() as conn:
                conn.execute(text(f'CREATE SCHEMA {schema}'))
            self.addCleanup(engine.dispose)
            self.addCleanup(self.borrar_schema, engine, schema)
            db_url = url.update_query_dict({'options': f'-csearch_path={schema}'})
        else:
            db_url = 'sqlite:///:memory:'
        config = type('Config', (), {
            'TESTING': True, 'SQLALCHEMY_DATABASE_URI': db_url,
            'JWT_SECRET_KEY': uuid4().hex + uuid4().hex,
            'INDEC_API_URL': 'https://icc.example.invalid/base', 'INDEC_API_KEY': 'sintetico',
        })
        self.app = create_app(config)
        self.ctx = self.app.app_context()
        self.ctx.push()
        self.addCleanup(db.engine.dispose)
        self.addCleanup(self.ctx.pop)
        user = db.session.scalar(select(User).filter_by(email='rodri@techo.org'))
        self.auth = {'Authorization': f'Bearer {create_access_token(identity=str(user.id))}'}
        self.client = self.app.test_client()

    @staticmethod
    def borrar_schema(engine, schema):
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))

    def test_tasas_manuales_historial_vigencia_y_correcciones(self):
        ruta = '/api/icc/tasas-punitorio'
        self.assertEqual(self.client.get(ruta).status_code, 401)
        inicial = self.client.get(ruta, headers=self.auth)
        self.assertEqual(inicial.json, {'tasas': [], 'vigente': None})
        admin = db.session.scalar(select(User).filter_by(rol='admin'))
        auth_admin = {'Authorization': f'Bearer {create_access_token(identity=str(admin.id))}'}
        with patch('app.routes.icc.fecha_operativa', return_value=date(2026, 11, 27)):
            for headers, tasa, vigencia in (
                (self.auth, '33.1250', '2026-01-01'),
                (auth_admin, '40', '2027-01-01'),
                (auth_admin, '35.5', '2026-01-01'),
                (self.auth, '37', '2026-10-01'),
            ):
                res = self.client.post(ruta, headers=headers, json={'tasaAnualPct': tasa, 'vigenciaDesde': vigencia})
                self.assertEqual(res.status_code, 201, res.json)
            historial = self.client.get(ruta, headers=self.auth).json
            self.assertEqual([x['tasaAnualPct'] for x in historial['tasas']], ['40.0000', '37.0000', '35.5000', '33.1250'])
            self.assertEqual(historial['vigente']['tasaAnualPct'], '37.0000')
            self.assertEqual(historial['tasas'][2]['autor']['id'], admin.id)
            self.assertTrue(historial['tasas'][2]['fechaRegistro'].endswith('+00:00'))
        with patch('app.routes.icc.fecha_operativa', return_value=date(2026, 2, 1)):
            self.assertEqual(self.client.get(ruta, headers=self.auth).json['vigente']['tasaAnualPct'], '35.5000')
        with patch('app.routes.icc.fecha_operativa', return_value=date(2025, 1, 1)):
            self.assertIsNone(self.client.get(ruta, headers=self.auth).json['vigente'])

    def test_tasas_rechaza_entradas_invalidas_y_usuarios_inactivos(self):
        ruta = '/api/icc/tasas-punitorio'
        for tasa, vigencia in (
            ('-1', '2026-01-01'), ('10000', '2026-01-01'), ('1.12345', '2026-01-01'),
            ('NaN', '2026-01-01'), (3, '2026-01-01'), ('2', '2026-02-30'), ('2', ''),
        ):
            res = self.client.post(ruta, headers=self.auth, json={'tasaAnualPct': tasa, 'vigenciaDesde': vigencia})
            self.assertEqual(res.status_code, 400, res.json)
        self.assertEqual(self.client.get(ruta, headers=self.auth).json['tasas'], [])
        usuario = db.session.scalar(select(User).filter_by(email='rodri@techo.org'))
        usuario.activo = False
        db.session.commit()
        self.assertEqual(self.client.get(ruta, headers=self.auth).status_code, 403)
        self.assertEqual(self.client.post(ruta, headers=self.auth, json={
            'tasaAnualPct': '1', 'vigenciaDesde': '2026-01-01',
        }).status_code, 403)

    @patch('app.icc_store.requests.get')
    def test_revision_y_definitivo_no_se_consulta_de_nuevo(self, proveedor):
        proveedor.return_value.status_code = 200
        proveedor.return_value.json.return_value = [fila_mensual(
            periodo='202601', mes=1, valor=2.1, observaciones='* Dato provisorio',
        )]
        self.assertEqual(sincronizar([2026], 'manual', date(2026, 1, 25)), 1)
        proveedor.return_value.json.return_value = [fila_mensual(
            periodo='202601', mes=1, valor=2.4, observaciones='* Dato provisorio',
        )]
        self.assertEqual(sincronizar([2026], 'manual', date(2026, 1, 25)), 1)
        proveedor.return_value.json.return_value = [fila_mensual(
            periodo='202601', mes=1, valor=2.4, observaciones=None,
        )]
        self.assertEqual(sincronizar([2026], 'manual', date(2026, 1, 25)), 1)
        proveedor.reset_mock()
        self.assertEqual(sincronizar([2026], 'manual', date(2026, 1, 25)), 0)
        proveedor.assert_not_called()
        res = self.client.get('/api/icc/historial?anio=2026', headers=self.auth)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json['indices'][0]['estado'], 'definitivo')
        self.assertEqual([r['variacionPct'] for r in res.json['revisiones']], [2.4, 2.4, 2.1])
        self.assertEqual(len(res.json['revisiones']), 3)

    @patch('app.icc_store.requests.get')
    def test_publicacion_fija_cuota_siguiente_y_revision_no_la_modifica(self, proveedor):
        resultado = self.app.test_cli_runner().invoke(args=[
            'crear-credito-prueba', '--referencia', 'sync', '--familia', 'Sync',
            '--ejecutivo', 'rodri@techo.org', '--capital', '600', '--tasa-anual', '0',
            '--plazo', '2', '--primer-vencimiento', '2026-03-10',
        ])
        self.assertEqual(resultado.exit_code, 0, resultado.output)
        valor = [None]
        def responder(*args, **kwargs):
            filas = [fila_mensual(periodo='202602', mes=2, valor=valor[0], observaciones='provisorio')] \
                if kwargs['params']['mes'] == 'eq.2' and valor[0] is not None else []
            return Mock(status_code=200, json=Mock(return_value=filas))
        proveedor.side_effect = responder
        sincronizar([2026], 'manual', date(2026, 3, 16))
        credito = self.client.get('/api/cobranzas', headers=self.auth).json['creditos'][0]
        ruta = f'/api/cobranzas/{credito["id"]}'
        self.assertFalse(self.client.get(ruta, headers=self.auth).json['cuotas'][1]['importeFijado'])
        valor[0] = 5
        sincronizar([2026], 'manual', date(2026, 3, 17))
        cuota = self.client.get(ruta, headers=self.auth).json['cuotas'][1]
        self.assertEqual(cuota['montoCentavos'], 31500)
        self.assertEqual(float(cuota['iccAplicado']['variacionPct']), 5)
        self.assertTrue(cuota['iccAplicado']['provisorio'])
        valor[0] = 2
        sincronizar([2026], 'manual', date(2026, 3, 18))
        cuota_revisada = self.client.get(ruta, headers=self.auth).json['cuotas'][1]
        self.assertEqual(cuota_revisada, cuota)
        self.assertEqual(float(db.session.get(IndiceGuardado, '2026-02').variacion), 2)
        proveedor.reset_mock()
        valor[0] = 7
        sincronizar([2026], 'manual', date(2026, 4, 17))
        self.assertFalse(any(c.kwargs['params']['mes'] == 'eq.2' for c in proveedor.call_args_list))
        self.assertEqual(float(db.session.get(IndiceGuardado, '2026-02').variacion), 2)
        self.assertEqual(self.client.get(ruta, headers=self.auth).json['cuotas'][1], cuota)

    def test_fijacion_usa_dato_guardado_sin_esperar_mes_de_cuota(self):
        from decimal import Decimal
        from app.icc_store import fijar_cuotas_disponibles

        resultado = self.app.test_cli_runner().invoke(args=[
            'crear-credito-prueba', '--referencia', 'mes', '--familia', 'Mes',
            '--ejecutivo', 'rodri@techo.org', '--capital', '600', '--tasa-anual', '0',
            '--plazo', '2', '--primer-vencimiento', '2027-01-10',
        ])
        self.assertEqual(resultado.exit_code, 0, resultado.output)
        indice = IndiceGuardado(
            periodo='2026-12', variacion=Decimal('5'), provisorio=True,
            actualizado_at=datetime.now(timezone.utc),
        )
        db.session.add(indice)
        db.session.flush()
        self.assertEqual(fijar_cuotas_disponibles(hoy=date(2027, 1, 31)), 1)
        indice.variacion = Decimal('3')
        db.session.flush()
        self.assertEqual(fijar_cuotas_disponibles(hoy=date(2027, 2, 1)), 0)
        db.session.commit()
        credito = self.client.get('/api/cobranzas', headers=self.auth).json['creditos'][0]
        ruta = f'/api/cobranzas/{credito["id"]}'
        cuota = self.client.get(ruta, headers=self.auth).json['cuotas'][1]
        self.assertEqual(cuota['montoCentavos'], 31500)
        self.assertEqual(float(cuota['iccAplicado']['variacionPct']), 5)
        indice.variacion = Decimal('7')
        db.session.flush()
        self.assertEqual(fijar_cuotas_disponibles(hoy=date(2027, 2, 2)), 0)
        db.session.commit()
        self.assertEqual(self.client.get(ruta, headers=self.auth).json['cuotas'][1], cuota)

    def test_indice_mes_actual_no_anticipa_cuota_de_dos_meses(self):
        from app.icc_store import fijar_cuotas_disponibles
        resultado = self.app.test_cli_runner().invoke(args=[
            'crear-credito-prueba', '--referencia', 'corte', '--familia', 'Corte',
            '--ejecutivo', 'rodri@techo.org', '--capital', '600', '--tasa-anual', '0',
            '--plazo', '2', '--primer-vencimiento', '2026-12-10',
        ])
        self.assertEqual(resultado.exit_code, 0, resultado.output)
        db.session.add(IndiceGuardado(
            periodo='2026-11', variacion=5, provisorio=True, actualizado_at=datetime.now(timezone.utc),
        ))
        db.session.flush()
        self.assertEqual(fijar_cuotas_disponibles(hoy=date(2026, 11, 30)), 0)
        self.assertEqual(fijar_cuotas_disponibles(hoy=date(2026, 12, 1)), 1)

    def test_historial_diferencia_criterio_techo_y_marca_indec(self):
        for periodo in ('2026-09', '2026-10', '2025-12'):
            db.session.add(IndiceGuardado(
                periodo=periodo, variacion=1.6, provisorio=True, actualizado_at=datetime.now(timezone.utc),
            ))
        db.session.commit()
        with patch('app.routes.icc.fecha_operativa', return_value=date(2026, 11, 27)):
            datos = self.client.get('/api/icc/historial', headers=self.auth).json
        por_periodo = {indice['periodo']: indice for indice in datos['indices']}
        self.assertEqual(por_periodo['2026-09']['estado'], 'definitivo')
        self.assertTrue(por_periodo['2026-09']['provisorioIndec'])
        self.assertEqual(por_periodo['2026-10']['estado'], 'provisorio')
        self.assertEqual(por_periodo['2025-12']['estado'], 'definitivo')

    @patch('app.icc_store.requests.get')
    def test_fijacion_del_mes_usa_dato_guardado_si_falla_el_proveedor(self, proveedor):
        resultado = self.app.test_cli_runner().invoke(args=[
            'crear-credito-prueba', '--referencia', 'fallo', '--familia', 'Fallo',
            '--ejecutivo', 'rodri@techo.org', '--capital', '600', '--tasa-anual', '0',
            '--plazo', '2', '--primer-vencimiento', '2027-01-10',
        ])
        self.assertEqual(resultado.exit_code, 0, resultado.output)
        db.session.add(IndiceGuardado(
            periodo='2026-12', variacion=5, provisorio=True,
            actualizado_at=datetime.now(timezone.utc),
        ))
        db.session.commit()
        proveedor.return_value.status_code = 503
        with self.assertRaises(ErrorICC):
            sincronizar([2026], 'manual', date(2027, 2, 1))
        credito = self.client.get('/api/cobranzas', headers=self.auth).json['creditos'][0]
        cuota = self.client.get(f'/api/cobranzas/{credito["id"]}', headers=self.auth).json['cuotas'][1]
        self.assertTrue(cuota['importeFijado'])
        self.assertEqual(cuota['montoCentavos'], 31500)
        self.assertEqual(float(cuota['iccAplicado']['variacionPct']), 5)

    @patch('app.icc_store.requests.get')
    def test_error_revierte_todo_y_conserva_ultimo_valor(self, proveedor):
        proveedor.return_value.status_code = 200
        proveedor.return_value.json.return_value = [fila_mensual(
            periodo='202601', mes=1, observaciones='provisorio',
        )]
        sincronizar([2026], 'manual', date(2026, 1, 1))

        def responder(*args, **kwargs):
            if kwargs['params']['mes'] == 'eq.1':
                proveedor.return_value.status_code = 200
                proveedor.return_value.json.return_value = [fila_mensual(
                    periodo='202601', mes=1, valor=4.2, observaciones='provisorio',
                )]
            else:
                proveedor.return_value.status_code = 503
            return proveedor.return_value
        proveedor.side_effect = responder
        with self.assertRaises(ErrorICC):
            sincronizar([2026], 'programada', date(2026, 2, 1))
        indice = db.session.get(IndiceGuardado, '2026-01')
        self.assertEqual(float(indice.variacion), 3.9)
        self.assertEqual(len(db.session.scalars(select(RevisionIndice)).all()), 1)
        self.assertEqual(db.session.scalars(select(ActualizacionICC).order_by(ActualizacionICC.id.desc())).first().resultado, 'error')
        self.assertEqual(self.client.get('/api/icc/historial?anio=2026', headers=self.auth).json['ultimaActualizacion']['resultado'], 'error')

    def test_autorizacion_y_horario(self):
        self.assertEqual(self.client.get('/api/icc/historial?anio=2026').status_code, 401)
        self.assertEqual(self.client.post('/api/icc/sincronizar', json={'anio': 2026}).status_code, 401)
        self.assertEqual(self.client.post('/api/icc/sincronizar', headers=self.auth, json={'anio': True}).status_code, 400)
        now = datetime(2026, 11, 24, 18, 30, tzinfo=timezone.utc)
        next_time = proxima_medianoche(now)
        self.assertEqual(next_time.isoformat(), '2026-11-25T00:00:00-03:00')

    @patch('app.icc_store.requests.get')
    def test_historial_completo_y_filtro_anual_sin_consultar_proveedor(self, proveedor):
        for periodo in ('2025-12', '2026-01'):
            db.session.add(IndiceGuardado(
                periodo=periodo, variacion=3.92, provisorio=False,
                actualizado_at=datetime.now(timezone.utc),
            ))
        db.session.commit()
        todos = self.client.get('/api/icc/historial', headers=self.auth)
        self.assertEqual(todos.status_code, 200)
        self.assertIsNone(todos.json['anio'])
        self.assertEqual([i['periodo'] for i in todos.json['indices']], ['2026-01', '2025-12'])
        self.assertEqual(todos.json['indices'][0]['variacionPct'], 3.92)
        filtrado = self.client.get('/api/icc/historial?anio=2025', headers=self.auth)
        self.assertEqual([i['periodo'] for i in filtrado.json['indices']], ['2025-12'])
        self.assertEqual(self.client.get('/api/icc/historial?anio=', headers=self.auth).status_code, 400)
        proveedor.assert_not_called()
