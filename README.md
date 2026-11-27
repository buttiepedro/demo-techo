# Central de Deudores · Demo de gestión de cobros

Demo de un sistema de **gestión de microcréditos para vivienda indexados por ICC**
(estilo UVA, pero con el Índice del Costo de la Construcción), pensado como
**"gestión de pagos" que se vincula con Odoo** para la facturación y la contabilidad.

> El **Dashboard**, **Familias** y su historial usan la cartera de PostgreSQL.
> El Simulador y la vista de Odoo usan datos en memoria.
> La pantalla de ICC muestra la serie oficial guardada, independiente de las simulaciones.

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
historial como saldo a favor sin aplicar ni recalcular cuotas futuras. Ese saldo
no se consume automáticamente, tampoco en las precancelaciones.

En **Cuotas por Cobrar → Ver ficha** se puede consultar el plan, el historial y
registrar un cobro con el mismo formulario del Dashboard. Si un crédito ya no
está en la lista de pendientes, se puede abrir desde el selector del historial.
La misma ficha se puede abrir desde **Familias**. No tiene alta manual de familias
ni contratos: esos datos vendrán de Odoo.

En la ficha, **Precancelar una cuota** permite pagar por completo la última
cuota futura pendiente, una por operación. Es necesario tener plan financiero,
la cuota del mes con importe fijado y pagada (aunque aún no haya vencido), y
ninguna deuda anterior ni punitorios pendientes. Las cuotas futuras pendientes
deben ser consecutivas y no estar parcialmente pagadas. Los créditos antiguos
sin plan o los que no tienen cuota futura pendiente no pueden precancelar.

La cotización usa el importe de la cuota actual, la tasa efectiva anual del
contrato y la cantidad de cuotas futuras pendientes: importe = cuota actual /
`(1 + tasa anual)^(cuotas pendientes / 12)`. La tasa mensual no se redondea
antes de calcular; el importe final se redondea a centavos. El ahorro mostrado
es la diferencia respecto de la cuota actual y supone que el valor futuro sería
igual, por lo que es una estimación, no una comparación con un ICC futuro.
Antes de confirmar se muestra el cálculo y se registra el medio, el comprobante
opcional y la nota. El servidor vuelve a validar el cálculo bajo bloqueo y
rechaza cotizaciones desactualizadas; los reintentos idénticos no duplican pagos.

La cuota precancelada muestra el importe efectivamente abonado y queda marcada
como tal. Se conserva en el historial el importe previo de esa cuota, la cuota
base, la tasa, las cuotas pendientes, el ahorro, el autor y la fecha. Si la cuota
ya tenía ICC fijado, su fijación original se conserva como antecedente: el
importe mostrado pasa a ser el importe acordado de precancelación. No se alteran
los pagos anteriores ni se envían movimientos a Odoo.

En **Bitácora / Notas** se pueden registrar notas de seguimiento y promesas de
pago con fecha comprometida. Las entradas quedan en PostgreSQL vinculadas al
crédito de la ficha, con el usuario y la fecha de registro asignados por el
servidor. Los ejecutivos solo acceden a su cartera y Admin puede acceder a todas.
La bitácora no registra cobros, no cambia saldos y no permite editar ni borrar
entradas; una corrección se registra como una entrada nueva.

En **Seguimiento de mora** se registra manualmente el estado de contacto o
negociación de cada crédito, con detalle, autor, fecha e historial. Los punitorios
se habilitan o desactivan por cuota con saldo pendiente, incluso antes de su
vencimiento; comienzan desactivados. Cada decisión requiere motivo y conserva
su historial. Las decisiones habilitadas antes de existir este cálculo eran
solo informativas y requieren confirmación explícita para empezar a generar
punitorios.

Al activar, se fija la última tasa manual vigente ese día y se calcula interés
simple desde el día siguiente al vencimiento: saldo de cuota × tasa anual (%) ×
días / 36.000. El día del pago se cuenta sobre el saldo anterior a ese pago; a
partir del día siguiente se usa el saldo reducido. El total acumulado se redondea
a centavos. Al desactivar, lo acumulado pendiente se conserva sin seguir creciendo;
al reactivar, se agregan los días intermedios a la tasa vigente en esa nueva
activación. Los períodos ya calculados conservan su tasa original. Si falta el
ICC para fijar la cuota vencida, no se calcula ni se cobra hasta contar con él.
En cada cuota se imputan los cobros primero a punitorios y luego al saldo de cuota,
siguiendo el orden FIFO de cuotas. Los cobros anteriores no se modifican. No se
envían movimientos a Odoo. Esta implementación es de prueba: la tasa y el
ejemplo numérico deben ser validados con TECHO antes del uso productivo.

Las pruebas se ejecutan desde `backend` con `python -m unittest discover -s tests -v`.
Con `TECHO_TEST_DATABASE_URL` apuntando a un PostgreSQL **de pruebas** con permisos
para crear esquemas, también se verifica el bloqueo entre cobros concurrentes.

### Consultar ICC del INDEC

Configurá `INDEC_API_URL` (URL base HTTPS) e `INDEC_API_KEY` en el `.env` local,
y recreá el backend para que Docker incorpore las variables. En **Índices ICC**,
elegí el año y presioná **Actualizar desde INDEC**. La clave Bearer se usa solo en Flask.
El historial muestra todos los períodos guardados, no solo el año seleccionado;
el año se usa para limitar la actualización manual. En el gráfico, los tramos
con valores provisorios se muestran en naranja punteado y los definitivos según
el criterio de TECHO en azul;
si faltan meses, la línea se interrumpe.

La consulta toma `/icc_precios_construccion` con filtro por año y selecciona
**ICC 93 · GBA · Nivel general · apertura 0 · `v_m`**. `valor` ya está
expresado en porcentaje: `3.9` significa `3,9 %` (factor de ajuste: `1,039`).
La consulta toma la marca de provisorio del campo `observaciones`: puede haber
varios meses provisorios a la vez. TECHO considera definitivos los períodos de
dos o más meses calendario anteriores al actual, aunque INDEC indique provisorio.
Por ejemplo, en noviembre septiembre y los meses anteriores son definitivos
para TECHO. Los períodos sin marca de provisorio también se consideran
definitivos por criterio previo; ninguna de estas etiquetas implica confirmación
explícita de INDEC. Se conserva y muestra por separado la marca del proveedor.
Los datos y sus cambios de valor, estado u observación se guardan en PostgreSQL.
Un período considerado definitivo deja de consultarse, tanto en el botón como en
el proceso programado; si todavía no está guardado se consulta aunque sea antiguo.

El servicio `icc-scheduler` consulta a las 00:00 de Argentina el año actual,
el anterior, los años con períodos provisorios guardados y los períodos pasados
necesarios para los planes financieros existentes. Consulta por mes solo los
no publicados o los provisorios que aún no son definitivos según TECHO. Al arrancar recupera la ejecución
del día si todavía no se intentó; ante un error se registra el fallo, se conservan
los valores existentes y se vuelve a intentar al día siguiente o manualmente.
La actualización manual consulta el año seleccionado. Si el proveedor falla,
la interfaz muestra el error y conserva la última serie guardada.
Para recuperar las fijaciones pendientes usando datos ya guardados:
`docker compose exec backend flask --app app:create_app fijar-cuotas-icc`.

En los créditos con plan financiero, desde la segunda cuota se usa el ICC
publicado de dos meses antes del vencimiento y el importe fijado de la cuota
anterior. Por ejemplo, al obtener en marzo el ICC de febrero, se fija la cuota de
abril, incluso si INDEC lo marca provisorio. La cuota se fija una sola vez y
una revisión posterior no la modifica. Se conserva proporcionalmente el ajuste
de centavos del plan base. No se fija una cuota usando un índice del mes actual
o futuro antes de finalizar el mes del índice.
La fijación usa primero el dato ya guardado y, si falta, el que obtenga la
sincronización. El proceso consulta una vez por día, por lo que la fijación puede
ocurrir después de la publicación. Si estuvo apagado, se recupera al arrancar
con el último dato guardado o consultado entonces; no se puede garantizar que
sea el valor que existía en la primera publicación.
Cada fijación guarda el período, el valor, su estado al aplicarlo y la fecha.
Las cuotas con pagos anteriores a esta funcionalidad conservan su importe.
Si falta un índice, la cuota muestra su importe base sin ICC y no se imputa un
cobro a ella hasta que esté fijada; un cobro que alcance esa cuota se rechaza
sin registrar ninguna imputación. Los saldos de cartera incluyen importes base
de cuotas futuras sin ICC y no representan su importe final. No se envían
movimientos a Odoo.

En **Índices ICC**, la tasa anual de punitorios se carga manualmente por un
administrador o ejecutivo, indicando su fecha de vigencia. Se conservan el
porcentaje, autor, fecha de registro y todas las correcciones; si hay varias
cargas para la misma fecha, la más reciente prevalece para esa vigencia. No se
precarga una tasa; registrar una no activa punitorios por sí solo. La tasa es
independiente del ICC y debe confirmarse con TECHO antes del uso productivo.

Las cuotas ya fijadas no se recalculan por revisiones del ICC, hayan sido
informadas o no, y tanto si están impagas como parcialmente o totalmente pagadas.
Una precancelación, en cambio, registra explícitamente el importe de pago
acordado y conserva la fijación original para auditoría.

### Crear un plan financiero de prueba

El plan base persistente usa sistema francés con **tasa efectiva anual por
contrato**: la tasa mensual es `(1 + tasa anual)^(1/12) - 1`. El simulador usa
la misma conversión. Los créditos antiguos sin plan financiero no se indexan
hasta definir su importación desde Odoo.

Para crear un crédito nuevo de prueba, asignado a un ejecutivo activo existente:

```bash
docker compose exec backend flask --app app:create_app crear-credito-prueba \
  --referencia frances-24 --familia "Plan Frances" --ejecutivo rodri@techo.org \
  --capital 5000000 --tasa-anual 10 --plazo 24 --primer-vencimiento 2026-12-10
```

`--capital` es el **capital financiado**, no el precio de la vivienda antes de
restar el anticipo. `--tasa-anual` se expresa en porcentaje efectivo (10 = 10 %).
Los importes no admiten separadores de miles. El plazo admite 1 a 360 cuotas y el
primer vencimiento debe ser día 5, 10 o 20. Repetir la referencia devuelve un error
sin reemplazar el plan ni duplicar el crédito. La familia se identifica como
**Familia Prueba**; no se agrega alta manual en la interfaz.

La ficha muestra las condiciones, el total base y capital/interés de cada cuota.
Los componentes son los originales del plan, no una distribución contable del
dinero cobrado. Los pagos siguen usando FIFO y no alteran ese desglose.
El cálculo usa precisión decimal y redondea a centavos; la última cuota ajusta
el capital restante para que su suma coincida exactamente con lo financiado.

Este comando aplica los índices ICC ya guardados a las cuotas correspondientes
cuando el mes del índice ya terminó; no aplica
punitorios ni precancelaciones, no crea cuotas de anticipo ni envía movimientos a Odoo.
Las condiciones y componentes se guardan
en tablas nuevas, sin sobrescribir cuotas ni cobros de la cartera previa.

## Qué muestra

| Pantalla | Qué resuelve |
|---|---|
| **Dashboard** | Estado de cartera, KPIs de cobrabilidad del mes, alertas de mora. |
| **Índices ICC** ⭐ | Muestra el historial y las revisiones del ICC oficial guardado; la actualización fija las cuotas que correspondan. |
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
