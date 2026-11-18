# Central de Deudores · Demo de gestión de cobros

Demo de un sistema de **gestión de microcréditos para vivienda indexados por ICC**
(estilo UVA, pero con el Índice del Costo de la Construcción), pensado como
**"gestión de pagos" que se vincula con Odoo** para la facturación y la contabilidad.

> El **Dashboard**, **Familias** y su historial usan la cartera de PostgreSQL.
> El Simulador, la simulación de Índices ICC y la vista de Odoo usan datos en memoria.
> La consulta del INDEC es independiente de las simulaciones.

## Cómo correrla

```bash
pnpm install
pnpm dev      # http://localhost:5173
```

`pnpm build` genera la versión de producción en `dist/`.

Al recargar una ruta protegida con una sesión guardada, la animación de TECHO
solo se muestra mientras se verifica la sesión. Si la sesión ya está validada,
la navegación entre rutas no muestra la animación.

### Probar cobranzas con Docker

Configurá `POSTGRES_PASSWORD`, `SECRET_KEY` y `JWT_SECRET_KEY` en el `.env` local.
Para una instalación nueva, generá un valor distinto para cada variable con
`python -c "import secrets; print(secrets.token_hex(32))"`. Si ya tenés un
volumen de PostgreSQL, usá su contraseña actual: cambiar la variable no cambia
la contraseña del usuario dentro del volumen.

Para crear las cuentas de prueba en una base vacía, agregá `SEED_DEMO_USERS=1`
al `.env`. No habilites esta opción fuera del entorno de prueba.

```bash
docker compose up -d --build
docker compose exec backend flask --app app:create_app seed-cobranzas-demo
```

Entrá en `http://localhost` con una cuenta demo. La carga crea cuatro familias
ficticias con un crédito por familia: Ceibo y Lapacho para Rodrigo; Jacarandá y
Ombú para Julieta. Los vencimientos se establecen al crear cada crédito y no
se modifican si se repite la carga. Cada ejecutivo ve su cartera; Admin ve las cuatro.

Al actualizar una instalación existente, el backend agrega las columnas de
contacto que falten al arrancar, sin borrar los créditos, cobros ni el volumen.

Desde el Dashboard se puede registrar un cobro parcial con uno o varios medios y
un enlace opcional al comprobante por medio. El backend guarda el autor y la fecha,
y aplica el pago a las cuotas impagas más antiguas con vencimiento hasta fin del
mes corriente (hora de Buenos Aires). Si queda un excedente, figura en el
historial como saldo a favor sin aplicar ni recalcular cuotas futuras. Mientras
no haya reglas de adelanto confirmadas, ese saldo no se consume automáticamente.

En **Cuotas por Cobrar → Ver ficha** se puede consultar el plan, el historial y
registrar un cobro con el mismo formulario del Dashboard. Si un crédito ya no
está en la lista de pendientes, se puede abrir desde el selector del historial.
La misma ficha se puede abrir desde **Familias**. No tiene alta manual de familias
ni contratos: esos datos vendrán de Odoo.

En **Bitácora / Notas** se pueden registrar notas de seguimiento y promesas de
pago con fecha comprometida. Las entradas quedan en PostgreSQL vinculadas al
crédito de la ficha, con el usuario y la fecha de registro asignados por el
servidor. Los ejecutivos solo acceden a su cartera y Admin puede acceder a todas.
La bitácora no registra cobros, no cambia saldos y no permite editar ni borrar
entradas; una corrección se registra como una entrada nueva.

Las pruebas se ejecutan desde `backend` con `python -m unittest discover -s tests -v`.
Con `TECHO_TEST_DATABASE_URL` apuntando a un PostgreSQL **de pruebas** con permisos
para crear esquemas, también se verifica el bloqueo entre cobros concurrentes.

### Consultar ICC del INDEC

Configurá `INDEC_API_URL` (URL base HTTPS) e `INDEC_API_KEY` en el `.env` local,
y recreá el backend para que Docker incorpore las variables. En **Índices ICC**,
elegí el año y presioná **Consultar INDEC**. La clave Bearer se usa solo en Flask.

La consulta toma `/icc_precios_construccion` con filtro por año y selecciona
**ICC 93 · GBA · Nivel general · apertura 0 · `v_m`**. `valor` ya está
expresado en porcentaje: `3.9` significa `3,9 %` (factor de ajuste: `1,039`).
La consulta toma la marca de provisorio del campo `observaciones`: puede haber
varios meses provisorios a la vez. Si el proveedor no informa ninguna marca,
la pantalla no interpreta eso como una confirmación de dato definitivo.
La consulta no persiste índices ni modifica cuotas operativas.

Para una futura sincronización, no se debe inferir el estado por antigüedad ni
limitar la revisión a los últimos dos o tres meses: hay que volver a revisar,
como mínimo, todos los períodos aún marcados como provisorios. Si el ICC del
período requerido ya se publicó, se usa aunque sea provisorio. Si cambia solo
su estado y no el porcentaje, no cambia el importe de la cuota.

Reglas acordadas para el futuro recálculo operativo por revisiones del ICC:

- **Cuota totalmente pagada:** conserva su importe y no se vuelve a abrir.
- **Cuota con pago parcial:** se recalcula su importe, se conserva lo ya
  abonado y se actualiza el saldo pendiente.

Antes de habilitar el recálculo operativo, queda por definir cómo tratar las
cuotas ya informadas que sigan pendientes y qué hacer si el nuevo importe de
una cuota parcial queda por debajo de lo ya abonado.

## Qué muestra

| Pantalla | Qué resuelve |
|---|---|
| **Dashboard** | Estado de cartera, KPIs de cobrabilidad del mes, alertas de mora. |
| **Índices ICC** ⭐ | Consulta el ICC publicado y, en una sección separada, permite probar el recálculo con índices simulados. No modifica los créditos de PostgreSQL. |
| **Simulador** | Prueba cuota por sistema francés y plan indexado sin dar de alta créditos en la cartera. |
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
