from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP, localcontext


@dataclass(frozen=True)
class CuotaFrancesa:
    capital_centavos: int
    interes_centavos: int

    @property
    def monto_centavos(self):
        return self.capital_centavos + self.interes_centavos


def plan_frances(capital_centavos: int, tasa_anual: Decimal, plazo: int) -> list[CuotaFrancesa]:
    if type(plazo) is not int or not 1 <= plazo <= 360:
        raise ValueError('El plazo debe estar entre 1 y 360 cuotas.')
    if type(capital_centavos) is not int or not plazo <= capital_centavos <= 999_999_999_999:
        raise ValueError('El capital debe permitir al menos un centavo por cuota y no superar el límite.')
    if not tasa_anual.is_finite() or not Decimal(0) <= tasa_anual <= Decimal(1):
        raise ValueError('La tasa anual efectiva debe estar entre 0 y 100 %.')

    with localcontext() as context:
        context.prec = 40
        mensual = ((1 + tasa_anual).ln() / 12).exp() - 1
        saldo = capital_centavos
        cuota = (
            Decimal(capital_centavos) * mensual / (1 - (1 + mensual) ** -plazo)
            if mensual else Decimal(capital_centavos) / plazo
        ).quantize(Decimal(1), rounding=ROUND_HALF_UP)
        resultado = []
        for numero in range(1, plazo + 1):
            interes = int((saldo * mensual).quantize(Decimal(1), rounding=ROUND_HALF_UP))
            capital = saldo if numero == plazo else int(cuota) - interes
            if capital <= 0 or (numero < plazo and capital >= saldo):
                raise ValueError('El capital y el plazo no permiten un plan válido al redondear en centavos.')
            resultado.append(CuotaFrancesa(capital, interes))
            saldo -= capital
        return resultado


def importe_precancelacion(cuota_centavos: int, tasa_anual: Decimal, cuotas_pendientes: int) -> int:
    if type(cuota_centavos) is not int or cuota_centavos <= 0:
        raise ValueError('La cuota actual debe tener un importe positivo.')
    if not tasa_anual.is_finite() or not Decimal(0) <= tasa_anual <= Decimal(1):
        raise ValueError('La tasa anual efectiva debe estar entre 0 y 100 %.')
    if type(cuotas_pendientes) is not int or not 1 <= cuotas_pendientes <= 360:
        raise ValueError('Debe haber entre 1 y 360 cuotas futuras pendientes.')
    with localcontext() as context:
        context.prec = 40
        factor = (-(1 + tasa_anual).ln() * Decimal(cuotas_pendientes) / 12).exp()
        return int((Decimal(cuota_centavos) * factor).quantize(Decimal(1), rounding=ROUND_HALF_UP))
