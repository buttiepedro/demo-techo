import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from tempfile import TemporaryDirectory
from uuid import uuid4

from flask_jwt_extended import create_access_token
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url

from app import create_app, init_db_with_retries
from app.collections import CuotaCobranza
from app.models import User, db


POSTGRES = os.environ.get('TECHO_TEST_DATABASE_URL')


class CobranzasTest(unittest.TestCase):
    def setUp(self):
        if POSTGRES:
            url = make_url(POSTGRES)
            schema = f'cobranzas_test_{uuid4().hex}'
            engine = create_engine(url)
            with engine.begin() as conn:
                conn.execute(text(f'CREATE SCHEMA {schema}'))
            self.addCleanup(engine.dispose)
            self.addCleanup(self.borrar_schema, engine, schema)
            db_url = url.update_query_dict({'options': f'-csearch_path={schema}'})
        else:
            tmp = TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            db_url = f'sqlite:///{(Path(tmp.name) / "cobranzas.db").as_posix()}'

        config = type('TestConfig', (), {
            'TESTING': True,
            'JWT_SECRET_KEY': uuid4().hex + uuid4().hex,
            'SQLALCHEMY_DATABASE_URI': db_url,
        })
        self.app = create_app(config)
        with self.app.app_context():
            self.addCleanup(db.engine.dispose)
            usuarios = db.session.scalars(select(User)).all()
            self.auth = {
                u.email: {'Authorization': f'Bearer {create_access_token(identity=str(u.id), additional_claims={"rol": "admin"})}'}
                for u in usuarios
            }
        runner = self.app.test_cli_runner()
        for cantidad in (4, 0):
            seed = runner.invoke(args=['seed-cobranzas-demo'])
            self.assertEqual(seed.exit_code, 0, f'{seed.output}\n{seed.exception!r}')
            self.assertIn(f'Créditos demo nuevos: {cantidad}', seed.output)
        self.rodrigo = self.auth['rodri@techo.org']
        self.julieta = self.auth['juli@techo.org']
        self.admin = self.auth['admin@techo.org']
        self.client = self.app.test_client()

    @staticmethod
    def borrar_schema(engine, schema):
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))

    def cartera(self, headers):
        res = self.client.get('/api/cobranzas', headers=headers)
        self.assertEqual(res.status_code, 200, res.json)
        return res.json['creditos']

    def primer_credito(self, headers):
        return min(self.cartera(headers), key=lambda credito: credito['id'])

    def enviar(self, id_credito, headers, datos):
        return self.client.post(f'/api/cobranzas/{id_credito}/cobros', headers=headers, json=datos)

    @staticmethod
    def cobro(centavos):
        return {'solicitudId': str(uuid4()), 'medios': [{'medio': 'efectivo', 'montoCentavos': centavos}]}

    def test_bitacora_persiste_notas_y_promesas_sin_afectar_cobros(self):
        credito = self.primer_credito(self.rodrigo)
        detalle_url = f'/api/cobranzas/{credito["id"]}'
        ruta = f'{detalle_url}/bitacora'
        antes = self.client.get(detalle_url, headers=self.rodrigo).json
        self.assertEqual(self.client.get(ruta, headers=self.rodrigo).json, {'entradas': []})

        nota = self.client.post(ruta, headers=self.rodrigo, json={
            'tipo': 'nota', 'texto': ' Contacto telefónico ',
            'autor': {'id': -1, 'nombre': 'Suplantación de prueba'}, 'fecha': '2000-01-01',
        })
        self.assertEqual(nota.status_code, 201, nota.json)
        entrada = nota.json['entrada']
        self.assertEqual(entrada['autor'], credito['ejecutivo'])
        self.assertEqual(entrada['texto'], 'Contacto telefónico')
        self.assertIsNone(entrada['fechaPrometida'])
        self.assertTrue(entrada['fecha'].endswith('+00:00'))
        self.assertNotEqual(entrada['fecha'], '2000-01-01')

        promesa = self.client.post(ruta, headers=self.admin, json={
            'tipo': 'promesa', 'texto': 'Se comprometió a transferir', 'fechaPrometida': '2026-12-10',
        })
        self.assertEqual(promesa.status_code, 201, promesa.json)
        self.assertEqual(promesa.json['entrada']['fechaPrometida'], '2026-12-10')
        self.assertEqual(promesa.json['entrada']['autor']['nombre'], 'Administrador TECHO')
        consulta = self.app.test_client().get(ruta, headers=self.rodrigo)
        self.assertEqual(consulta.json['entradas'], [promesa.json['entrada'], entrada])
        self.assertEqual(self.client.get(detalle_url, headers=self.rodrigo).json, antes)

    def test_bitacora_protege_lectura_y_escritura_y_valida_entradas(self):
        credito = self.primer_credito(self.rodrigo)
        ruta = f'/api/cobranzas/{credito["id"]}/bitacora'
        nota = {'tipo': 'nota', 'texto': 'Texto válido'}
        self.assertEqual(self.client.get(ruta).status_code, 401)
        self.assertEqual(self.client.post(ruta, json=nota).status_code, 401)
        self.assertEqual(self.client.get(ruta, headers=self.julieta).status_code, 404)
        self.assertEqual(self.client.post(ruta, headers=self.julieta, json=nota).status_code, 404)
        for datos in (
            {**nota, 'texto': '  '}, {**nota, 'texto': 'a' * 1001}, {**nota, 'tipo': 'otro'},
            {**nota, 'tipo': 'promesa'}, {**nota, 'tipo': 'promesa', 'fechaPrometida': '2026-02-30'},
            {**nota, 'fechaPrometida': '2026-12-10'},
        ):
            with self.subTest(datos=datos):
                self.assertEqual(self.client.post(ruta, headers=self.rodrigo, json=datos).status_code, 400)
        self.assertEqual(self.client.get(ruta, headers=self.admin).json, {'entradas': []})

    @unittest.skipUnless(POSTGRES, 'La migración de columnas requiere PostgreSQL')
    def test_arranque_actualiza_esquema_anterior_sin_perder_cobros(self):
        credito = self.primer_credito(self.rodrigo)
        res = self.enviar(credito['id'], self.rodrigo, self.cobro(1_000))
        self.assertEqual(res.status_code, 201, res.json)
        with self.app.app_context():
            with db.engine.begin() as conn:
                conn.execute(text('ALTER TABLE creditos_cobranza DROP COLUMN telefono, DROP COLUMN barrio'))
        for _ in range(2):
            with self.app.app_context():
                init_db_with_retries()

        actualizado = self.primer_credito(self.rodrigo)
        self.assertEqual(actualizado, {
            **credito, 'telefono': None, 'barrio': None,
            'saldoTotalCentavos': credito['saldoTotalCentavos'] - 1_000,
            'pendiente': {**credito['pendiente'], 'pagadoCentavos': 1_000, 'saldoCentavos': 4_999_000},
        })
        historial = self.client.get(f'/api/cobranzas/{credito["id"]}/cobros', headers=self.rodrigo)
        self.assertEqual(historial.json['cobros'], [res.json['cobro']])

    def test_parcial_multimedio_fifo_historial_y_saldo_a_favor(self):
        credito = self.primer_credito(self.julieta)
        ruta = f'/api/cobranzas/{credito["id"]}/cobros'
        datos = {
            **self.cobro(1),
            'nota': 'Cobro dividido',
            'autor': {'nombre': 'Suplantación de prueba'},
            'medios': [
                {'medio': 'transferencia', 'montoCentavos': 1_000_001, 'comprobanteUrl': 'https://example.invalid/a'},
                {'medio': 'deposito', 'montoCentavos': 999_999, 'comprobanteUrl': 'https://example.invalid/b'},
            ],
        }
        res = self.enviar(credito['id'], self.julieta, datos)
        self.assertEqual(res.status_code, 201, res.json)
        parcial = res.json['cobro']
        self.assertEqual(parcial['imputaciones'], [{'cuotaRef': 'C-1', 'montoCentavos': 2_000_000}])
        self.assertEqual(parcial['autor']['nombre'], credito['ejecutivo']['nombre'])
        self.assertEqual(self.primer_credito(self.julieta)['pendiente']['saldoCentavos'], 3_000_000)

        repetido = self.enviar(credito['id'], self.julieta, datos)
        self.assertEqual(repetido.status_code, 200)
        self.assertEqual(repetido.json['cobro']['id'], parcial['id'])
        self.assertEqual(self.enviar(credito['id'], self.julieta, {**datos, 'nota': 'Otro cobro'}).status_code, 409)

        saldo = self.enviar(credito['id'], self.julieta, self.cobro(8_500_000))
        self.assertEqual(saldo.status_code, 201, saldo.json)
        completo = saldo.json['cobro']
        self.assertEqual(completo['imputaciones'], [
            {'cuotaRef': 'C-1', 'montoCentavos': 3_000_000},
            {'cuotaRef': 'C-2', 'montoCentavos': 5_000_000},
        ])
        self.assertEqual(completo['saldoFavorCentavos'], 500_000)
        self.assertIsNone(self.primer_credito(self.julieta)['pendiente'])
        with self.app.app_context():
            futura = db.session.scalar(select(CuotaCobranza).filter_by(credito_id=credito['id'], ref='C-3'))
            self.assertEqual(futura.pagado_centavos, 0)
        historial = self.app.test_client().get(ruta, headers=self.julieta).json['cobros']
        self.assertEqual(historial, [completo, parcial])
        self.assertEqual(historial[1]['medios'], datos['medios'])

    def test_cartera_autorizada_e_importes_y_enlaces_invalidos(self):
        propio = self.primer_credito(self.rodrigo)
        otro = self.primer_credito(self.julieta)
        self.assertEqual(self.client.get('/api/cobranzas').status_code, 401)
        self.assertEqual(self.enviar(otro['id'], self.rodrigo, self.cobro(100)).status_code, 404)
        self.assertEqual(self.client.get(f'/api/cobranzas/{otro["id"]}/cobros', headers=self.rodrigo).status_code, 404)
        for campos in ({'montoCentavos': 0}, {'montoCentavos': 1.5}, {'comprobanteUrl': 'javascript:alert(1)'}):
            datos = self.cobro(100)
            datos['medios'][0].update(campos)
            self.assertEqual(self.enviar(propio['id'], self.rodrigo, datos).status_code, 400)
        self.assertEqual(self.primer_credito(self.rodrigo)['pendiente']['pagadoCentavos'], 0)

    def test_ficha_comparte_saldo_e_historial_y_respeta_cartera(self):
        credito = self.primer_credito(self.rodrigo)
        ruta = f'/api/cobranzas/{credito["id"]}'
        self.assertEqual(self.client.get(ruta).status_code, 401)
        self.assertEqual(self.client.get(ruta, headers=self.julieta).status_code, 404)
        inicial = self.client.get(ruta, headers=self.admin)
        self.assertEqual(inicial.status_code, 200, inicial.json)
        self.assertEqual(inicial.json['credito'], credito)
        self.assertEqual([cuota['ref'] for cuota in inicial.json['cuotas']], ['C-1', 'C-2'])
        self.assertEqual(inicial.json['cobros'], [])

        datos = self.cobro(1_234_567)
        datos['medios'][0]['comprobanteUrl'] = 'https://example.invalid/traspaso'
        res = self.enviar(credito['id'], self.rodrigo, datos)
        self.assertEqual(res.status_code, 201, res.json)
        actual = self.app.test_client().get(ruta, headers=self.rodrigo)
        self.assertEqual(actual.status_code, 200, actual.json)
        fila = self.primer_credito(self.rodrigo)
        self.assertEqual(actual.json['credito'], fila)
        self.assertEqual(actual.json['cuotas'][0], fila['pendiente'])
        self.assertEqual(fila['pendiente']['saldoCentavos'], 3_765_433)
        self.assertEqual(actual.json['cuotas'][1]['pagadoCentavos'], 0)
        self.assertEqual(actual.json['cobros'][0]['medios'], datos['medios'])
        self.assertEqual(actual.json['cobros'], self.client.get(f'{ruta}/cobros', headers=self.rodrigo).json['cobros'])

    def test_cuatro_familias_y_metricas_respetan_la_cartera_visible(self):
        rodri = self.cartera(self.rodrigo)
        juli = self.cartera(self.julieta)
        self.assertCountEqual([c['familia'] for c in rodri], ['Familia Demo Ceibo', 'Familia Demo Lapacho'])
        self.assertCountEqual([c['familia'] for c in juli], ['Familia Demo Jacarandá', 'Familia Demo Ombú'])
        self.assertCountEqual(self.cartera(self.admin), [*rodri, *juli])

        ceibo = self.primer_credito(self.rodrigo)
        self.assertEqual(ceibo['saldoTotalCentavos'], 10_000_000)
        self.assertEqual(self.enviar(ceibo['id'], self.rodrigo, self.cobro(1_234_567)).status_code, 201)
        self.assertEqual(self.primer_credito(self.rodrigo)['saldoTotalCentavos'], 8_765_433)

        for headers, esperado, cobrado in (
            (self.rodrigo, 11_500_000, 1_234_567),
            (self.julieta, 12_250_000, 0),
            (self.admin, 23_750_000, 1_234_567),
        ):
            respuesta = self.client.get('/api/cobranzas', headers=headers).json
            serie = respuesta['resumen']['serie']
            self.assertEqual(len(serie), 6)
            self.assertEqual(serie[-1], {
                'periodo': respuesta['periodo'],
                'esperadoCentavos': esperado,
                'cobradoCentavos': cobrado,
            })

    @unittest.skipUnless(POSTGRES, 'El bloqueo de fila requiere PostgreSQL')
    def test_dos_cobros_simultaneos_no_sobregiran_la_cuota(self):
        credito = self.primer_credito(self.rodrigo)
        inicio = Barrier(2, timeout=5)

        def enviar():
            inicio.wait()
            return self.app.test_client().post(
                f'/api/cobranzas/{credito["id"]}/cobros', headers=self.rodrigo, json=self.cobro(4_000_000),
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            respuestas = [pool.submit(enviar) for _ in range(2)]
            resultados = [respuesta.result(timeout=10) for respuesta in respuestas]
        self.assertEqual([res.status_code for res in resultados], [201, 201])
        cobros = [res.json['cobro'] for res in resultados]
        self.assertEqual(sum(i['montoCentavos'] for c in cobros for i in c['imputaciones']), 5_000_000)
        self.assertEqual(sum(c['saldoFavorCentavos'] for c in cobros), 3_000_000)
        self.assertIsNone(self.primer_credito(self.rodrigo)['pendiente'])
