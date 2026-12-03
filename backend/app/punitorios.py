from collections import defaultdict
from datetime import timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select

from app.collections import (
    ActivacionPunitorio, Cobro, CuotaCobranza, DecisionPunitorio, ImputacionCobro,
    ImputacionPunitorio, fecha_operativa,
)
from app.models import db


class ErrorPunitorio(ValueError):
    pass


def fecha_utc(instante):
    return fecha_operativa(instante if instante.tzinfo else instante.replace(tzinfo=timezone.utc))


def calcular_punitorios(credito, hoy):
    cuotas = {cuota.id: cuota for cuota in credito.cuotas}
    if not cuotas:
        return {}
    decisiones = db.session.execute(
        select(DecisionPunitorio, ActivacionPunitorio)
        .join(CuotaCobranza, DecisionPunitorio.cuota_id == CuotaCobranza.id)
        .outerjoin(ActivacionPunitorio, ActivacionPunitorio.decision_id == DecisionPunitorio.id)
        .where(CuotaCobranza.credito_id == credito.id)
        .order_by(DecisionPunitorio.id)
    ).all()
    por_cuota = defaultdict(list)
    for decision, activacion in decisiones:
        if cuotas[decision.cuota_id].ref.startswith('A-'):
            continue
        por_cuota[decision.cuota_id].append((decision, activacion))
    if not por_cuota:
        return {}

    pagos = defaultdict(list)
    for cuota_id, monto, instante in db.session.execute(
        select(ImputacionCobro.cuota_id, ImputacionCobro.monto_centavos, Cobro.creado_at)
        .join(Cobro, ImputacionCobro.cobro_id == Cobro.id)
        .where(ImputacionCobro.cuota_id.in_(por_cuota))
    ):
        pagos[cuota_id].append((fecha_utc(instante), monto))
    pagados = defaultdict(int)
    for cuota_id, monto in db.session.execute(
        select(ImputacionPunitorio.cuota_id, ImputacionPunitorio.monto_centavos)
        .where(ImputacionPunitorio.cuota_id.in_(por_cuota))
    ):
        pagados[cuota_id] += monto

    resultado = {}
    for cuota_id, eventos in por_cuota.items():
        cuota = cuotas[cuota_id]
        periodos = []
        activa = None
        ultimo_cierre = cuota.vencimiento
        for decision, activacion in eventos:
            fecha = fecha_utc(decision.creado_at)
            if decision.habilitado and activacion is not None:
                activa = (max(cuota.vencimiento + timedelta(days=1), ultimo_cierre + timedelta(days=1)),
                          activacion.tasa_anual_pct)
            elif not decision.habilitado and activa is not None:
                periodos.append((activa[0], fecha, activa[1]))
                ultimo_cierre = max(ultimo_cierre, fecha)
                activa = None
        if activa is not None:
            periodos.append((activa[0], hoy, activa[1]))

        principal_antes_del_historial = cuota.pagado_centavos - sum(monto for _, monto in pagos[cuota_id])
        if principal_antes_del_historial != 0:
            raise ErrorPunitorio(f'No se puede calcular punitorios de {cuota.ref}: el historial de pagos no coincide con el saldo.')
        total = Decimal(0)
        componente = cuota.componente
        sin_icc = componente is not None and componente.numero != 1 and cuota.fijacion_icc is None and cuota.pagado_centavos == 0
        for inicio, fin, tasa in ([] if sin_icc else periodos):
            fin = min(fin, hoy)
            if fin < inicio:
                continue
            anteriores = sum(monto for fecha, monto in pagos[cuota_id] if fecha < inicio)
            saldo = cuota.monto_centavos - anteriores
            cursor = inicio
            for fecha, monto in sorted(pagos[cuota_id]):
                if fecha < inicio or fecha > fin:
                    continue
                dias = (fecha - cursor).days + 1
                if dias > 0:
                    total += Decimal(saldo) * tasa * dias / Decimal(36000)
                    cursor = fecha + timedelta(days=1)
                saldo -= monto
            if cursor <= fin:
                total += Decimal(saldo) * tasa * ((fin - cursor).days + 1) / Decimal(36000)
        generado = int(total.quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        pendiente = generado - pagados[cuota_id]
        if pendiente < 0:
            raise ErrorPunitorio(f'No se puede calcular punitorios de {cuota.ref}: los pagos superan el importe calculado.')
        ultima, ultima_activacion = eventos[-1]
        resultado[cuota_id] = {
            'habilitado': activa is not None,
            'requiereConfirmacion': ultima.habilitado and ultima_activacion is None,
            'generadoCentavos': generado,
            'pagadoCentavos': pagados[cuota_id],
            'saldoCentavos': pendiente,
            'tasaAnualPct': str(activa[1]) if activa else None,
            'esperandoICC': bool(sin_icc and periodos and cuota.vencimiento < hoy),
        }
    return resultado
