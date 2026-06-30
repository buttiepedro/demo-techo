import { create } from 'zustand'
import type { Credito, IndiceICC, MedioPago, Pago } from '../domain/types'
import { seedCreditos, seedIndices } from '../domain/seed'

export interface NuevoPago {
  cuotaRef: string
  monto: number
  fecha: string
  medio: MedioPago
  nota?: string
}

export interface NuevoCredito {
  familia: string
  modeloVivienda: string
  montoTotal: number
  adelantoPct: number
  adelantoCuotas: number
  plazoCuotas: number
  tasaAnual: number
  vencimientoAdelanto: string
  vencimientoPrimeraCuota: string
  scoringTIRR?: number
}

interface StoreState {
  indices: IndiceICC[]
  creditos: Credito[]
  // marca el último período de ICC tocado, para resaltar el recálculo
  ultimoIndiceTocado: string | null

  cargarICC: (periodo: string, valor: number, definitivo: boolean) => void
  registrarPagos: (creditoId: string, pagos: NuevoPago[]) => void
  crearCredito: (input: NuevoCredito) => string
  resetDemo: () => void
}

function nuevoId(prefix: string): string {
  return `${prefix}-${Date.now().toString(36)}${Math.floor(Math.random() * 1e4).toString(36)}`
}

const indicesIniciales = seedIndices()

export const useStore = create<StoreState>((set) => ({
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

  registrarPagos: (creditoId, nuevos) =>
    set((state) => ({
      creditos: state.creditos.map((c) => {
        if (c.id !== creditoId) return c
        const pagos: Pago[] = nuevos.map((p, i) => ({
          id: nuevoId(`${c.id}-pg`) + i,
          fecha: p.fecha,
          monto: p.monto,
          medio: p.medio,
          cuotaRef: p.cuotaRef,
          nota: p.nota,
        }))
        return { ...c, pagos: [...c.pagos, ...pagos] }
      }),
    })),

  crearCredito: (input) => {
    const id = nuevoId('cr')
    set((state) => ({
      creditos: [
        ...state.creditos,
        {
          id,
          familia: input.familia,
          modeloVivienda: input.modeloVivienda,
          montoTotal: input.montoTotal,
          adelantoPct: input.adelantoPct,
          adelantoCuotas: input.adelantoCuotas,
          plazoCuotas: input.plazoCuotas,
          tasaAnual: input.tasaAnual,
          vencimientoAdelanto: input.vencimientoAdelanto,
          vencimientoPrimeraCuota: input.vencimientoPrimeraCuota,
          scoringTIRR: input.scoringTIRR,
          pagos: [],
        },
      ],
    }))
    return id
  },

  resetDemo: () => {
    const idx = seedIndices()
    set({ indices: idx, creditos: seedCreditos(idx), ultimoIndiceTocado: null })
  },
}))
