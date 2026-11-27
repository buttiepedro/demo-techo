from decimal import Decimal
import unittest

from app.finance import importe_precancelacion, plan_frances


class PlanFrancesTest(unittest.TestCase):
    def test_precancelacion_descuenta_con_precision_mensual_completa(self):
        importe = importe_precancelacion(25_000_000, Decimal('0.10'), 11)
        self.assertEqual(importe, 22_908_503)
        self.assertEqual(25_000_000 - importe, 2_091_497)
        self.assertEqual(importe_precancelacion(25_000_000, Decimal(0), 11), 25_000_000)

    def test_ejemplo_pdf_y_cierre_en_centavos(self):
        cuotas = plan_frances(500_000_000, Decimal('0.10'), 24)
        self.assertEqual(len(cuotas), 24)
        self.assertEqual(cuotas[0].monto_centavos, 22_973_119)
        self.assertEqual(cuotas[0].interes_centavos, 3_987_070)
        self.assertEqual(cuotas[0].capital_centavos, 18_986_049)
        self.assertEqual(sum(c.capital_centavos for c in cuotas), 500_000_000)
        self.assertTrue(all(c.monto_centavos == cuotas[0].monto_centavos for c in cuotas[:-1]))
        self.assertLess(abs(cuotas[-1].monto_centavos - cuotas[0].monto_centavos), 24)
        self.assertTrue(all(a.interes_centavos > b.interes_centavos for a, b in zip(cuotas, cuotas[1:])))

    def test_tasa_cero_y_una_cuota(self):
        cuotas = plan_frances(100, Decimal(0), 3)
        self.assertEqual([c.monto_centavos for c in cuotas], [33, 33, 34])
        self.assertEqual(sum(c.interes_centavos for c in cuotas), 0)
        unica = plan_frances(100_000, Decimal('0.10'), 1)
        self.assertEqual(unica[0].capital_centavos, 100_000)
        self.assertEqual(unica[0].interes_centavos, 797)
        self.assertNotEqual(
            plan_frances(500_000_000, Decimal('0.05'), 24)[0].monto_centavos,
            plan_frances(500_000_000, Decimal('0.10'), 24)[0].monto_centavos,
        )

    def test_rechaza_condiciones_invalidas_o_plan_no_representable(self):
        for capital, tasa, plazo in (
            (0, Decimal('0.1'), 24), (100, Decimal('-0.1'), 24),
            (100, Decimal('NaN'), 24), (100, Decimal('1.01'), 24),
            (100, Decimal(0), 0), (100, Decimal(0), 361),
            (24, Decimal(1), 24), (999_999_999_999 + 1, Decimal(0), 24),
        ):
            with self.subTest(capital=capital, tasa=tasa, plazo=plazo):
                with self.assertRaises(ValueError):
                    plan_frances(capital, tasa, plazo)
