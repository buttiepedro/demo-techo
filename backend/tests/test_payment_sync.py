from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import unittest
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import select, text

from app import init_db_with_retries
from app.collections import Cobro, CreditoCobranza, PlanFinanciero
from app.models import db
from app.odoo import ErrorOdoo
from app.icc_odoo import AjusteICCOdoo, sincronizar_ajustes
from app.punitorios_odoo import NotaPunitorioOdoo
from app.prepayment_odoo import AjustePrecancelacionOdoo
from app.icc_store import FijacionICC, IndiceGuardado
from app.payment_sync import (
    AplicacionPagoOdoo, CuentaCreditoOdoo, DevengamientoInteresOdoo, NotaInteresOdoo,
    PagoOdoo, devengar_cartera, eventos_cobro, exclusion_credito,
)
import test_sales


class PagosOdooTest(unittest.TestCase):
    def setUp(self):
        self.venta = test_sales.VentasTest()
        self.addCleanup(self.venta.doCleanups)
        self.venta.setUp()
        self.venta.habilitar_confirmacion()
        confirmada = self.venta.confirmar()
        self.assertEqual(confirmada.status_code, 200, confirmada.json)
        self.app, self.client, self.auth = self.venta.app, self.venta.client, self.venta.auth
        self.app.config['ODOO_COBROS_HABILITADOS'] = True
        self.app.config.update(
            ODOO_INTERESES_HABILITADOS=True, ODOO_INTERES_SIN_IMPUESTOS_VALIDADO=True, ODOO_CUENTA_INTERES_ID='410',
            ODOO_CUENTA_INTERES_DIFERIDO_ID='420', ODOO_DIARIO_DEVENGAMIENTO_ID='77',
        )
        with self.app.app_context():
            self.credito_id = db.session.scalar(select(CreditoCobranza.id))
        self.ruta = f'/api/cobranzas/{self.credito_id}'
        self.odoo = self.venta.odoo
        self.leer_base = self.odoo.search_read.side_effect
        self.pagos, self.parciales = [], []
        self.factura_saldo = self.termino_saldo = None
        self.lineas_saldo = []
        self.perder = None
        self.residual_externo = 0
        self.credito_externo = 0
        self.notas = []
        self.asientos = []
        self.auto_conciliar = False
        self.autor_conciliacion = 1
        self.desconciliaciones = []
        self.tipo_diferida = 'liability_current'
        self.impuestos_interes = []
        self.odoo.search_read.side_effect = self.leer
        self.odoo.call.side_effect = self.escribir
        self.odoo.call.reset_mock()
        for destino, opciones in (
            ('app.payment_sync.Odoo', {'return_value': self.odoo}),
            ('app.routes.collections.fecha_operativa', {'return_value': date(2027, 3, 10)}),
            ('app.payment_sync.fecha_operativa', {'return_value': date(2027, 3, 10)}),
        ):
            parche = patch(destino, **opciones)
            parche.start()
            self.addCleanup(parche.stop)

    @staticmethod
    def valor(domain, campo):
        return next((d[2] for d in domain if d[0] == campo), None)

    @staticmethod
    def factura_dict(factura):
        return {k: [v, 'Nombre'] if k in (
            'journal_id', 'invoice_payment_term_id', 'l10n_latam_document_type_id',
        ) and type(v) is int else v for k, v in factura.items()}

    def leer(self, modelo, domain, fields, **kwargs):
        if modelo == 'product.product' and self.valor(domain, 'id') == 901:
            return [{
                'id': 901, 'display_name': 'Interés financiero', 'type': 'service', 'sale_ok': True,
                'company_id': [1, 'TECHO'], 'property_account_income_id': [420, 'Intereses a devengar'],
                'taxes_id': self.impuestos_interes,
            }]
        if modelo == 'account.account':
            cuenta_id = self.valor(domain, 'id')
            return [{'id': cuenta_id, 'account_type': 'income' if cuenta_id == 410 else self.tipo_diferida,
                     'code': '4.4.1.01.030' if cuenta_id == 410 else '1.1.5.05.090'}]
        if modelo == 'account.tax':
            return [{'id': 999, 'amount': 21, 'amount_type': 'percent', 'type_tax_use': 'sale',
                     'company_id': [1, 'TECHO'], 'active': True}]
        if modelo == 'l10n_latam.document.type' and self.valor(domain, 'code') == '12':
            return [{'id': 12, 'code': '12'}]
        if modelo == 'res.company':
            return [{'id': 1, 'currency_id': [1, 'ARS']}]
        if modelo == 'account.journal':
            if self.valor(domain, 'id') == 77:
                return [{'id': 77, 'type': 'general', 'company_id': [1, 'TECHO'], 'currency_id': False}]
            return [
                {'id': id_, 'name': nombre, 'type': tipo, 'currency_id': False,
                 'inbound_payment_method_line_ids': [metodo]}
                for id_, nombre, tipo, metodo in (
                    (26, 'Banco', 'bank', 160), (32, 'Caja chica', 'cash', 94),
                    (40, 'Mercado Pago', 'bank', 152),
                )
            ]
        if modelo == 'account.payment.method.line':
            return [{'id': self.valor(domain, 'id')[0], 'name': 'Manual', 'payment_account_id': [776, 'Pendientes']}]
        if modelo == 'account.payment':
            return [
                {k: [v, 'Nombre'] if k in (
                    'currency_id', 'company_id', 'partner_id', 'journal_id', 'payment_method_line_id',
                    'destination_account_id', 'move_id',
                ) and type(v) is int else v for k, v in p.items()}
                for p in self.pagos if p['memo'] == self.valor(domain, 'memo')
            ]
        if modelo == 'account.partial.reconcile':
            ids = self.valor(domain, 'id')
            debito, credito = self.valor(domain, 'debit_move_id'), self.valor(domain, 'credit_move_id')
            return [dict(p, debit_move_id=[p['debit_move_id'], 'Débito'],
                         credit_move_id=[p['credit_move_id'], 'Crédito'])
                    for p in self.parciales if (ids is None or p['id'] in ids)
                    and (debito is None or p['debit_move_id'] == debito)
                    and (credito is None or p['credit_move_id'] == credito)]
        if modelo == 'account.move':
            if self.valor(domain, 'ref'):
                return [dict(a, journal_id=[a['journal_id'], 'Devengamientos'],
                             company_id=[a['company_id'], 'TECHO'], currency_id=[1, 'ARS'])
                        for a in self.asientos if a['ref'] == self.valor(domain, 'ref')]
            if self.valor(domain, 'id') in [p['move_id'] for p in self.pagos if p['move_id']]:
                return [{'id': self.valor(domain, 'id'), 'state': 'posted'}]
            if self.factura_saldo and self.valor(domain, 'id') == [600]:
                return [self.factura_dict(self.factura_saldo)]
            return [self.venta.factura]
        if modelo == 'account.payment.term' and str(self.valor(domain, 'name')).startswith(('TECHO-SAL-', 'TECHO-TOT-')):
            return [{'id': 301, 'name': self.termino_saldo['name']}] if self.termino_saldo else []
        if modelo == 'account.payment.term.line' and self.valor(domain, 'payment_id') == 301:
            return [dict(id=i, **l[2]) for i, l in enumerate(self.termino_saldo['line_ids'])]
        if modelo == 'account.move.line':
            ids = self.valor(domain, 'id')
            if isinstance(ids, list):
                return [dict(l, move_id=[600, 'Factura']) for l in self.leer(
                    modelo, [['move_id', '=', 600], ['display_type', '=', 'payment_term']], fields,
                ) if l['id'] in ids]
            move = self.valor(domain, 'move_id')
            for asiento in self.asientos:
                if move == asiento['id']:
                    return [dict(l[2], id=3000 + i, account_id=[l[2]['account_id'], 'Cuenta'],
                                 partner_id=[l[2]['partner_id'], 'Familia'], currency_id=[1, 'ARS'])
                            for i, l in enumerate(asiento['line_ids'])]
            for pago in self.pagos:
                if pago['move_id'] and (move == pago['move_id'] or self.valor(domain, 'id') == 2000 + pago['id']):
                    return [{
                        'id': 2000 + pago['id'], 'amount_currency': -pago['amount'], 'currency_id': [1, 'ARS'],
                        'amount_residual_currency': round(-pago['amount'] + self.credito_externo
                            + sum(p['amount'] for p in self.parciales if p['credit_move_id'] == 2000 + pago['id']), 2),
                    }]
            if move == 600:
                if self.valor(domain, 'display_type') == 'product':
                    nombre = self.valor(domain, 'name')
                    return [
                        dict(linea, account_id=[linea['account_id'], 'Cuenta']
                             if type(linea['account_id']) is int else linea['account_id'])
                        for linea in self.lineas_saldo if not nombre or linea.get('name') == nombre
                    ]
                fecha = date.fromisoformat(self.factura_saldo['invoice_date'])
                restante = self.factura_saldo['amount_total']
                lineas = []
                for i, (_, _, linea) in enumerate(self.termino_saldo['line_ids']):
                    importe = linea['value_amount'] if linea['value'] == 'fixed' else restante
                    restante = round(restante - importe, 2)
                    lineas.append({
                        'id': 900 + i,
                        'date_maturity': (fecha + timedelta(days=linea['nb_days'])).isoformat(),
                        'amount_currency': importe, 'account_id': [88, 'Por cobrar'],
                        'amount_residual_currency': round(importe - self.residual_externo - sum(
                            p['amount'] for p in self.parciales if p['debit_move_id'] == 900 + i
                        ), 2),
                    })
                return lineas
            lineas = self.leer_base(modelo, domain, fields, **kwargs)
            if self.valor(domain, 'display_type') == 'payment_term':
                return [
                    dict(linea, id=700 + i, account_id=[88, 'Por cobrar'], currency_id=[1, 'ARS'],
                         amount_residual_currency=round(linea['amount_currency'] - self.residual_externo
                             - sum(p['amount'] for p in self.parciales if p['debit_move_id'] == 700 + i), 2))
                    for i, linea in enumerate(lineas)
                ]
            return lineas
        return self.leer_base(modelo, domain, fields, **kwargs)

    def escribir(self, modelo, metodo, body):
        resultado = True
        if (modelo, metodo) == ('account.move', 'create'):
            asiento = dict(body['vals_list'][0], id=800 + len(self.asientos), state='draft', name='/')
            self.asientos.append(asiento)
            resultado = [asiento['id']]
        elif (modelo, metodo) == ('account.payment', 'create'):
            pago = dict(body['vals_list'][0], id=len(self.pagos) + 1, name='Pago', state='draft', move_id=False,
                        company_id=1)
            self.pagos.append(pago)
            resultado = [pago['id']]
        elif (modelo, metodo) == ('account.payment', 'action_post'):
            pago = next(p for p in self.pagos if p['id'] == body['ids'][0])
            pago.update(state='paid', move_id=1000 + pago['id'])
        elif (modelo, metodo) == ('account.partial.reconcile', 'create'):
            parcial = dict(body['vals_list'][0], id=len(self.parciales) + 1,
                           create_uid=[1, 'Integración'],
                           create_date=datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'))
            self.parciales.append(parcial)
            resultado = [parcial['id']]
        elif (modelo, metodo) == ('account.partial.reconcile', 'unlink'):
            self.desconciliaciones.extend(body['ids'])
            self.parciales[:] = [p for p in self.parciales if p['id'] not in body['ids']]
        elif (modelo, metodo) == ('account.payment.term', 'create'):
            self.termino_saldo = body['vals_list'][0]
            resultado = [301]
        elif (modelo, metodo) == ('sale.advance.payment.inv', 'create'):
            self.assertEqual(body['vals_list'][0]['advance_payment_method'], 'delivered')
            self.assertFalse(body['vals_list'][0]['deduct_down_payments'])
            resultado = [401]
        elif (modelo, metodo) == ('sale.advance.payment.inv', 'create_invoices'):
            self.assertIsNone(self.factura_saldo, 'No debe repetirse la emisión del saldo.')
            self.factura_saldo = {
                'id': 600, 'name': '/', 'state': 'draft', 'move_type': 'out_invoice',
                'amount_total': self.venta.datos['precioCentavos'] / 100, 'partner_id': [10, 'Familia'],
                'currency_id': [1, 'ARS'], 'company_id': [1, 'TECHO'], 'journal_id': [21, 'Ventas'],
                'invoice_date': False, 'invoice_payment_term_id': False, 'ref': False,
                'l10n_latam_document_type_id': False,
            }
            self.lineas_saldo = [{
                'id': 949, 'account_id': [99, 'Capital'], 'product_id': [20, 'Vivienda'],
                'quantity': 1, 'price_unit': self.venta.datos['precioCentavos'] / 100, 'discount': 0,
                'analytic_distribution': {'17': 100}, 'name': 'Vivienda',
            }]
            self.venta.pedido['invoice_ids'] = [600]
        elif (modelo, metodo) == ('account.move', 'write'):
            if body['ids'] == [600]:
                self.assertEqual(self.factura_saldo['state'], 'draft')
                if 'invoice_line_ids' in body['vals']:
                    self.assertNotIn('invoice_line_ids', self.factura_saldo)
                    for comando, id_, valores in body['vals']['invoice_line_ids']:
                        if comando == 1:
                            linea = next(l for l in self.lineas_saldo if l['id'] == id_)
                            linea.update(valores)
                            if type(linea['account_id']) is list:
                                linea['account_id'] = linea['account_id'][0]
                        elif comando == 0:
                            self.factura_saldo['amount_total'] += valores['price_unit']
                            self.lineas_saldo.append(dict(valores, id=950, product_id=False,
                                account_id=[valores['account_id'], 'Diferidos'],
                                tax_ids=valores['tax_ids'][0][2]))
                self.factura_saldo.update(body['vals'])
            else:
                raise AssertionError(('Escritura inesperada', body))
        elif (modelo, metodo) == ('account.move', 'action_post'):
            if body['ids'] == [600]:
                self.factura_saldo.update(state='posted', name='C 0001-00000002')
            else:
                asiento = next(a for a in self.asientos if a['id'] == body['ids'][0])
                asiento.update(state='posted', name=f'AS-{asiento["id"]}')
        else:
            raise AssertionError((modelo, metodo, body))
        if self.perder == (modelo, metodo):
            self.perder = None
            raise ErrorOdoo('Respuesta perdida.', incierto=True)
        return resultado

    def datos_cobro(self, importe, diario=26, medio='transferencia'):
        return {
            'solicitudId': str(uuid4()), 'nota': 'Prueba',
            'medios': [{'medio': medio, 'montoCentavos': importe, 'comprobanteUrl': '', 'diarioOdooId': diario}],
        }

    def cobrar(self, datos):
        return self.client.post(self.ruta + '/cobros', json=datos, headers=self.auth['admin'])

    def sincronizar(self):
        return self.client.post(self.ruta + '/odoo/sincronizar', headers=self.auth['admin'])

    def habilitar_intereses(self):
        if self.factura_saldo is None:
            res = self.cobrar(self.datos_cobro(25_000_000))
            self.assertEqual(res.status_code, 201, res.json)
        self.app.config.update(
            ODOO_INTERESES_HABILITADOS=True, ODOO_INTERES_SIN_IMPUESTOS_VALIDADO=True, ODOO_CUENTA_INTERES_ID='410',
            ODOO_CUENTA_INTERES_DIFERIDO_ID='420', ODOO_DIARIO_DEVENGAMIENTO_ID='77',
        )
        detalle = self.client.get(self.ruta, headers=self.auth['admin']).json
        return detalle['planFinanciero']['cuotas'][0]

    def cobrar_financiada(self, importe):
        with patch('app.routes.collections.fecha_operativa', return_value=date(2027, 4, 10)):
            return self.cobrar(self.datos_cobro(importe))

    def test_destinos_y_permisos_se_validan_antes_del_cobro(self):
        for cambio in ({'diarioOdooId': 32}, {'diarioOdooId': 999}, {'medio': 'efectivo'}, {'medio': 'mercadopago'}):
            datos = self.datos_cobro(100)
            datos['medios'][0].update(cambio)
            self.assertEqual(self.cobrar(datos).status_code, 400)
        datos = self.datos_cobro(100)
        del datos['medios'][0]['diarioOdooId']
        self.assertEqual(self.cobrar(datos).status_code, 400)
        for rol, esperado in (('ventas', 403), ('microcreditos', 404)):
            self.assertEqual(self.client.get(self.ruta + '/odoo/diarios', headers=self.auth[rol]).status_code, esperado)
            self.assertEqual(self.client.post(self.ruta + '/odoo/sincronizar', headers=self.auth[rol]).status_code, esperado)
        self.app.config['ODOO_COBROS_HABILITADOS'] = False
        self.assertEqual(self.cobrar(self.datos_cobro(100)).status_code, 409)
        with self.app.app_context():
            self.assertEqual(db.session.query(Cobro).count(), 0)
        self.odoo.call.assert_not_called()

    def test_parciales_multimedio_saldo_con_interes_diferido_e_idempotencia(self):
        datos = self.datos_cobro(5_000_000)
        datos['medios'].append(self.datos_cobro(5_000_000, 32, 'efectivo')['medios'][0])
        res = self.cobrar(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'pendiente_factura_total')
        self.assertIsNone(res.json['cobro']['odoo']['error'])
        self.assertEqual(len(self.pagos), 2)
        self.assertEqual(self.parciales, [])
        self.assertIsNone(self.factura_saldo)
        llamadas = self.odoo.call.call_count
        self.assertEqual(self.cobrar(datos).status_code, 200)
        self.assertEqual(self.odoo.call.call_count, llamadas)
        datos['medios'][0]['diarioOdooId'] = 40
        self.assertEqual(self.cobrar(datos).status_code, 409)
        res = self.cobrar(self.datos_cobro(15_000_000))
        self.assertEqual(res.status_code, 201, res.json)
        detalle = self.client.get(self.ruta, headers=self.auth['admin']).json
        self.assertEqual(detalle['integracionOdoo']['etapaSaldo'], 'completa', detalle['integracionOdoo'])
        with self.app.app_context():
            cuenta = db.session.get(CuentaCreditoOdoo, self.credito_id)
            total = db.session.scalar(select(test_sales.ConfirmacionVenta)).resumen['precioBaseFacturaCentavos']
            vencimientos_esperados = sorted(
                (p['vencimiento'], p['montoCentavos']) for p in cuenta.resumen_saldo['pagos']
            )
        self.assertEqual(round(self.factura_saldo['amount_total'] * 100), total)
        interes = next(c[2] for c in self.factura_saldo['invoice_line_ids'] if c[0] == 0)
        self.assertNotIn('product_id', interes)
        self.assertEqual(interes['account_id'], 420)
        self.assertEqual(round(interes['price_unit'] * 100), detalle['planFinanciero']['interesTotalCentavos'])
        self.assertEqual(len(self.termino_saldo['line_ids']), 27)
        lineas = self.leer('account.move.line', [['move_id', '=', 600]], [])
        self.assertEqual(sorted((l['date_maturity'], round(l['amount_currency'] * 100)) for l in lineas),
                         vencimientos_esperados)
        self.assertEqual(sum(monto for _, monto in vencimientos_esperados), total)
        self.assertEqual(sum(p['amount'] for p in self.parciales), 250000)
        llamadas = self.odoo.call.call_count
        self.assertEqual(self.sincronizar().status_code, 200)
        self.assertEqual(self.odoo.call.call_count, llamadas)
        self.assertEqual(self.venta.confirmar().status_code, 200)

    def test_excedente_se_registra_completo_y_no_se_aplica_al_saldo(self):
        res = self.cobrar(self.datos_cobro(30_000_000))
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['saldoFavorCentavos'], 5_000_000)
        self.assertEqual(self.pagos[0]['amount'], 300000)
        self.assertEqual(sum(round(p['amount'] * 100) for p in self.parciales), 25_000_000)
        self.assertEqual(round(self.factura_saldo['amount_total'] * 100), 107_703_232)

    def test_respuestas_perdidas_no_duplican_pago_publicacion_ni_imputacion(self):
        for paso in (('account.payment', 'create'), ('account.payment', 'action_post')):
            with self.subTest(paso=paso):
                anteriores = len(self.pagos)
                self.perder = paso
                datos = self.datos_cobro(25_000_000)
                res = self.cobrar(datos)
                self.assertEqual(res.status_code, 201, res.json)
                self.assertEqual(res.json['cobro']['odoo']['estado'], 'pendiente')
                self.assertIn('Respuesta perdida', res.json['cobro']['odoo']['error'])
                self.assertEqual(self.cobrar(datos).status_code, 200)
                recuperada = self.sincronizar()
                self.assertEqual(recuperada.status_code, 200, recuperada.json)
                self.assertEqual(len(self.pagos), anteriores + 1)
        self.assertEqual(len(self.parciales), 3)

    def test_respuesta_perdida_en_conciliacion_no_duplica_imputacion(self):
        self.perder = ('account.partial.reconcile', 'create')
        datos = self.datos_cobro(25_000_000)
        res = self.cobrar(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'pendiente')
        self.assertIn('Respuesta perdida', res.json['cobro']['odoo']['error'])
        self.assertEqual(len(self.parciales), 1)
        self.assertEqual(self.cobrar(datos).status_code, 200)
        self.assertEqual(self.sincronizar().status_code, 200)
        self.assertEqual(len(self.parciales), 3)

    def test_respuesta_incierta_sin_evidencia_no_reenvia(self):
        self.perder = ('account.payment', 'create')
        self.assertEqual(self.cobrar(self.datos_cobro(100_000)).status_code, 201)
        self.pagos.clear()
        llamadas = self.odoo.call.call_count
        self.assertEqual(self.sincronizar().status_code, 502)
        self.assertEqual(self.sincronizar().status_code, 502)
        self.assertEqual(self.odoo.call.call_count, llamadas)

    def test_aplicacion_externa_detiene_conciliacion_y_facturacion(self):
        self.residual_externo = 1
        res = self.cobrar(self.datos_cobro(25_000_000))
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'pendiente')
        self.assertIn('externas', res.json['cobro']['odoo']['error'])
        self.assertEqual(self.parciales, [])
        self.assertEqual(self.factura_saldo['state'], 'posted')

    def test_factura_saldo_incierta_recupera_sin_otra_emision(self):
        self.perder = ('sale.advance.payment.inv', 'create_invoices')
        self.assertEqual(self.cobrar(self.datos_cobro(25_000_000)).status_code, 201)
        recuperada = self.sincronizar()
        self.assertEqual(recuperada.status_code, 200, recuperada.json)
        self.assertEqual(recuperada.json['integracionOdoo']['etapaSaldo'], 'completa')
        emisiones = [c for c in self.odoo.call.call_args_list if c.args[:2] == ('sale.advance.payment.inv', 'create_invoices')]
        self.assertEqual(len(emisiones), 1)

    def test_pago_aplicado_externamente_no_se_imputa_nuevamente(self):
        self.credito_externo = 1
        res = self.cobrar(self.datos_cobro(25_000_000))
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'pendiente')
        self.assertIn('aplicaciones externas', res.json['cobro']['odoo']['error'])
        self.assertEqual(self.parciales, [])

    def test_publicacion_saldo_incierta_recupera_sin_republicar(self):
        self.perder = ('account.move', 'action_post')
        self.assertEqual(self.cobrar(self.datos_cobro(25_000_000)).status_code, 201)
        recuperada = self.sincronizar()
        self.assertEqual(recuperada.status_code, 200, recuperada.json)
        publicaciones = [c for c in self.odoo.call.call_args_list if c.args[:2] == ('account.move', 'action_post')]
        self.assertEqual(len(publicaciones), 1)
        self.assertEqual(recuperada.json['integracionOdoo']['etapaSaldo'], 'completa')

    def test_lease_activo_no_envia_dos_veces_y_deja_cobro_encolado(self):
        self.assertEqual(self.cobrar(self.datos_cobro(100_000)).status_code, 201)
        with self.app.app_context():
            cuenta = db.session.get(CuentaCreditoOdoo, self.credito_id)
            cuenta.ocupado_at = datetime.now(timezone.utc)
            db.session.commit()
        llamadas = self.odoo.call.call_count
        self.assertEqual(self.sincronizar().status_code, 409)
        res = self.cobrar(self.datos_cobro(100_000))
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'pendiente')
        self.assertEqual(self.odoo.call.call_count, llamadas)
        with self.app.app_context():
            self.assertEqual(db.session.query(PagoOdoo).count(), 2)
            db.session.get(CuentaCreditoOdoo, self.credito_id).ocupado_at = None
            db.session.commit()
        self.assertEqual(self.sincronizar().status_code, 200)
        self.assertEqual(len(self.pagos), 2)

    def test_cuota_financiada_queda_explicita_sin_comprobantes_no_creados(self):
        self.app.config['ODOO_INTERESES_HABILITADOS'] = False
        self.assertEqual(self.cobrar(self.datos_cobro(25_000_000)).status_code, 201)
        with patch('app.routes.collections.fecha_operativa', return_value=date(2027, 4, 10)):
            res = self.cobrar(self.datos_cobro(100_000))
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'pendiente_factura_total')
        self.assertIn('bloqueada', res.json['cobro']['odoo']['error'])
        self.assertEqual(res.json['cobro']['odoo']['pendienteComprobantesCentavos'], 100_000)
        self.assertEqual(len(self.parciales), 0)
        self.assertEqual(len(self.pagos), 2)
        self.assertEqual(self.notas, [])
        detalle = self.client.get(self.ruta, headers=self.auth['admin']).json
        self.assertFalse(detalle['integracionOdoo']['interesesHabilitados'])
        self.assertEqual(detalle['integracionOdoo']['notasInteres'], [])
        self.assertEqual(detalle['integracionOdoo']['devengamientos'], [])
        self.assertIsNone(self.factura_saldo)
        self.assertIn('bloqueada', detalle['integracionOdoo']['error'])

    def test_cobros_parciales_cancelan_un_solo_vencimiento_sin_notas(self):
        cuota = self.habilitar_intereses()
        capital, interes = cuota['capitalCentavos'], cuota['interesCentavos']
        primero = self.cobrar_financiada(100_000)
        self.assertEqual(primero.status_code, 201, primero.json)
        self.assertEqual(primero.json['cobro']['odoo']['estado'], 'sincronizado', primero.json)
        self.assertEqual(self.notas, [])
        self.assertEqual(self.asientos, [], 'No se devenga antes del vencimiento por recibir dinero.')
        self.assertEqual(self.parciales[-1]['debit_move_id'], 903)
        self.assertEqual(round(self.parciales[-1]['amount'] * 100), 100_000)
        segundo = self.cobrar_financiada(capital - 100_000 + interes // 2)
        self.assertEqual(segundo.json['cobro']['odoo']['estado'], 'sincronizado', segundo.json)
        self.assertEqual(self.parciales[-1]['debit_move_id'], 903)
        tercero = self.cobrar_financiada(interes - interes // 2)
        self.assertEqual(tercero.json['cobro']['odoo']['estado'], 'sincronizado', tercero.json)
        self.assertEqual(self.notas, [])
        self.assertEqual(sum(round(p['amount'] * 100) for p in self.parciales if p['debit_move_id'] == 903), capital + interes)
        llamadas = self.odoo.call.call_count
        self.assertEqual(self.sincronizar().status_code, 200)
        self.assertEqual(self.odoo.call.call_count, llamadas)

    def test_pago_completo_multimedio_no_duplica_comprobantes(self):
        cuota = self.habilitar_intereses()
        datos = self.datos_cobro(100_000)
        datos['medios'].append(self.datos_cobro(
            cuota['capitalCentavos'] + cuota['interesCentavos'] - 100_000, 32, 'efectivo',
        )['medios'][0])
        with patch('app.routes.collections.fecha_operativa', return_value=date(2027, 4, 10)):
            res = self.cobrar(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'sincronizado', res.json)
        self.assertEqual(self.notas, [])
        self.assertEqual(sum(p['debit_move_id'] == 903 for p in self.parciales), 2)
        llamadas = self.odoo.call.call_count
        self.assertEqual(self.cobrar(datos).status_code, 200)
        self.assertEqual(self.odoo.call.call_count, llamadas)

    def ejecutar_devengamiento(self, hoy=date(2027, 4, 10)):
        with self.app.app_context(), patch('app.payment_sync.fecha_operativa', return_value=hoy):
            return devengar_cartera()

    def test_devenga_al_vencimiento_sin_cobro_y_recupera_meses_omitidos(self):
        cuota = self.habilitar_intereses()
        pagos = len(self.pagos)
        self.assertEqual(self.ejecutar_devengamiento(date(2027, 4, 9)), 0)
        self.assertEqual(self.asientos, [])
        self.assertEqual(self.ejecutar_devengamiento(), 0)
        self.assertEqual(len(self.asientos), 1)
        asiento = self.asientos[0]
        self.assertEqual(asiento['date'], '2027-04-10')
        self.assertEqual(asiento['state'], 'posted')
        debito, credito = [l[2] for l in asiento['line_ids']]
        self.assertEqual((debito['account_id'], credito['account_id']), (420, 410))
        self.assertEqual(round(debito['debit'] * 100), cuota['interesCentavos'])
        self.assertEqual(debito['debit'], credito['credit'])
        self.assertEqual(self.ejecutar_devengamiento(date(2027, 6, 10)), 0)
        self.assertEqual([a['date'] for a in self.asientos], ['2027-04-10', '2027-05-10', '2027-06-10'])
        llamadas = self.odoo.call.call_count
        self.assertEqual(self.ejecutar_devengamiento(date(2027, 6, 10)), 0)
        self.assertEqual(self.odoo.call.call_count, llamadas)
        self.assertEqual(len(self.pagos), pagos, 'El programador no registra dinero ni depende de cobros.')

    def recuperar_devengamiento(self, paso):
        self.habilitar_intereses()
        self.perder = paso
        self.assertEqual(self.ejecutar_devengamiento(), 1)
        detalle = self.client.get(self.ruta, headers=self.auth['admin']).json['integracionOdoo']
        self.assertIn('Respuesta perdida', detalle['errorDevengamiento'])
        self.assertEqual(self.ejecutar_devengamiento(), 0)
        self.assertEqual(len(self.asientos), 1)
        self.assertEqual(self.asientos[0]['state'], 'posted')
        emisiones = [c for c in self.odoo.call.call_args_list if c.args[:2] == ('account.move', 'create')]
        self.assertEqual(len(emisiones), 1)

    def test_recupera_creacion_incierta_de_devengamiento(self):
        self.recuperar_devengamiento(('account.move', 'create'))

    def test_recupera_configuracion_incierta_de_factura_sin_duplicar_interes(self):
        self.perder = ('account.move', 'write')
        self.assertEqual(self.cobrar(self.datos_cobro(25_000_000)).status_code, 201)
        self.assertEqual(self.sincronizar().status_code, 200)
        self.assertEqual(len([c for c in self.factura_saldo['invoice_line_ids'] if c[0] == 0]), 1)

    def test_recupera_publicacion_incierta_de_devengamiento(self):
        self.recuperar_devengamiento(('account.move', 'action_post'))

    def test_devengamiento_incierto_sin_evidencia_no_reenvia(self):
        self.habilitar_intereses()
        self.perder = ('account.move', 'create')
        self.assertEqual(self.ejecutar_devengamiento(), 1)
        self.asientos.clear()
        llamadas = self.odoo.call.call_count
        self.assertEqual(self.ejecutar_devengamiento(), 1)
        self.assertEqual(self.ejecutar_devengamiento(), 1)
        self.assertEqual(self.odoo.call.call_count, llamadas)

    def test_configuracion_fiscal_pendiente_impide_facturar_intereses(self):
        self.app.config['ODOO_INTERES_SIN_IMPUESTOS_VALIDADO'] = False
        res = self.cobrar(self.datos_cobro(25_000_000))
        self.assertEqual(res.status_code, 201, res.json)
        detalle = self.client.get(self.ruta, headers=self.auth['admin']).json
        self.assertIn('Falta validar', detalle['integracionOdoo']['error'])
        self.assertIsNone(self.factura_saldo)
        self.assertFalse(any(c.args[0] == 'account.debit.note' for c in self.odoo.call.call_args_list))

    def test_cuenta_diferida_no_puede_ser_de_ingresos(self):
        self.tipo_diferida = 'income'
        self.cobrar(self.datos_cobro(25_000_000))
        detalle = self.client.get(self.ruta, headers=self.auth['admin']).json
        self.assertIn('balance', detalle['integracionOdoo']['error'])
        self.assertIsNone(self.factura_saldo)

    def test_sin_interes_no_requiere_configuracion_y_aplica_cobros(self):
        with self.app.app_context():
            plan = db.session.scalar(select(PlanFinanciero).where(PlanFinanciero.credito_id == self.credito_id))
            plan.tasa_anual = 0
            venta = db.session.scalar(select(test_sales.ConfirmacionVenta))
            venta.resumen = {
                **venta.resumen,
                'precioBaseFacturaCentavos': 100_000_000,
                'primeraCuotaCentavos': 3_125_000,
            }
            for componente in plan.componentes:
                componente.capital_centavos = 3_125_000
                componente.interes_centavos = 0
                componente.cuota.monto_centavos = 3_125_000
            db.session.commit()
        self.app.config.update(ODOO_INTERESES_HABILITADOS=False, ODOO_INTERES_SIN_IMPUESTOS_VALIDADO=False)
        self.assertEqual(self.cobrar(self.datos_cobro(25_000_000)).status_code, 201)
        self.assertEqual(self.factura_saldo['amount_total'], 1_000_000)
        self.assertFalse(any(c[0] == 0 for c in self.factura_saldo['invoice_line_ids']))
        res = self.cobrar_financiada(100_000)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'sincronizado', res.json)
        self.assertEqual(self.parciales[-1]['debit_move_id'], 903)
        self.assertEqual(self.asientos, [])

    def test_migra_desglose_anterior_solo_si_no_hay_evidencia_remota(self):
        self.habilitar_intereses()
        self.app.config['ODOO_INTERESES_HABILITADOS'] = False
        self.cobrar_financiada(100_000)
        with self.app.app_context():
            aplicacion = db.session.scalar(select(AplicacionPagoOdoo).where(AplicacionPagoOdoo.concepto == 'cuota'))
            aplicacion.concepto = 'capital'
            aplicacion.monto_centavos = 90_000
            db.session.add(AplicacionPagoOdoo(
                medio_id=aplicacion.medio_id, cuota_id=aplicacion.cuota_id, concepto='interes',
                monto_centavos=10_000,
            ))
            db.session.commit()
        self.app.config['ODOO_INTERESES_HABILITADOS'] = True
        pagos = len(self.pagos)
        res = self.sincronizar()
        self.assertEqual(res.status_code, 200, res.json)
        self.assertEqual(len(self.pagos), pagos)
        with self.app.app_context():
            nuevas = db.session.scalars(select(AplicacionPagoOdoo).where(AplicacionPagoOdoo.concepto != 'anticipo')).all()
            self.assertEqual([(a.concepto, a.monto_centavos, a.etapa) for a in nuevas], [('cuota', 100_000, 'completa')])
        self.assertEqual(self.notas, [])

    def test_conciliacion_anterior_no_se_borra_ni_se_repite(self):
        self.habilitar_intereses()
        self.cobrar_financiada(100_000)
        with self.app.app_context():
            aplicacion = db.session.scalar(select(AplicacionPagoOdoo).where(AplicacionPagoOdoo.concepto == 'cuota'))
            aplicacion.concepto = 'capital'
            parcial_id = aplicacion.parcial_id
            db.session.commit()
        llamadas = self.odoo.call.call_count
        res = self.sincronizar()
        self.assertEqual(res.status_code, 502, res.json)
        self.assertIn('esquema anterior', res.json['error'])
        self.assertEqual(self.odoo.call.call_count, llamadas)
        with self.app.app_context():
            aplicacion = db.session.scalar(select(AplicacionPagoOdoo).where(AplicacionPagoOdoo.concepto == 'capital'))
            self.assertEqual(aplicacion.parcial_id, parcial_id)

    def test_recupera_financiados_historicos_sin_reenviar_el_dinero(self):
        self.assertEqual(self.cobrar(self.datos_cobro(25_000_000)).status_code, 201)
        self.app.config['ODOO_INTERESES_HABILITADOS'] = False
        res = self.cobrar_financiada(100_000)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'pendiente_comprobantes')
        with self.app.app_context():
            db.session.query(AplicacionPagoOdoo).filter(AplicacionPagoOdoo.concepto != 'anticipo').delete()
            db.session.commit()
        self.habilitar_intereses()
        pagos = len(self.pagos)
        res = self.sincronizar()
        self.assertEqual(res.status_code, 200, res.json)
        self.assertEqual(len(self.pagos), pagos)
        self.assertEqual(self.notas, [])
        detalle = self.client.get(self.ruta, headers=self.auth['admin']).json
        self.assertEqual(detalle['cobros'][0]['odoo']['estado'], 'sincronizado')

    def fijar_segunda_cuota(self, diferencia):
        self.habilitar_intereses()
        with self.app.app_context():
            credito = db.session.get(CreditoCobranza, self.credito_id)
            cuota = [c for c in credito.cuotas if c.componente and c.componente.numero == 2][0]
            base = cuota.componente.capital_centavos + cuota.componente.interes_centavos
            db.session.add(IndiceGuardado(periodo='2027-03', variacion=0, provisorio=False,
                                         actualizado_at=datetime.now(timezone.utc)))
            cuota.fijacion_icc = FijacionICC(
                periodo='2027-03', variacion=0, provisorio=False, monto_anterior_centavos=base,
                monto_fijado_centavos=base + diferencia, fijado_at=datetime.now(timezone.utc),
            )
            cuota.monto_centavos = base + diferencia
            db.session.commit()
            return cuota.id, base

    def simular_notas_icc(self):
        notas, asistentes = [], []
        leer_anterior, escribir_anterior = self.odoo.search_read.side_effect, self.odoo.call.side_effect

        def leer(modelo, domain, fields, **kwargs):
            if modelo == 'account.move' and self.valor(domain, 'id') in [n['id'] for n in notas]:
                return [n for n in notas if n['id'] == self.valor(domain, 'id')]
            if modelo == 'l10n_latam.document.type' and self.valor(domain, 'code') in ('12', '13'):
                return [{'id': int(self.valor(domain, 'code'))}]
            if modelo == 'account.move' and (any(
                d[0] in ('debit_origin_id', 'reversed_entry_id') for d in domain
            ) or str(self.valor(domain, 'ref')).startswith(('%TECHO-PUN-', '%TECHO-PRE-'))):
                origen = next((d[0] for d in domain if d[0] in ('debit_origin_id', 'reversed_entry_id')),
                              'debit_origin_id')
                return [dict(n, **{origen: [600, 'Factura']}) for n in notas if n['origen'] == origen
                        and n['ref'].lower().endswith(self.valor(domain, 'ref')[1:].lower())]
            if modelo == 'account.move.line':
                ids = self.valor(domain, 'id')
                if ids is not None:
                    seleccion = ids if isinstance(ids, list) else [ids]
                    lineas_notas = [
                        dict(linea, move_id=[n['id'], 'Nota'])
                        for n in notas for linea in leer(modelo, [
                            ['move_id', '=', n['id']], ['display_type', '=', 'payment_term'],
                        ], fields) if linea['id'] in seleccion
                    ]
                    if lineas_notas:
                        return lineas_notas + (leer_anterior(modelo, domain, fields, **kwargs)
                                               if isinstance(ids, list) else [])
                move = self.valor(domain, 'move_id')
                nota = next((n for n in notas if n['id'] == move), None)
                if nota:
                    linea = nota.get('linea')
                    if self.valor(domain, 'display_type') == 'product':
                        return [dict(l, id=move + 100 + i, product_id=False,
                                     account_id=[l['account_id'], 'Ingresos'],
                                     tax_ids=l['tax_ids'][0][2])
                                for i, l in enumerate(nota.get('lineas', [linea] if linea else []))]
                    monto = nota['amount_total'] * (-1 if nota['origen'] == 'reversed_entry_id' else 1)
                    aplicado = sum(p['amount'] for p in self.parciales
                                   if p['debit_move_id'] == move + 200 or p['credit_move_id'] == move + 200)
                    return [{'id': move + 200, 'date_maturity': nota['invoice_date_due'],
                             'account_id': [88, 'Cartera'], 'amount_currency': monto,
                             'amount_residual_currency': monto - aplicado if monto > 0 else monto + aplicado}]
                lineas = leer_anterior(modelo, domain, fields, **kwargs)
                fecha = self.valor(domain, 'date_maturity')
                return [l for l in lineas if l.get('date_maturity') == fecha] if fecha else lineas
            return leer_anterior(modelo, domain, fields, **kwargs)

        def escribir(modelo, metodo, body):
            if modelo in ('account.debit.note', 'account.move.reversal') and metodo == 'create':
                asistentes.append(body['vals_list'][0])
                return [len(asistentes)]
            if (modelo, metodo) in (('account.debit.note', 'create_debit'), ('account.move.reversal', 'refund_moves')):
                asistente = asistentes[body['ids'][0] - 1]
                positivo = modelo == 'account.debit.note'
                notas.append({
                    'id': 5000 + len(notas), 'name': '/', 'ref': 'Factura, ' + asistente['reason'],
                    'state': 'draft', 'move_type': 'out_invoice' if positivo else 'out_refund',
                    'partner_id': [10, 'Familia'], 'company_id': [1, 'TECHO'], 'currency_id': [1, 'ARS'],
                    'journal_id': [21, 'Ventas'], 'origen': 'debit_origin_id' if positivo else 'reversed_entry_id',
                    'auto_post': 'no' if positivo else 'at_date',
                    'write_uid': [1, 'Integración'],
                })
            elif (modelo, metodo) == ('account.move', 'write') and body['ids'][0] >= 5000:
                nota = next(n for n in notas if n['id'] == body['ids'][0])
                vals = body['vals']
                nota.update({k: v for k, v in vals.items() if k != 'invoice_line_ids'})
                nota['l10n_latam_document_type_id'] = [vals['l10n_latam_document_type_id'], 'C']
                nota['linea'] = vals['invoice_line_ids'][1][2]
                nota['lineas'] = [l[2] for l in vals['invoice_line_ids'] if l[0] == 0]
                nota['amount_total'] = round(sum(l['price_unit'] for l in nota['lineas']), 2)
            elif (modelo, metodo) == ('account.move', 'action_post') and body['ids'][0] >= 5000:
                nota = next(n for n in notas if n['id'] == body['ids'][0])
                if nota['auto_post'] != 'no':
                    raise ErrorOdoo('El movimiento está programado para publicarse automáticamente en su fecha.')
                nota.update(state='posted', name='Nota C')
                if self.auto_conciliar and nota['origen'] == 'reversed_entry_id':
                    pendientes = self.leer('account.move.line', [
                        ['move_id', '=', 600], ['display_type', '=', 'payment_term'],
                    ], ['amount_residual_currency', 'date_maturity'])
                    destino = min((l for l in pendientes if l['amount_residual_currency'] > 0),
                                  key=lambda l: l['date_maturity'])
                    aplicado = min(nota['amount_total'], destino['amount_residual_currency'])
                    self.parciales.append({
                        'id': len(self.parciales) + 1, 'debit_move_id': destino['id'],
                        'credit_move_id': nota['id'] + 200, 'amount': aplicado,
                        'debit_amount_currency': aplicado, 'credit_amount_currency': aplicado,
                        'create_uid': [self.autor_conciliacion, 'Autor'],
                        'create_date': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'),
                    })
            else:
                return escribir_anterior(modelo, metodo, body)
            if self.perder == (modelo, metodo):
                self.perder = None
                raise ErrorOdoo('Respuesta perdida.', incierto=True)
            return True

        self.odoo.search_read.side_effect = leer
        self.odoo.call.side_effect = escribir
        return notas

    def preparar_precancelacion(self, diferencia_icc=None):
        self.habilitar_intereses()
        with self.app.app_context():
            credito = db.session.get(CreditoCobranza, self.credito_id)
            importe = next(c.monto_centavos for c in credito.cuotas if c.ref == 'C-1')
        self.assertEqual(self.cobrar_financiada(importe).status_code, 201)
        notas = self.simular_notas_icc()
        self.fecha_precancelacion = date(2027, 4, 13)
        if diferencia_icc is not None:
            _, base = self.fijar_segunda_cuota(diferencia_icc)
            self.fecha_precancelacion = date(2027, 5, 13)
            self.app.config['ODOO_NOTAS_ICC_HABILITADAS'] = True
            with patch('app.routes.collections.fecha_operativa', return_value=self.fecha_precancelacion):
                res = self.cobrar(self.datos_cobro(base + diferencia_icc))
            self.assertEqual(res.status_code, 201, res.json)
            self.assertEqual(res.json['cobro']['odoo']['estado'], 'sincronizado', res.json)
        with patch('app.routes.collections.fecha_operativa', return_value=self.fecha_precancelacion):
            res = self.client.get(self.ruta + '/precancelacion', headers=self.auth['admin'])
        self.assertEqual(res.status_code, 200, res.json)
        datos = self.datos_cobro(res.json['cotizacion']['montoCentavos'])
        datos['cotizacion'] = res.json['cotizacion']
        self.app.config['ODOO_PRECANCELACIONES_HABILITADAS'] = True
        return datos, notas

    def precancelar(self, datos):
        with patch('app.routes.collections.fecha_operativa', return_value=self.fecha_precancelacion), \
                patch('app.routes.collections.datetime') as reloj, \
                patch('app.payment_sync.fecha_operativa', return_value=self.fecha_precancelacion), \
                patch('app.prepayment_odoo.fecha_operativa', return_value=self.fecha_precancelacion):
            reloj.now.return_value = datetime.combine(self.fecha_precancelacion, datetime.min.time(), timezone.utc) + timedelta(hours=12)
            return self.client.post(self.ruta + '/precancelacion', json=datos, headers=self.auth['admin'])

    def test_precancelacion_nota_credito_multimedio_y_reintento(self):
        datos, notas = self.preparar_precancelacion()
        total = datos['medios'][0]['montoCentavos']
        datos['medios'][0]['montoCentavos'] = 100
        datos['medios'].append(self.datos_cobro(total - 100, 32, 'efectivo')['medios'][0])
        res = self.precancelar(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'sincronizado', res.json)
        self.assertEqual(res.json['cobro']['odoo']['pendienteComprobantesCentavos'], 0)
        self.assertEqual(len(notas), 1)
        self.assertEqual(notas[0]['origen'], 'reversed_entry_id')
        self.assertEqual(notas[0]['auto_post'], 'no')
        descuento = datos['cotizacion']['montoOriginalCentavos'] - total
        self.assertEqual(round(notas[0]['amount_total'] * 100), descuento)
        self.assertEqual(len(notas[0]['lineas']), 1)
        self.assertEqual([l['account_id'] for l in notas[0]['lineas']], [420])
        self.assertTrue(all(l['analytic_distribution'] == {'8': 100, '17': 100}
                            and l['tax_ids'] == [[6, 0, []]] for l in notas[0]['lineas']))
        self.assertEqual(self.parciales[-3]['credit_move_id'], 5200)
        self.assertEqual(sum(round(p['amount'] * 100) for p in self.parciales[-2:]), total)
        self.assertEqual(self.parciales[-2]['debit_move_id'], self.parciales[-3]['debit_move_id'])
        llamadas = self.odoo.call.call_count
        self.assertEqual(self.precancelar(datos).status_code, 200)
        self.assertEqual(self.sincronizar().status_code, 200)
        self.assertEqual(self.odoo.call.call_count, llamadas)
        with self.app.app_context():
            ajuste = db.session.scalar(select(AjustePrecancelacionOdoo))
            self.assertEqual(ajuste.etapa, 'completa')
            self.assertIsNone(db.session.get(DevengamientoInteresOdoo, ajuste.cuota_id))
            self.assertEqual(ajuste.resumen['interesBonificadoCentavos'], descuento)
            self.assertGreater(descuento, ajuste.cuota.componente.interes_centavos)
            bonificaciones = ajuste.resumen['bonificacionesInteres']
            self.assertGreater(len(bonificaciones), 1)
            self.assertEqual(sum(b['montoCentavos'] for b in bonificaciones), descuento)

    def test_precancelacion_bloqueada_emite_recibo_sin_aplicarlo_y_recupera(self):
        datos, notas = self.preparar_precancelacion()
        self.app.config['ODOO_PRECANCELACIONES_HABILITADAS'] = False
        res = self.precancelar(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'pendiente_comprobantes')
        self.assertEqual(notas, [])
        cantidad_pagos = len(self.pagos)
        self.app.config['ODOO_PRECANCELACIONES_HABILITADAS'] = True
        self.assertEqual(self.sincronizar().status_code, 200)
        self.assertEqual(len(notas), 1)
        self.assertEqual(len(self.pagos), cantidad_pagos)

    def test_precancelacion_recupera_respuestas_perdidas_sin_reemitir(self):
        datos, notas = self.preparar_precancelacion()
        for paso in (
            ('account.move.reversal', 'refund_moves'), ('account.move', 'write'),
            ('account.move', 'action_post'), ('account.partial.reconcile', 'create'),
        ):
            with self.subTest(paso=paso):
                if notas:
                    with patch('app.routes.collections.fecha_operativa', return_value=date(2027, 4, 13)):
                        cotizacion = self.client.get(self.ruta + '/precancelacion', headers=self.auth['admin']).json['cotizacion']
                    datos = self.datos_cobro(cotizacion['montoCentavos'])
                    datos['cotizacion'] = cotizacion
                anteriores = len(notas)
                self.perder = paso
                res = self.precancelar(datos)
                self.assertEqual(res.status_code, 201, res.json)
                self.assertEqual(res.json['cobro']['odoo']['estado'], 'pendiente', res.json)
                res = self.sincronizar()
                self.assertEqual(res.status_code, 200, res.json)
                self.assertEqual(len(notas), anteriores + 1)
                llamadas = self.odoo.call.call_count
                self.assertEqual(self.precancelar(datos).status_code, 200)
                self.assertEqual(self.sincronizar().status_code, 200)
                self.assertEqual(self.odoo.call.call_count, llamadas)

    def test_precancelacion_incierta_sin_evidencia_no_reemite(self):
        datos, notas = self.preparar_precancelacion()
        self.perder = ('account.move.reversal', 'refund_moves')
        self.assertEqual(self.precancelar(datos).status_code, 201)
        notas.clear()
        llamadas = self.odoo.call.call_count
        for _ in range(2):
            res = self.sincronizar()
            self.assertEqual(res.status_code, 502, res.json)
        self.assertEqual(self.odoo.call.call_count, llamadas)

    def test_precancelacion_nota_alterada_no_se_publica(self):
        datos, notas = self.preparar_precancelacion()
        self.perder = ('account.move', 'write')
        self.assertEqual(self.precancelar(datos).status_code, 201)
        notas[0]['lineas'][0]['account_id'] = 9999
        llamadas = self.odoo.call.call_count
        res = self.sincronizar()
        self.assertEqual(res.status_code, 502, res.json)
        self.assertIn('ajuste aprobado', res.json['error'])
        self.assertEqual(notas[0]['state'], 'draft')
        self.assertEqual(self.odoo.call.call_count, llamadas)

    def test_precancelacion_con_cuota_actual_ajustada_emite_debito_y_devenga_al_vencimiento(self):
        datos, notas = self.preparar_precancelacion(diferencia_icc=1_000_000)
        res = self.precancelar(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'sincronizado', res.json)
        self.assertEqual(res.json['cobro']['odoo']['pendienteComprobantesCentavos'], 0)
        diferencia = datos['cotizacion']['montoCentavos'] - datos['cotizacion']['montoOriginalCentavos']
        self.assertGreater(diferencia, 0)
        self.assertEqual(notas[-1]['origen'], 'debit_origin_id')
        self.assertEqual(round(notas[-1]['amount_total'] * 100), diferencia)
        self.assertEqual({l['account_id'] for l in notas[-1]['lineas']}, {410, 420})
        self.assertEqual(self.parciales[-1]['debit_move_id'], notas[-1]['id'] + 200)
        with self.app.app_context():
            ajuste = db.session.scalar(select(AjustePrecancelacionOdoo))
            cuota_id, vencimiento = ajuste.cuota_id, ajuste.cuota.vencimiento
            self.assertIsNone(db.session.get(DevengamientoInteresOdoo, cuota_id))
        llamadas = self.odoo.call.call_count
        self.assertEqual(self.precancelar(datos).status_code, 200)
        with patch('app.payment_sync.fecha_operativa', return_value=date(2027, 5, 13)):
            self.assertEqual(self.sincronizar().status_code, 200)
        self.assertEqual(self.odoo.call.call_count, llamadas)
        with patch('app.payment_sync.fecha_operativa', return_value=vencimiento):
            self.assertEqual(self.sincronizar().status_code, 200)
        with self.app.app_context():
            devengo = db.session.get(DevengamientoInteresOdoo, cuota_id)
            self.assertIsNone(devengo, 'El interés bonificado no debe devengarse ni al vencimiento.')

    def test_precancelacion_destino_cambiado_despues_de_cotizar_bloquea_ajuste(self):
        datos, notas = self.preparar_precancelacion()
        self.app.config['ODOO_PRECANCELACIONES_HABILITADAS'] = False
        res = self.precancelar(datos)
        self.assertEqual(res.status_code, 201, res.json)
        with self.app.app_context():
            credito = db.session.get(CreditoCobranza, self.credito_id)
            cuota = next(c for c in credito.cuotas if c.precancelacion is not None)
            db.session.add(IndiceGuardado(periodo='2029-02', variacion=1, provisorio=False,
                                         actualizado_at=datetime.now(timezone.utc)))
            cuota.fijacion_icc = FijacionICC(
                periodo='2029-02', variacion=1, provisorio=False,
                monto_anterior_centavos=datos['cotizacion']['montoOriginalCentavos'],
                monto_fijado_centavos=datos['cotizacion']['montoOriginalCentavos'] + 100,
                fijado_at=datetime.now(timezone.utc),
            )
            db.session.commit()
        self.app.config['ODOO_PRECANCELACIONES_HABILITADAS'] = True
        res = self.sincronizar()
        self.assertEqual(res.status_code, 502, res.json)
        self.assertIn('cotización registrada', res.json['error'])
        self.assertEqual(notas, [])

    def test_precancelacion_sin_diferencia_compensa_icc_e_intereses_sin_nota_cero(self):
        self.habilitar_intereses()
        with self.app.app_context():
            credito = db.session.get(CreditoCobranza, self.credito_id)
            base = next(c.monto_centavos for c in credito.cuotas if c.ref == 'C-2')
        actual = int((Decimal(base) * Decimal('1.10') ** (Decimal(22) / 12)).quantize(
            Decimal(1), rounding=ROUND_HALF_UP,
        ))
        datos, notas = self.preparar_precancelacion(diferencia_icc=actual - base)
        self.assertEqual(datos['cotizacion']['montoCentavos'], base)
        notas_previas = len(notas)
        res = self.precancelar(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'sincronizado', res.json)
        self.assertEqual(len(notas), notas_previas)
        with self.app.app_context():
            ajuste = db.session.scalar(select(AjustePrecancelacionOdoo))
            self.assertEqual(ajuste.monto_centavos, 0)
            cuota_id, vencimiento = ajuste.cuota_id, ajuste.cuota.vencimiento
            self.assertIsNone(db.session.get(DevengamientoInteresOdoo, cuota_id))
            self.assertIsNotNone(ajuste.factura_id)
            asiento = next(a for a in self.asientos if a['id'] == ajuste.factura_id)
            self.assertEqual(asiento['state'], 'posted')
            self.assertEqual([l[2]['account_id'] for l in asiento['line_ids']], [420, 410])
        llamadas = self.odoo.call.call_count
        self.assertEqual(self.precancelar(datos).status_code, 200)
        with patch('app.payment_sync.fecha_operativa', return_value=self.fecha_precancelacion):
            self.assertEqual(self.sincronizar().status_code, 200)
        self.assertEqual(self.odoo.call.call_count, llamadas)
        with patch('app.payment_sync.fecha_operativa', return_value=vencimiento):
            self.assertEqual(self.sincronizar().status_code, 200)
            llamadas = self.odoo.call.call_count
            self.assertEqual(self.sincronizar().status_code, 200)
            self.assertEqual(self.odoo.call.call_count, llamadas)
        with self.app.app_context():
            devengo = db.session.get(DevengamientoInteresOdoo, cuota_id)
            self.assertIsNone(devengo)

    def test_precancelaciones_sucesivas_conservan_capital_y_devengan_solo_interes_restante(self):
        datos, notas = self.preparar_precancelacion()
        for _ in range(2):
            res = self.precancelar(datos)
            self.assertEqual(res.status_code, 201, res.json)
            self.assertEqual(res.json['cobro']['odoo']['estado'], 'sincronizado', res.json)
            with patch('app.routes.collections.fecha_operativa', return_value=self.fecha_precancelacion):
                cotizacion = self.client.get(self.ruta + '/precancelacion', headers=self.auth['admin']).json['cotizacion']
            datos = self.datos_cobro(cotizacion['montoCentavos'])
            datos['cotizacion'] = cotizacion
        self.assertEqual(len(notas), 2)
        self.assertTrue(all(l['account_id'] == 420 for n in notas for l in n['lineas']))
        descuento = sum(round(n['amount_total'] * 100) for n in notas)
        with self.app.app_context():
            cuenta = db.session.get(CuentaCreditoOdoo, self.credito_id)
            pagos = {p['cuotaId']: p for p in cuenta.resumen_saldo['pagos']}
            self.assertTrue(all(d.resumen['fecha'] <= self.fecha_precancelacion.isoformat()
                                for d in db.session.scalars(select(DevengamientoInteresOdoo))))
            ultima_fecha = date.fromisoformat(max(p['vencimiento'] for p in pagos.values()))
        with patch('app.payment_sync.fecha_operativa', return_value=ultima_fecha):
            res = self.sincronizar()
            self.assertEqual(res.status_code, 200, res.json)
            llamadas = self.odoo.call.call_count
            self.assertEqual(self.sincronizar().status_code, 200)
            self.assertEqual(self.odoo.call.call_count, llamadas)
        with self.app.app_context():
            devengamientos = db.session.scalars(select(DevengamientoInteresOdoo)).all()
            self.assertEqual(sum(d.monto_centavos for d in devengamientos) + descuento,
                             sum(p['interesCentavos'] for p in pagos.values()))
            for devengo in devengamientos:
                self.assertEqual(devengo.resumen['fecha'], pagos[devengo.cuota_id]['vencimiento'])
                self.assertEqual(devengo.etapa, 'completa')
                self.assertLessEqual(devengo.monto_centavos, pagos[devengo.cuota_id]['interesCentavos'])
                asiento = next(a for a in self.asientos if a['id'] == devengo.asiento_id)
                self.assertEqual([l[2]['account_id'] for l in asiento['line_ids']], [420, 410])

    def test_precancelacion_no_bonifica_devengamientos_iniciados_ni_reduce_capital(self):
        datos, notas = self.preparar_precancelacion()
        with self.app.app_context():
            cuenta = db.session.get(CuentaCreditoOdoo, self.credito_id)
            ultima = max(p['vencimiento'] for p in cuenta.resumen_saldo['pagos'])
            for pago in cuenta.resumen_saldo['pagos']:
                if self.fecha_precancelacion.isoformat() < pago['vencimiento'] < ultima:
                    db.session.add(DevengamientoInteresOdoo(
                        cuota_id=pago['cuotaId'], monto_centavos=pago['interesCentavos'], etapa='creando',
                        resumen={**cuenta.resumen_saldo['configuracionInteres'],
                                 'fecha': pago['vencimiento'], 'referencia': f"DEV-{pago['cuotaId']}"},
                    ))
            db.session.commit()
        res = self.precancelar(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertIn('interés contractual disponible', res.json['cobro']['odoo']['error'])
        self.assertEqual(notas, [])

    def test_precancelacion_con_reparto_anterior_no_reemite_ni_devenga(self):
        datos, notas = self.preparar_precancelacion()
        self.perder = ('account.move.reversal', 'refund_moves')
        self.assertEqual(self.precancelar(datos).status_code, 201)
        with self.app.app_context():
            ajuste = db.session.scalar(select(AjustePrecancelacionOdoo))
            ajuste.resumen = {k: v for k, v in ajuste.resumen.items() if k != 'modeloContable'}
            db.session.commit()
        llamadas = self.odoo.call.call_count
        res = self.sincronizar()
        self.assertEqual(res.status_code, 502, res.json)
        self.assertIn('reparto contable anterior', res.json['error'])
        self.assertEqual(len(notas), 1)
        self.assertEqual(self.odoo.call.call_count, llamadas)
        with patch('app.payment_sync.fecha_operativa', return_value=date(2030, 1, 1)):
            self.assertEqual(self.sincronizar().status_code, 502)
        self.assertEqual(self.asientos, [])

    def test_precancelacion_con_aplicaciones_externas_no_emite_nota(self):
        datos, notas = self.preparar_precancelacion()
        self.residual_externo = 1
        res = self.precancelar(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertIn('aplicaciones externas', res.json['cobro']['odoo']['error'])
        self.assertEqual(notas, [])

    def test_precancelacion_reasigna_conciliacion_automatica_solo_a_cuota_destino(self):
        datos, notas = self.preparar_precancelacion()
        self.auto_conciliar = True
        self.perder = ('account.partial.reconcile', 'unlink')
        res = self.precancelar(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'pendiente', res.json)
        self.assertEqual(len(self.desconciliaciones), 1)
        res = self.sincronizar()
        self.assertEqual(res.status_code, 200, res.json)
        self.assertEqual(len(self.desconciliaciones), 1, 'No debe repetirse un unlink de respuesta perdida.')
        with self.app.app_context():
            ajuste = db.session.scalar(select(AjustePrecancelacionOdoo))
            self.assertEqual(ajuste.etapa, 'completa')
            self.assertEqual(ajuste.debito_id, self.parciales[-1]['debit_move_id'])
            self.assertNotEqual(ajuste.debito_id, ajuste.resumen['conciliacionesAutomaticas'][0]['debitoId'])
        self.assertEqual(len(notas), 1)
        llamadas = self.odoo.call.call_count
        self.assertEqual(self.sincronizar().status_code, 200)
        self.assertEqual(self.odoo.call.call_count, llamadas)

    def test_precancelacion_no_deshace_aplicacion_de_otro_usuario(self):
        datos, notas = self.preparar_precancelacion()
        self.auto_conciliar = True
        self.autor_conciliacion = 999
        res = self.precancelar(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertIn('otro usuario', res.json['cobro']['odoo']['error'])
        self.assertEqual(self.desconciliaciones, [])
        self.assertEqual(notas[0]['state'], 'posted')

    def activar_punitorio_financiado(self):
        self.habilitar_intereses()
        tasa = self.client.post('/api/icc/tasas-punitorio', headers=self.auth['admin'], json={
            'tasaAnualPct': '36', 'vigenciaDesde': '2027-01-01',
        })
        self.assertEqual(tasa.status_code, 201, tasa.json)
        with patch('app.routes.collections.fecha_operativa', return_value=date(2027, 4, 7)):
            decision = self.client.post(self.ruta + '/cuotas/C-1/punitorios', headers=self.auth['admin'], json={
                'habilitado': True, 'estadoAnterior': False, 'detalle': 'Prueba de punitorio',
            })
        self.assertEqual(decision.status_code, 201, decision.json)
        self.app.config.update(
            ODOO_NOTAS_PUNITORIO_HABILITADAS=True, ODOO_PUNITORIO_SIN_IMPUESTOS_VALIDADO=True,
        )
        return self.simular_notas_icc()

    def cobrar_punitorio(self, datos):
        with patch('app.routes.collections.fecha_operativa', return_value=date(2027, 4, 13)), \
                patch('app.routes.collections.datetime') as reloj:
            reloj.now.return_value = datetime(2027, 4, 13, 12, tzinfo=timezone.utc)
            return self.cobrar(datos)

    def test_punitorios_por_importe_cobrado_multimedio_y_reintento(self):
        notas = self.activar_punitorio_financiado()
        self.assertEqual(notas, [], 'Activar punitorios no emite notas.')
        datos = self.datos_cobro(400)
        datos['medios'].append(self.datos_cobro(1600, 32, 'efectivo')['medios'][0])
        res = self.cobrar_punitorio(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'sincronizado', res.json)
        self.assertEqual(res.json['cobro']['imputaciones'], [])
        self.assertEqual(res.json['cobro']['imputacionesPunitorio'], [{'cuotaRef': 'C-1', 'montoCentavos': 2000}])
        self.assertEqual(len(notas), 1)
        self.assertEqual(notas[0]['amount_total'], 20)
        self.assertEqual(notas[0]['linea']['account_id'], 410)
        self.assertEqual(notas[0]['linea']['name'], 'Punitorio')
        self.assertEqual(notas[0]['linea']['tax_ids'], [[6, 0, []]])
        self.assertEqual(notas[0]['linea']['analytic_distribution'], {'8': 100, '17': 100})
        self.assertEqual([p['amount'] for p in self.parciales[-2:]], [4, 16])
        self.assertEqual([p['debit_move_id'] for p in self.parciales[-2:]], [5200, 5200])
        llamadas = self.odoo.call.call_count
        self.assertEqual(self.cobrar_punitorio(datos).status_code, 200)
        self.assertEqual(self.sincronizar().status_code, 200)
        self.assertEqual(self.odoo.call.call_count, llamadas)
        segundo = self.cobrar_punitorio(self.datos_cobro(1000))
        self.assertEqual(segundo.json['cobro']['odoo']['estado'], 'sincronizado', segundo.json)
        self.assertEqual(len(notas), 2)
        self.assertEqual(notas[1]['amount_total'], 10)
        self.assertEqual(self.parciales[-1]['debit_move_id'], 5201)
        with patch('app.routes.collections.fecha_operativa', return_value=date(2027, 4, 13)):
            detalle_res = self.client.get(self.ruta, headers=self.auth['admin'])
        self.assertEqual(detalle_res.status_code, 200, detalle_res.json)
        detalle = detalle_res.json
        self.assertEqual([n['montoCentavos'] for n in detalle['integracionOdoo']['notasPunitorio']], [2000, 1000])
        self.assertTrue(all(n['etapa'] == 'completa' for n in detalle['integracionOdoo']['notasPunitorio']))

    def test_punitorio_bloqueado_emite_recibo_y_recupera_sin_duplicarlo(self):
        notas = self.activar_punitorio_financiado()
        self.app.config['ODOO_NOTAS_PUNITORIO_HABILITADAS'] = False
        res = self.cobrar_punitorio(self.datos_cobro(1000))
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'pendiente_comprobantes', res.json)
        self.assertEqual(res.json['cobro']['odoo']['pendienteComprobantesCentavos'], 1000)
        self.assertEqual(notas, [])
        cantidad_pagos = len(self.pagos)
        self.app.config['ODOO_NOTAS_PUNITORIO_HABILITADAS'] = True
        self.app.config['ODOO_PUNITORIO_SIN_IMPUESTOS_VALIDADO'] = False
        res = self.sincronizar()
        self.assertEqual(res.status_code, 502, res.json)
        self.assertIn('sin impuestos', res.json['error'])
        self.assertEqual(notas, [])
        self.app.config['ODOO_PUNITORIO_SIN_IMPUESTOS_VALIDADO'] = True
        res = self.sincronizar()
        self.assertEqual(res.status_code, 200, res.json)
        self.assertEqual(len(self.pagos), cantidad_pagos)
        self.assertEqual(len(notas), 1)
        with patch('app.routes.collections.fecha_operativa', return_value=date(2027, 4, 13)):
            detalle_res = self.client.get(self.ruta, headers=self.auth['admin'])
        self.assertEqual(detalle_res.status_code, 200, detalle_res.json)
        detalle = detalle_res.json
        self.assertEqual(detalle['cobros'][0]['odoo']['estado'], 'sincronizado')

    def test_punitorio_y_cuota_se_concilian_con_comprobantes_distintos(self):
        notas = self.activar_punitorio_financiado()
        res = self.cobrar_punitorio(self.datos_cobro(20_000))
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'sincronizado', res.json)
        punitorio = res.json['cobro']['imputacionesPunitorio'][0]['montoCentavos']
        self.assertEqual(notas[0]['amount_total'], punitorio / 100)
        self.assertEqual([p['debit_move_id'] for p in self.parciales[-2:]], [5200, 903])
        self.assertEqual(sum(round(p['amount'] * 100) for p in self.parciales[-2:]), 20_000)
        self.assertEqual(res.json['cobro']['odoo']['pendienteComprobantesCentavos'], 0)

    def test_punitorios_recuperan_respuestas_perdidas_en_cada_etapa(self):
        notas = self.activar_punitorio_financiado()
        for paso in (
            ('account.debit.note', 'create_debit'), ('account.move', 'write'),
            ('account.move', 'action_post'), ('account.partial.reconcile', 'create'),
        ):
            with self.subTest(paso=paso):
                anteriores, conciliaciones = len(notas), len(self.parciales)
                self.perder = paso
                res = self.cobrar_punitorio(self.datos_cobro(100))
                self.assertEqual(res.status_code, 201, res.json)
                self.assertEqual(res.json['cobro']['odoo']['estado'], 'pendiente', res.json)
                res = self.sincronizar()
                self.assertEqual(res.status_code, 200, res.json)
                self.assertEqual(len(notas), anteriores + 1)
                self.assertEqual(len(self.parciales), conciliaciones + 1)
                escrituras = self.odoo.call.call_count
                self.assertEqual(self.sincronizar().status_code, 200)
                self.assertEqual(self.odoo.call.call_count, escrituras)

    def test_punitorio_incierto_sin_evidencia_no_reemite(self):
        notas = self.activar_punitorio_financiado()
        self.perder = ('account.debit.note', 'create_debit')
        res = self.cobrar_punitorio(self.datos_cobro(1000))
        self.assertEqual(res.status_code, 201, res.json)
        notas.clear()
        escrituras = self.odoo.call.call_count
        for _ in range(2):
            res = self.sincronizar()
            self.assertEqual(res.status_code, 502, res.json)
        self.assertEqual(self.odoo.call.call_count, escrituras)
        with self.app.app_context():
            nota = db.session.scalar(select(NotaPunitorioOdoo))
            self.assertEqual(nota.etapa, 'creando')
            self.assertIsNotNone(nota.error)

    def test_punitorio_con_aplicacion_externa_no_se_concilia(self):
        self.activar_punitorio_financiado()
        self.credito_externo = 1
        res = self.cobrar_punitorio(self.datos_cobro(1000))
        self.assertEqual(res.status_code, 201, res.json)
        self.assertIn('externas', res.json['cobro']['odoo']['error'])
        self.assertEqual(len(self.parciales), 3, 'Solo deben existir las aplicaciones del anticipo.')

    def test_punitorio_preexistente_no_se_vuelve_a_emitir(self):
        notas = self.activar_punitorio_financiado()
        self.assertEqual(self.cobrar_punitorio(self.datos_cobro(1000)).status_code, 201)
        with self.app.app_context():
            nota = db.session.scalar(select(NotaPunitorioOdoo))
            aplicacion = db.session.scalar(select(AplicacionPagoOdoo).where(
                AplicacionPagoOdoo.concepto == 'punitorio',
            ))
            aplicacion.etapa = 'pendiente'
            db.session.delete(nota)
            db.session.commit()
        escrituras = self.odoo.call.call_count
        res = self.sincronizar()
        self.assertEqual(res.status_code, 502, res.json)
        self.assertIn('Ya existe una nota de punitorio', res.json['error'])
        self.assertEqual(len(notas), 1)
        self.assertEqual(self.odoo.call.call_count, escrituras)

    def test_nota_punitorio_alterada_no_se_publica(self):
        notas = self.activar_punitorio_financiado()
        self.perder = ('account.move', 'write')
        self.assertEqual(self.cobrar_punitorio(self.datos_cobro(1000)).status_code, 201)
        notas[0]['linea']['tax_ids'] = [[6, 0, [999]]]
        escrituras = self.odoo.call.call_count
        res = self.sincronizar()
        self.assertEqual(res.status_code, 502, res.json)
        self.assertIn('línea de punitorio', res.json['error'])
        self.assertEqual(notas[0]['state'], 'draft')
        self.assertEqual(self.odoo.call.call_count, escrituras)

    def test_notas_icc_positiva_y_negativa_se_publican_y_recuperan_sin_duplicar(self):
        for diferencia in (50_000, -30_000):
            with self.subTest(diferencia=diferencia):
                cuota_id, base = self.fijar_segunda_cuota(diferencia)
                notas = self.simular_notas_icc()
                self.app.config['ODOO_NOTAS_ICC_HABILITADAS'] = True
                self.perder = ('account.move', 'action_post')
                with self.app.app_context(), patch('app.icc_odoo.fecha_operativa', return_value=date(2027, 3, 10)):
                    cuenta = db.session.get(CuentaCreditoOdoo, self.credito_id)
                    with self.assertRaises(ErrorOdoo):
                        sincronizar_ajustes(self.odoo, cuenta)
                    ajuste = db.session.get(AjusteICCOdoo, cuota_id)
                    self.assertEqual(ajuste.etapa, 'publicando')
                    sincronizar_ajustes(self.odoo, cuenta)
                    self.assertEqual(ajuste.etapa, 'completa')
                    self.assertEqual(len(notas), 1)
                    self.assertEqual(notas[0]['amount_total'], abs(diferencia) / 100)
                    if diferencia < 0:
                        self.assertEqual(self.parciales[-1]['amount'], -diferencia / 100)
                        self.assertEqual(self.parciales[-1]['debit_move_id'], 904)
                    llamadas = self.odoo.call.call_count
                    sincronizar_ajustes(self.odoo, cuenta)
                    self.assertEqual(self.odoo.call.call_count, llamadas)
                    db.session.delete(ajuste)
                    cuota = ajuste.cuota
                    db.session.delete(cuota.fijacion_icc)
                    cuota.monto_centavos = base
                    db.session.delete(db.session.get(IndiceGuardado, '2027-03'))
                    db.session.commit()
                self.odoo.search_read.side_effect = self.leer
                self.odoo.call.side_effect = self.escribir

    def test_icc_positivo_divide_cobros_en_factura_y_nota_y_queda_bloqueado_por_defecto(self):
        cuota_id, base = self.fijar_segunda_cuota(50_000)
        with self.app.app_context():
            credito = db.session.get(CreditoCobranza, self.credito_id)
            cuota1 = next(c for c in credito.cuotas if c.componente and c.componente.numero == 1)
            monto_primera = cuota1.monto_centavos
        self.assertEqual(self.cobrar_financiada(monto_primera).status_code, 201)
        with patch('app.routes.collections.fecha_operativa', return_value=date(2027, 5, 10)):
            res = self.cobrar(self.datos_cobro(base - 10_000))
            self.assertEqual(res.status_code, 201, res.json)
            res = self.cobrar(self.datos_cobro(60_000))
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'pendiente_comprobantes')
        with self.app.app_context():
            cobro = db.session.scalar(select(Cobro).order_by(Cobro.id.desc()))
            eventos = eventos_cobro(cobro)
            self.assertEqual([(e[0].id, e[1], e[3]) for e in eventos if e[0]],
                             [(cuota_id, 10_000, 'cuota'), (cuota_id, 50_000, 'icc')])
            self.assertIsNone(db.session.get(AjusteICCOdoo, cuota_id))

    def test_icc_positivo_aplica_parciales_a_factura_y_luego_nota(self):
        cuota_id, base = self.fijar_segunda_cuota(50_000)
        with self.app.app_context():
            credito = db.session.get(CreditoCobranza, self.credito_id)
            primera = next(c.monto_centavos for c in credito.cuotas if c.componente and c.componente.numero == 1)
        self.assertEqual(self.cobrar_financiada(primera).status_code, 201)
        notas = self.simular_notas_icc()
        self.app.config['ODOO_NOTAS_ICC_HABILITADAS'] = True
        with patch('app.icc_odoo.fecha_operativa', return_value=date(2027, 3, 10)), \
                patch('app.routes.collections.fecha_operativa', return_value=date(2027, 5, 10)):
            self.assertEqual(self.cobrar(self.datos_cobro(base - 10_000)).json['cobro']['odoo']['estado'], 'sincronizado')
            res = self.cobrar(self.datos_cobro(60_000))
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'sincronizado', res.json)
        self.assertEqual([p['debit_move_id'] for p in self.parciales[-2:]], [904, notas[0]['id'] + 200])
        self.assertEqual([round(p['amount'] * 100) for p in self.parciales[-2:]], [10_000, 50_000])
        with self.app.app_context():
            self.assertEqual(db.session.get(AjusteICCOdoo, cuota_id).etapa, 'completa')

    def test_icc_negativo_recupera_conciliacion_incierta_sin_duplicar(self):
        cuota_id, _ = self.fijar_segunda_cuota(-30_000)
        notas = self.simular_notas_icc()
        self.app.config['ODOO_NOTAS_ICC_HABILITADAS'] = True
        self.perder = ('account.partial.reconcile', 'create')
        with self.app.app_context(), patch('app.icc_odoo.fecha_operativa', return_value=date(2027, 3, 10)):
            cuenta = db.session.get(CuentaCreditoOdoo, self.credito_id)
            with self.assertRaises(ErrorOdoo):
                sincronizar_ajustes(self.odoo, cuenta)
            ajuste = db.session.get(AjusteICCOdoo, cuota_id)
            self.assertEqual(ajuste.etapa, 'conciliando')
            parciales = len(self.parciales)
            sincronizar_ajustes(self.odoo, cuenta)
            self.assertEqual(ajuste.etapa, 'completa')
            self.assertEqual(len(self.parciales), parciales)
            self.assertEqual(len(notas), 1)

    def test_icc_negativo_aplica_credito_y_luego_pago_sin_exceder_saldo(self):
        cuota_id, base = self.fijar_segunda_cuota(-30_000)
        with self.app.app_context():
            credito = db.session.get(CreditoCobranza, self.credito_id)
            primera = next(c.monto_centavos for c in credito.cuotas if c.componente and c.componente.numero == 1)
        self.assertEqual(self.cobrar_financiada(primera).status_code, 201)
        notas = self.simular_notas_icc()
        self.app.config['ODOO_NOTAS_ICC_HABILITADAS'] = True
        with patch('app.icc_odoo.fecha_operativa', return_value=date(2027, 3, 10)), \
                patch('app.routes.collections.fecha_operativa', return_value=date(2027, 5, 10)):
            res = self.cobrar(self.datos_cobro(base - 30_000))
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'sincronizado', res.json)
        self.assertEqual([p['debit_move_id'] for p in self.parciales[-2:]], [904, 904])
        self.assertEqual(self.parciales[-2]['credit_move_id'], notas[0]['id'] + 200)
        self.assertEqual([round(p['amount'] * 100) for p in self.parciales[-2:]], [30_000, base - 30_000])
        with self.app.app_context():
            self.assertEqual(db.session.get(AjusteICCOdoo, cuota_id).etapa, 'completa')

    def test_icc_cero_no_genera_nota(self):
        cuota_id, _ = self.fijar_segunda_cuota(0)
        self.simular_notas_icc()
        with self.app.app_context():
            cuenta = db.session.get(CuentaCreditoOdoo, self.credito_id)
            llamadas = self.odoo.call.call_count
            sincronizar_ajustes(self.odoo, cuenta)
            self.assertEqual(self.odoo.call.call_count, llamadas)
            self.assertIsNone(db.session.get(AjusteICCOdoo, cuota_id))

    def test_creacion_icc_incierta_sin_evidencia_no_repite_emision(self):
        cuota_id, _ = self.fijar_segunda_cuota(50_000)
        notas = self.simular_notas_icc()
        self.perder = ('account.debit.note', 'create_debit')
        with self.app.app_context(), patch('app.icc_odoo.fecha_operativa', return_value=date(2027, 3, 10)):
            cuenta = db.session.get(CuentaCreditoOdoo, self.credito_id)
            with self.assertRaises(ErrorOdoo):
                sincronizar_ajustes(self.odoo, cuenta)
            self.assertEqual(db.session.get(AjusteICCOdoo, cuota_id).etapa, 'creando')
            notas.clear()
            llamadas = self.odoo.call.call_count
            for _ in range(2):
                with self.assertRaises(ErrorOdoo):
                    sincronizar_ajustes(self.odoo, cuenta)
            self.assertEqual(self.odoo.call.call_count, llamadas)

    def test_nota_icc_preexistente_no_se_duplica(self):
        cuota_id, _ = self.fijar_segunda_cuota(50_000)
        notas = self.simular_notas_icc()
        with self.app.app_context(), patch('app.icc_odoo.fecha_operativa', return_value=date(2027, 3, 10)):
            cuenta = db.session.get(CuentaCreditoOdoo, self.credito_id)
            sincronizar_ajustes(self.odoo, cuenta)
            db.session.delete(db.session.get(AjusteICCOdoo, cuota_id))
            db.session.commit()
            llamadas = self.odoo.call.call_count
            with self.assertRaisesRegex(ErrorOdoo, 'Ya existe una nota ICC'):
                sincronizar_ajustes(self.odoo, cuenta)
            self.assertEqual(len(notas), 1)
            self.assertEqual(self.odoo.call.call_count, llamadas)

    def test_programador_emite_icc_fijado_sin_cobro_y_recupera_creacion(self):
        cuota_id, _ = self.fijar_segunda_cuota(50_000)
        notas = self.simular_notas_icc()
        self.app.config['ODOO_NOTAS_ICC_HABILITADAS'] = True
        self.perder = ('account.debit.note', 'create_debit')
        with self.app.app_context(), patch('app.icc_odoo.fecha_operativa', return_value=date(2027, 3, 10)), \
                patch('app.payment_sync.fecha_operativa', return_value=date(2027, 3, 10)):
            self.assertEqual(devengar_cartera(), 1)
            self.assertEqual(db.session.get(AjusteICCOdoo, cuota_id).etapa, 'creando')
            self.assertEqual(devengar_cartera(), 0)
            self.assertEqual(db.session.get(AjusteICCOdoo, cuota_id).etapa, 'completa')
            self.assertEqual(len(notas), 1)
            self.assertIsNone(db.session.get(CuentaCreditoOdoo, self.credito_id).error_icc)

    def test_precancelacion_no_modifica_cuotas_durante_sincronizacion(self):
        with self.app.app_context():
            if db.engine.dialect.name != 'postgresql':
                self.skipTest('Requiere PostgreSQL para verificar exclusión entre conexiones.')
            with exclusion_credito(self.credito_id) as libre:
                self.assertTrue(libre)
                datos = self.datos_cobro(100)
                datos['cotizacion'] = {}
                res = self.client.post(self.ruta + '/precancelacion', json=datos, headers=self.auth['admin'])
                self.assertEqual(res.status_code, 409)
                self.assertIn('sincronización', res.json['error'])

    def test_factura_anterior_publicada_no_se_modifica_ni_devenga(self):
        self.habilitar_intereses()
        with self.app.app_context():
            cuenta = db.session.get(CuentaCreditoOdoo, self.credito_id)
            resumen = dict(cuenta.resumen_saldo)
            resumen.pop('modeloIntereses')
            cuenta.resumen_saldo = resumen
            db.session.commit()
        llamadas = self.odoo.call.call_count
        self.assertEqual(self.ejecutar_devengamiento(), 0)
        self.assertEqual(self.odoo.call.call_count, llamadas)
        res = self.cobrar_financiada(100_000)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertIn('esquema anterior', res.json['cobro']['odoo']['error'])
        detalle = self.client.get(self.ruta, headers=self.auth['admin']).json
        self.assertTrue(detalle['integracionOdoo']['requiereRevisionContable'])
        self.assertEqual(self.asientos, [])
        self.assertFalse(any(c.args[:2] == ('account.move', 'write')
                             for c in self.odoo.call.call_args_list[llamadas:]))

    def test_migracion_conserva_imputaciones_y_conciliaciones_del_anticipo(self):
        self.assertEqual(self.cobrar(self.datos_cobro(10_000_000)).status_code, 201)
        with self.app.app_context():
            with db.engine.begin() as conn:
                columnas = 'id, medio_id, cuota_id, monto_centavos, etapa, parcial_id'
                anteriores = conn.execute(text(f'SELECT {columnas} FROM aplicaciones_pago_odoo ORDER BY id')).all()
                conn.execute(text('DROP INDEX uq_aplicacion_odoo_componente'))
                conn.execute(text('ALTER TABLE aplicaciones_pago_odoo DROP COLUMN concepto'))
            init_db_with_retries()
            with db.engine.connect() as conn:
                actuales = conn.execute(text(f'SELECT {columnas} FROM aplicaciones_pago_odoo ORDER BY id')).all()
                conceptos = conn.execute(text('SELECT concepto FROM aplicaciones_pago_odoo')).scalars().all()
            self.assertEqual(actuales, anteriores)
            self.assertTrue(all(c == 'anticipo' for c in conceptos))
        llamadas = self.odoo.call.call_count
        self.assertEqual(self.sincronizar().status_code, 200)
        self.assertEqual(self.odoo.call.call_count, llamadas)

    def test_sincronizacion_lenta_no_duplica_devengamiento_aunque_venza_lease(self):
        with self.app.app_context():
            if db.engine.dialect.name != 'postgresql':
                self.skipTest('Requiere PostgreSQL para verificar exclusión entre conexiones.')
        self.assertEqual(self.cobrar(self.datos_cobro(25_000_000)).status_code, 201)
        self.assertEqual(self.cobrar_financiada(100_000).status_code, 201)
        self.habilitar_intereses()
        inicio, continuar = Event(), Event()
        original = self.odoo.search_read.side_effect

        def lenta(modelo, domain, fields, **kwargs):
            if modelo == 'account.move' and self.valor(domain, 'ref') and not inicio.is_set():
                inicio.set()
                if not continuar.wait(15):
                    raise AssertionError('No se liberó la validación contable de prueba.')
            return original(modelo, domain, fields, **kwargs)

        self.odoo.search_read.side_effect = lenta

        def sincronizar():
            with self.app.test_client() as client:
                return client.post(self.ruta + '/odoo/sincronizar', headers=self.auth['admin'])

        with patch('app.payment_sync.fecha_operativa', return_value=date(2027, 4, 10)), ThreadPoolExecutor(max_workers=1) as pool:
            pendiente = pool.submit(sincronizar)
            try:
                self.assertTrue(inicio.wait(10))
                with self.app.app_context():
                    cuenta = db.session.get(CuentaCreditoOdoo, self.credito_id)
                    cuenta.ocupado_at = datetime.now(timezone.utc) - timedelta(minutes=3)
                    db.session.commit()
                segunda = sincronizar()
                self.assertEqual(segunda.status_code, 409, segunda.json)
            finally:
                continuar.set()
            primera = pendiente.result(timeout=15)
            self.assertEqual(primera.status_code, 200, primera.json)
        self.assertEqual(len(self.asientos), 1)


if __name__ == '__main__':
    unittest.main()
