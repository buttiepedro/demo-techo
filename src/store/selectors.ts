import { useMemo } from 'react'
import { useStore } from './useStore'
import { generarPlan, indicesPorPeriodo, kpisCartera } from '../domain/finance'
import type { PlanCredito } from '../domain/types'

export function usePlanes(): PlanCredito[] {
  const creditos = useStore((s) => s.creditos)
  const indices = useStore((s) => s.indices)
  return useMemo(() => {
    const map = indicesPorPeriodo(indices)
    return creditos.map((c) => generarPlan(c, map))
  }, [creditos, indices])
}

export function usePlan(id: string | undefined): PlanCredito | null {
  const planes = usePlanes()
  if (!id) return null
  return planes.find((p) => p.credito.id === id) ?? null
}

export function useKpis() {
  const planes = usePlanes()
  return useMemo(() => kpisCartera(planes), [planes])
}
