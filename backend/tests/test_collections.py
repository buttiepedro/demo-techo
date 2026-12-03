import os
import unittest
from datetime import date, datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from flask_jwt_extended import create_access_token
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url

from app import create_app, init_db_with_retries
from app.collections import CambioResponsable, Cobro, ComprobanteCobro, CreditoCobranza, CuotaCobranza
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

    def plan_para_precancelar(self, plazo=12):
        resultado = self.app.test_cli_runner().invoke(args=[
            'crear-credito-prueba', '--referencia', 'precancelacion', '--familia', 'Precancela',
            '--ejecutivo', 'rodri@techo.org', '--capital', '3000000', '--tasa-anual', '10',
            '--plazo', str(plazo), '--primer-vencimiento', '2026-03-10',
        ])
        self.assertEqual(resultado.exit_code, 0, f'{resultado.output}\n{resultado.exception!r}')
        with self.app.app_context():
            from app.collections import CreditoCobranza
            credito = db.session.scalar(select(CreditoCobranza).filter_by(referencia_demo='demo-plan-precancelacion'))
            credito.cuotas[0].monto_centavos = 25_000_000
            db.session.commit()
            return credito.id

    def test_reasignar_proyecto_cambia_cartera_y_conserva_historial(self):
        credito = self.primer_credito(self.rodrigo)
        ruta = f'/api/cobranzas/{credito["id"]}'
        self.assertEqual(self.enviar(credito['id'], self.rodrigo, self.cobro(1_234)).status_code, 201)
        nota = self.client.post(f'{ruta}/bitacora', headers=self.rodrigo, json={'tipo': 'nota', 'texto': 'Contacto anterior'})
        self.assertEqual(nota.status_code, 201)
        antes = self.client.get(ruta, headers=self.admin).json
        anterior, nuevo = credito['ejecutivo'], self.primer_credito(self.julieta)['ejecutivo']
        datos = {'responsableAnteriorId': anterior['id'], 'responsableId': nuevo['id']}
        with patch('requests.sessions.Session.request', side_effect=AssertionError('No consultar Odoo')):
            cambio = self.client.put(f'{ruta}/responsable', headers=self.admin, json=datos)
        self.assertEqual(cambio.status_code, 200, cambio.json)
        self.assertEqual(cambio.json['responsable'], nuevo)
        self.assertNotIn(credito['id'], [c['id'] for c in self.cartera(self.rodrigo)])
        self.assertIn(credito['id'], [c['id'] for c in self.cartera(self.julieta)])
        self.assertEqual(self.client.get(ruta, headers=self.rodrigo).status_code, 404)
        despues = self.client.get(ruta, headers=self.julieta).json
        self.assertEqual(despues['credito']['ejecutivo'], nuevo)
        self.assertEqual(despues['cuotas'], antes['cuotas'])
        self.assertEqual(despues['cobros'], antes['cobros'])
        self.assertEqual(self.client.get(f'{ruta}/bitacora', headers=self.julieta).json['entradas'], [nota.json['entrada']])
        evento = despues['cambiosResponsable'][0]
        self.assertEqual((evento['anterior'], evento['nuevo']), (anterior, nuevo))
        self.assertEqual(evento['autor']['nombre'], 'Administrador TECHO')
        self.assertTrue(evento['fecha'].endswith('+00:00'))
        repetido = self.client.put(f'{ruta}/responsable', headers=self.admin, json=datos)
        self.assertEqual(repetido.status_code, 200)
        with self.app.app_context():
            self.assertEqual(db.session.query(CambioResponsable).count(), 1)

    def test_reasignar_exige_admin_y_responsable_activo_microcreditos(self):
        credito = self.primer_credito(self.rodrigo)
        ruta = f'/api/cobranzas/{credito["id"]}/responsable'
        anterior = credito['ejecutivo']['id']
        nuevo = self.primer_credito(self.julieta)['ejecutivo']['id']
        with self.app.app_context():
            vendedor = User(nombre='Ventas', email='ventas@ejemplo.test', rol='ventas', activo=True, password_hash='')
            inactivo = User(nombre='Inactivo', email='inactivo@ejemplo.test', rol='microcreditos', activo=False, password_hash='')
            db.session.add_all([vendedor, inactivo])
            db.session.flush()
            vendedor_id, inactivo_id = vendedor.id, inactivo.id
            ventas = {'Authorization': f'Bearer {create_access_token(identity=str(vendedor.id))}'}
            admin_id = db.session.scalar(select(User.id).where(User.rol == 'admin'))
            db.session.commit()
        datos = {'responsableAnteriorId': anterior, 'responsableId': nuevo}
        self.assertEqual(self.client.put(ruta, json=datos).status_code, 401)
        for headers in (self.rodrigo, self.julieta, ventas):
            self.assertEqual(self.client.put(ruta, headers=headers, json=datos).status_code, 403)
        for invalido in (vendedor_id, inactivo_id, admin_id, 999999, True, 0, '1'):
            self.assertEqual(self.client.put(ruta, headers=self.admin, json={**datos, 'responsableId': invalido}).status_code, 400)
        self.assertEqual(self.client.put(ruta, headers=self.admin, json={**datos, 'autor': 'otro'}).status_code, 400)
        self.assertEqual(self.client.put(ruta, headers=self.admin, json={**datos, 'responsableAnteriorId': nuevo}).status_code, 409)
        self.assertEqual(self.client.put('/api/cobranzas/999999/responsable', headers=self.admin, json=datos).status_code, 404)
        with self.app.app_context():
            self.assertEqual(db.session.get(CreditoCobranza, credito['id']).ejecutivo_id, anterior)
            self.assertEqual(db.session.query(CambioResponsable).count(), 0)
            db.session.get(User, anterior).activo = False
            db.session.commit()
        self.assertEqual(self.client.put(ruta, headers=self.admin, json={
            'responsableAnteriorId': anterior, 'responsableId': anterior,
        }).status_code, 400)

    @unittest.skipUnless(POSTGRES, 'El bloqueo concurrente requiere PostgreSQL')
    def test_reasignaciones_concurrentes_no_sobrescriben_otro_cambio(self):
        credito = self.primer_credito(self.rodrigo)
        anterior = credito['ejecutivo']['id']
        primer_destino = self.primer_credito(self.julieta)['ejecutivo']['id']
        with self.app.app_context():
            tercero = User(nombre='Otro responsable', email='otro@ejemplo.test', rol='microcreditos', activo=True, password_hash='')
            db.session.add(tercero)
            db.session.commit()
            segundo_destino = tercero.id
        inicio = Barrier(2)

        def cambiar(destino):
            inicio.wait()
            with self.app.test_client() as client:
                return client.put(f'/api/cobranzas/{credito["id"]}/responsable', headers=self.admin, json={
                    'responsableAnteriorId': anterior, 'responsableId': destino,
                }).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = list(pool.map(cambiar, (primer_destino, segundo_destino)))
        self.assertCountEqual(resultados, [200, 409])
        with self.app.app_context():
            self.assertIn(db.session.get(CreditoCobranza, credito['id']).ejecutivo_id, (primer_destino, segundo_destino))
            self.assertEqual(db.session.query(CambioResponsable).count(), 1)

    def datos_comprobante(self, cobro):
        with self.app.app_context():
            return db.session.get(ComprobanteCobro, cobro['id']).datos

    def test_comprobante_pdf_conserva_saldos_y_respeta_cartera(self):
        credito = self.primer_credito(self.rodrigo)
        with self.app.app_context():
            db.session.get(CreditoCobranza, credito['id']).familia = 'Familia Núñez & <Hijos>'
            db.session.commit()
        datos = self.cobro(1_234_567)
        registrado = self.enviar(credito['id'], self.rodrigo, datos)
        self.assertEqual(registrado.status_code, 201, registrado.json)
        cobro = registrado.json['cobro']
        snapshot = self.datos_comprobante(cobro)
        self.assertEqual(snapshot['familia'], 'Familia Núñez & <Hijos>')
        self.assertEqual(snapshot['totalConceptosCentavos'], 5_000_000)
        self.assertEqual(snapshot['recibidoCentavos'], 1_234_567)
        self.assertEqual(snapshot['pagadoAcumuladoCentavos'], 1_234_567)
        self.assertEqual(snapshot['adeudadoCentavos'], 3_765_433)
        self.assertEqual(snapshot['conceptos'][0]['concepto'], 'Cuota 1')
        ruta = f'/api/cobranzas/{credito["id"]}/cobros/{cobro["id"]}/comprobante'
        with patch('requests.sessions.Session.request', side_effect=AssertionError('No consultar Odoo')):
            pdf = self.client.get(ruta, headers=self.rodrigo)
            self.assertEqual(pdf.status_code, 200)
            self.assertEqual(pdf.mimetype, 'application/pdf')
            self.assertTrue(pdf.data.startswith(b'%PDF-'))
            self.assertTrue(pdf.data.rstrip().endswith(b'%%EOF'))
            self.assertIn(cobro['comprobante']['numero'], pdf.headers['Content-Disposition'])
            self.assertIn('no-store', pdf.headers['Cache-Control'])
            self.assertEqual(self.client.get(ruta, headers=self.admin).data, pdf.data)
            self.assertEqual(self.client.get(ruta).status_code, 401)
            self.assertEqual(self.client.get(ruta, headers=self.julieta).status_code, 404)
            otro = self.primer_credito(self.julieta)
            cruzada = f'/api/cobranzas/{otro["id"]}/cobros/{cobro["id"]}/comprobante'
            self.assertEqual(self.client.get(cruzada, headers=self.admin).status_code, 404)

        self.assertEqual(self.enviar(credito['id'], self.rodrigo, self.cobro(100)).status_code, 201)
        with self.app.app_context():
            db.session.get(CreditoCobranza, credito['id']).familia = 'Nombre actualizado'
            cuota = db.session.scalar(select(CuotaCobranza).filter_by(credito_id=credito['id'], ref='C-1'))
            cuota.monto_centavos += 200_000
            db.session.commit()
        self.assertEqual(self.datos_comprobante(cobro), snapshot)
        self.assertEqual(self.client.get(ruta, headers=self.rodrigo).data, pdf.data)
        repetido = self.enviar(credito['id'], self.rodrigo, datos)
        self.assertEqual(repetido.status_code, 200, repetido.json)
        self.assertEqual(repetido.json['cobro']['comprobante'], cobro['comprobante'])

        with self.app.app_context():
            usuario = db.session.scalar(select(User).filter_by(email='rodri@techo.org'))
            usuario.rol = 'ventas'
            db.session.commit()
        self.assertEqual(self.client.get(ruta, headers=self.rodrigo).status_code, 403)
        with self.app.app_context():
            usuario = db.session.scalar(select(User).filter_by(email='rodri@techo.org'))
            usuario.rol, usuario.activo = 'microcreditos', False
            db.session.commit()
        self.assertEqual(self.client.get(ruta, headers=self.rodrigo).status_code, 403)

    def test_comprobante_generacion_diferida_no_duplica_pago_y_no_inventa_historicos(self):
        credito = self.primer_credito(self.rodrigo)
        datos = self.cobro(1_000)
        with patch('app.routes.collections.renderizar_pdf', side_effect=RuntimeError('PDF interrumpido')) as generar:
            res = self.enviar(credito['id'], self.rodrigo, datos)
            self.assertEqual(res.status_code, 201, res.json)
            generar.assert_not_called()
            cobro = res.json['cobro']
            ruta = f'/api/cobranzas/{credito["id"]}/cobros/{cobro["id"]}/comprobante'
            with self.assertRaisesRegex(RuntimeError, 'PDF interrumpido'):
                self.client.get(ruta, headers=self.rodrigo)
            repetido = self.enviar(credito['id'], self.rodrigo, datos)
            self.assertEqual(repetido.status_code, 200, repetido.json)
            self.assertEqual(repetido.json, res.json)
        self.assertEqual(self.client.get(ruta, headers=self.rodrigo).status_code, 200)
        with self.app.app_context():
            self.assertEqual(db.session.query(Cobro).count(), 1)
            self.assertEqual(db.session.query(ComprobanteCobro).count(), 1)
            db.session.delete(db.session.get(ComprobanteCobro, cobro['id']))
            db.session.commit()
        historial = self.client.get(f'/api/cobranzas/{credito["id"]}/cobros', headers=self.rodrigo)
        self.assertIsNone(historial.json['cobros'][0]['comprobante'])
        self.assertEqual(self.client.get(ruta, headers=self.rodrigo).status_code, 404)

    def test_comprobante_con_proyecto_texto_largo_y_varias_paginas(self):
        from app.receipts import renderizar_pdf
        from app.sales import ConfirmacionVenta, Cotizacion

        credito = self.primer_credito(self.rodrigo)
        vivienda = 'Vivienda Núñez & <Modelo 60 m²> ' * 8
        with self.app.app_context():
            cotizacion = Cotizacion(
                solicitud_id=str(uuid4()), autor_id=credito['ejecutivo']['id'],
                responsable_id=credito['ejecutivo']['id'], datos={'vivienda': vivienda},
            )
            db.session.add(ConfirmacionVenta(
                cotizacion=cotizacion, autor_id=credito['ejecutivo']['id'],
                credito_id=credito['id'], resumen={},
            ))
            db.session.commit()
        with patch('app.payment_sync.validar_destinos', return_value=None):
            res = self.enviar(credito['id'], self.rodrigo, self.cobro(1_000))
        self.assertEqual(res.status_code, 201, res.json)
        snapshot = self.datos_comprobante(res.json['cobro'])
        self.assertEqual(snapshot['proyecto'], vivienda)
        pdf = renderizar_pdf({**snapshot, 'conceptos': snapshot['conceptos'] * 80})
        self.assertTrue(pdf.startswith(b'%PDF-'))
        self.assertGreater(pdf.count(b'/Type /Page\n'), 1)

    def test_precancelacion_admite_anticipo_pagado_en_mes_de_primera_cuota(self):
        credito_id = self.plan_para_precancelar()
        ruta = f'/api/cobranzas/{credito_id}'
        with patch('app.routes.collections.fecha_operativa', return_value=date(2026, 3, 5)):
            self.assertEqual(self.enviar(credito_id, self.rodrigo, self.cobro(25_000_000)).status_code, 201)
            with self.app.app_context():
                db.session.add(CuotaCobranza(
                    credito_id=credito_id, ref='A-1', vencimiento=date(2026, 3, 1),
                    monto_centavos=100, pagado_centavos=100,
                ))
                db.session.commit()
            res = self.client.get(f'{ruta}/precancelacion', headers=self.rodrigo)
            self.assertEqual(res.status_code, 200, res.json)
            self.assertEqual(res.json['cotizacion']['cuotaActualRef'], 'C-1')
            with self.app.app_context():
                anticipo = db.session.scalar(select(CuotaCobranza).filter_by(credito_id=credito_id, ref='A-1'))
                anticipo.pagado_centavos = 0
                db.session.commit()
            res = self.client.get(f'{ruta}/precancelacion', headers=self.rodrigo)
            self.assertEqual(res.status_code, 409, res.json)
            self.assertIn('pagar la cuota del mes', res.json['error'])

    def test_precancelacion_ejemplo_idempotencia_y_dos_operaciones(self):
        credito_id = self.plan_para_precancelar()
        ruta = f'/api/cobranzas/{credito_id}'
        with patch('app.routes.collections.fecha_operativa', return_value=date(2026, 3, 5)), \
                patch('app.routes.collections.datetime') as reloj:
            reloj.now.return_value = datetime(2026, 3, 5, 12, tzinfo=timezone.utc)
            self.assertEqual(self.client.get(f'{ruta}/precancelacion', headers=self.julieta).status_code, 404)
            self.assertEqual(self.client.get(f'{ruta}/precancelacion', headers=self.rodrigo).status_code, 409)
            previo = self.enviar(credito_id, self.rodrigo, self.cobro(25_000_123))
            self.assertEqual(previo.status_code, 201, previo.json)
            self.assertEqual(previo.json['cobro']['saldoFavorCentavos'], 123)
            cotizacion = self.client.get(f'{ruta}/precancelacion', headers=self.rodrigo).json['cotizacion']
            self.assertEqual(cotizacion['cuotasPendientes'], 11)
            self.assertEqual(cotizacion['cuotaDestinoRef'], 'C-12')
            self.assertEqual(cotizacion['montoCentavos'], 22_908_503)
            self.assertEqual(cotizacion['ahorroCentavos'], 2_091_497)
            datos = {**self.cobro(cotizacion['montoCentavos']), 'cotizacion': cotizacion, 'nota': 'Acuerdo'}
            registrado = self.client.post(f'{ruta}/precancelacion', headers=self.rodrigo, json=datos)
            self.assertEqual(registrado.status_code, 201, registrado.json)
            self.assertEqual(registrado.json['cobro']['precancelacion'], cotizacion)
            self.assertEqual(registrado.json['cobro']['imputaciones'], [{'cuotaRef': 'C-12', 'montoCentavos': 22_908_503}])
            recibo = self.datos_comprobante(registrado.json['cobro'])
            self.assertEqual(recibo['conceptos'][0]['concepto'], 'Precancelación de cuota 12')
            self.assertEqual(recibo['totalConceptosCentavos'], 22_908_503)
            self.assertEqual(recibo['recibidoCentavos'], 22_908_503)
            self.assertEqual(recibo['adeudadoCentavos'], 0)
            repetido = self.client.post(f'{ruta}/precancelacion', headers=self.rodrigo, json=datos)
            self.assertEqual(repetido.status_code, 200, repetido.json)
            self.assertEqual(repetido.json, registrado.json)
            self.assertEqual(self.enviar(credito_id, self.rodrigo, datos).status_code, 409)
            distinto = {**datos, 'solicitudId': str(uuid4())}
            self.assertEqual(self.client.post(f'{ruta}/precancelacion', headers=self.rodrigo, json=distinto).status_code, 409)
            cotizacion2 = self.client.get(f'{ruta}/precancelacion', headers=self.rodrigo).json['cotizacion']
            self.assertEqual(cotizacion2['cuotaDestinoRef'], 'C-11')
            self.assertEqual(cotizacion2['cuotasPendientes'], 10)
            segunda = self.client.post(f'{ruta}/precancelacion', headers=self.rodrigo, json={
                **self.cobro(cotizacion2['montoCentavos']), 'cotizacion': cotizacion2,
            })
            self.assertEqual(segunda.status_code, 201, segunda.json)
            detalle = self.client.get(ruta, headers=self.rodrigo).json
            self.assertEqual(detalle['cobros'][-1], previo.json['cobro'])
            self.assertEqual(detalle['cobros'][-1]['saldoFavorCentavos'], 123)
            self.assertTrue(detalle['cuotas'][-1]['precancelada'])
            self.assertTrue(detalle['cuotas'][-2]['precancelada'])
            self.assertEqual(detalle['cuotas'][-1]['saldoCentavos'], 0)
            self.assertEqual(detalle['cuotas'][1]['pagadoCentavos'], 0)

    def test_precancelacion_valida_plan_icc_pagos_y_cotizacion(self):
        viejo = self.primer_credito(self.rodrigo)
        self.assertEqual(self.client.get(f'/api/cobranzas/{viejo["id"]}/precancelacion', headers=self.rodrigo).status_code, 409)
        credito_id = self.plan_para_precancelar()
        ruta = f'/api/cobranzas/{credito_id}'
        with patch('app.routes.collections.fecha_operativa', return_value=date(2026, 2, 5)):
            self.assertEqual(self.client.get(f'{ruta}/precancelacion', headers=self.rodrigo).status_code, 409)
        with patch('app.routes.collections.fecha_operativa', return_value=date(2026, 3, 5)):
            parcial = self.enviar(credito_id, self.rodrigo, self.cobro(24_999_999))
            self.assertEqual(parcial.status_code, 201, parcial.json)
            self.assertEqual(self.client.get(f'{ruta}/precancelacion', headers=self.rodrigo).status_code, 409)
            self.assertEqual(self.enviar(credito_id, self.rodrigo, self.cobro(1)).status_code, 201)
            cotizacion = self.client.get(f'{ruta}/precancelacion', headers=self.rodrigo).json['cotizacion']
            datos = {**self.cobro(cotizacion['montoCentavos'] - 1), 'cotizacion': cotizacion}
            self.assertEqual(self.client.post(f'{ruta}/precancelacion', headers=self.rodrigo, json=datos).status_code, 400)
            datos['medios'][0]['montoCentavos'] += 1
            datos['cotizacion'] = {**cotizacion, 'cuotasPendientes': 10}
            self.assertEqual(self.client.post(f'{ruta}/precancelacion', headers=self.rodrigo, json=datos).status_code, 409)
            with self.app.app_context():
                futura = db.session.scalar(select(CuotaCobranza).filter_by(credito_id=credito_id, ref='C-12'))
                futura.pagado_centavos = 1
                db.session.commit()
            self.assertEqual(self.client.get(f'{ruta}/precancelacion', headers=self.rodrigo).status_code, 409)
        with patch('app.routes.collections.fecha_operativa', return_value=date(2026, 4, 5)):
            respuesta = self.client.get(f'{ruta}/precancelacion', headers=self.rodrigo)
            self.assertEqual(respuesta.status_code, 409)
            self.assertIn('ICC', respuesta.json['error'])

    def test_precancelacion_con_icc_fijado_y_punitorios_anticipados(self):
        from decimal import Decimal
        from app.icc_store import IndiceGuardado, fijar_cuotas_disponibles

        credito_id = self.plan_para_precancelar(plazo=2)
        ruta = f'/api/cobranzas/{credito_id}'
        with self.app.app_context():
            db.session.add(IndiceGuardado(
                periodo='2026-02', variacion=Decimal('5'), provisorio=True,
                actualizado_at=datetime(2026, 3, 5, 12, tzinfo=timezone.utc),
            ))
            db.session.flush()
            self.assertEqual(fijar_cuotas_disponibles([credito_id], hoy=date(2026, 3, 5)), 1)
            db.session.commit()
        with patch('app.routes.collections.fecha_operativa', return_value=date(2026, 3, 5)), \
                patch('app.routes.collections.datetime') as reloj:
            reloj.now.return_value = datetime(2026, 3, 5, 12, tzinfo=timezone.utc)
            self.assertEqual(self.client.post('/api/icc/tasas-punitorio', headers=self.admin, json={
                'tasaAnualPct': '33', 'vigenciaDesde': '2026-01-01',
            }).status_code, 201)
            activado = self.client.post(f'{ruta}/cuotas/C-2/punitorios', headers=self.rodrigo, json={
                'habilitado': True, 'estadoAnterior': False, 'detalle': 'Activación anticipada',
            })
            self.assertEqual(activado.status_code, 201, activado.json)
            self.assertEqual(self.enviar(credito_id, self.rodrigo, self.cobro(25_000_000)).status_code, 201)
            cotizacion = self.client.get(f'{ruta}/precancelacion', headers=self.rodrigo).json['cotizacion']
            original = cotizacion['montoOriginalCentavos']
            pago = self.client.post(f'{ruta}/precancelacion', headers=self.rodrigo, json={
                **self.cobro(cotizacion['montoCentavos']), 'cotizacion': cotizacion,
            })
            self.assertEqual(pago.status_code, 201, pago.json)
        with self.app.app_context():
            self.assertEqual(fijar_cuotas_disponibles([credito_id], hoy=date(2026, 5, 1)), 0)
            cuota = db.session.scalar(select(CuotaCobranza).filter_by(credito_id=credito_id, ref='C-2'))
            self.assertEqual(cuota.fijacion_icc.monto_fijado_centavos, original)
            self.assertEqual(cuota.monto_centavos, cotizacion['montoCentavos'])
            db.session.commit()
        with patch('app.routes.collections.fecha_operativa', return_value=date(2026, 5, 1)):
            cuota = self.client.get(ruta, headers=self.rodrigo).json['cuotas'][-1]
            self.assertTrue(cuota['precancelada'])
            self.assertEqual(cuota['punitorios']['saldoCentavos'], 0)
            self.assertEqual(self.client.get(f'{ruta}/precancelacion', headers=self.rodrigo).status_code, 409)

    @unittest.skipUnless(POSTGRES, 'El bloqueo de fila requiere PostgreSQL')
    def test_precancelaciones_concurrentes_no_duplican(self):
        credito_id = self.plan_para_precancelar()
        ruta = f'/api/cobranzas/{credito_id}/precancelacion'
        with patch('app.routes.collections.fecha_operativa', return_value=date(2026, 3, 5)):
            self.assertEqual(self.enviar(credito_id, self.rodrigo, self.cobro(25_000_000)).status_code, 201)
            cotizacion = self.client.get(ruta, headers=self.rodrigo).json['cotizacion']
            inicio = Barrier(2, timeout=5)

            def enviar():
                inicio.wait()
                return self.app.test_client().post(ruta, headers=self.rodrigo, json={
                    **self.cobro(cotizacion['montoCentavos']), 'cotizacion': cotizacion,
                })

            with ThreadPoolExecutor(max_workers=2) as pool:
                respuestas = [pool.submit(enviar) for _ in range(2)]
                resultados = [respuesta.result(timeout=10) for respuesta in respuestas]
            self.assertEqual(sorted(res.status_code for res in resultados), [201, 409])
            detalle = self.client.get(f'/api/cobranzas/{credito_id}', headers=self.rodrigo).json
            self.assertEqual(sum(bool(c['precancelacion']) for c in detalle['cobros']), 1)

    def test_crea_plan_financiero_persistente_sin_modificar_cartera_anterior(self):
        antes = self.cartera(self.admin)
        args = [
            'crear-credito-prueba', '--referencia', 'frances-24', '--familia', 'Plan Francés',
            '--ejecutivo', 'rodri@techo.org', '--capital', '5000000', '--tasa-anual', '10',
            '--plazo', '24', '--primer-vencimiento', '2026-12-10',
        ]
        runner = self.app.test_cli_runner()
        creado = runner.invoke(args=args)
        self.assertEqual(creado.exit_code, 0, f'{creado.output}\n{creado.exception!r}')
        nuevo = max(self.cartera(self.admin), key=lambda c: c['id'])
        ruta = f'/api/cobranzas/{nuevo["id"]}'
        detalle = self.app.test_client().get(ruta, headers=self.rodrigo).json
        plan = detalle['planFinanciero']
        self.assertEqual(plan['capitalCentavos'], 500_000_000)
        self.assertEqual(float(plan['tasaAnualEfectivaPct']), 10)
        self.assertEqual(sum(c['capitalCentavos'] for c in plan['cuotas']), 500_000_000)
        self.assertEqual(plan['totalBaseCentavos'], sum(c['montoCentavos'] for c in detalle['cuotas']))
        self.assertEqual(
            plan['interesTotalCentavos'], plan['totalBaseCentavos'] - plan['capitalCentavos'],
        )
        self.assertEqual(detalle['cuotas'][0]['vencimiento'], '2026-12-10')
        self.assertEqual(detalle['cuotas'][-1]['vencimiento'], '2028-11-10')
        self.assertEqual(len(plan['cuotas']), 24)
        self.assertEqual(self.client.get(ruta, headers=self.julieta).status_code, 404)
        self.assertEqual(runner.invoke(args=args).exit_code, 1)
        self.assertEqual(self.cartera(self.admin)[:-1], antes)
        viejo = self.client.get(f'/api/cobranzas/{antes[0]["id"]}', headers=self.admin).json
        self.assertIsNone(viejo['planFinanciero'])
        with self.app.app_context():
            cuota = db.session.scalar(select(CuotaCobranza).filter_by(credito_id=nuevo['id'], ref='C-1'))
            cuota.vencimiento = date.today().replace(day=10)
            db.session.commit()
        pagado = self.enviar(nuevo['id'], self.rodrigo, self.cobro(12345))
        self.assertEqual(pagado.status_code, 201, pagado.json)
        actualizado = self.app.test_client().get(ruta, headers=self.rodrigo).json
        self.assertEqual(actualizado['planFinanciero'], plan)
        self.assertEqual(actualizado['cuotas'][0]['pagadoCentavos'], 12345)

    def test_comando_plan_rechaza_entradas_sin_crear_creditos(self):
        antes = self.cartera(self.admin)
        args = [
            'crear-credito-prueba', '--referencia', 'invalido', '--familia', 'Prueba',
            '--ejecutivo', 'rodri@techo.org', '--capital', '5000000',
            '--tasa-anual', '10', '--plazo', '24', '--primer-vencimiento', '2026-12-10',
        ]
        for opcion, valor in (
            ('--capital', '1.000.000'), ('--capital', '0'), ('--tasa-anual', '101'),
            ('--primer-vencimiento', '2026-02-30'), ('--primer-vencimiento', '2026-12-5'),
            ('--ejecutivo', 'admin@techo.org'), ('--familia', '   '),
        ):
            with self.subTest(opcion=opcion, valor=valor):
                invalido = args.copy()
                invalido[invalido.index(opcion) + 1] = valor
                resultado = self.app.test_cli_runner().invoke(args=invalido)
                self.assertNotEqual(resultado.exit_code, 0, resultado.output)
                self.assertEqual(self.cartera(self.admin), antes)

    def test_vista_previa_icc_usa_datos_guardados_sin_modificar_cuotas(self):
        from datetime import datetime, timezone
        from decimal import Decimal
        from app.icc_store import IndiceGuardado, anios_programados

        args = [
            'crear-credito-prueba', '--referencia', 'preview', '--familia', 'Vista previa',
            '--ejecutivo', 'rodri@techo.org', '--capital', '1000', '--tasa-anual', '0',
            '--plazo', '3', '--primer-vencimiento', '2026-01-10',
        ]
        resultado = self.app.test_cli_runner().invoke(args=args)
        self.assertEqual(resultado.exit_code, 0, resultado.output)
        credito = max(self.cartera(self.admin), key=lambda c: c['id'])
        ruta = f'/api/cobranzas/{credito["id"]}'
        inicial = self.client.get(ruta, headers=self.rodrigo).json
        self.assertEqual(inicial['vistaPreviaICC']['periodoFaltante'], '2025-12')
        self.assertEqual(len(inicial['vistaPreviaICC']['cuotas']), 1)
        with self.app.app_context():
            self.assertIn(2025, anios_programados(date(2030, 1, 1)))
            db.session.add(IndiceGuardado(
                periodo='2025-12', variacion=Decimal('10'), provisorio=True,
                actualizado_at=datetime.now(timezone.utc),
            ))
            db.session.commit()
        despues = self.client.get(ruta, headers=self.rodrigo).json
        self.assertEqual(despues['cuotas'], inicial['cuotas'])
        self.assertEqual(despues['vistaPreviaICC']['cuotas'][1]['estimadoCentavos'], 36666)
        self.assertEqual(despues['vistaPreviaICC']['periodoFaltante'], '2026-01')
        self.assertEqual(self.client.get(ruta, headers=self.julieta).status_code, 404)
        with self.app.app_context():
            primero = db.session.get(IndiceGuardado, '2025-12')
            primero.variacion = Decimal(0)
            db.session.add(IndiceGuardado(
                periodo='2026-01', variacion=Decimal(0), provisorio=True,
                actualizado_at=datetime.now(timezone.utc),
            ))
            db.session.commit()
        sin_variacion = self.client.get(ruta, headers=self.rodrigo).json['vistaPreviaICC']
        self.assertIsNone(sin_variacion['periodoFaltante'])
        self.assertEqual(
            [c['estimadoCentavos'] for c in sin_variacion['cuotas']],
            [c['montoCentavos'] for c in inicial['cuotas']],
        )

    def test_icc_fija_una_vez_y_fifo_no_imputa_cuotas_sin_importe(self):
        from datetime import datetime, timezone
        from decimal import Decimal
        from app.icc_store import IndiceGuardado, fijar_cuotas_disponibles

        args = [
            'crear-credito-prueba', '--referencia', 'fijacion', '--familia', 'Fijacion',
            '--ejecutivo', 'rodri@techo.org', '--capital', '900', '--tasa-anual', '0',
            '--plazo', '3', '--primer-vencimiento', '2026-03-10',
        ]
        resultado = self.app.test_cli_runner().invoke(args=args)
        self.assertEqual(resultado.exit_code, 0, resultado.output)
        credito = max(self.cartera(self.admin), key=lambda c: c['id'])
        ruta = f'/api/cobranzas/{credito["id"]}'
        with self.app.app_context():
            db.session.add(IndiceGuardado(
                periodo='2026-02', variacion=Decimal('5'), provisorio=True,
                actualizado_at=datetime.now(timezone.utc),
            ))
            db.session.flush()
            self.assertEqual(fijar_cuotas_disponibles(), 1)
            db.session.commit()
        cuotas = self.client.get(ruta, headers=self.rodrigo).json['cuotas']
        self.assertEqual([c['montoCentavos'] for c in cuotas], [30000, 31500, 30000])
        self.assertEqual([c['importeFijado'] for c in cuotas], [True, True, False])
        self.assertEqual(cuotas[1]['iccAplicado']['periodo'], '2026-02')
        self.assertTrue(cuotas[1]['iccAplicado']['provisorio'])
        with patch('app.routes.collections.fecha_operativa', return_value=date(2026, 5, 1)):
            bloqueado = self.enviar(credito['id'], self.rodrigo, self.cobro(61501))
            self.assertEqual(bloqueado.status_code, 409)
            sin_cambios = self.client.get(ruta, headers=self.rodrigo).json['cuotas']
            self.assertEqual([c['pagadoCentavos'] for c in sin_cambios], [0, 0, 0])
            self.assertEqual([c['montoCentavos'] for c in sin_cambios], [30000, 31500, 30000])
            cobrado = self.enviar(credito['id'], self.rodrigo, self.cobro(45500))
            self.assertEqual(cobrado.status_code, 201, cobrado.json)
        with self.app.app_context():
            db.session.get(IndiceGuardado, '2026-02').variacion = Decimal('2')
            db.session.add(IndiceGuardado(
                periodo='2026-03', variacion=Decimal('3'), provisorio=False,
                actualizado_at=datetime.now(timezone.utc),
            ))
            db.session.flush()
            self.assertEqual(fijar_cuotas_disponibles(), 1)
            db.session.commit()
            self.assertEqual(fijar_cuotas_disponibles(), 0)
            db.session.commit()
        cuotas = self.client.get(ruta, headers=self.rodrigo).json['cuotas']
        self.assertEqual([c['montoCentavos'] for c in cuotas], [30000, 31500, 32445])
        self.assertEqual(cuotas[1]['pagadoCentavos'], 15500)
        self.assertEqual(Decimal(cuotas[1]['iccAplicado']['variacionPct']), Decimal(5))
        self.assertEqual(cuotas[2]['iccAplicado']['periodo'], '2026-03')

    def test_credito_nuevo_fija_icc_ya_guardado(self):
        from datetime import datetime, timezone
        from decimal import Decimal
        from app.icc_store import IndiceGuardado

        with self.app.app_context():
            db.session.add(IndiceGuardado(
                periodo='2026-02', variacion=Decimal('5'), provisorio=True,
                actualizado_at=datetime.now(timezone.utc),
            ))
            db.session.commit()
        resultado = self.app.test_cli_runner().invoke(args=[
            'crear-credito-prueba', '--referencia', 'indice-existente', '--familia', 'Existente',
            '--ejecutivo', 'rodri@techo.org', '--capital', '600', '--tasa-anual', '0',
            '--plazo', '2', '--primer-vencimiento', '2026-03-10',
        ])
        self.assertEqual(resultado.exit_code, 0, resultado.output)
        credito = max(self.cartera(self.admin), key=lambda c: c['id'])
        cuotas = self.client.get(f'/api/cobranzas/{credito["id"]}', headers=self.rodrigo).json['cuotas']
        self.assertEqual(cuotas[1]['montoCentavos'], 31500)
        self.assertTrue(cuotas[1]['importeFijado'])
        self.assertEqual(cuotas[1]['iccAplicado']['periodo'], '2026-02')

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

    def test_seguimiento_y_punitorios_por_cuota_sin_modificar_saldos(self):
        credito = self.primer_credito(self.rodrigo)
        ruta = f'/api/cobranzas/{credito["id"]}'
        seguimiento = f'{ruta}/seguimiento-mora'
        detalle_inicial = self.client.get(ruta, headers=self.rodrigo).json
        ref = detalle_inicial['cuotas'][0]['ref']
        punitorios = f'{ruta}/cuotas/{ref}/punitorios'
        inicial = self.client.get(seguimiento, headers=self.rodrigo).json
        self.assertEqual(inicial, {'estado': 'sin_seguimiento', 'historial': [], 'punitorios': {}, 'historialPunitorios': []})
        datos = {'estado': 'negociacion', 'estadoAnterior': 'sin_seguimiento', 'detalle': 'Se acordó contacto'}
        self.assertEqual(self.client.post(seguimiento, headers=self.julieta, json=datos).status_code, 404)
        guardado = self.client.post(seguimiento, headers=self.rodrigo, json=datos)
        self.assertEqual(guardado.status_code, 201, guardado.json)
        self.assertEqual(guardado.json['seguimiento']['autor'], credito['ejecutivo'])
        self.assertEqual(self.client.post(seguimiento, headers=self.admin, json=datos).status_code, 409)
        decision = {'habilitado': True, 'estadoAnterior': False, 'detalle': 'Incumplió el acuerdo'}
        self.assertEqual(self.client.post(punitorios, headers=self.julieta, json=decision).status_code, 404)
        tasa = self.client.post('/api/icc/tasas-punitorio', headers=self.admin, json={
            'tasaAnualPct': '0', 'vigenciaDesde': '2000-01-01',
        })
        self.assertEqual(tasa.status_code, 201)
        with patch('app.routes.collections.fecha_operativa', return_value=date(2100, 1, 1)):
            activado = self.client.post(punitorios, headers=self.rodrigo, json=decision)
            self.assertEqual(activado.status_code, 201, activado.json)
            tras_activar = self.client.get(seguimiento, headers=self.rodrigo).json
            self.assertTrue(tras_activar['punitorios'][ref])
            self.assertNotIn(detalle_inicial['cuotas'][1]['ref'], tras_activar['punitorios'])
            self.assertEqual(self.client.post(punitorios, headers=self.admin, json=decision).status_code, 409)
            desactivado = self.client.post(punitorios, headers=self.admin, json={
                'habilitado': False, 'estadoAnterior': True, 'detalle': 'Nuevo acuerdo',
            })
            self.assertEqual(desactivado.status_code, 201, desactivado.json)
        actual = self.client.get(seguimiento, headers=self.rodrigo).json
        self.assertEqual(actual['estado'], 'negociacion')
        self.assertEqual(actual['punitorios'][ref], False)
        self.assertEqual([d['habilitado'] for d in actual['historialPunitorios']], [False, True])
        self.assertEqual(actual['historialPunitorios'][1]['autor'], credito['ejecutivo'])
        detalle_actual = self.client.get(ruta, headers=self.rodrigo).json
        self.assertEqual(detalle_actual['credito']['saldoTotalCentavos'], detalle_inicial['credito']['saldoTotalCentavos'])
        self.assertEqual(detalle_actual['cuotas'][0]['saldoCentavos'], detalle_inicial['cuotas'][0]['saldoCentavos'])
        self.assertEqual(detalle_actual['cuotas'][0]['punitorios']['saldoCentavos'], 0)

    def test_anticipo_no_admite_punitorios_aun_con_activacion_anterior(self):
        from app.collections import ActivacionPunitorio, CreditoCobranza, DecisionPunitorio
        from app.models import TasaPunitorio
        from app.punitorios import calcular_punitorios

        credito = self.primer_credito(self.rodrigo)
        ruta = f'/api/cobranzas/{credito["id"]}'
        with self.app.app_context():
            cuota = db.session.scalar(select(CuotaCobranza).filter_by(credito_id=credito['id'], ref='C-1'))
            cuota.ref = 'A-1'
            cuota.vencimiento = date(2026, 1, 10)
            cuota.monto_centavos = 100_000
            db.session.commit()
        tasa = self.client.post('/api/icc/tasas-punitorio', headers=self.admin, json={
            'tasaAnualPct': '36', 'vigenciaDesde': '2026-01-01',
        })
        self.assertEqual(tasa.status_code, 201, tasa.json)
        with patch('app.routes.collections.fecha_operativa', return_value=date(2026, 1, 13)):
            respuesta = self.client.post(f'{ruta}/cuotas/A-1/punitorios', headers=self.rodrigo, json={
                'habilitado': True, 'estadoAnterior': False, 'detalle': 'Intento sobre anticipo',
            })
        self.assertEqual(respuesta.status_code, 409, respuesta.json)
        self.assertIn('anticipo', respuesta.json['error'])
        with self.app.app_context():
            self.assertEqual(db.session.query(DecisionPunitorio).count(), 0)
            cuota = db.session.scalar(select(CuotaCobranza).filter_by(credito_id=credito['id'], ref='A-1'))
            anterior = DecisionPunitorio(
                cuota_id=cuota.id, habilitado=True, detalle='Registro anterior',
                autor_id=credito['ejecutivo']['id'], autor_nombre=credito['ejecutivo']['nombre'],
                creado_at=datetime(2026, 1, 11, 12, tzinfo=timezone.utc),
            )
            db.session.add(anterior)
            db.session.flush()
            db.session.add(ActivacionPunitorio(
                decision_id=anterior.id, tasa_id=db.session.scalar(select(TasaPunitorio.id)),
                tasa_anual_pct=36,
            ))
            db.session.commit()
            calculados = calcular_punitorios(db.session.get(CreditoCobranza, credito['id']), date(2026, 1, 13))
            self.assertNotIn(cuota.id, calculados)
        with patch('app.routes.collections.fecha_operativa', return_value=date(2026, 1, 13)):
            detalle = self.client.get(ruta, headers=self.rodrigo).json
            anticipo = next(c for c in detalle['cuotas'] if c['ref'] == 'A-1')
            self.assertIsNone(anticipo['punitorios'])
            cobro = self.enviar(credito['id'], self.rodrigo, self.cobro(1_000))
        self.assertEqual(cobro.status_code, 201, cobro.json)
        self.assertEqual(cobro.json['cobro']['imputacionesPunitorio'], [])
        self.assertEqual(cobro.json['cobro']['imputaciones'], [{'cuotaRef': 'A-1', 'montoCentavos': 1_000}])
        recibo = self.datos_comprobante(cobro.json['cobro'])
        self.assertEqual(recibo['conceptos'][0]['concepto'], 'Anticipo 1')
        self.assertEqual(recibo['adeudadoCentavos'], 99_000)

    def test_punitorios_pagos_parciales_desactivacion_y_reactivacion(self):
        credito = self.primer_credito(self.rodrigo)
        ruta = f'/api/cobranzas/{credito["id"]}'
        with self.app.app_context():
            cuota = db.session.scalar(select(CuotaCobranza).filter_by(credito_id=credito['id'], ref='C-1'))
            cuota.vencimiento = date(2026, 1, 10)
            cuota.monto_centavos = 100_000
            segunda = db.session.scalar(select(CuotaCobranza).filter_by(credito_id=credito['id'], ref='C-2'))
            segunda.vencimiento = date(2026, 1, 20)
            db.session.commit()
        for tasa, vigencia in [('33', '2026-01-01'), ('36', '2026-01-16')]:
            respuesta = self.client.post('/api/icc/tasas-punitorio', headers=self.admin, json={
                'tasaAnualPct': tasa, 'vigenciaDesde': vigencia,
            })
            self.assertEqual(respuesta.status_code, 201, respuesta.json)
        decision = f'{ruta}/cuotas/C-1/punitorios'

        with patch('app.routes.collections.fecha_operativa') as fecha, patch('app.routes.collections.datetime') as reloj:
            def hoy(dia):
                fecha.return_value = date(2026, 1, dia)
                reloj.now.return_value = datetime(2026, 1, dia, 12, tzinfo=timezone.utc)

            hoy(7)
            activado = self.client.post(decision, headers=self.rodrigo, json={
                'habilitado': True, 'estadoAnterior': False, 'detalle': 'Activado antes del vencimiento',
            })
            self.assertEqual(activado.status_code, 201, activado.json)
            self.assertEqual(activado.json['decision']['tasaAnualPct'], '33.0000')
            self.assertEqual(self.client.get(ruta, headers=self.rodrigo).json['cuotas'][0]['punitorios']['saldoCentavos'], 0)

            hoy(13)
            cuota = self.client.get(ruta, headers=self.rodrigo).json['cuotas'][0]
            self.assertEqual(cuota['punitorios']['saldoCentavos'], 275)
            pago = self.enviar(credito['id'], self.rodrigo, self.cobro(15_000))
            self.assertEqual(pago.status_code, 201, pago.json)
            self.assertEqual(pago.json['cobro']['imputacionesPunitorio'], [{'cuotaRef': 'C-1', 'montoCentavos': 275}])
            self.assertEqual(pago.json['cobro']['imputaciones'], [{'cuotaRef': 'C-1', 'montoCentavos': 14_725}])
            recibo = self.datos_comprobante(pago.json['cobro'])
            self.assertEqual(recibo['recibidoCentavos'], 15_000)
            self.assertEqual(recibo['adeudadoCentavos'], 85_275)
            self.assertEqual(
                [(c['concepto'], c['totalCentavos'], c['recibidoCentavos'], c['saldoCentavos']) for c in recibo['conceptos']],
                [('Cuota 1', 100_000, 14_725, 85_275), ('Punitorios · cuota 1', 275, 275, 0)],
            )

            hoy(15)
            cuota = self.client.get(ruta, headers=self.rodrigo).json['cuotas'][0]
            self.assertEqual(cuota['punitorios']['saldoCentavos'], 156)
            desactivado = self.client.post(decision, headers=self.rodrigo, json={
                'habilitado': False, 'estadoAnterior': True, 'detalle': 'Acuerdo',
            })
            self.assertEqual(desactivado.status_code, 201, desactivado.json)
            hoy(20)
            cuota = self.client.get(ruta, headers=self.rodrigo).json['cuotas'][0]
            self.assertEqual(cuota['punitorios']['saldoCentavos'], 156)
            reactivado = self.client.post(decision, headers=self.rodrigo, json={
                'habilitado': True, 'estadoAnterior': False, 'detalle': 'Incumplimiento',
            })
            self.assertEqual(reactivado.status_code, 201, reactivado.json)
            self.assertEqual(reactivado.json['decision']['tasaAnualPct'], '36.0000')
            cuota = self.client.get(ruta, headers=self.rodrigo).json['cuotas'][0]
            self.assertEqual(cuota['saldoCentavos'], 85_275)
            self.assertEqual(cuota['punitorios']['saldoCentavos'], 583)
            self.assertEqual(cuota['saldoTotalCentavos'], 85_858)
            datos_pago_final = self.cobro(85_908)
            pago_final = self.enviar(credito['id'], self.rodrigo, datos_pago_final)
            self.assertEqual(pago_final.status_code, 201, pago_final.json)
            self.assertEqual(pago_final.json['cobro']['imputacionesPunitorio'][0]['montoCentavos'], 583)
            self.assertEqual(pago_final.json['cobro']['imputaciones'], [
                {'cuotaRef': 'C-1', 'montoCentavos': 85_275}, {'cuotaRef': 'C-2', 'montoCentavos': 50},
            ])
            repetido = self.enviar(credito['id'], self.rodrigo, datos_pago_final)
            self.assertEqual(repetido.status_code, 200)
            self.assertEqual(repetido.json['cobro'], pago_final.json['cobro'])
            detalle = self.client.get(ruta, headers=self.rodrigo).json
            self.assertEqual(detalle['cuotas'][0]['saldoTotalCentavos'], 0)
            self.assertEqual(detalle['cuotas'][1]['pagadoCentavos'], 50)

    def test_activacion_tardia_respeta_cobros_previos_y_decision_informativa(self):
        from app.collections import DecisionPunitorio
        credito = self.primer_credito(self.rodrigo)
        ruta = f'/api/cobranzas/{credito["id"]}'
        with self.app.app_context():
            cuota = db.session.scalar(select(CuotaCobranza).filter_by(credito_id=credito['id'], ref='C-1'))
            cuota.vencimiento = date(2026, 1, 10)
            cuota.monto_centavos = 100_000
            db.session.add(DecisionPunitorio(
                cuota_id=cuota.id, habilitado=True, detalle='Solo informativo', autor_id=credito['ejecutivo']['id'],
                autor_nombre=credito['ejecutivo']['nombre'], creado_at=datetime(2026, 1, 11, 12, tzinfo=timezone.utc),
            ))
            db.session.commit()
        self.client.post('/api/icc/tasas-punitorio', headers=self.admin, json={
            'tasaAnualPct': '33', 'vigenciaDesde': '2026-01-01',
        })
        with patch('app.routes.collections.fecha_operativa') as fecha, patch('app.routes.collections.datetime') as reloj:
            fecha.return_value = date(2026, 1, 12)
            reloj.now.return_value = datetime(2026, 1, 12, 12, tzinfo=timezone.utc)
            previo = self.enviar(credito['id'], self.rodrigo, self.cobro(15_000))
            self.assertEqual(previo.status_code, 201, previo.json)
            self.assertEqual(previo.json['cobro']['imputacionesPunitorio'], [])
            fecha.return_value = date(2026, 1, 13)
            reloj.now.return_value = datetime(2026, 1, 13, 12, tzinfo=timezone.utc)
            antes = self.client.get(ruta, headers=self.rodrigo).json['cuotas'][0]
            self.assertTrue(antes['punitorios']['requiereConfirmacion'])
            self.assertEqual(antes['punitorios']['saldoCentavos'], 0)
            activado = self.client.post(f'{ruta}/cuotas/C-1/punitorios', headers=self.rodrigo, json={
                'habilitado': True, 'estadoAnterior': True, 'detalle': 'Confirmación del cálculo',
            })
            self.assertEqual(activado.status_code, 201, activado.json)
            cuota = self.client.get(ruta, headers=self.rodrigo).json['cuotas'][0]
            self.assertEqual(cuota['pagadoCentavos'], 15_000)
            self.assertEqual(cuota['punitorios']['saldoCentavos'], 261)

    def test_seguimiento_rechaza_datos_invalidos_y_cuotas_no_vencidas_o_pagadas(self):
        credito = self.primer_credito(self.rodrigo)
        ruta = f'/api/cobranzas/{credito["id"]}'
        detalle = self.client.get(ruta, headers=self.rodrigo).json
        ref = detalle['cuotas'][0]['ref']
        seguimiento = f'{ruta}/seguimiento-mora'
        punitorios = f'{ruta}/cuotas/{ref}/punitorios'
        self.assertEqual(self.client.get(seguimiento).status_code, 401)
        self.assertEqual(self.client.post(seguimiento, headers=self.rodrigo, json={
            'estado': 'negociacion', 'estadoAnterior': 'sin_seguimiento', 'detalle': ' ',
        }).status_code, 400)
        self.assertEqual(self.client.post(punitorios, headers=self.rodrigo, json={
            'habilitado': 'true', 'estadoAnterior': False, 'detalle': 'Motivo',
        }).status_code, 400)
        datos = {'habilitado': True, 'estadoAnterior': False, 'detalle': 'Motivo'}
        self.assertEqual(self.client.post(f'{ruta}/cuotas/no-existe/punitorios', headers=self.rodrigo, json=datos).status_code, 404)
        with patch('app.routes.collections.fecha_operativa', return_value=date(2000, 1, 1)):
            self.assertEqual(self.client.post(punitorios, headers=self.rodrigo, json=datos).status_code, 409)
        with self.app.app_context():
            cuota = db.session.scalar(select(CuotaCobranza).filter_by(credito_id=credito['id'], ref=ref))
            cuota.pagado_centavos = cuota.monto_centavos
            db.session.commit()
        with patch('app.routes.collections.fecha_operativa', return_value=date(2100, 1, 1)):
            self.assertEqual(self.client.post(punitorios, headers=self.rodrigo, json=datos).status_code, 409)
        self.assertEqual(self.client.get(seguimiento, headers=self.rodrigo).json['historialPunitorios'], [])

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
            'pendiente': {**credito['pendiente'], 'pagadoCentavos': 1_000, 'saldoCentavos': 4_999_000, 'saldoTotalCentavos': 4_999_000},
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
        recibo = self.datos_comprobante(completo)
        self.assertEqual([c['ref'] for c in recibo['conceptos']], ['C-1', 'C-2'])
        self.assertEqual(recibo['totalConceptosCentavos'], 10_000_000)
        self.assertEqual(recibo['pagadoAcumuladoCentavos'], 10_000_000)
        self.assertEqual(recibo['recibidoCentavos'], 8_500_000)
        self.assertEqual(recibo['aplicadoCentavos'], 8_000_000)
        self.assertEqual(recibo['saldoFavorCentavos'], 500_000)
        self.assertEqual(recibo['adeudadoCentavos'], 0)
        self.assertIsNone(self.primer_credito(self.julieta)['pendiente'])
        with self.app.app_context():
            futura = db.session.scalar(select(CuotaCobranza).filter_by(credito_id=credito['id'], ref='C-3'))
            self.assertEqual(futura.pagado_centavos, 0)
        historial = self.app.test_client().get(ruta, headers=self.julieta).json['cobros']
        self.assertEqual(historial, [completo, parcial])
        self.assertEqual(historial[1]['medios'], datos['medios'])
        a_cuenta = self.enviar(credito['id'], self.julieta, self.cobro(500)).json['cobro']
        recibo = self.datos_comprobante(a_cuenta)
        self.assertEqual(recibo['conceptos'], [])
        self.assertEqual(recibo['recibidoCentavos'], recibo['saldoFavorCentavos'])
        pdf = self.client.get(
            f'/api/cobranzas/{credito["id"]}/cobros/{a_cuenta["id"]}/comprobante', headers=self.julieta,
        )
        self.assertEqual(pdf.status_code, 200)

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
