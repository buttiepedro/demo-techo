# Central de Deudores · Demo de gestión de cobros

Demo de un sistema de **gestión de microcréditos para vivienda indexados por ICC**
(estilo UVA, pero con el Índice del Costo de la Construcción), pensado como
**"gestión de pagos" que se vincula con Odoo** para la facturación y la contabilidad.

> El **Dashboard**, **Proyectos** y su historial usan la cartera de PostgreSQL.
> El Simulador usa datos en memoria.
> La pantalla de ICC muestra la serie oficial guardada, independiente de las simulaciones.

## Interfaz y avisos

La interfaz conserva la identidad TECHO y adapta su navegación a escritorio y
móvil. Las solicitudes muestran progreso; las pantallas y secciones en carga usan
la casita animada de TECHO, en tamaño reducido para cargas compactas. Los botones
de operaciones y las búsquedas conservan indicadores pequeños. La información
cargada aparece suavemente, salvo si el dispositivo solicita movimiento reducido.
Los errores y advertencias importantes
de una operación se muestran como notificaciones persistentes, con cierre manual; los
avisos de éxito desaparecen después de seis segundos. Los avisos no se guardan
entre sesiones. Los resultados transitorios se muestran solo en el toast, sin
repetir el mensaje dentro de las tarjetas o formularios. Los bloqueos y problemas
operativos persistentes permanecen en su sección, sin generar otro toast.

Los iconos de información abren una ayuda con las fórmulas, criterios de cálculo
y aclaraciones contables. Se puede cerrar con la X, Escape o el fondo. Los importes,
bloqueos operativos y confirmaciones de efectos reales siguen visibles.

## Ventas y roles

En la ficha de cada proyecto, Admin puede cambiar el responsable por otro
usuario activo de Microcréditos. La cartera y sus permisos pasan al nuevo
responsable; cuotas, pagos y notas se conservan. La ficha registra quién hizo
el cambio, cuándo y los responsables anterior y nuevo. La cotización conserva
como referencia al responsable elegido al crearla; no se modifica Odoo.

Los roles son **Ventas**, **Microcreditos** y **Admin**. Ventas accede a
cotizaciones y al simulador; Microcreditos conserva proyectos, cobranzas e ICC,
sin acceso al simulador. Admin accede a ventas, cartera y gestión de usuarios;
el simulador y sus fichas de ejemplo son exclusivos del rol Ventas, también
al ingresar por URL. Las simulaciones se calculan y guardan únicamente en
memoria del navegador: no llaman a Odoo ni crean cotizaciones o créditos reales.
La sección **Proyectos** utiliza `/proyectos`; los enlaces anteriores a
`/familias` redirigen allí. Al arrancar, los usuarios
con el rol antiguo `ejecutivo` pasan a `microcreditos` sin cambiar sus IDs ni
las asignaciones de cartera. Las autorizaciones del backend consultan el rol
actual del usuario, no un rol anterior guardado en el JWT.

### Primera entrega: cotizaciones y PDF

Configurá `ODOO_URL` y `ODOO_API_KEY` en el `.env` local y recreá el backend
para incorporar esas variables. La integración usa **JSON-2**, disponible desde
Odoo 19, con la clave exclusivamente en Flask. `ODOO_URL` puede ser la URL base
o un enlace a una pantalla de esa instancia; se utiliza su origen HTTPS.
`ODOO_DB` es opcional si Odoo selecciona la base por el hostname. Usuario y
contraseña no se utilizan en este protocolo.

En **Ventas / Cotizaciones**, se elige un contacto existente de Odoo y un
producto vendible de la categoría `Producto Terminado / Vivienda de Emergencia`.
El campo **Familia / Contacto** busca desde 2 caracteres por nombre o
identificación y muestra hasta 50 coincidencias en el mismo desplegable.
Se elige con un clic o con las flechas y Enter; Escape cierra la lista.
El contacto seleccionado muestra sus datos y puede reemplazarse con **Cambiar**.
Ventas elige el **Almacén** (Buenos Aires o Posadas), el responsable
activo de Microcreditos, el precio
acordado antes de impuestos, anticipo por monto o porcentaje (1–6 pagos), plazo
(1–24 cuotas), tasa efectiva anual (0–100 %), vencimientos y validez.
El almacén identifica el origen de fabricación o de los materiales, no dónde se
construye la vivienda. Conserva la ubicación analítica que ya se envía a Odoo;
este campo no selecciona almacenes logísticos de Odoo ni modifica stock.
Las condiciones se guardan en PostgreSQL y como texto en la cotización de Odoo;
no se crean términos de pago contables ni cuotas operativas en esta etapa.
La fecha del primer anticipo y la primera cuota del saldo se pactan por separado:
pueden caer en distintos días del mes, sin limitarse a fechas predeterminadas.
Cada plan mensual conserva su día; cuando un mes no lo tiene (por ejemplo, el
31 en febrero), el vencimiento cae el último día de ese mes. La primera cuota
del saldo debe ser posterior al último pago previsto del anticipo. No se permite
editar esas fechas desde la app.

Cada alta conserva una solicitud única en PostgreSQL y en `client_order_ref`
de Odoo. Un reintento con los mismos datos e identificador no crea otra
cotización. Si se pierde la respuesta de Odoo, la solicitud queda visible para
revisión: **Verificar en Odoo** busca el pedido por esa referencia y recupera
sus datos sin reenviar el alta. Si no aparece o hay más de uno, se muestra un
error y requiere revisión manual antes de iniciar otra solicitud. El listado
permite reintentar la misma solicitud solo si Odoo rechazó explícitamente el
alta, sin confirmarla; los fallos inciertos no se reenvían. Junto al formulario
se muestran las tres solicitudes más recientes. En **Cotizaciones** se consultan
las solicitudes de la app en una tabla paginada, separando las confirmadas de
los borradores y las operaciones en proceso o revisión. Se puede buscar por
familia, vivienda o número y abrir cada solicitud para consultar sus datos y PDF.
Ventas y Admin ven todas las solicitudes de la app; la confirmación, verificación
y reintento quedan disponibles para quien las creó y para Admin. No se importan
automáticamente cotizaciones creadas directamente en Odoo.

El detalle se abre en un modal desde la tabla y permite verificar, descargar
o registrar la aceptación según el estado. Un borrador queda **Vencida** desde
el día siguiente a su fecha de validez (hora de Buenos Aires) y no permite
iniciar su confirmación. Si una aceptación ya se había registrado, conserva su
estado de confirmación en curso para poder recuperar la operación sin duplicarla.
Al iniciar una confirmación también se valida la vigencia en Odoo.

Las cotizaciones anteriores a la incorporación de ubicación no se completan
automáticamente ni se confirman con una ubicación supuesta; requieren revisión.
Al cambiar a una base Odoo distinta se debe utilizar una base de la app separada:
los identificadores de contactos, pedidos y comprobantes no son intercambiables.

El servicio `sales-scheduler` revisa cada cinco minutos las cotizaciones de la
app sin confirmación en curso. Refleja como **Cancelada** una cancelación en
Odoo y cancela allí los borradores vencidos sin facturas, que quedan **Vencida**
en la app. La fecha de validez debe coincidir en ambos sistemas. Las ventas se
confirman exclusivamente desde la app: confirmar directamente en Odoo podría
interferir con la cancelación automática. No se cancelan confirmaciones en
curso ni ventas incorporadas. Un error se muestra en el detalle; si el resultado
de una cancelación es incierto, se consulta Odoo sin reenviar la operación y
se requiere revisión si no se acredita la cancelación. Es necesario mantener
el servicio `sales-scheduler` en ejecución y recrearlo al actualizar Compose.

**Descargar PDF** obtiene el documento desde Odoo a través del backend.
No expone la API key ni el token de portal al navegador; no envía correos.
El alta de la cotización la deja sin confirmar y **no crea créditos, facturas,
cobros ni órdenes de fabricación**; la aceptación es una acción posterior
explícita. El anticipo mostrado es una propuesta
sobre el precio ingresado antes de impuestos; Odoo calcula los impuestos
y el total real cotizado. La moneda de la lista de precios del contacto debe
ser ARS.

### Aceptación de la venta y factura total

**Registrar aceptación** presenta el total real cotizado, el anticipo, sus
vencimientos y el importe contractual exacto de la factura total. Tras
confirmar expresamente la aceptación de la familia, se confirma la venta en
Odoo y se incorpora el crédito a la cartera del responsable activo de
Microcreditos. En este paso no se emiten facturas ni recibos.
Odoo puede generar fabricación y entregas según las reglas del producto.

Esta operación requiere `ODOO_CONFIRMACION_HABILITADA=1` y
`ODOO_DIARIO_VENTAS_ID` en el backend. Por defecto está bloqueada: habilitarla
solo en una base de pruebas o tras validar contabilidad y las reglas de
fabricación/stock. El diario debe ser de ventas, de la compañía de la venta
y utilizar documentos fiscales argentinos. No se configuran certificados,
cuentas, secuencias ni reglas de fabricación desde la app.

El anticipo porcentual se calcula sobre el total real de Odoo, incluidos sus
impuestos; el fijo representa el importe final a pagar. El resumen debe aceptarse nuevamente si cambia antes del envío. Sus pagos
mensuales se distribuyen en centavos, con el resto en el último pago, y se
verifican contra los vencimientos contables antes de facturar. Las cuotas
financiadas conservan el mismo importe desde la primera hasta la última; el ICC
empieza en la segunda cuota financiada. El anticipo y la primera cuota no
reciben ajustes ICC. El importe facturado se calcula exactamente como
`anticipo + primera cuota × plazo`, sin redondear ese total.

Cada confirmación conserva autor, fecha, etapa y crédito vinculados.
Una respuesta incierta bloquea el reenvío: **Verificar en Odoo** recupera
evidencia sin repetir operaciones remotas. Si el paso quedó confirmado,
**Continuar confirmación** retoma los restantes; si no hay evidencia o hay
comprobantes distintos/duplicados, requiere revisión manual. No se modifican
facturas publicadas.

### Comprobantes de pago de la app (PDF no fiscal)

Cada nuevo cobro, incluido un anticipo o una precancelación, queda asociado a
un comprobante propio de la app. Se descarga desde el historial de cobranzas
del Dashboard o de la ficha del crédito, con los mismos permisos de cartera.
Es independiente de Odoo: no requiere sincronización ni reemplaza sus
facturas, recibos contables o la conciliación bancaria.

Se conservan únicamente los datos del comprobante en la base, dentro de la
misma transacción del cobro; **no se almacenan archivos PDF ni binarios**.
El PDF se construye en memoria en cada descarga. Los datos se congelan al
registrar el pago: nuevos pagos, cambios de nombres o ajustes ICC posteriores
no alteran los importes ni saldos de un comprobante anterior. Reintentar el
mismo cobro devuelve el mismo comprobante, sin duplicarlo.

Incluye número, fecha, familia, proyecto/vivienda (o identificación del crédito
si no proviene de una venta), medios de pago y todas las cuotas o anticipos
alcanzados por FIFO. Los punitorios se detallan por separado y las
precancelaciones muestran el importe efectivamente cobrado, no el ahorro
como dinero recibido. El total y el adeudado corresponden **solo a los conceptos
incluidos**, al momento del cobro, no al crédito completo ni a sus cuotas
futuras pendientes de ICC. El excedente figura como saldo a favor de ese pago.
Los cobros anteriores a esta función no tienen comprobante local: no se
reconstruyen saldos históricos con datos actuales.

### Recibos del anticipo y factura total

Con `ODOO_COBROS_HABILITADOS=1`, cada medio de un cobro de un crédito comercial
requiere elegir su diario/cuenta de destino de Odoo: caja para efectivo, banco
para transferencia o depósito, y Mercado Pago para ese medio. Se ofrecen
diarios de la compañía en ARS con método manual y cuenta de cobros pendientes
configurada. La app no elige un banco automáticamente ni modifica cuentas.
Los créditos locales anteriores conservan su operatoria sin integración.

El cobro y sus envíos quedan persistidos juntos antes de contactar Odoo.
Se registra un recibo por cada pago, por el monto completo, como pago entrante
en Odoo, aunque todavía no exista una factura a la cual aplicarlo. Al quedar
cancelado el anticipo en la app y confirmarse que sus recibos están publicados,
se crea una única Factura C por el total exacto: anticipo más primera cuota
financiada por cantidad de cuotas. El plazo de pago de la factura contiene
todos los vencimientos del anticipo y del plan financiado.

La factura parte de la venta de Odoo, con la cuenta de capital
`4.1.1.01.020` y la analítica de ubicación y centro de costo MNS. El contacto
de la familia debe tener asignada la cuenta por cobrar microcréditos
`1.1.5.05.010`; la app lo verifica antes de confirmar la venta. Los intereses
de financiación se agregan en una línea separada contra **Intereses a devengar**,
sin impuestos, y los recibos previos se concilian FIFO contra sus vencimientos.
Si falta validar la configuración de intereses, los recibos se emiten y quedan
pendientes de aplicación; la factura total se bloquea y el error queda visible.
Mientras el anticipo sigue pendiente, un recibo publicado genera una confirmación
de éxito, no una advertencia; los errores reales de sincronización sí se advierten.
El excedente de un cobro queda como saldo a favor sin aplicar. No se crean ni
concilian extractos bancarios: la factura puede quedar `in_payment` aun con
residual cero, hasta que contabilidad realice la conciliación bancaria.

La ficha muestra los recibos, la factura total, los errores y **Sincronizar / recuperar
operaciones**. El historial distingue dinero guardado localmente, pagos enviados
y comprobantes pendientes. Una respuesta incierta se recupera mediante
referencias y evidencia persistida; nunca se repite a ciegas una escritura.
Las sincronizaciones se serializan por crédito. Si un cobro quedó guardado
pero Odoo falló, no debe cargarse otro cobro: revisar el historial y recuperar
la sincronización. Las aplicaciones externas o inconsistencias bloquean
la conciliación automática y requieren revisión.

El proxy espera hasta 10 minutos sin respuesta del backend, pero una operación
puede tardar más o perder su conexión. Antes de enviar un cobro o una
precancelación, el navegador guarda el intento para ese crédito y usuario,
incluidos sus datos y el identificador de solicitud. Si la respuesta se pierde,
al volver a abrir cualquiera de los dos formularios se ofrece reintentar el
mismo intento sin modificarlo, incluso después de recargar o cerrar el
navegador. Otro usuario en ese navegador debe pedir al autor que lo resuelva.
Solo se debe liberar manualmente tras revisar el historial y confirmar que no
hay una operación anterior en curso. El almacenamiento local puede contener
notas y enlaces a comprobantes: usar dispositivos confiables. Esta protección
no se comparte entre dispositivos, perfiles de navegador ni orígenes, y borrar
los datos del navegador la elimina; ante incertidumbre, revisar siempre el
historial antes de cargar otro cobro.

### Intereses diferidos y devengamiento al vencimiento

Se sigue la lógica de **Logica Web App.pdf**. El interés normal **no genera notas de
débito al cobrar** ni se reconoce como ingreso al emitir la factura. Se incluye
en la factura total contra una cuenta de balance de intereses diferidos.
Al vencer cada cuota, un asiento debita **Intereses a devengar** y acredita
**Intereses por créditos otorgados** por su interés base, aunque no haya cobros.
El importe sale del plan de la app; Odoo no lo recalcula.

Dentro de la cuota se conserva la prioridad de capital antes de interés, el
FIFO entre cuotas y la prioridad de punitorios. Capital e interés se aplican
al **mismo vencimiento** de la factura, mediante una única conciliación por
medio/cuota, sin volver a facturar capital ni duplicar dinero.

La emisión real queda bloqueada por defecto con
`ODOO_INTERESES_HABILITADOS=0`. Para habilitarla tras aprobación contable:

- `ODOO_CUENTA_INTERES_DIFERIDO_ID`: cuenta de balance **Intereses a devengar**,
  activa y de la compañía, código **1.1.5.05.090**.
- `ODOO_CUENTA_INTERES_ID`: cuenta de ingresos **4.4.1.01.030**, indicada por
  su ID real en Odoo.
- `ODOO_DIARIO_DEVENGAMIENTO_ID`: diario general activo, de la misma compañía
  y moneda.
- `ODOO_INTERES_SIN_IMPUESTOS_VALIDADO=1`: únicamente tras confirmar el
  tratamiento fiscal sin impuestos con Contabilidad.

El interés se agrega como una línea sin producto y sin impuestos. No se crean
cuentas, diarios ni impuestos automáticamente. Si Contabilidad determina otro
tratamiento fiscal, se requiere ajustar y validar la integración antes de emitir.
El funcionamiento de la línea sin producto debe probarse en Odoo antes del uso
productivo.

El servicio Docker **interest-scheduler** revisa vencimientos cada hora usando
el día operativo de Buenos Aires. Recupera cuotas vencidas durante una caída,
con la fecha contractual de cada vencimiento. No carga pagos ni confirma ventas.
También se ejecuta al sincronizar el crédito. Para una revisión manual:

```bash
docker compose exec backend flask --app app:create_app devengar-intereses-odoo
```

Cada cuota tiene un único devengamiento persistido y una referencia única de
la app. La creación y publicación tienen etapas recuperables: una respuesta
incierta se verifica antes de avanzar, sin reenviar escrituras a ciegas.
Los períodos contables bloqueados o discrepancias de Odoo generan errores
visibles; no se reemplazan por fechas o importes alternativos. La exclusión
PostgreSQL por crédito se comparte con los cobros y se mantiene entre commits,
incluso si vence el lease.

**Compatibilidad:** no se modifican facturas publicadas de esquemas anteriores,
incluidas las facturas con intereses diferidos asociados a un producto; requieren
revisión antes de continuar su integración.
Tampoco se modifican facturas publicadas del esquema anterior
que contenían solo capital, ni se les agregan intereses automáticamente. Se
señalan para revisión contable y no habilitan aplicaciones financiadas ni
devengamientos del nuevo modelo. Las notas antiguas se conservan como
antecedentes, pero no se emiten nuevas notas de interés normal. Solo se
reconstruyen aplicaciones pendientes sin evidencia remota; conciliaciones
anteriores de capital/interés requieren revisión, no se borran ni se repiten.
Los pagos ya enviados no se vuelven a enviar.

### Ajustes ICC en Odoo

La integración de notas ICC está **bloqueada por defecto** con
`ODOO_NOTAS_ICC_HABILITADAS=0`; no debe activarse hasta probar y validar el
circuito completo y sus efectos fiscales en una base de pruebas segura.
También requiere cobros habilitados y `ODOO_CUENTA_INTERES_ID` configurada
con la cuenta de ingresos **4.4.1.01.030**. No crea productos ni impuestos.

Después de publicar la factura total, cada fijación se compara con el
capital e interés base facturados para esa cuota. Si la diferencia es positiva
se prepara una nota de débito C; si es negativa, una nota de crédito C aplicada
al vencimiento correspondiente. Una diferencia cero no genera nota. Las notas
llevan ubicación y centro de costo MNS. Los pagos de una cuota con ICC positivo
se aplican primero al importe base y luego a su nota, manteniendo el FIFO entre
cuotas. Con las notas bloqueadas, esos importes quedan pendientes de aplicación.

El programador `interest-scheduler` revisa las notas cada hora y al sincronizar
un crédito. Las etapas y referencias persistidas permiten recuperar respuestas
inciertas sin repetir escrituras a ciegas; documentos duplicados, aplicaciones
externas o discrepancias se bloquean para revisión y se muestran en la ficha.
Si se precancela una cuota fijada, el circuito requiere revisión: no se modifica
una nota publicada ni se genera automáticamente la nota de precancelación.

### Notas de débito por punitorios cobrados

Los punitorios se documentan **al cobrarlos**, solo por el importe efectivamente
imputado a ese concepto, nunca por toda la deuda acumulada. No se emiten notas
al activar punitorios ni por el paso de los días. El anticipo no admite punitorios.

Con `ODOO_NOTAS_PUNITORIO_HABILITADAS=1` y
`ODOO_PUNITORIO_SIN_IMPUESTOS_VALIDADO=1`, se emite una Nota de Débito C
vinculada a la factura total publicada, por cada cobro y cuota con punitorio.
Varios medios del mismo cobro comparten la nota; un cobro posterior genera
otra por lo cobrado en esa nueva operación. Usa `ODOO_CUENTA_INTERES_ID`,
cuenta de ingresos **4.4.1.01.030**, la cartera **1.1.5.05.010**, la analítica
de la venta y una línea «Punitorio» sin producto ni impuestos, igual que el
ajuste ICC. No se crean productos ni se cambian cuentas globales en Odoo.
La nota se fecha y vence el día de inicio de su emisión; esa fecha se conserva
en los reintentos. El recibo conserva la fecha original del cobro.

Los recibos se registran por el dinero completo y la parte de punitorio se
concilia contra la nota, no contra la factura base. Con la emisión bloqueada
o su configuración fiscal pendiente, el importe queda explícitamente pendiente
de aplicación. Las notas, etapas y errores se ven en la ficha; **Sincronizar /
recuperar operaciones** continúa el mismo envío, sin cargar otro cobro. Cada
nota tiene una referencia persistente por cobro/cuota; una respuesta incierta
se verifica en Odoo sin reenviar la emisión a ciegas. Las aplicaciones externas
se bloquean para revisión. La generación real debe validarse en pruebas antes
de activar ambos interruptores; el tratamiento sin impuestos requiere aprobación
contable específica. No se modifican notas publicadas ni imputaciones históricas.

### Comprobantes de precancelación en Odoo

El cálculo y los requisitos de precancelación no cambian. Para ventas integradas,
el recibo conserva el importe efectivamente recibido y se aplica a la cuota
adelantada, no por FIFO a otra cuota. Varios medios comparten el mismo ajuste.
Los importes quedan pendientes de aplicación mientras el circuito esté bloqueado.

Para habilitarlo hacen falta `ODOO_COBROS_HABILITADOS=1`,
`ODOO_PRECANCELACIONES_HABILITADAS=1`. Las escrituras están deshabilitadas por
defecto. Se reutilizan las cuentas y el tratamiento **sin impuestos** ya
configurados para los intereses; no hay una aprobación contable adicional:

- El importe a cobrar sigue calculándose con la cuota actual con ICC. Para
  separar conceptos se aplica el mismo factor de descuento a la cuota
  contractual sin ICC: la diferencia contractual se bonifica contra intereses
  diferidos del plan (`1.1.5.05.090`), nunca capital (`4.1.1.01.020`).
  La distribución se guarda desde el último vencimiento hacia atrás, sobre
  intereses futuros sin devengamiento iniciado y sin reutilizar bonificaciones.
- La diferencia restante se imputa a la cuenta financiera del ICC
  (`4.4.1.01.030`). Los centavos de redondeo que excedan el interés contractual
  disponible se identifican en el resumen y se absorben en esa misma cuenta,
  sin alterar el pago ni producir un saldo diferido negativo. Una diferencia
  superior a un centavo por vencimiento contractual bloquea la operación.
- Se consideran las notas ICC previas de esa cuota, sin modificarlas. Una nota
  incierta o en borrador se recupera primero por sus etapas; si su emisión está
  deshabilitada, queda pendiente explícitamente. Una fijación sin nota iniciada
  se integra directamente en la precancelación, sin emitir un ajuste histórico
  innecesario.
- La nota complementaria es NC si el pago es menor que la deuda documentada
  (factura más notas ICC previas), o ND si es mayor. Sus líneas separan interés
  e ICC, incluso con signos opuestos. Una NC puede aplicarse a varios documentos
  de la misma cuota; el recibo cancela el saldo restante, primero factura base,
  después ND ICC previa y finalmente ND complementaria.
- Si la deuda no cambia pero se compensan interés e ICC, se registra un asiento
  de reclasificación entre diferidos e ingresos financieros, sin tocar cartera,
  sin devengar interés adicional y sin emitir una nota de importe cero.
  Si tampoco hay conceptos que compensar, no se emite comprobante.
- El interés no bonificado conserva sus vencimientos originales: no se devenga
  al cobrar ni se vuelve a devengar lo bonificado. Las precancelaciones sucesivas
  conservan el capital y la identidad: interés facturado = interés bonificado +
  interés devengado + interés pendiente de devengar. Requiere la configuración
  existente de intereses y `ODOO_INTERESES_HABILITADOS=1`.
- Mientras haya una precancelación pendiente de documentar, se bloquea el
  devengamiento del crédito para no reconocer intereses que podrían bonificarse.

Las notas llevan Ubicación y MNS, sin producto, y se verifican cuentas, importes,
documento, compañía y vínculo a la factura. Las etapas y referencias persistidas
permiten recuperar respuestas perdidas sin volver a crear notas, recibos ni
conciliaciones. Una discrepancia o falta de evidencia bloquea el reenvío y se
muestra en la ficha. Las notas publicadas no se modifican.

Odoo 19 puede conciliar automáticamente una nota de crédito al publicarla contra
la primera cuota pendiente, incluso parcialmente. El circuito verifica importe,
moneda, documentos, cuenta, autor y fecha antes de liberar únicamente esas
aplicaciones automáticas y aplicar la nota a los documentos de la cuota correcta.
Cada aplicación y su recuperación se guardan por separado. Se conserva el
detalle liberado; ante una respuesta incierta se comprueba su desaparición sin
repetir el borrado. Aplicaciones de otro usuario, previas o incompatibles quedan
bloqueadas. Las notas se publican desde la app, sin programar un autoposteado
posterior que pueda eludir esta verificación.

**Límites actuales:** un devengamiento previo de la cuota destino o aplicaciones
externas a los comprobantes requieren revisión. No se revierten automáticamente
esos movimientos. Si la factura total todavía
no se emitió, la precancelación también requiere revisión: no se reconstruye
automáticamente una factura histórica. El devengamiento sigue requiriendo
habilitación de intereses: habilitar las precancelaciones no lo activa.
Los créditos sin interés no requieren configuración de financiación.
No se presenta el dinero pendiente como totalmente aplicado.
Los ajustes anteriores que podían reducir capital, adelantar devengamientos o
mezclar ICC con interés se bloquean para regularización explícita. Los ajustes
ya publicados del modelo de intereses futuros sin ICC se conservan compatibles.
No se reinterpretan ni se alteran automáticamente notas publicadas.

Validación histórica sin ICC (`intereses-futuros-v2`, 03/12/2026): venta ficticia
S00008, factura FA-C 00001-00000008 por $10.119,94, precancelación de C-3 por
$2.499,95 y NC-C 00001-00000002 por $40,03, íntegramente contra intereses
diferidos, sin reducción de capital. Los cuatro recibos quedaron conciliados,
C-3 sin saldo y C-2 pendiente por $2.539,98. Al simular sus vencimientos se
devengaron $59,81 de C-1 y solo $20,10 de C-2: $79,91 devengados más $40,03
bonificados igualan los $119,94 de interés facturado; el diferido final quedó en
cero. No se devengó interés de C-3 ni se duplicaron notas o asientos al recuperar
respuestas perdidas. Las fechas se simularon solo dentro del proceso de prueba;
la base habitual, los comprobantes anteriores y los flags generales no cambiaron.
La evidencia local se conserva en el esquema aislado
`precancelacion_validada_20261203_a1f70e64`.

Validación del modelo `intereses-contractuales-icc-v3` en Odoo staging
(03/12/2026), con ventas y cobros ficticios:

| Caso | Venta | Pago | Interés bonificado | ICC complementario | Comprobante nuevo |
| --- | --- | --- | --- | --- | --- |
| Cuota actual con ICC negativo | S00009 | $1.511,93 | $20,09 | -$1.007,96 | NC-C 00001-00000004, $1.028,05 (id 127) |
| NC ICC previa conservada (id 133) | S00010 | $3.764,89 | $30,01 | $189,74 | ND-C 00001-00000004, $159,73 (id 135) |
| ND ICC previa conservada (id 140) | S00011 | $3.764,89 | $30,01 | -$7.589,83 | NC-C 00001-00000006, $7.619,84 (id 142) |

Odoo aceptó las líneas de signos opuestos. La última NC se aplicó a la factura
base y a la ND previa; se recuperó una respuesta perdida después de publicar la
misma nota, sin duplicados. Todos los recibos quedaron conciliados y los
documentos de cada cuota sin saldo. En las tres ventas el capital quedó intacto,
el diferido final en cero y el interés facturado igual a bonificado más devengado
a sus fechas contractuales. Los planes de dos cuotas incluyen el centavo de
redondeo en la cuenta financiera, sin sobrebonificar diferidos.
La evidencia reanudable se conserva en `smoke_evidence` del esquema aislado
`precancelacion_icc_20261203_612c53d4`. Las fijaciones y fechas simuladas
pertenecen solo a esa prueba; no representan publicaciones reales del INDEC.
La base habitual, los documentos anteriores y los flags generales quedaron
intactos. Las pruebas automatizadas cubren además compensación neta cero,
fijación sin nota previa, notas inciertas, cotizaciones obsoletas, aplicaciones
externas y precancelaciones sucesivas.

Prueba integrada en la base Odoo de pruebas: crédito ficticio 14, venta S00006,
anticipo FA-C 00001-00000004 por $250.000, pagos ficticios de $100.000 y
$150.000, y factura restante FA-C 00001-00000005 por $750.000 con 24
vencimientos de capital verificados (esquema anterior; se conserva sin alterar y
requiere revisión antes de integrar sus intereses). Se simuló marzo de 2027 solo en el reloj
operativo del test para respetar el corte FIFO; no se cambiaron vencimientos
contractuales ni se simuló conciliación bancaria. Los reintentos no duplicaron
pagos ni facturas.

## Cómo correrla

```bash
pnpm install
pnpm dev      # http://localhost:5173
```

`pnpm build` genera la versión de producción en `dist/`.

Al recargar una ruta protegida con una sesión guardada, la animación de TECHO
solo se muestra mientras se verifica la sesión. Si la sesión ya está validada,
la navegación entre rutas no vuelve a verificarla; cada pantalla muestra la casita
si necesita cargar sus datos, sin demoras artificiales.

Los selectores usan un desplegable visual compartido en toda la app, también
en los modales. Permiten elegir con clic, flechas y Enter, buscar por las primeras
letras, cerrar con Escape y avanzar con Tab; conservan la validación obligatoria
y los bloqueos del formulario. La lista se adapta al espacio de la ventana.

### Probar cobranzas con Docker

Configurá `POSTGRES_PASSWORD`, `SECRET_KEY` y `JWT_SECRET_KEY` en el `.env` local.
`POSTGRES_DB` permite elegir una base de la app distinta de `techo_db`. En un
volumen PostgreSQL ya inicializado, cambiar este nombre no crea la base: hay que
prepararla por separado antes de iniciar la app. No reutilices datos vinculados
a otra base Odoo sin una migración validada.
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
La misma ficha se puede abrir desde **Proyectos**. El alta comercial comienza en
**Ventas / Cotizaciones**, seleccionando contactos y viviendas de Odoo. La
cotización ingresa a la cartera tras confirmar la venta; cada pago posterior del
anticipo genera su recibo y la factura total se emite al cancelarlo.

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
los pagos anteriores. En ventas integradas se encolan el recibo y los ajustes
descritos en «Comprobantes de precancelación en Odoo»; en créditos no integrados
la operación sigue siendo exclusivamente local.

En **Bitácora / Notas** se pueden registrar notas de seguimiento y promesas de
pago con fecha comprometida. Las entradas quedan en PostgreSQL vinculadas al
crédito de la ficha, con el usuario y la fecha de registro asignados por el
servidor. Los ejecutivos solo acceden a su cartera y Admin puede acceder a todas.
La bitácora no registra cobros, no cambia saldos y no permite editar ni borrar
entradas; una corrección se registra como una entrada nueva.

En **Seguimiento de mora** se registra manualmente el estado de contacto o
negociación de cada crédito, con detalle, autor, fecha e historial. El anticipo
no admite punitorios: no se pueden activar ni se calculan, incluso si conserva
una activación anterior en el historial. Los punitorios
se habilitan o desactivan por cuota financiada con saldo pendiente, incluso antes de su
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
siguiendo el orden FIFO de cuotas. Los cobros anteriores no se modifican. En los
créditos integrados se registra el recibo y, con los interruptores de punitorios
habilitados, su nota de débito por el importe cobrado. Esta implementación es de prueba: la tasa y el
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
| **Simulador** | Exclusivo de Ventas: simula una cotización y su plan indexado en memoria, sin llamadas a Odoo ni altas reales. |
| **Proyectos** | Seguimiento individual de los créditos y su historial de cobranzas. ⭐ |

## El motor financiero

- **Financiado** = monto total − adelanto (25%, en 1 a 6 cuotas).
- **1ª cuota** por sistema francés: `P · i(1+i)ⁿ / ((1+i)ⁿ−1)`, tasa anual configurable (10%).
- **Indexación**: `Cuota(n) = Cuota(n−1) × (1 + ICC)`, con 2 meses de desfasaje
  (la cuota de junio usa el ICC de abril).
- Todo es función pura: ante cualquier cambio de ICC o de pagos, el plan se recalcula.

Lógica financiera en [`src/domain/finance.ts`](src/domain/finance.ts). La integración
operativa con Odoo se encuentra en el backend.

## Stack

Vite · React · TypeScript · Tailwind v4 · Zustand · Recharts · React Router.

## Mapeo de requerimientos (PDF)

Cubre los puntos críticos del relevamiento: RF‑01..05 (originación), RF‑09..12
(motor de indexación), RF‑16..20 (cobranza y pagos parciales), RF‑25/28 (mora y
alertas), RF‑33..36 (tableros y seguimiento), más la integración contable con Odoo.
