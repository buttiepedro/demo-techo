// Formateo es-AR y utilidades de fechas/períodos

const ARS = new Intl.NumberFormat('es-AR', {
  style: 'currency',
  currency: 'ARS',
  maximumFractionDigits: 0,
})

export const fmtMoney = (n: number) => ARS.format(Math.round(n))

export const fmtMoneyShort = (n: number) => {
  const abs = Math.abs(n)
  if (abs >= 1_000_000) return `$${(n / 1_000_000).toFixed(1)}M`
  if (abs >= 1_000) return `$${Math.round(n / 1_000)}k`
  return `$${Math.round(n)}`
}

export const fmtPct = (n: number, d = 2) => `${(n * 100).toFixed(d)}%`

export const fmtDate = (iso: string) =>
  new Date(iso + 'T00:00:00').toLocaleDateString('es-AR', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  })

export const fmtPeriodo = (p: string) => {
  const [y, m] = p.split('-').map(Number)
  const d = new Date(y, m - 1, 1)
  return d
    .toLocaleDateString('es-AR', { month: 'long', year: 'numeric' })
    .replace(/^\w/, (c) => c.toUpperCase())
}

// ---- fechas ----
const pad = (n: number) => String(n).padStart(2, '0')

export function addMonthsISO(iso: string, m: number): string {
  const [y, mo, d] = iso.split('-').map(Number)
  const date = new Date(y, mo - 1 + m, 1)
  const lastDay = new Date(date.getFullYear(), date.getMonth() + 1, 0).getDate()
  date.setDate(Math.min(d, lastDay))
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

export function addDiasISO(iso: string, d: number): string {
  const [y, mo, day] = iso.split('-').map(Number)
  const date = new Date(y, mo - 1, day + d)
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

export function addMonthsPeriodo(periodo: string, m: number): string {
  const [y, mo] = periodo.split('-').map(Number)
  const date = new Date(y, mo - 1 + m, 1)
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}`
}

export const periodoDe = (iso: string) => iso.slice(0, 7)

export function diffDias(desdeISO: string, hastaISO: string): number {
  const a = new Date(desdeISO + 'T00:00:00').getTime()
  const b = new Date(hastaISO + 'T00:00:00').getTime()
  return Math.round((b - a) / 86_400_000)
}
