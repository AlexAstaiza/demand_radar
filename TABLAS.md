# Diccionario de tablas (esquema v5.2)

Qué hace cada tabla y con quién se conecta. **Las conexiones se generaron leyendo las claves foráneas de la base de datos real** (51 relaciones entre 26 tablas), no escritas de memoria. Las descripciones de "quién escribe" y "quién lee" son lo **previsto** en el diseño: ese código (`ingestion/`, `features/`, `decisions/`...) todavía no existe.

## Cómo leer este documento

- **Perfume vs. presentación.** `fragrances` es el perfume (lo que se analiza: Dior Sauvage EDT). `products` son sus tamaños y formatos (lo que se compra y se vende: 60 ml, 100 ml, decant).
- **Global vs. privado.** Las tablas de las secciones A a D son compartidas por todos los clientes. Las de la sección E son privadas de cada cliente y están protegidas con seguridad por fila (RLS): un cliente nunca ve datos de otro. Están marcadas con 🔒.
- **Crudo vs. derivado.** Lo crudo (`raw_payloads`, `signals`, `supplier_prices`, `sales_events`) es la fuente de verdad y no se pierde. Lo derivado (features, etapas, predicciones, oportunidades) se puede recalcular.
- **"Apunta a"** significa que la tabla necesita que exista una fila en la otra tabla (clave foránea). **"Es usada por"** son las tablas que apuntan a esta.

## Mapa general

```
regions ─┬─ tenants (cliente: tú = owner)
         └─ aparece también en signals, supplier..., features, predicciones, oportunidades...

fragrances (PERFUME) ──┬─ products (PRESENTACIONES: tamaño/formato)
                       │     ├─ supplier_products ── suppliers
                       │     ├─ supplier_prices   ── suppliers
                       │     ├─ sales_events 🔒   ── tenants
                       │     ├─ inventory 🔒      ── tenants
                       │     ├─ tenant_product_features_daily 🔒
                       │     └─ buy_recommendations 🔒 ── recommendation_actions 🔒
                       ├─ product_aliases
                       ├─ signals ── sources, scrape_runs
                       ├─ fragrance_features_daily
                       ├─ fragrance_trend_status
                       ├─ model_predictions ── model_versions
                       ├─ tenant_opportunities 🔒
                       └─ alerts 🔒

Vistas y función: signals_latest, signals_as_of (sobre signals);
fragrance_latest_features, fragrance_latest_trend_status (último estado por perfume).
```

## A. Catálogo (qué perfumes existen)

### `discovery_candidates`

Nombres que aparecen seguido en redes y que no están en tu catálogo: los posibles perfumes nuevos en tendencia. Cada candidato pasa por estados: nuevo, en revisión, promovido (se convierte en perfume del catálogo) o ignorado.

- **Apunta a:** `fragrances` (por `promoted_fragrance_id`).
- **Es usada por:** ninguna tabla (nadie depende de ella; se consulta directamente).
- **Escribe (previsto):** Recolectores y emparejador.
- **Lee (previsto):** Tú, al revisarlos.

### `fragrances`

El perfume como concepto: categoría + marca + nombre + concentración (Dior Sauvage EDT y Dior Sauvage EDP son perfumes distintos). Es la unidad de ANÁLISIS: las señales, las features, las etapas de tendencia y las predicciones son por perfume, no por tamaño. También guarda sus atributos (familia olfativa, género, nivel de precio, lanzamiento) y el volumen de búsqueda mensual cargado a mano (Ahrefs/SEMrush).

- **Apunta a:** ninguna tabla (es independiente).
- **Es usada por:** `alerts` (por `fragrance_id`); `buy_recommendations` (por `fragrance_id`); `discovery_candidates` (por `promoted_fragrance_id`); `fragrance_features_daily` (por `fragrance_id`); `fragrance_trend_status` (por `fragrance_id`); `model_predictions` (por `fragrance_id`); `product_aliases` (por `fragrance_id`); `products` (por `fragrance_id`); `signals` (por `fragrance_id`); `tenant_opportunities` (por `fragrance_id`).
- **Escribe (previsto):** `ingestion/manual_inputs.py` (carga del catálogo).
- **Lee (previsto):** Casi todo el sistema.
- **A tener en cuenta:** `updated_at` se actualiza solo (trigger).

### `product_aliases`

Los nombres con que se menciona un perfume ("khamrah", "lattafa khamrah", "#khamrah"). Sirve para reconocerlo en redes y en catálogos de mayoristas. Uno de los alias se marca como término de búsqueda: el texto exacto que se envía a Google Trends. Un alias no puede repetirse entre perfumes, así cada alias es inequívoco.

- **Apunta a:** `fragrances` (por `fragrance_id`).
- **Es usada por:** ninguna tabla (nadie depende de ella; se consulta directamente).
- **Escribe (previsto):** `manual_inputs.py` y `matching/product_matcher.py`.
- **Lee (previsto):** Los recolectores y el emparejador de nombres.
- **A tener en cuenta:** Los nombres genéricos ("sauvage", "oud") no se registran: usa marca + nombre + concentración.

### `products`

Cada presentación vendible de un perfume: 30 ml, 100 ml, decant, tester o set. Es la unidad de NEGOCIO: el inventario, las ventas, los precios de mayoristas y las recomendaciones de compra son por presentación. La unicidad usa `size_ml` (un número), no el texto del tamaño, para que "100 ml" y "100ml" no se dupliquen.

- **Apunta a:** `fragrances` (por `fragrance_id`).
- **Es usada por:** `alerts` (por `product_id`); `buy_recommendations` (por `product_id`, `(product_id, fragrance_id)`); `inventory` (por `product_id`); `sales_events` (por `product_id`); `supplier_prices` (por `product_id`); `supplier_products` (por `product_id`); `tenant_opportunities` (por `product_id`, `(product_id, fragrance_id)`); `tenant_product_features_daily` (por `product_id`).
- **Escribe (previsto):** `ingestion/manual_inputs.py`.
- **Lee (previsto):** Inventario, ventas, mayoristas, recomendaciones y oportunidades.
- **A tener en cuenta:** `size_ml` = volumen total en ml (en un set, la suma de sus contenidos).

### `regions`

Lista oficial de regiones (Colombia, Cauca, Antioquia...). Cualquier tabla que guarde una región usa estos códigos, para que no aparezca "CO" escrito de una forma en un lado y distinto en otro. Admite jerarquía: Cauca pertenece a Colombia.

- **Apunta a:** `regions` (por `parent_code`).
- **Es usada por:** `buy_recommendations` (por `region_code`); `calendar_events` (por `region_code`); `fragrance_features_daily` (por `region_code`); `fragrance_trend_status` (por `region_code`); `model_predictions` (por `region_code`); `regions` (por `parent_code`); `sales_events` (por `region_code`); `signals` (por `region_code`); `tenant_opportunities` (por `region_code`); `tenant_product_features_daily` (por `region_code`); `tenants` (por `default_region_code`).
- **Escribe (previsto):** Tú, a mano (el esquema instala CO, CO-CAU y CO-ANT).
- **Lee (previsto):** Casi todas las tablas, para validar el código de región.

### `tenants` 🔒

Los clientes del sistema. Tú eres el cliente `owner`; los futuros suscriptores serán otras filas. Guarda su región por defecto, su WhatsApp y su plan. Todo dato privado (inventario, ventas, recomendaciones, oportunidades, alertas) cuelga de aquí.

- **Apunta a:** `regions` (por `default_region_code`).
- **Es usada por:** `alerts` (por `tenant_id`); `buy_recommendations` (por `tenant_id`); `inventory` (por `tenant_id`); `recommendation_actions` (por `tenant_id`); `sales_events` (por `tenant_id`); `tenant_opportunities` (por `tenant_id`); `tenant_product_features_daily` (por `tenant_id`).
- **Escribe (previsto):** Tú / el registro de clientes.
- **Lee (previsto):** Todas las tablas privadas, por `tenant_id`.
- **A tener en cuenta:** Se identifica por `tenant_slug`, nunca por número. Tiene seguridad por fila (RLS).

## B. Ingesta (de dónde vienen los datos)

### `pipeline_runs`

Lo mismo que `scrape_runs`, pero para las etapas internas: ingesta, cálculo de features, refresco de vistas, entrenamiento, predicción, evaluación, decisiones y alertas.

- **Apunta a:** ninguna tabla (es independiente).
- **Es usada por:** ninguna tabla (nadie depende de ella; se consulta directamente).
- **Escribe (previsto):** `scripts/run_daily.py` y cada etapa.
- **Lee (previsto):** Tú, para monitorear.
- **A tener en cuenta:** Si el cálculo diario falla, la vista materializada queda con datos de ayer: aquí lo notas.

### `raw_payloads`

Copia de la respuesta original de cada fuente (en JSON). Permite volver a interpretar los datos sin descargarlos otra vez. Es la tabla que más crece y necesita política de borrado.

- **Apunta a:** `scrape_runs` (por `run_id`); `sources` (por `source_id`).
- **Es usada por:** ninguna tabla (nadie depende de ella; se consulta directamente).
- **Escribe (previsto):** Los recolectores.
- **Lee (previsto):** Los procesos que reinterpretan datos.
- **A tener en cuenta:** Conservar también los términos de cada consulta de Trends, el ancla, la región y el intervalo.

### `scrape_runs`

Bitácora de cada descarga: de qué fuente, cuándo empezó y terminó, cuántas filas guardó y si salió bien, parcial o falló (con el error). Si un scraper se rompe, aquí ves desde cuándo.

- **Apunta a:** `sources` (por `source_id`).
- **Es usada por:** `raw_payloads` (por `run_id`); `signals` (por `run_id`).
- **Escribe (previsto):** Los recolectores.
- **Lee (previsto):** Tú, para monitorear.
- **A tener en cuenta:** Si el proceso muere, queda en `running`: al iniciar, hay que marcar como fallidas las corridas viejas.

### `signals`

El corazón de los datos: una fila por cada medición de un perfume en una fuente (índice de Trends, vistas, menciones...). Está VERSIONADA: si la fuente corrige un valor, se agrega una fila nueva en vez de sobrescribir. Cada fila guarda cuándo ocurrió el dato (`recorded_at`) y cuándo lo conoció el sistema (`collected_at`, nunca se falsea). Las cargas históricas se marcan `is_backfill`.

- **Apunta a:** `fragrances` (por `fragrance_id`); `regions` (por `region_code`); `scrape_runs` (por `run_id`); `sources` (por `source_id`).
- **Es usada por:** ninguna tabla (nadie depende de ella; se consulta directamente).
- **Escribe (previsto):** Los recolectores (`ingestion/*_fetcher.py`).
- **Lee (previsto):** `build_features.py`, a través de `signals_as_of` y `signals_latest`.
- **A tener en cuenta:** Particionar por mes solo cuando llegue a decenas de millones de filas.

### `sources`

Las fuentes de datos (Google Trends, TikTok, Reddit, YouTube, Instagram, Ahrefs, SEMrush, mayoristas), cada cuánto se actualizan y su configuración (por ejemplo, el término ancla de Trends).

- **Apunta a:** ninguna tabla (es independiente).
- **Es usada por:** `raw_payloads` (por `source_id`); `scrape_runs` (por `source_id`); `signals` (por `source_id`).
- **Escribe (previsto):** El esquema al instalarse; tú al cambiar la configuración.
- **Lee (previsto):** Los recolectores; `signals`, `scrape_runs` y `raw_payloads` apuntan aquí.
- **A tener en cuenta:** Agregar una fuente es insertar una fila, no cambiar el esquema.

## C. Negocio y mayoristas

### `calendar_events`

Fechas que mueven la demanda de perfumes (Amor y Amistad, Día de la Madre, Navidad, Black Friday...) con un peso.

- **Apunta a:** `regions` (por `region_code`).
- **Es usada por:** ninguna tabla (nadie depende de ella; se consulta directamente).
- **Escribe (previsto):** Tú, a mano.
- **Lee (previsto):** `build_features.py` (días al próximo evento).

### `sales_events` 🔒

Preventas, compras, ventas y devoluciones de cada cliente, por presentación, con canal (WhatsApp, Instagram, tienda...), precio y costo.

- **Apunta a:** `products` (por `product_id`); `regions` (por `region_code`); `tenants` (por `tenant_id`).
- **Es usada por:** ninguna tabla (nadie depende de ella; se consulta directamente).
- **Escribe (previsto):** Tú / la app del cliente.
- **Lee (previsto):** Cálculo de ventas y días de cobertura.
- **A tener en cuenta:** Para medir demanda se usa `sale + presale - return`; las compras (`purchase`) NO cuentan como demanda.

### `supplier_prices`

Historial de precio y disponibilidad de cada presentación en cada mayorista (una "foto" cada vez que se hace scraping). Da el costo real para calcular márgenes y señales: producto nuevo en catálogo, agotado, cambio de precio.

- **Apunta a:** `products` (por `product_id`); `suppliers` (por `supplier_id`).
- **Es usada por:** ninguna tabla (nadie depende de ella; se consulta directamente).
- **Escribe (previsto):** `wholesaler_scraper.py`.
- **Lee (previsto):** `build_features.py` y `decisions/`.
- **A tener en cuenta:** `recorded_at` = momento del scraping. `fx_rate` sirve si un mayorista cotiza en dólares.

### `supplier_products`

Cómo llama cada mayorista a cada producto suyo y a qué presentación tuya corresponde. Lo que no se pudo emparejar queda en estado `pending` para revisar a mano.

- **Apunta a:** `products` (por `product_id`); `suppliers` (por `supplier_id`).
- **Es usada por:** ninguna tabla (nadie depende de ella; se consulta directamente).
- **Escribe (previsto):** `wholesaler_scraper.py` y tú.
- **Lee (previsto):** El scraper, para saber a qué producto pertenece cada fila.
- **A tener en cuenta:** `updated_at` se actualiza solo (trigger).

### `suppliers`

Los mayoristas (Fragancias Colombia, Fragancias Medellín...) con su ciudad, pedido mínimo y tiempo de entrega.

- **Apunta a:** ninguna tabla (es independiente).
- **Es usada por:** `buy_recommendations` (por `supplier_id`); `recommendation_actions` (por `supplier_id`); `supplier_prices` (por `supplier_id`); `supplier_products` (por `supplier_id`).
- **Escribe (previsto):** Tú, a mano.
- **Lee (previsto):** Precios, mapeo de productos y recomendaciones.

## D. Features, tendencias y modelo

### `fragrance_features_daily`

Las "características" de cada perfume en cada día: cambio a 7 y 14 días, percentil de ranking, cuántas fuentes suben, estado de los mayoristas, calidad del dato... Es lo que lee el modelo. Cuando pasa el horizonte (7 o 14 días), se llenan las etiquetas con lo que realmente ocurrió. Cada fila dice con qué modo temporal se calculó.

- **Apunta a:** `fragrances` (por `fragrance_id`); `regions` (por `region_code`).
- **Es usada por:** ninguna tabla (nadie depende de ella; se consulta directamente).
- **Escribe (previsto):** `features/build_features.py`.
- **Lee (previsto):** El modelo, `classify_trends.py` y la vista materializada.
- **A tener en cuenta:** Una sola fila por perfume, región y fecha. Etiquetas futuras en NULL, nunca FALSE.

### `fragrance_trend_status`

La etapa de tendencia de cada perfume por día, clasificada con reglas: emergente, acelerada, estable, descendente o "sin datos suficientes". Incluye la bandera `possible_fad` (posible tendencia pasajera, que es una hipótesis, no una clase), las razones en JSON y la versión de reglas usada. Describe lo ya ocurrido; no predice.

- **Apunta a:** `fragrances` (por `fragrance_id`); `regions` (por `region_code`).
- **Es usada por:** ninguna tabla (nadie depende de ella; se consulta directamente).
- **Escribe (previsto):** `features/classify_trends.py`.
- **Lee (previsto):** `decisions/opportunities.py` y tú.
- **A tener en cuenta:** Los umbrales de las etapas se definen con datos reales.

### `model_predictions`

El ranking diario del modelo por perfume: probabilidad calibrada de que suba, puntaje de momentum y, cuando pasa el tiempo, el resultado real (`actual_outcome`) para medir si acertó.

- **Apunta a:** `fragrances` (por `fragrance_id`); `model_versions` (por `model_version`); `regions` (por `region_code`).
- **Es usada por:** `buy_recommendations` (por `(prediction_id, fragrance_id)`).
- **Escribe (previsto):** `models/train_and_predict.py` (predicción) y `models/evaluate.py` (resultado real).
- **Lee (previsto):** `decisions/`, la CLI y la futura API.
- **A tener en cuenta:** Una predicción por día, región, perfume, horizonte y versión de modelo.

### `model_versions`

Cada modelo entrenado: horizonte (7 o 14 días), modo temporal con que se entrenó, rango de fechas, parámetros y métricas.

- **Apunta a:** ninguna tabla (es independiente).
- **Es usada por:** `buy_recommendations` (por `model_version`); `model_predictions` (por `model_version`).
- **Escribe (previsto):** `models/train_and_predict.py`.
- **Lee (previsto):** `model_predictions` y `buy_recommendations`.
- **A tener en cuenta:** Una versión de modelo = un horizonte.

## E. Datos privados de cada cliente

### `alerts` 🔒

Los avisos pendientes de enviar a un cliente por CLI, WhatsApp o email: tendencia, stock bajo, riesgo de agotarse, producto nuevo, baja de precio, agotado en mayorista, oportunidad y riesgo de inventario parado.

- **Apunta a:** `fragrances` (por `fragrance_id`); `products` (por `product_id`); `tenants` (por `tenant_id`).
- **Es usada por:** ninguna tabla (nadie depende de ella; se consulta directamente).
- **Escribe (previsto):** Los procesos diarios.
- **Lee (previsto):** El envío de alertas (hoy CLI; mañana WhatsApp).
- **A tener en cuenta:** Antes de WhatsApp hace falta una clave de deduplicación.

### `buy_recommendations` 🔒

Cuánto comprar de qué presentación y a qué mayorista, por cliente y día. Guarda de dónde salió: una predicción del modelo (`basis = model`) o la regla simple (`baseline_rule`). La base garantiza que el producto recomendado sea del mismo perfume que la predicción.

- **Apunta a:** `fragrances` (por `fragrance_id`); `model_predictions` (por `(prediction_id, fragrance_id)`); `model_versions` (por `model_version`); `products` (por `product_id`, `(product_id, fragrance_id)`); `regions` (por `region_code`); `suppliers` (por `supplier_id`); `tenants` (por `tenant_id`).
- **Es usada por:** `recommendation_actions` (por `(rec_id, tenant_id)`).
- **Escribe (previsto):** `decisions/buy_recommendations.py`.
- **Lee (previsto):** El cliente, la CLI y la futura API.
- **A tener en cuenta:** Región de la recomendación y región de la predicción pueden ser distintas a propósito.

### `inventory` 🔒

Cuánto stock tiene cada cliente de cada presentación: físico, reservado (preventas) y vendible (calculado solo: físico menos reservado).

- **Apunta a:** `products` (por `product_id`); `tenants` (por `tenant_id`).
- **Es usada por:** ninguna tabla (nadie depende de ella; se consulta directamente).
- **Escribe (previsto):** Tú / la app del cliente.
- **Lee (previsto):** Oportunidades, recomendaciones y alertas.
- **A tener en cuenta:** Una ubicación por cliente. Varias tiendas necesitarían una tabla de ubicaciones.

### `recommendation_actions` 🔒

Qué hizo el cliente con cada recomendación (aceptó, rechazó, modificó, ignoró), cuántas unidades pidió y a qué costo. Cierra el ciclo para medir si el sistema realmente genera ventas.

- **Apunta a:** `buy_recommendations` (por `(rec_id, tenant_id)`); `suppliers` (por `supplier_id`); `tenants` (por `tenant_id`).
- **Es usada por:** ninguna tabla (nadie depende de ella; se consulta directamente).
- **Escribe (previsto):** El cliente / la app.
- **Lee (previsto):** Medición de resultados.
- **A tener en cuenta:** La acción debe ser del mismo cliente que la recomendación (lo garantiza la base).

### `tenant_opportunities` 🔒

Oportunidades y riesgos por cliente: la etapa del perfume cruzada con su inventario, con una acción sugerida (candidato a comprar, evaluar reposición, mantener, reposición normal, no reponer, riesgo de inventario parado u observar). Incluye perfumes que el cliente aún no tiene (`product_id` vacío).

- **Apunta a:** `fragrances` (por `fragrance_id`); `products` (por `product_id`, `(product_id, fragrance_id)`); `regions` (por `region_code`); `tenants` (por `tenant_id`).
- **Es usada por:** ninguna tabla (nadie depende de ella; se consulta directamente).
- **Escribe (previsto):** `decisions/opportunities.py` (proceso diario).
- **Lee (previsto):** El cliente, la CLI y la futura API (solo lectura).
- **A tener en cuenta:** Es una TABLA y no una vista a propósito: una vista sobre tablas con RLS filtraría datos entre clientes.

### `tenant_product_features_daily` 🔒

Características privadas de cada cliente por presentación: unidades vendidas, velocidad de venta, días de cobertura y margen. No entran al modelo global porque son privadas.

- **Apunta a:** `products` (por `product_id`); `regions` (por `region_code`); `tenants` (por `tenant_id`).
- **Es usada por:** ninguna tabla (nadie depende de ella; se consulta directamente).
- **Escribe (previsto):** `decisions/` (cálculo diario).
- **Lee (previsto):** `decisions/opportunities.py`.
- **A tener en cuenta:** Un margen negativo es válido (es un dato real).

## Vistas, vista materializada y funciones

| Objeto | Qué es | Qué hace | Lee de |
|---|---|---|---|
| `signals_latest` | Vista | Para cada observación, la versión más reciente conocida hoy (prefiere la captura en vivo sobre el backfill). | `signals` |
| `signals_as_of(fecha, modo, ...)` | Función | Lo que el sistema sabía en una fecha. Modo `strict` (solo lo conocido entonces, sin backfill) o `retrospective` (incluye la historia importada, no es un backtest estricto). Acepta filtros por perfume, región, métrica y desde; rechaza modo o fecha vacíos. | `signals` |
| `fragrance_latest_features` | Vista materializada | Último estado de las features por perfume y región, sin etiquetas. Se refresca una vez al terminar el cálculo diario (`REFRESH MATERIALIZED VIEW CONCURRENTLY`). | `fragrance_features_daily` |
| `fragrance_latest_trend_status` | Vista | Último estado de tendencia por perfume y región. | `fragrance_trend_status` |
| `current_tenant_id()` | Función | Devuelve el cliente declarado en la transacción actual; la usan las políticas de seguridad (RLS). | configuración de la sesión |
| `set_updated_at()` | Función de trigger | Actualiza `updated_at` en cada modificación de `fragrances`, `products`, `supplier_products` e `inventory`. | — |

## Todas las relaciones (lista completa)

Generada de la base de datos. Formato: tabla (columnas) → tabla a la que apunta.

| Tabla | Columnas | Apunta a | Columnas de destino |
|---|---|---|---|
| `alerts` | `fragrance_id` | `fragrances` | `fragrance_id` |
| `alerts` | `product_id` | `products` | `product_id` |
| `alerts` | `tenant_id` | `tenants` | `tenant_id` |
| `buy_recommendations` | `fragrance_id` | `fragrances` | `fragrance_id` |
| `buy_recommendations` | `prediction_id, fragrance_id` | `model_predictions` | `prediction_id, fragrance_id` |
| `buy_recommendations` | `model_version` | `model_versions` | `model_version` |
| `buy_recommendations` | `product_id` | `products` | `product_id` |
| `buy_recommendations` | `product_id, fragrance_id` | `products` | `product_id, fragrance_id` |
| `buy_recommendations` | `region_code` | `regions` | `region_code` |
| `buy_recommendations` | `supplier_id` | `suppliers` | `supplier_id` |
| `buy_recommendations` | `tenant_id` | `tenants` | `tenant_id` |
| `calendar_events` | `region_code` | `regions` | `region_code` |
| `discovery_candidates` | `promoted_fragrance_id` | `fragrances` | `fragrance_id` |
| `fragrance_features_daily` | `fragrance_id` | `fragrances` | `fragrance_id` |
| `fragrance_features_daily` | `region_code` | `regions` | `region_code` |
| `fragrance_trend_status` | `fragrance_id` | `fragrances` | `fragrance_id` |
| `fragrance_trend_status` | `region_code` | `regions` | `region_code` |
| `inventory` | `product_id` | `products` | `product_id` |
| `inventory` | `tenant_id` | `tenants` | `tenant_id` |
| `model_predictions` | `fragrance_id` | `fragrances` | `fragrance_id` |
| `model_predictions` | `model_version` | `model_versions` | `model_version` |
| `model_predictions` | `region_code` | `regions` | `region_code` |
| `product_aliases` | `fragrance_id` | `fragrances` | `fragrance_id` |
| `products` | `fragrance_id` | `fragrances` | `fragrance_id` |
| `raw_payloads` | `run_id` | `scrape_runs` | `run_id` |
| `raw_payloads` | `source_id` | `sources` | `source_id` |
| `recommendation_actions` | `rec_id, tenant_id` | `buy_recommendations` | `rec_id, tenant_id` |
| `recommendation_actions` | `supplier_id` | `suppliers` | `supplier_id` |
| `recommendation_actions` | `tenant_id` | `tenants` | `tenant_id` |
| `regions` | `parent_code` | `regions` | `region_code` |
| `sales_events` | `product_id` | `products` | `product_id` |
| `sales_events` | `region_code` | `regions` | `region_code` |
| `sales_events` | `tenant_id` | `tenants` | `tenant_id` |
| `scrape_runs` | `source_id` | `sources` | `source_id` |
| `signals` | `fragrance_id` | `fragrances` | `fragrance_id` |
| `signals` | `region_code` | `regions` | `region_code` |
| `signals` | `run_id` | `scrape_runs` | `run_id` |
| `signals` | `source_id` | `sources` | `source_id` |
| `supplier_prices` | `product_id` | `products` | `product_id` |
| `supplier_prices` | `supplier_id` | `suppliers` | `supplier_id` |
| `supplier_products` | `product_id` | `products` | `product_id` |
| `supplier_products` | `supplier_id` | `suppliers` | `supplier_id` |
| `tenant_opportunities` | `fragrance_id` | `fragrances` | `fragrance_id` |
| `tenant_opportunities` | `product_id` | `products` | `product_id` |
| `tenant_opportunities` | `product_id, fragrance_id` | `products` | `product_id, fragrance_id` |
| `tenant_opportunities` | `region_code` | `regions` | `region_code` |
| `tenant_opportunities` | `tenant_id` | `tenants` | `tenant_id` |
| `tenant_product_features_daily` | `product_id` | `products` | `product_id` |
| `tenant_product_features_daily` | `region_code` | `regions` | `region_code` |
| `tenant_product_features_daily` | `tenant_id` | `tenants` | `tenant_id` |
| `tenants` | `default_region_code` | `regions` | `region_code` |
