import unittest

from app.routes.icc import extraer_variaciones


def fila_mensual(**cambios):
    return {
        'indicador': 'ICC', 'codigo_apertura': '0', 'clasificador': 'ICC 93',
        'nivel': 'Nivel general', 'region': 'GBA', 'tipo_de_indicador': 'v_m',
        'unidad_de_medida': 'Porcentaje', 'periodo': '202604', 'anio': 2026,
        'mes': 4, 'valor': 3.9, 'observaciones': None,
        **cambios,
    }


class ConsultaICCTest(unittest.TestCase):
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
        self.assertEqual(extraer_variaciones(filas, 2026), [
            {'periodo': '2026-05', 'variacionPct': -0.1, 'estado': 'provisorio', 'observaciones': '* Dato provisorio'},
            {'periodo': '2026-04', 'variacionPct': 3.9, 'estado': 'sin_marca', 'observaciones': None},
        ])

    def test_rechaza_filas_inconsistentes(self):
        for filas in ([fila_mensual(), fila_mensual(valor=7)], [fila_mensual(mes=5)], [fila_mensual(valor=1e308)]):
            with self.assertRaises(ValueError):
                extraer_variaciones(filas, 2026)
