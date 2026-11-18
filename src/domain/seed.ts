import type { Credito, IndiceICC, MedioPago, Pago } from './types'
import { generarPlan, indicesPorPeriodo, HOY } from './finance'
import { addDiasISO, diffDias } from '../lib/format'

const SERIE_ICC: Array<[string, number, boolean]> = [
  ['2024-08', 0.042, true],
  ['2024-09', 0.039, true],
  ['2024-10', 0.041, true],
  ['2024-11', 0.035, true],
  ['2024-12', 0.033, true],
  ['2025-01', 0.037, true],
  ['2025-02', 0.031, true],
  ['2025-03', 0.034, true],
  ['2025-04', 0.029, true],
  ['2025-05', 0.028, true],
  ['2025-06', 0.026, true],
  ['2025-07', 0.027, true],
  ['2025-08', 0.024, true],
  ['2025-09', 0.025, true],
  ['2025-10', 0.022, true],
  ['2025-11', 0.023, true],
  ['2025-12', 0.026, true],
  ['2026-01', 0.030, true],
  ['2026-02', 0.025, true],
  ['2026-03', 0.022, true],
  ['2026-04', 0.020, false],
]

export function seedIndices(): IndiceICC[] {
  return SERIE_ICC.map(([periodo, valor, definitivo]) => ({ periodo, valor, definitivo }))
}

type Comportamiento = 'al_dia' | 'mora' | 'puchitos' | 'adelanto' | 'finalizado'

interface Spec {
  id: string
  familia: string
  telefono: string
  barrio: string
  ejecutivoAsignado: string
  diaVencimiento: 5 | 10 | 20
  modeloVivienda: string
  montoTotal: number
  adelantoPct: number
  adelantoCuotas: number
  plazoCuotas: number
  vencimientoAdelanto: string
  vencimientoPrimeraCuota: string
  scoringTIRR: number
  comportamiento: Comportamiento
}

const SPECS: Spec[] = [
  { id: 'cr-01', familia: 'Familia González', telefono: '+54 11 4059-2811', barrio: 'Barrio San Cayetano', ejecutivoAsignado: 'Rodrigo (Ejecutivo)', diaVencimiento: 10, modeloVivienda: 'Módulo 48m²', montoTotal: 9_500_000, adelantoPct: 0.25, adelantoCuotas: 3, plazoCuotas: 24, vencimientoAdelanto: '2024-11-10', vencimientoPrimeraCuota: '2025-04-10', scoringTIRR: 78, comportamiento: 'al_dia' },
  { id: 'cr-02', familia: 'Familia Ramírez', telefono: '+54 11 3822-9014', barrio: 'La Esperanza', ejecutivoAsignado: 'Julieta (Ejecutiva)', diaVencimiento: 5, modeloVivienda: 'Módulo 36m²', montoTotal: 6_200_000, adelantoPct: 0.25, adelantoCuotas: 1, plazoCuotas: 18, vencimientoAdelanto: '2025-05-05', vencimientoPrimeraCuota: '2025-07-05', scoringTIRR: 71, comportamiento: 'al_dia' },
  { id: 'cr-03', familia: 'Familia Sosa', telefono: '+54 11 5911-3044', barrio: 'Los Pinos', ejecutivoAsignado: 'Rodrigo (Ejecutivo)', diaVencimiento: 20, modeloVivienda: 'Vivienda 60m²', montoTotal: 13_800_000, adelantoPct: 0.25, adelantoCuotas: 6, plazoCuotas: 24, vencimientoAdelanto: '2024-08-20', vencimientoPrimeraCuota: '2025-03-20', scoringTIRR: 54, comportamiento: 'mora' },
  { id: 'cr-04', familia: 'Familia Quiroga', telefono: '+54 11 6720-4100', barrio: 'San Martín', ejecutivoAsignado: 'Julieta (Ejecutiva)', diaVencimiento: 10, modeloVivienda: 'Módulo 48m²', montoTotal: 10_100_000, adelantoPct: 0.25, adelantoCuotas: 3, plazoCuotas: 24, vencimientoAdelanto: '2025-04-10', vencimientoPrimeraCuota: '2025-09-10', scoringTIRR: 66, comportamiento: 'puchitos' },
  { id: 'cr-05', familia: 'Familia Mamani', telefono: '+54 11 2290-7811', barrio: 'Villa Jardín', ejecutivoAsignado: 'Rodrigo (Ejecutivo)', diaVencimiento: 5, modeloVivienda: 'Módulo 42m²', montoTotal: 7_800_000, adelantoPct: 0.25, adelantoCuotas: 5, plazoCuotas: 20, vencimientoAdelanto: '2026-02-05', vencimientoPrimeraCuota: '2026-08-05', scoringTIRR: 69, comportamiento: 'adelanto' },
  { id: 'cr-06', familia: 'Familia Figueroa', telefono: '+54 11 8841-0023', barrio: '2 de Abril', ejecutivoAsignado: 'Julieta (Ejecutiva)', diaVencimiento: 20, modeloVivienda: 'Ampliación 30m²', montoTotal: 5_400_000, adelantoPct: 0.30, adelantoCuotas: 1, plazoCuotas: 12, vencimientoAdelanto: '2025-06-20', vencimientoPrimeraCuota: '2025-08-20', scoringTIRR: 82, comportamiento: 'al_dia' },
  { id: 'cr-07', familia: 'Familia Acosta', telefono: '+54 11 3340-9912', barrio: 'La Loma', ejecutivoAsignado: 'Rodrigo (Ejecutivo)', diaVencimiento: 10, modeloVivienda: 'Vivienda 60m²', montoTotal: 15_500_000, adelantoPct: 0.25, adelantoCuotas: 4, plazoCuotas: 24, vencimientoAdelanto: '2024-09-10', vencimientoPrimeraCuota: '2025-02-10', scoringTIRR: 75, comportamiento: 'al_dia' },
  { id: 'cr-08', familia: 'Familia Benítez', telefono: '+54 11 6100-3345', barrio: 'Los Ceibos', ejecutivoAsignado: 'Julieta (Ejecutiva)', diaVencimiento: 5, modeloVivienda: 'Módulo 36m²', montoTotal: 6_000_000, adelantoPct: 0.25, adelantoCuotas: 2, plazoCuotas: 18, vencimientoAdelanto: '2025-03-05', vencimientoPrimeraCuota: '2025-05-05', scoringTIRR: 58, comportamiento: 'mora' },
  { id: 'cr-09', familia: 'Familia Luna', telefono: '+54 11 4409-1229', barrio: 'Barrio Mitre', ejecutivoAsignado: 'Rodrigo (Ejecutivo)', diaVencimiento: 10, modeloVivienda: 'Ampliación 24m²', montoTotal: 5_200_000, adelantoPct: 0.25, adelantoCuotas: 1, plazoCuotas: 12, vencimientoAdelanto: '2024-07-10', vencimientoPrimeraCuota: '2024-08-10', scoringTIRR: 80, comportamiento: 'finalizado' },
  { id: 'cr-10', familia: 'Familia Vera', telefono: '+54 11 7721-0094', barrio: 'El Triángulo', ejecutivoAsignado: 'Julieta (Ejecutiva)', diaVencimiento: 20, modeloVivienda: 'Módulo 42m²', montoTotal: 8_300_000, adelantoPct: 0.25, adelantoCuotas: 2, plazoCuotas: 20, vencimientoAdelanto: '2025-04-20', vencimientoPrimeraCuota: '2025-06-20', scoringTIRR: 73, comportamiento: 'al_dia' },
  { id: 'cr-11', familia: 'Familia Cardozo', telefono: '+54 11 9901-4412', barrio: 'Barrio Luján', ejecutivoAsignado: 'Rodrigo (Ejecutivo)', diaVencimiento: 10, modeloVivienda: 'Vivienda 54m²', montoTotal: 11_200_000, adelantoPct: 0.25, adelantoCuotas: 3, plazoCuotas: 24, vencimientoAdelanto: '2025-06-10', vencimientoPrimeraCuota: '2025-11-10', scoringTIRR: 64, comportamiento: 'puchitos' },
  { id: 'cr-12', familia: 'Familia Ojeda', telefono: '+54 11 5012-7788', barrio: 'San Roque', ejecutivoAsignado: 'Julieta (Ejecutiva)', diaVencimiento: 5, modeloVivienda: 'Módulo 36m²', montoTotal: 6_600_000, adelantoPct: 0.25, adelantoCuotas: 1, plazoCuotas: 18, vencimientoAdelanto: '2025-01-05', vencimientoPrimeraCuota: '2025-03-05', scoringTIRR: 70, comportamiento: 'al_dia' },
  { id: 'cr-13', familia: 'Familia Maidana', telefono: '+54 11 3199-6621', barrio: 'Nuevo Amanecer', ejecutivoAsignado: 'Rodrigo (Ejecutivo)', diaVencimiento: 20, modeloVivienda: 'Módulo 48m²', montoTotal: 10_500_000, adelantoPct: 0.25, adelantoCuotas: 5, plazoCuotas: 24, vencimientoAdelanto: '2026-03-20', vencimientoPrimeraCuota: '2026-09-20', scoringTIRR: 67, comportamiento: 'adelanto' },
]

function specToCredito(s: Spec): Credito {
  return {
    id: s.id,
    familia: s.familia,
    telefono: s.telefono,
    barrio: s.barrio,
    ejecutivoAsignado: s.ejecutivoAsignado,
    diaVencimiento: s.diaVencimiento,
    modeloVivienda: s.modeloVivienda,
    montoTotal: s.montoTotal,
    adelantoPct: s.adelantoPct,
    adelantoCuotas: s.adelantoCuotas,
    plazoCuotas: s.plazoCuotas,
    tasaAnual: 0.10,
    vencimientoAdelanto: s.vencimientoAdelanto,
    vencimientoPrimeraCuota: s.vencimientoPrimeraCuota,
    scoringTIRR: s.scoringTIRR,
    pagos: [],
  }
}

const MEDIOS: MedioPago[] = ['transferencia', 'efectivo', 'mercadopago']

function generarPagos(c: Credito, indices: IndiceICC[], comportamiento: Comportamiento): Pago[] {
  const map = indicesPorPeriodo(indices)
  const lineas = generarPlan(c, map, HOY).lineas
  const pagos: Pago[] = []
  let seq = 1
  const mk = (ref: string, monto: number, fecha: string, medio: MedioPago = 'transferencia', nota?: string) => {
    pagos.push({
      id: `${c.id}-p${seq++}`,
      fecha,
      monto: Math.round(monto),
      medio,
      cuotaRef: ref,
      nota,
      cargadoPor: c.ejecutivoAsignado,
    })
  }
  const vencidas = lineas.filter((l) => diffDias(l.vencimiento, HOY) >= 0)
  const medioDe = (n: number) => MEDIOS[n % MEDIOS.length]

  switch (comportamiento) {
    case 'finalizado':
      lineas.forEach((l, i) => mk(l.ref, l.monto, l.vencimiento, medioDe(i)))
      break

    case 'al_dia':
      vencidas.forEach((l, i) => mk(l.ref, l.monto, l.vencimiento, medioDe(i)))
      break

    case 'puchitos': {
      const ultima = vencidas.at(-1)
      vencidas.forEach((l, i) => {
        if (l === ultima) {
          mk(l.ref, l.monto * 0.30, addDiasISO(l.vencimiento, 1), 'efectivo', 'Pago parcial 1/3')
          mk(l.ref, l.monto * 0.22, addDiasISO(l.vencimiento, 9), 'mercadopago', 'Pago parcial 2/3')
          mk(l.ref, l.monto * 0.18, addDiasISO(l.vencimiento, 16), 'efectivo', 'Pago parcial 3/3')
        } else {
          mk(l.ref, l.monto, l.vencimiento, medioDe(i))
        }
      })
      break
    }

    case 'mora': {
      const corte = vencidas.slice(0, Math.max(0, vencidas.length - 3))
      corte.forEach((l, i) => mk(l.ref, l.monto, l.vencimiento, medioDe(i)))
      break
    }

    case 'adelanto': {
      const adel = lineas.filter((l) => l.tipo === 'adelanto')
      const pagas = adel.filter((l) => diffDias(l.vencimiento, HOY) >= 0)
      pagas.forEach((l, i) => mk(l.ref, l.monto, l.vencimiento, medioDe(i)))
      break
    }
  }
  return pagos
}

export function seedCreditos(indices: IndiceICC[]): Credito[] {
  return SPECS.map((s) => {
    const credito = specToCredito(s)
    credito.pagos = generarPagos(credito, indices, s.comportamiento)
    return credito
  })
}
