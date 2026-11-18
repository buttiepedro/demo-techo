import { create } from 'zustand'
import type { Credito, IndiceICC, MedioPago, Pago, NotaFamilia } from '../domain/types'
import { seedCreditos, seedIndices } from '../domain/seed'
import { generarPlan, indicesPorPeriodo, HOY } from '../domain/finance'

export interface NuevoPago {
  monto: number
  fecha: string
  medio: MedioPago
  nota?: string
  comprobanteUrl?: string
  cargadoPor?: string
}

export interface NuevoCredito {
  familia: string
  telefono?: string
  barrio?: string
  modeloVivienda: string
  montoTotal: number
  adelantoPct: number
  adelantoCuotas: number
  plazoCuotas: number
  tasaAnual: number
  diaVencimiento?: 5 | 10 | 20
  ejecutivoAsignado?: string
  vencimientoAdelanto: string
  vencimientoPrimeraCuota: string
  scoringTIRR?: number
}

interface StoreState {
  indices: IndiceICC[]
  creditos: Credito[]
  ultimoIndiceTocado: string | null

  cargarICC: (periodo: string, valor: number, definitivo: boolean) => void
  /** Imputación estricta por FIFO según normativa: salda la cuota más vieja primero */
  registrarCobroFIFO: (creditoId: string, cobros: NuevoPago[]) => { pagosAplicados: number; totalMonto: number }
  /** Bitácora / Notas de seguimiento de cobranza */
  agregarNotaFamilia: (creditoId: string, texto: string, autor: string) => void
  eliminarNotaFamilia: (creditoId: string, notaId: string) => void
  crearCredito: (input: NuevoCredito) => string
}

function nuevoId(prefix: string): string {
  return `${prefix}-${Date.now().toString(36)}${Math.floor(Math.random() * 1e4).toString(36)}`
}

const indicesIniciales = seedIndices()

export const useStore = create<StoreState>((set, get) => ({
  indices: indicesIniciales,
  creditos: seedCreditos(indicesIniciales),
  ultimoIndiceTocado: null,

  cargarICC: (periodo, valor, definitivo) =>
    set((state) => {
      const existe = state.indices.some((i) => i.periodo === periodo)
      const indices = existe
        ? state.indices.map((i) => (i.periodo === periodo ? { ...i, valor, definitivo } : i))
        : [...state.indices, { periodo, valor, definitivo }]
      indices.sort((a, b) => a.periodo.localeCompare(b.periodo))
      return { indices, ultimoIndiceTocado: periodo }
    }),

  registrarCobroFIFO: (creditoId, cobros) => {
    const state = get()
    const credito = state.creditos.find((c) => c.id === creditoId)
    if (!credito) return { pagosAplicados: 0, totalMonto: 0 }

    const map = indicesPorPeriodo(state.indices)
    let plan = generarPlan(credito, map, HOY)

    const nuevosPagos: Pago[] = []
    let totalMonto = 0

    for (const cobro of cobros) {
      let remanente = cobro.monto
      totalMonto += cobro.monto

      // Repartir el monto en cascada sobre las cuotas impagas en orden cronológico (FIFO)
      for (const linea of plan.lineas) {
        if (remanente <= 0) break
        if (linea.saldo <= 1) continue // ya pagada

        const aImputar = Math.min(remanente, linea.saldo)
        nuevosPagos.push({
          id: nuevoId(`${credito.id}-pg`),
          fecha: cobro.fecha,
          monto: aImputar,
          medio: cobro.medio,
          cuotaRef: linea.ref,
          nota: cobro.nota,
          comprobanteUrl: cobro.comprobanteUrl,
          cargadoPor: cobro.cargadoPor,
        })

        remanente -= aImputar
        linea.saldo -= aImputar
        linea.pagado += aImputar
      }

      // Si aún sobra plata (adelanto extraordinario de cuotas futuras)
      if (remanente > 0 && plan.lineas.length > 0) {
        const ultima = plan.lineas[plan.lineas.length - 1]
        nuevosPagos.push({
          id: nuevoId(`${credito.id}-pg`),
          fecha: cobro.fecha,
          monto: remanente,
          medio: cobro.medio,
          cuotaRef: ultima.ref,
          nota: `${cobro.nota ? cobro.nota + ' - ' : ''}Excedente a cuenta`,
          comprobanteUrl: cobro.comprobanteUrl,
          cargadoPor: cobro.cargadoPor,
        })
      }
    }

    set((state) => ({
      creditos: state.creditos.map((c) =>
        c.id === creditoId ? { ...c, pagos: [...c.pagos, ...nuevosPagos] } : c,
      ),
    }))

    return { pagosAplicados: nuevosPagos.length, totalMonto }
  },

  agregarNotaFamilia: (creditoId, texto, autor) => {
    const ahora = new Date()
    const fechaHora = `${HOY} ${ahora.toTimeString().slice(0, 5)}`
    const nuevaNota: NotaFamilia = {
      id: nuevoId('nota'),
      fecha: fechaHora,
      texto,
      autor,
    }

    set((state) => ({
      creditos: state.creditos.map((c) =>
        c.id === creditoId
          ? { ...c, notas: [nuevaNota, ...(c.notas || [])] }
          : c,
      ),
    }))
  },

  eliminarNotaFamilia: (creditoId, notaId) => {
    set((state) => ({
      creditos: state.creditos.map((c) =>
        c.id === creditoId
          ? { ...c, notas: (c.notas || []).filter((n) => n.id !== notaId) }
          : c,
      ),
    }))
  },

  crearCredito: (input) => {
    const id = nuevoId('cr')
    set((state) => ({
      creditos: [
        ...state.creditos,
        {
          id,
          familia: input.familia,
          telefono: input.telefono,
          barrio: input.barrio,
          modeloVivienda: input.modeloVivienda,
          montoTotal: input.montoTotal,
          adelantoPct: input.adelantoPct,
          adelantoCuotas: input.adelantoCuotas,
          plazoCuotas: input.plazoCuotas,
          tasaAnual: input.tasaAnual,
          diaVencimiento: input.diaVencimiento || 10,
          ejecutivoAsignado: input.ejecutivoAsignado || 'Rodrigo (Ejecutivo)',
          vencimientoAdelanto: input.vencimientoAdelanto,
          vencimientoPrimeraCuota: input.vencimientoPrimeraCuota,
          scoringTIRR: input.scoringTIRR,
          pagos: [],
          notas: [],
        },
      ],
    }))
    return id
  },
}))
