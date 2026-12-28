# TrackIt — Roadmap

## Contexto del producto

App personal de finanzas que lee emails bancarios de Gmail, extrae transacciones automáticamente y ayuda al usuario a entender sus gastos, pagar deudas y construir hábitos financieros.

Usuario objetivo: persona con deudas activas, sin claridad de en qué gasta, sin sistema de ahorro.

Stack: FastAPI + PostgreSQL (backend) · React Native + Expo (mobile) · Gmail OAuth

## Estado actual

- [x] Setup mono-repo
- [x] Docker Compose + PostgreSQL
- [x] FastAPI boilerplate
- [x] Google OAuth (login + Gmail)
- [x] Parser de emails Itaú (3 templates: compra, depósito, débito por canal)
- [x] Gmail sync (`POST /gmail/sync` con dedupe por `raw_email_reference`)
- [x] Categorización automática (reglas — IA planeada para Fase 4)
- [x] Edición manual de transacciones — `PATCH /transactions/{id}` parcial (categoría y/o nombre/merchant; `null` limpia); mobile: tap en cualquier transacción abre sheet de edición (renombrar + categorizar), refresca barras de presupuesto/dashboard/insights
- [x] Categorías de presupuesto personalizadas — sin tabla nueva: una categoría custom es un slug libre (`^[a-z0-9_]{1,64}$`) que vive en `budgets`/`transactions` que la referencian. Mobile: botón "Agregar categoría" en Presupuesto, aparecen en picker de edición y chips de Movimientos; `getCategory` renderiza fallback (label capitalizado, ícono pricetag). Eliminar el presupuesto de una categoría custom elimina la categoría: sus transacciones vuelven a "Otros" (`category=NULL`); en categorías del sistema solo quita el límite.
- [x] Nota/descripción libre en transacciones — columna `note` (migración `7060b3ffdf44`), editable en el mismo sheet de edición, visible en la fila de Movimientos (itálica, 1 línea)
- [x] Créditos Nequi excluidos de "Recibido" — el parser tagea todo "Recibiste por Bre-B" como `category="transfer"` de entrada (pareado o no); backfill hecho sobre filas existentes sin categoría
- [x] Backfill CLI (`python -m app.scripts.recategorize`)
- [x] Dashboard mensual (backend `GET /dashboard` + pantalla mobile con dual hero y trend chart)
- [x] Tracker de deudas (backend CRUD `/debts` + pantalla mobile con bottom sheet)
- [x] Pareo de transferencias Itaú → Nequi activo end-to-end (parser Nequi Bre-B + matcher). Daviplata/Falabella pendientes de notificaciones transaccionales reales (ver PARSERS.md)

## Fase 1 — MVP (mes 1) ✅

### Sprint 3 — Parser + Categorización ✅

- [x] Parser modular de emails Itaú Colombia
- [x] Extracción: monto, comercio, fecha, últimos dígitos de tarjeta, tipo (débito/crédito)
- [x] Gmail sync end-to-end con dedupe por `message_id`
- [x] Categorización por reglas (7 categorías iniciales, case+accent-insensitive)
- [x] Backfill CLI para recategorizar filas existentes
- [x] Endpoint GET /transactions con filtros por mes y categoría
- [x] Endpoint GET /transactions/summary

### Sprint 4 — Dashboard + Deudas ✅

- [x] Dashboard backend: `GET /dashboard` — tendencia 6 meses, snapshot mes actual, totales de deuda (3 queries concurrentes)
- [x] CRUD de deudas: banco, monto, tasa de interés, pago mínimo (`GET/POST /debts`, `PATCH/DELETE /debts/{id}`)
- [x] Pantallas mobile: Dashboard, Transactions, DebtTracker (react-query + chart-kit + bottom sheet; ver `docs/superpowers/specs/2026-07-01-mobile-screens-design.md`)
- [x] Sync automático con cron (APScheduler en lifespan, `SYNC_INTERVAL_HOURS`, default 6h)
- [x] Transfer matcher (`app/services/transfer_matcher.py`) + migración `is_pairing_candidate` + `transfer_pair_id` — lado crédito inerte hasta tener parsers de Nequi/Daviplata/Falabella (ver PARSERS.md)

## Fase 2 — Entender patrones (mes 2)

- [x] Reconciliación con extracto mensual Itaú: parser del email de cierre mensual + job que cruza contra la DB, marca diferencias y agrega lo que solo aparece ahí (intereses, comisiones, cuotas de manejo). Las notificaciones por transacción siguen siendo la fuente de tiempo real; el extracto es backfill autoritativo.
  - [x] Versión CLI manual: `python -m app.scripts.reconcile_statement <csv> --account <n>` — cruza CSV del extracto por (fecha local ±1 día, monto, tipo), inserta faltantes con ref idempotente `statement:*`. CSVs en `backend/statements/` (gitignoreado).
  - [x] Parser automático: `POST /gmail/sync-statements` detecta el email de `extractos@clienteitau.co`, baja el PDF adjunto (protegido con cédula vía `ITAU_STATEMENT_PDF_PASSWORD`), extrae movimientos (`app/parsers/itau_statement.py`) y reconcilia (`app/services/statement_reconciler.py`, compartido con el CLI). Ver "Extracto mensual Itaú" en `PARSERS.md` para gotchas (fuente CID rota en páginas de encabezado, periodo inferido de la fecha del email).
- [x] Presupuesto por categoría con alertas al 80% y 100% — tabla `budgets` (unique user+category), `PUT/DELETE /budgets/{category}` + `GET /budgets/status` (spent/pct/estado por mes local), tab mobile "Presupuesto" con barras de progreso y sheet de edición, badges ⚠️/🔴 en Dashboard. Alertas son in-app; push queda con "Resumen semanal". Sección "Presupuesto del mes" en Dashboard (`BudgetOverview`): barra total + barras por categoría con gastado/límite y %, tap navega al tab Presupuesto.
- [x] Detector de suscripciones recurrentes — `GET /subscriptions` (sin tabla nueva, calculado al vuelo como `/dashboard`): agrupa por comercio normalizado, clusteriza por monto (±10%) y detecta cadencia (semanal/quincenal/mensual/anual) solo si todos los gaps entre ocurrencias caen en la misma ventana (`app/services/subscription_detector.py`, lógica pura testeada). Tab mobile "Suscripciones" con total mensualizado estimado y próximo cobro por comercio.
- [x] Resumen semanal automático (email) — cron `CronTrigger` lunes 8am hora local (`app/services/scheduler.py::send_weekly_summaries_job`), envía por usuario el resumen de la semana Mon-Sun anterior (gastado, recibido, breakdown por categoría) vía Resend (`app/services/email_sender.py`). Sin tabla nueva — se calcula al vuelo igual que dashboard/subscriptions. Salta usuarios sin actividad en la semana (no manda email vacío). Requiere `RESEND_API_KEY` en `.env`.
- [x] Estrategia de pago de deudas: modo avalancha vs bola de nieve — `GET /debts/strategy?extra_monthly=N` (sin tabla nueva, simulación pura en `app/services/debt_strategy.py`: interés EA→mensual, presupuesto total constante con rollover de mínimos, cap 600 meses si no converge). Compara ambas estrategias (meses hasta libre, intereses totales, orden de pago) y recomienda: avalancha si ahorra intereses, bola de nieve si empatan. Mobile: botón "Estrategia de pago" en Deudas abre sheet con input de abono extra y comparación.

## Fase 3 — Construir hábitos (mes 3) ✅

- [x] Metas de ahorro con fecha y progreso visual — tabla `savings_goals` (monto objetivo, `current_amount` reportado por el usuario — TrackIt no ve saldos, solo emails), CRUD `/goals` con `pct` calculado. Pantalla mobile "Metas de ahorro" (stack, acceso desde Dashboard) con barras de progreso y sheet de edición.
- [x] Flujo de caja proyectado — `GET /cashflow` (calculado al vuelo desde `income_sources` + `planned_payments`, lógica pura en `app/services/cash_flow.py`): ingresos fijos − compromisos = disponible mensual, próximo ingreso esperado, vencimientos próximos y checklist. Pantalla mobile "Plan del mes".
- [x] Alertas de gasto inusual — `GET /insights/unusual-spending` (`app/services/spending_anomalies.py`, puro): mes actual vs promedio de hasta 6 meses de historia por categoría; alerta si ≥1.5× el promedio, ≥$50k y ≥2 meses de baseline. Banner en Dashboard.
- [x] Score de salud financiera — `GET /insights/health-score` (`app/services/health_score.py`, puro): 0-100 en 4 componentes explicables — deuda 30 (carga de mínimos vs ingreso mensual), presupuestos 25, metas 25 (progreso promedio), gasto inusual 20. Sin datos configurados → crédito neutral parcial. Card en Dashboard con color por rango.
- [x] Calendario de ingresos configurable — tabla `income_sources` (una fila por depósito recurrente: quincena 1, quincena 2, bonificación), CRUD `/income-sources`. "Próximo ingreso: X el día N por $Y" en la pantalla Plan. La comparación contra el depósito real queda como mejora futura.
- [x] "Apartado" / dinero comprometido — tabla `planned_payments` (una tabla sirve apartados + recordatorios + checklist): el disponible calculado del `/cashflow` resta todos los compromisos del ingreso esperado. El banco sigue siendo la fuente de verdad del saldo.
- [x] Checklist de "pagar primero" — `checklist` en `/cashflow`: pagos ordenados deudas-primero (`is_debt_payment`) y luego por vencimiento más próximo. Sección "Al cobrar, pagá en este orden" en la pantalla Plan.
- [x] Check mensual de compromisos — `paid_month` ("YYYY-MM", migración `eab7d2db244a`) en `planned_payments`: tap en el checklist del Plan tacha/destacha el pago del mes (los pagados van al fondo, contador N/M); al cambiar el mes local el check se resetea solo, sin cron.
- [x] Recordatorios de pagos con fecha límite — `due_day` + `grace_days` en `planned_payments` (ej. arriendo: corte 24 + 15 días) → `deadline` y `days_left` en `/cashflow.upcoming`; mobile colorea vencimientos ≤3 días (rojo) y ≤7 (amarillo). Push notifications quedan para futuro; hoy es in-app.

## Fase 4 — Inteligencia (futuro)

- [x] Push notifications — tabla `push_tokens` (registro vía `POST /notifications/token` post-login en mobile con `expo-notifications`) + job diario 8am (`send_push_alerts_job`): presupuestos al 80/100%, vencimientos ≤3 días y gasto inusual, con dedupe por periodo en `notification_logs` (una alerta suena una vez por mes/vencimiento, no todos los días). Envío vía Expo Push API (`app/services/push_sender.py`); tokens muertos (`DeviceNotRegistered`) se purgan solos. Nota: en Expo Go (SDK 53+) push remoto no funciona — requiere development build; el registro falla silencioso en dev.
- [x] Cliente web — la app Expo exportada al navegador (static site `trackit-web` en Render), login y conexión de Gmail por redirect con `return_url` en allowlist; storage/alertas con shims web, sin push en web (ADR-009)
- [x] Coach financiero (Claude API): chat en la app (`/coach/chat`, pantalla Coach) con snapshot de tus datos y 3 botones (¿Puedo comprar esto?, Check-in de la quincena, ¿Me pasé?). Requiere `ANTHROPIC_API_KEY` en Render.
- [ ] Análisis de patrones con IA proactivo (alertas/insights sin preguntar)
- [x] Parser Davivienda (cuenta de nómina desde 2026-09): compras, PSE, abonos, transferencias a llave → Nequi pareadas (ver PARSERS.md)
- [x] Tarjetas de crédito conectadas por email, con remitente configurable desde la app (RappiCard primero): compras = gasto + suben la deuda, pagos bajan la deuda y su débito bancario pasa a `debt_payment`, el extracto actualiza mínimo y fecha límite (ver PARSERS.md)
- [x] Destino de un pago de deuda (2026-11-08): en "Editar movimiento", un débito marcado "Pago de deuda" se apunta a una deuda cargada a mano (`PATCH /transactions/{id}` con `debt_id`) y le baja el saldo; cambiarlo o quitarlo se lo devuelve. Las tarjetas leídas por email no se ofrecen: su email de pago ya baja la deuda.
- [x] Patrimonio — tablas `accounts` (Davivienda, Nequi, Efectivo) + `account_adjustments`, `GET /accounts`, `PUT /accounts/{kind}`, `POST /accounts/{kind}/reconcile`, `POST /transactions/cash`. El saldo se **calcula** (saldo inicial + movimientos de esa cuenta desde entonces + ajustes) usando `transactions.source`, nunca se acumula. Patrimonio neto = cuentas − deudas. Conciliar guarda la diferencia con el saldo real como ajuste visible ("sin explicar"), no como gasto. Pantalla mobile "Patrimonio" (acceso desde Inicio). Lógica en `app/services/net_worth.py`.
- [x] Gastos en efectivo con fecha — selector Hoy/Ayer/Anteayer/Otro día al crear y al editar (`occurred_at` en `POST /transactions/cash` y `PATCH`, solo filas `cash`). Un gasto anterior al último conteo de efectivo no vuelve a bajar el saldo: el último ajuste de conciliación absorbe la diferencia (`net_worth.reconciled_delta`).
- [x] Reglas por comercio — tabla `merchant_category_rules` ("contiene `d1` → mercado"), aplicadas en el sync antes de las reglas del sistema (`categorizer.categorize(merchant, user_rules)`). Al cambiar la categoría de un movimiento: Solo este / Este y los próximos / Todos (los anteriores solo se mueven si conservan la categoría automática). `GET/POST/DELETE /category-rules`, `GET /category-rules/suggestion`. Lista en Presupuesto. Renombrar o eliminar una categoría propia arrastra sus reglas.
- [ ] **Flujo de caja por quincenas** (diseño acordado el 2026-10-19). Quincenas 5–19 y 20–4; "libre de verdad" = saldo − plata de terceros − lo que vence antes de la próxima nómina − básicos − lo que las nóminas siguientes no alcanzan a cubrir.
  - [x] Etapa 1: núcleo puro `app/services/cash_position.py` (posición, estados confirmado/provisional/indeterminado, "¿Puedo comprar esto?").
  - [x] Etapa 2: `GET /cashflow/position` de solo lectura, armado con cuentas, `income_sources`, `planned_payments` y el último extracto de cada deuda (`app/services/cash_position_sources.py`). Las deudas aceptan la fecha límite cargada a mano (tarjetas sin email de extracto).
  - [x] Etapa 3: tablas `fund_holds` (plata de terceros, sección en Patrimonio) y `obligation_payments` (pagos parciales o adelantados por fecha de vencimiento; `from_cash` registra también el gasto en efectivo), `planned_payments.due_date` (pagos de una sola vez) y `debts.planned_payment` ("cuánto pienso pagar", se usa el mayor contra el mínimo). Las deudas cargadas a mano repiten su fecha cada mes.
  - [x] Etapa 4: tarjeta "Tu quincena" arriba en Inicio (`FortnightCard`): libre de verdad, "te queda por pagar X de Y", pagos agrupados por nómina con tachado cuando están pagados y botón "Pagar" (monto parcial, efectivo o banco, día) → `POST /obligation-payments`. Reemplaza la lista de "Pagos fijos pendientes".
  - [x] Etapa 5a (2026-12-22): "cuánto podés gastar hoy". Los básicos (mercado, comida, transporte) salen de los presupuestos mensuales del usuario a la mitad por quincena y se apartan dentro de "libre" (`essentials_from_budgets`); `services/daily_allowance.py` reparte el libre entre los días hasta la próxima nómina y avisa cuando el gasto por gusto del día (sin básicos, deudas, transferencias ni cuentas fijas) pasa su parte (`allowance` en `GET /cashflow/position`, bloque "Hoy podés gastar" en Tu quincena). Además: un depósito mayor al esperado confirma el ingreso (la nómina que llega junto al quinquenio), el próximo extracto de una tarjeta por email es un estimado y no pide monto, y las cuentas variables (luz, gas, agua) piden el monto desde el día 7.
  - [ ] Etapa 5b+: topes discrecionales por quincena (hoy `budget_remaining` no se usa), "¿Puedo comprar esto?" en la app, alertas push de faltante o de pasarse del día.
  - [x] Tarjeta "Tu quincena": un subtotal "por pagar" por nómina en vez de un total junto, y el ahorro aparte (2026-12-28). El ahorro se reconoce por el nombre del pago ("Ahorro …").
  - [ ] **Diario de gasto + sobre de mercado** (pedido el 2026-12-27). Reutiliza `services/daily_allowance.py` y `allowance` de `GET /cashflow/position`.
    - **Sobre**: monto fijo por quincena que se entrega en efectivo a quien hace el mercado de la casa. Se aparta dentro de "libre" y, al entregarlo, cuenta como gasto de `mercado`, no como transferencia.
    - **Diario**: vista día a día de la quincena con gastado vs. tope del día, sobrante o faltante acumulado, desglose por categoría y nota libre por día.
    - Por definir: si el sobre es un `planned_payment` recurrente o una categoría propia; si el tope diario lo excluye; cómo mostrar días pasados.
  - [ ] **Línea de gustos con monto variable** (pedido el 2026-12-27): línea para cine, salidas y regalos con un monto que cambia mes a mes y que muestre cuánto queda en el día y la quincena. Se apoya en "Presupuesto por mes". Por definir: categoría propia o etiqueta sobre las existentes, y si los regalos van aparte.
- [x] Inicio como dashboard completo: indicadores del mes (gastado vs. mes pasado, recibido, patrimonio neto, deuda), ingresos vs. gastos 6 meses (`total_received` en `GET /dashboard`), top 5 categorías con % del gasto, últimos movimientos, metas con cuánto apartar por quincena y salud financiera desglosada con consejo.
- [ ] **Presupuesto por mes** (pedido el 2026-12-23): hoy cada tope de categoría es único y vale para todos los meses. Permitir fijar topes distintos por mes (ej. diciembre con más mercado o regalos) y ver/comparar meses anteriores. Por definir: tabla `budgets` con columna de mes (`YYYY-MM`) y los topes del mes anterior como valor por defecto, o un override solo para ese mes.
- [ ] Soporte para más bancos: Bancolombia, Nu Colombia
- [ ] Reporte mensual exportable en PDF
- [ ] Modo finanzas en pareja (gastos compartidos)
  - [x] Entrega 1 (2026-11-07): `transactions.shared_amount` (la parte que pone otra persona; el gasto cuenta solo `amount - shared_amount`, la cuenta baja por el total) + categoría `reimbursement` (la devolución no cuenta como Recibido). Se edita desde "Editar movimiento" → "Lo comparto".
  - [x] Entrega 3 (2026-11-09): cuentas por persona — tabla `contacts` + `transactions.contact_id`. Balance calculado (no guardado) en `services/contact_balance.py`: lo que pagó el usuario por el otro (`shared_amount`) − lo que pagó el otro por el usuario (filas `source="contact"`, no mueven cuentas, la parte propia cuenta como gasto) − reembolsos recibidos + reembolsos/préstamos enviados (`reimbursement` en un débito ya no cuenta como gasto). `POST /transactions/manual` para lo que llega por llave sin email (si es anterior a la última conciliación, el ajuste lo absorbe); si el email aparece después, el sync lo engancha a la fila tipeada (±3 días, mismo monto) en vez de duplicarla. Tarjeta "Compartido" con balance por persona, "Me pagó todo / Le pagué todo" y hoja "Movimiento con una persona".
  - [ ] Entrega 4: arriendo apartado entero desde la quincena del 5, con la parte fija de Jesús (550k) como plata del arriendo.
  - [x] Entrega 4 (2026-11-25): un gasto con varias personas — tabla `transaction_shares` (una parte por contacto); `shared_amount` queda como la suma, así los totales de gasto no cambian, y los balances leen las partes (`contact_balance.balance_effects`). `PATCH /transactions/{id}` con `shares: [{contact_id, amount}]` (`[]` = no compartido). "Lo comparto" → `ShareSplitEditor` (varias personas, "Dividir en partes iguales").
  - [x] Feedback 2026-12-04: ojo de privacidad en "Compartido" (montos enmascarados, persistido; hover en web / mantener apretado revela), hoja "¿Por qué este saldo?" por persona (`GET /transactions/shared/{contact_id}`: cada movimiento con su efecto), filtro por persona en Movimientos (`contact_id` en `GET /transactions`), selector de mes en Inicio (`GET /dashboard?month=`), y "Más adelante este mes" en Tu quincena (`later` en `/cashflow/position`: lo que vence después del horizonte, p. ej. el arriendo del 24, visible hasta pagarlo, fuera de "libre").
  - [x] Entrega 2 (2026-11-07): pagos fijos cada N meses (`every_months` + `first_month`; agua cada 2), monto variable → estimado (`amount_varies`), parte compartida (`shared_pct`, "te devuelven X" en Tu quincena) + tarjeta "Compartido" en Inicio (`GET /transactions/shared`: te deben = partes de otros − reembolsos).

## Principios de ingeniería

- Antes de implementar una feature, verificar que no bloquea features futuras del roadmap
- Parser architecture debe ser extensible (BaseBankParser)
- Nunca guardar credenciales bancarias, solo OAuth tokens encriptados con Fernet
- Mobile-first: toda feature debe tener pantalla en Expo antes de considerarse completa
- Tests para todos los parsers (casos reales de emails)
