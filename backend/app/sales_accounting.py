from decimal import Decimal, InvalidOperation

from app.odoo import ErrorOdoo


UBICACIONES = ('Buenos Aires', 'Posadas')


def crear_nota_debito(odoo, factura_id, diario_id, fecha, referencia):
    wizard = odoo.call('account.debit.note', 'create', {'vals_list': [{
        'move_ids': [[6, 0, [factura_id]]], 'journal_id': diario_id,
        'date': fecha, 'reason': referencia, 'copy_lines': False,
    }]})
    if not isinstance(wizard, list) or len(wizard) != 1 or type(wizard[0]) is not int:
        raise ErrorOdoo('Odoo no devolvió el asistente de la nota de débito.', incierto=True)
    odoo.call('account.debit.note', 'create_debit', {'ids': wizard})


def crear_nota_credito(odoo, factura_id, diario_id, compania_id, fecha, referencia):
    wizard = odoo.call('account.move.reversal', 'create', {'vals_list': [{
        'move_ids': [[6, 0, [factura_id]]], 'journal_id': diario_id,
        'company_id': compania_id, 'date': fecha, 'reason': referencia,
    }]})
    if not isinstance(wizard, list) or len(wizard) != 1 or type(wizard[0]) is not int:
        raise ErrorOdoo('Odoo no devolvió el asistente de la nota de crédito.', incierto=True)
    odoo.call('account.move.reversal', 'refund_moves', {'ids': wizard})


def configuracion_contable(odoo, ubicacion, compania_id):
    from app.sales_confirmation import unico

    if ubicacion not in UBICACIONES:
        raise ErrorOdoo('La cotización no tiene una ubicación válida. Requiere revisión.')
    planes = {}
    for nombre in ('Ubicación', 'Centro de costo'):
        plan = unico(odoo.search_read('account.analytic.plan', [['name', '=', nombre]],
                                     ['name'], limit=2),
                     f'No se encontró un único plan analítico {nombre}.')
        planes[nombre] = plan['id']

    analiticas = {}
    for nombre, plan in ((ubicacion, 'Ubicación'), ('MNS', 'Centro de costo')):
        cuenta = unico(odoo.search_read('account.analytic.account', [
            ['name', '=', nombre], ['root_plan_id', '=', planes[plan]],
            ['company_id', 'in', [False, compania_id]], ['active', '=', True],
        ], ['name', 'root_plan_id', 'company_id'], limit=2),
            f'No se encontró una única cuenta analítica {nombre} para la compañía.')
        analiticas[plan] = cuenta['id']

    cuentas = {}
    for nombre, codigo in (('capitalId', '4.1.1.01.020'), ('carteraId', '1.1.5.05.010')):
        cuenta = unico(odoo.search_read('account.account', [
            ['code', '=', codigo], ['company_ids', 'in', [compania_id]], ['active', '=', True],
        ], ['code', 'account_type'], limit=2),
            f'No se encontró una única cuenta {codigo} activa para la compañía.')
        tipo = cuenta.get('account_type')
        if (nombre == 'capitalId' and tipo not in ('income', 'income_other')) or (
            nombre == 'carteraId' and tipo != 'asset_receivable'
        ):
            raise ErrorOdoo(f'La cuenta {codigo} no tiene el tipo contable esperado.')
        cuentas[nombre] = cuenta['id']
    return {
        'ubicacion': ubicacion, 'ubicacionId': analiticas['Ubicación'],
        'planUbicacionId': planes['Ubicación'], 'centroId': analiticas['Centro de costo'],
        'planCentroId': planes['Centro de costo'], **cuentas,
    }


def distribucion_analitica(odoo, distribucion, config, completar=False):
    from app.sales_confirmation import relacion

    if distribucion is False or distribucion is None:
        distribucion = {}
    if not isinstance(distribucion, dict):
        raise ErrorOdoo('La distribución analítica de la factura es inválida.')
    ids = set()
    parsed = []
    try:
        for clave, valor in distribucion.items():
            partes = clave.split(',')
            if not partes or any(not p.isdecimal() or int(p) < 1 for p in partes):
                raise ValueError()
            cuentas = [int(p) for p in partes]
            porcentaje = Decimal(str(valor))
            if len(set(cuentas)) != len(cuentas) or not porcentaje.is_finite() or porcentaje <= 0:
                raise ValueError()
            ids.update(cuentas)
            parsed.append((cuentas, porcentaje))
    except (AttributeError, ValueError, InvalidOperation):
        raise ErrorOdoo('La distribución analítica de la factura es inválida.')
    cuentas = odoo.search_read('account.analytic.account', [['id', 'in', sorted(ids)]],
                                ['root_plan_id'], limit=len(ids) + 1) if ids else []
    if {c['id'] for c in cuentas} != ids:
        raise ErrorOdoo('La factura contiene cuentas analíticas que no se pueden verificar.')
    planes = {c['id']: relacion(c['root_plan_id']) for c in cuentas}
    resultado = dict(distribucion)
    for plan, elegida in ((config['planUbicacionId'], config['ubicacionId']),
                          (config['planCentroId'], config['centroId'])):
        otras = sum((porcentaje for grupo, porcentaje in parsed
                     if any(planes[c] == plan and c != elegida for c in grupo)), Decimal(0))
        total = sum((porcentaje for grupo, porcentaje in parsed if elegida in grupo), Decimal(0))
        if otras or total not in (0, 100):
            raise ErrorOdoo('La factura contiene una ubicación o centro de costo incompatible. Requiere revisión.')
        if not total:
            if not completar:
                raise ErrorOdoo('La factura no tiene la ubicación y el centro de costo MNS completos.')
            resultado[str(elegida)] = 100
    return resultado


def lineas_factura(odoo, factura_id, config, cuentas_permitidas, completar=False, cuenta_forzada=None):
    from app.sales_confirmation import relacion

    lineas = odoo.search_read('account.move.line', [
        ['move_id', '=', factura_id], ['display_type', '=', 'product'],
    ], ['account_id', 'analytic_distribution'], limit=100)
    if not lineas or len(lineas) == 100:
        raise ErrorOdoo('No se pudieron verificar todas las líneas contables de la factura.')
    cambios = []
    for linea in lineas:
        cuenta_actual = relacion(linea.get('account_id'))
        if cuenta_forzada is not None and cuenta_forzada not in cuentas_permitidas:
            raise ErrorOdoo('La cuenta contable forzada no está entre las cuentas aprobadas.')
        if cuenta_actual not in cuentas_permitidas and cuenta_forzada is None:
            raise ErrorOdoo('Una línea de la factura usa una cuenta contable distinta de la aprobada.')
        distribucion = distribucion_analitica(
            odoo, linea.get('analytic_distribution'), config, completar=completar,
        )
        if completar:
            valores = {'analytic_distribution': distribucion}
            if cuenta_forzada is not None:
                valores['account_id'] = cuenta_forzada
            cambios.append([1, linea['id'], valores])
    return cambios
