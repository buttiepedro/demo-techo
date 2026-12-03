from datetime import date, datetime, timezone
from unittest import TestCase
from unittest.mock import patch

from sqlalchemy import select

from app.collections import CreditoCobranza
from app.icc_odoo import AjusteICCOdoo
from app.icc_store import FijacionICC, IndiceGuardado
from app.models import db
from app.payment_sync import DevengamientoInteresOdoo, devengar_cartera
from app.prepayment_odoo import AjustePrecancelacionOdoo
import test_payment_sync
import test_sales


class PrecancelacionICCTest(TestCase):
    def setUp(self):
        self.h = test_payment_sync.PagosOdooTest()
        self.addCleanup(self.h.doCleanups)
        habilitar = test_sales.VentasTest.habilitar_confirmacion

        def venta_corta(venta):
            venta.datos.update(plazo=3, precioCentavos=100_000_002,
                               anticipoTipo='monto', anticipoValor=25_000_000)
            return habilitar(venta, total=venta.datos['precioCentavos'] / 100)

        with patch.object(test_sales.VentasTest, 'habilitar_confirmacion', venta_corta):
            self.h.setUp()

    def preparar(self, icc_actual=0, icc_destino=None, nota_previa=False):
        h = self.h
        datos, notas = h.preparar_precancelacion(diferencia_icc=icc_actual)
        if icc_destino is not None:
            with h.app.app_context():
                credito = db.session.get(CreditoCobranza, h.credito_id)
                destino = max(credito.cuotas, key=lambda c: c.vencimiento)
                base = destino.componente.capital_centavos + destino.componente.interes_centavos
                db.session.add(IndiceGuardado(periodo='2027-04', variacion=0, provisorio=False,
                                             actualizado_at=datetime.now(timezone.utc)))
                destino.fijacion_icc = FijacionICC(
                    periodo='2027-04', variacion=0, provisorio=False,
                    monto_anterior_centavos=base, monto_fijado_centavos=base + icc_destino,
                    fijado_at=datetime.now(timezone.utc),
                )
                destino.monto_centavos = base + icc_destino
                db.session.commit()
            if nota_previa:
                with patch('app.payment_sync.fecha_operativa', return_value=h.fecha_precancelacion):
                    res = h.sincronizar()
                self.assertEqual(res.status_code, 200, res.json)
            with patch('app.routes.collections.fecha_operativa', return_value=h.fecha_precancelacion):
                quote = h.client.get(h.ruta + '/precancelacion', headers=h.auth['admin']).json['cotizacion']
            datos = h.datos_cobro(quote['montoCentavos'])
            datos['cotizacion'] = quote
        return datos, notas

    def verificar_final(self, datos, notas):
        h = self.h
        total = datos['cotizacion']['montoCentavos']
        with h.app.app_context():
            ajuste = db.session.scalar(select(AjustePrecancelacionOdoo))
            self.assertEqual(ajuste.etapa, 'completa')
            self.assertEqual(ajuste.resumen['importeCentavos'], total)
            self.assertEqual(
                ajuste.resumen['iccComplementarioCentavos'] - ajuste.resumen['interesBonificadoCentavos'],
                ajuste.monto_centavos,
            )
            parent_id = ajuste.factura_id
            snapshot = dict(ajuste.resumen)
            cuenta = db.session.get(CreditoCobranza, h.credito_id).cuenta_odoo
            interes_facturado = cuenta.resumen_saldo['interesCentavos']
            fecha_final = date.fromisoformat(max(p['vencimiento'] for p in cuenta.resumen_saldo['pagos']))
            self.assertTrue(all(d.resumen['fecha'] <= str(h.fecha_precancelacion)
                                for d in db.session.scalars(select(DevengamientoInteresOdoo))))
            origen = h.leer('account.move.line', [['move_id', '=', 600], ['display_type', '=', 'payment_term']], [])
            vencimiento = datos['cotizacion']['vencimientoDestino']
            self.assertEqual(next(l['amount_residual_currency'] for l in origen
                                  if l['date_maturity'] == vencimiento), 0)
        nota = next((n for n in notas if n['id'] == parent_id), None)
        if nota:
            factor = 1 if nota['origen'] == 'debit_origin_id' else -1
            diferido = sum(round(l['price_unit'] * 100) * factor
                           for l in nota['lineas'] if l['account_id'] == 420)
            icc = sum(round(l['price_unit'] * 100) * factor
                      for l in nota['lineas'] if l['account_id'] == 410)
            self.assertEqual(diferido, -snapshot['interesBonificadoCentavos'])
            self.assertEqual(icc, snapshot['iccComplementarioCentavos'])
            self.assertTrue(all(l['account_id'] in (420, 410) for l in nota['lineas']))
        llamadas = h.odoo.call.call_count
        self.assertEqual(h.precancelar(datos).status_code, 200)
        self.assertEqual(h.sincronizar().status_code, 200)
        self.assertEqual(h.odoo.call.call_count, llamadas)
        with h.app.app_context(), patch('app.payment_sync.fecha_operativa', return_value=fecha_final):
            self.assertEqual(devengar_cartera(), 0)
            devengado = sum(d.monto_centavos for d in db.session.scalars(select(DevengamientoInteresOdoo)))
            self.assertEqual(devengado + snapshot['interesBonificadoCentavos'], interes_facturado)
        return snapshot

    def test_icc_negativo_actual_separa_bonificacion_y_ajuste_sin_tocar_capital(self):
        datos, notas = self.preparar(icc_actual=-1_000_000)
        res = self.h.precancelar(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'sincronizado', res.json)
        snapshot = self.verificar_final(datos, notas)
        self.assertLess(snapshot['iccComplementarioCentavos'], 0)
        self.assertGreater(-snapshot['iccComplementarioCentavos'], snapshot['interesBonificadoCentavos'])

    def test_icc_positivo_actual_emite_debito_con_bonificacion_de_intereses(self):
        datos, notas = self.preparar(icc_actual=1_000_000)
        res = self.h.precancelar(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'sincronizado', res.json)
        self.assertEqual(notas[-1]['origen'], 'debit_origin_id')
        self.assertTrue(any(l['account_id'] == 420 and l['price_unit'] < 0 for l in notas[-1]['lineas']))
        self.verificar_final(datos, notas)

    def test_destino_fijado_sin_nota_no_emite_ni_duplica_ajuste_historico(self):
        datos, notas = self.preparar(icc_destino=100_000)
        res = self.h.precancelar(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'sincronizado', res.json)
        self.assertEqual(len(notas), 1)
        snapshot = self.verificar_final(datos, notas)
        self.assertEqual(snapshot['iccPrevioCentavos'], 0)
        with self.h.app.app_context():
            self.assertIsNone(db.session.get(AjusteICCOdoo,
                                             db.session.scalar(select(AjustePrecancelacionOdoo)).cuota_id))

    def test_nota_credito_icc_previa_se_conserva_y_se_compensa_con_debito(self):
        datos, notas = self.preparar(icc_destino=-1_000_000, nota_previa=True)
        original = dict(notas[0])
        res = self.h.precancelar(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'sincronizado', res.json)
        self.assertEqual(notas[0], original)
        self.assertEqual(notas[-1]['origen'], 'debit_origin_id')
        self.verificar_final(datos, notas)

    def test_nota_debito_icc_previa_admite_credito_repartido_y_recupera_respuesta_perdida(self):
        datos, notas = self.preparar(icc_destino=60_000_000, nota_previa=True)
        original = dict(notas[0])
        self.h.auto_conciliar = True
        self.h.perder = ('account.partial.reconcile', 'create')
        res = self.h.precancelar(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'pendiente', res.json)
        res = self.h.sincronizar()
        self.assertEqual(res.status_code, 200, res.json)
        self.assertEqual(len(notas), 2)
        self.assertEqual(notas[0], original)
        with self.h.app.app_context():
            ajuste = db.session.scalar(select(AjustePrecancelacionOdoo))
            self.assertEqual(len(ajuste.resumen['aplicacionesCredito']), 2)
        self.verificar_final(datos, notas)

    def test_nota_icc_previa_con_aplicacion_externa_no_crea_complemento(self):
        datos, notas = self.preparar(icc_destino=100_000, nota_previa=True)
        self.h.parciales.append({
            'id': 100, 'debit_move_id': notas[0]['id'] + 200, 'credit_move_id': 999999,
            'amount': 1, 'debit_amount_currency': 1, 'credit_amount_currency': 1,
        })
        res = self.h.precancelar(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertIn('aplicaciones externas', res.json['cobro']['odoo']['error'])
        self.assertEqual(len(notas), 1)

    def test_nota_icc_incierta_se_recupera_antes_del_complemento_sin_duplicar(self):
        datos, notas = self.preparar(icc_destino=100_000)
        self.h.perder = ('account.debit.note', 'create_debit')
        self.assertEqual(self.h.sincronizar().status_code, 502)
        self.assertEqual(len(notas), 1)
        res = self.h.precancelar(datos)
        self.assertEqual(res.status_code, 201, res.json)
        self.assertEqual(res.json['cobro']['odoo']['estado'], 'sincronizado', res.json)
        self.assertEqual(len(notas), 2)
        self.verificar_final(datos, notas)

    def test_cotizacion_obsoleta_no_publica_la_nota_icc_previa_incierta(self):
        datos, notas = self.preparar(icc_destino=100_000)
        self.h.perder = ('account.debit.note', 'create_debit')
        self.assertEqual(self.h.sincronizar().status_code, 502)
        self.h.app.config['ODOO_PRECANCELACIONES_HABILITADAS'] = False
        self.assertEqual(self.h.precancelar(datos).status_code, 201)
        with self.h.app.app_context():
            ajuste = db.session.scalar(select(AjusteICCOdoo))
            ajuste.cuota.fijacion_icc.monto_fijado_centavos += 1
            db.session.commit()
        self.h.app.config['ODOO_PRECANCELACIONES_HABILITADAS'] = True
        llamadas = self.h.odoo.call.call_count
        res = self.h.sincronizar()
        self.assertEqual(res.status_code, 502)
        self.assertIn('cotización', res.json['error'])
        self.assertEqual(self.h.odoo.call.call_count, llamadas)
        self.assertEqual(notas[0]['state'], 'draft')

    def test_precancelaciones_sucesivas_absorben_un_centavo_sin_exceder_interes_diferido(self):
        h = self.h
        datos, notas = h.preparar_precancelacion()
        for _ in range(2):
            res = h.precancelar(datos)
            self.assertEqual(res.status_code, 201, res.json)
            self.assertEqual(res.json['cobro']['odoo']['estado'], 'sincronizado', res.json)
            with patch('app.routes.collections.fecha_operativa', return_value=h.fecha_precancelacion):
                siguiente = h.client.get(h.ruta + '/precancelacion', headers=h.auth['admin'])
            if siguiente.status_code == 200:
                quote = siguiente.json['cotizacion']
                datos = h.datos_cobro(quote['montoCentavos'])
                datos['cotizacion'] = quote
        self.assertEqual(siguiente.status_code, 409)
        self.assertEqual(len(notas), 2)
        detalle = h.client.get(h.ruta, headers=h.auth['admin']).json
        self.assertEqual(sum(a['redondeoCentavos'] for a in
                             detalle['integracionOdoo']['ajustesPrecancelacion']), 1)
        with h.app.app_context(), patch('app.payment_sync.fecha_operativa', return_value=date(2030, 1, 1)):
            ajustes = list(db.session.scalars(select(AjustePrecancelacionOdoo)))
            self.assertEqual(sum(a.resumen['redondeoCentavos'] for a in ajustes), 1)
            self.assertEqual(devengar_cartera(), 0)
            cuenta = db.session.get(CreditoCobranza, h.credito_id).cuenta_odoo
            bonificado = sum(a.resumen['interesBonificadoCentavos'] for a in ajustes)
            devengado = sum(d.monto_centavos for d in db.session.scalars(select(DevengamientoInteresOdoo)))
            self.assertEqual(bonificado + devengado, cuenta.resumen_saldo['interesCentavos'])
            self.assertTrue(all(l['account_id'] in (420, 410) for n in notas for l in n['lineas']))
