# Central de Deudores · Demo de gestión de cobros

Demo de un sistema de **gestión de microcréditos para vivienda indexados por ICC**
(estilo UVA, pero con el Índice del Costo de la Construcción), pensado como
**"gestión de pagos" que se vincula con Odoo** para la facturación y la contabilidad.

> Datos sintéticos en memoria. No persiste: el botón **Reiniciar demo** vuelve al estado inicial.

## Cómo correrla

```bash
pnpm install
pnpm dev      # http://localhost:5173
```

`pnpm build` genera la versión de producción en `dist/`.

## Qué muestra

| Pantalla | Qué resuelve |
|---|---|
| **Dashboard** | Estado de cartera, KPIs de cobrabilidad del mes, alertas de mora. |
| **Índices ICC** ⭐ | Cargás el ICC del mes en un solo lugar y **toda la cartera se recalcula sola**. Maneja el desfasaje provisorio→definitivo. |
| **Simulador** | Origina un crédito: cuota por sistema francés + plan de pagos indexado. |
| **Familias** | Seguimiento individual; **carga de pagos parciales "de a puchitos"** en tanda. ⭐ |
| **Integración Odoo** | Simula la vinculación: cada cuota → factura, cada pago → `account.payment` + asiento conciliado. |

## El motor financiero

- **Financiado** = monto total − adelanto (25%, en 1 a 6 cuotas).
- **1ª cuota** por sistema francés: `P · i(1+i)ⁿ / ((1+i)ⁿ−1)`, tasa anual configurable (10%).
- **Indexación**: `Cuota(n) = Cuota(n−1) × (1 + ICC)`, con 2 meses de desfasaje
  (la cuota de junio usa el ICC de abril).
- Todo es función pura: ante cualquier cambio de ICC o de pagos, el plan se recalcula.

Lógica en [`src/domain/finance.ts`](src/domain/finance.ts). Vinculación con Odoo en
[`src/domain/odoo.ts`](src/domain/odoo.ts).

## Stack

Vite · React · TypeScript · Tailwind v4 · Zustand · Recharts · React Router.

## Mapeo de requerimientos (PDF)

Cubre los puntos críticos del relevamiento: RF‑01..05 (originación), RF‑09..12
(motor de indexación), RF‑16..20 (cobranza y pagos parciales), RF‑25/28 (mora y
alertas), RF‑33..36 (tableros y seguimiento), más la integración contable con Odoo.
