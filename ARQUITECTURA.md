# demand_radar: arquitectura (esquema v5.2)

Documento de referencia. Describe **exactamente** lo que contiene `schema.sql` v5.2: 26 tablas, 2 vistas (`signals_latest`, `fragrance_latest_trend_status`), 1 vista materializada (`fragrance_latest_features`) y 1 función de consulta temporal (`signals_as_of`). Si el SQL cambia, este documento debe cambiar con él.

**Estado (15 de diciembre de 2026):** Fase 0 terminada (27 de noviembre). El esquema está instalado en el PC del usuario (Ubuntu 24.04, PostgreSQL 16.15) y `verify_install.sql` dio 17 de 17 chequeos en OK. Fase 1 (catálogo) terminada. **Fase 2 en curso:** captura diaria con cron de Google Trends (49 perfumes), YouTube y las tiendas Fragancias Colombia y Disfragancias (Shopify, `/products.json` público); TikTok se registra a mano una vez por semana. El esquema sigue en v5.2 según lo reportado (no se ha vuelto a verificar). Ver `Fases/FASE_2_AVANCE.md`, `Fases/Bitacoras/` y `PENDIENTES.md`.

---

## 1. Objetivos y cómo los sirve el diseño

| Objetivo | Cómo lo resuelve |
|---|---|
| **Ganar dinero vendiendo lociones** | Reglas (hoy) y modelo (después) detectan qué perfumes suben; `decisions/` lo convierte en oportunidades y unidades a comprar por presentación. |
| **No quedarte con inventario parado** | La clasificación de tendencia se cruza con tu inventario y marca **riesgo de inventario parado** (tendencia en descenso con stock alto), además de las oportunidades. |
| **App por suscripción a futuro** | Datos globales de mercado separados de los datos privados de cada cliente (`tenant_id` + Row Level Security). |

---

## 2. Las cuatro capas

```
1. INGESTA          scripts que descargan señales (hoy secuencial; mañana workers)
        │ escriben series crudas y versionadas
        ▼
2. ALMACENAMIENTO   PostgreSQL: catálogo, señales, ventas, mayoristas
        │ lectura en lote
        ▼
3. FEATURES + ML    Python + pandas + XGBoost: features diarias, entrenamiento, predicción
        │ guardan resultados ya calculados
        ▼
4. SERVICIO         PostgreSQL (model_predictions, buy_recommendations, alerts)
                    hoy CLI en terminal; mañana API FastAPI y WhatsApp
```

El modelo nunca corre "en vivo": corre una vez al día, guarda el ranking en tablas con índice, y todo lo que consulta (CLI, API, WhatsApp) solo lee.

---

## 3. Estructura de carpetas

```
demand_radar/
├── .env / .env.example        credenciales (el .env va en .gitignore)
├── datos_privados/            hojas de precios, capturas de tiendas (wholesaler_snapshots.csv, raw_wholesalers/), tiktok_manual.csv y respaldos: NO se suben a git
├── requirements.txt
├── core/                      config.py (lee .env), db.py (conexión única)
├── db/
│   ├── schema.sql
│   ├── seleccion_inicial.txt  perfumes que se descargan de Trends (una línea por alias; 49 desde el 11-dic)
│   ├── seleccion_youtube.txt  misma lista para YouTube (copia de seleccion_inicial.txt)
│   ├── cargar_catalogo.sql    catálogo con precios del mayorista: solo en el PC, no se sube a git
│   └── migrations/            Alembic, desde que haya datos reales
├── ingestion/                 trends_fetcher, youtube_fetcher, descargador_web, wholesaler_scraper,
│                              (reddit_fetcher y manual_inputs: pendientes)
├── matching/                  product_matcher.py (pendiente; hoy el cruce vive en wholesaler_scraper: alias exactos + candidatos)
├── features/                  build_features.py, classify_trends.py (etapas por reglas)
├── models/                    baseline_rules.py, train_and_predict.py, evaluate.py
├── decisions/                 buy_recommendations.py ("compra X unidades"), opportunities.py (oportunidades y riesgos por cliente)
├── scripts/                   run_wholesalers.sh (cron de tiendas), consult_top.py, run_daily.py (orquestador, pendiente)
├── Fases/                     informes de fase y Bitacoras/ (una por día)
├── logs/                      trends.log, youtube.log, wholesalers.log (en .gitignore; las corridas manuales no escriben aquí)
└── tests/                     verify_install.sql (existe); test_schema.sql, test_rls.py, run_tests.sh (por recuperar)
```

---

## 4. Concepto central: perfume vs. presentación

| Nivel | Tabla | Qué es | Ejemplo | Qué cuelga de él |
|---|---|---|---|---|
| **Perfume** (unidad de análisis) | `fragrances` | Categoría + marca + nombre + concentración | Dior Sauvage EDT | alias, señales, features de mercado, predicciones |
| **Presentación** (unidad de negocio) | `products` | Un tamaño/formato vendible del perfume | Sauvage EDT 100 ml, 60 ml, decant 5 ml | inventario, ventas, precios de mayoristas, recomendaciones de compra |

**Por qué:** Google Trends, TikTok y Reddit miden el interés por el *perfume*; no existe "tendencia del frasco de 60 ml". En cambio el stock, el precio y la compra sí son por presentación. Sauvage EDT y Sauvage EDP son perfumes distintos (la concentración forma parte de la identidad).

Reglas:
- `products.size_ml` (numérico, volumen **total** en ml; en sets, la suma de contenidos) es la clave de unicidad. `variant_size` es solo una etiqueta para mostrar. Normalizar siempre a ml al insertar.
- `presentation_type`: `bottle`, `tester`, `decant`, `set`.
- Los sets de **un solo perfume** (por ejemplo, 3 × 30 ml del mismo perfume) se representan bien. Un set **mixto** (varios perfumes distintos) no queda representado completamente: `fragrance_id` identifica solo un perfume. Hasta que exista una tabla de componentes, no registrar sets mixtos.

---

## 5. Tablas, una por una

### A) Catálogo

| Tabla | Para qué sirve |
|---|---|
| `regions` | Lista única de códigos de región (`CO`, `CO-CAU`, `CO-ANT`). Todo `region_code` tiene clave foránea aquí. |
| `tenants` | Clientes. Se identifican por `tenant_slug` único (`owner`, `sandbox`...), **nunca por tener id 1**. Guarda WhatsApp, plan y `default_region_code`. |
| `fragrances` | El perfume, con sus atributos (subcategoría, concentración, género, familia olfativa, nivel de precio, lanzamiento) y `monthly_search_vol` (ancla manual Ahrefs/SEMrush; no es un dato universal). |
| `products` | Las presentaciones de cada perfume (ver sección 4). |
| `product_aliases` | Nombres con que se menciona un **perfume**; marca cuál es el término exacto de búsqueda (`is_search_term`, uno por perfume) y la confianza del emparejamiento. |
| `discovery_candidates` | Nombres que aparecen en redes y no están en el catálogo: tu mayor ventaja para detectar perfumes antes de que exploten. |

### B) Ingesta

| Tabla | Para qué sirve |
|---|---|
| `sources` | Fuentes (Google Trends, TikTok, Reddit...) con frecuencia y `config` JSON (término ancla, geo). |
| `scrape_runs` | Registro de cada descarga: estado, filas, error. |
| `pipeline_runs` | Igual, para etapas internas (features, refresh de la vista, entrenamiento, alertas). |
| `raw_payloads` | Respuesta cruda (JSONB). Permite reparsear sin volver a scrapear. Es la tabla que más crece. |
| `signals` | **Todas** las señales, en formato largo y **versionadas**: perfume, fuente, región, métrica, valor, `recorded_at`, `collected_at`, `is_backfill`. |
| `signals_latest` (vista) | Última versión conocida hoy de cada observación (captura en vivo antes que backfill). |
| `signals_as_of()` (función) | Lo que el sistema sabía en una fecha, en modo `strict` o `retrospective` (sección 6). |

### C) Negocio

| Tabla | Para qué sirve |
|---|---|
| `suppliers` | Mayoristas, con pedido mínimo y tiempo de entrega. |
| `supplier_products` | Cómo llama cada mayorista a cada presentación; `match_status = 'pending'` marca lo que falta por mapear. |
| `supplier_prices` | Histórico de precio, stock y productos nuevos por mayorista. `recorded_at` = momento del scraping. `fx_rate` para mayoristas en USD. |
| `sales_events` | Preventas, compras, ventas y devoluciones por cliente y presentación. |
| `calendar_events` | Fechas que mueven la demanda (Amor y Amistad, Día de la Madre, Navidad). |

### D) Features y modelo

| Tabla | Para qué sirve |
|---|---|
| `fragrance_features_daily` | Features de **mercado** por perfume y día + etiquetas de qué pasó 7 y 14 días después. Entrena XGBoost. Cada fila guarda su `temporal_mode`. Incluye percentil de ranking y calidad del dato (`n_sources_used`, `history_days`). |
| `fragrance_latest_features` (vista materializada) | Último estado por perfume, lectura instantánea. Columnas explícitas y sin etiquetas. |
| `fragrance_trend_status` | Etapa de tendencia de cada perfume por día (`emerging`, `accelerating`, `stable`, `declining`, `insufficient_data`), bandera `possible_fad`, razones en JSON y `rules_version`. Global y derivada (sección 6b). |
| `fragrance_latest_trend_status` (vista) | Último estado de tendencia por perfume. Es una vista normal porque la tabla es global (sin RLS). |
| `model_versions` | Cada modelo entrenado: horizonte, **`temporal_mode`** (obligatorio), rango, parámetros, métricas. |
| `model_predictions` | Ranking diario **por perfume**: probabilidad calibrada, `actual_outcome` (se llena después), calidad del dato. |

### E) Datos por cliente (privados)

| Tabla | Para qué sirve |
|---|---|
| `inventory` | Stock físico, reservado y vendible (`available_qty` calculado) por presentación. |
| `tenant_product_features_daily` | Features **privadas** (ventas, días de cobertura, margen). No entran al modelo global. |
| `buy_recommendations` | Cuánto comprar, de qué presentación y a qué mayorista. Guarda `fragrance_id`, `prediction_id` y `basis` (`model` o `baseline_rule`). |
| `recommendation_actions` | Si el cliente aceptó, rechazó o modificó cada recomendación; permite medir si el sistema genera ventas. |
| `tenant_opportunities` | Oportunidades y riesgos por cliente: tendencia del perfume cruzada con su inventario, con una acción sugerida. `product_id` nulo = perfume que aún no tienes. Tabla con RLS que escribe el proceso diario; la API solo lee (sección 6b). |
| `alerts` | Qué avisar y por qué canal (`cli`, `whatsapp`, `email`). Tipos: tendencia, stock bajo, riesgo de agotarse, producto nuevo, baja de precio, agotado en mayorista, **oportunidad** y **riesgo de inventario parado**. Se asocia a un perfume o a una presentación. |

### F) Triggers, comentarios y seguridad

- Trigger `set_updated_at()` en `fragrances`, `products`, `supplier_products` e `inventory`.
- `COMMENT ON COLUMN` en las columnas de semántica delicada (temporalidad, `size_ml`, `basis`).
- Row Level Security en 8 tablas privadas (sección 7).

---

## 6. Semántica temporal (lo que evita engañarte al medir el modelo)

Cada señal tiene dos instantes: `recorded_at` (a qué momento corresponde el dato) y `collected_at` (cuándo lo conoció realmente tu sistema, **nunca se falsea**). Las correcciones de una observación no la sobrescriben: se insertan como filas nuevas.

| Modo de `signals_as_of(fecha)` | Qué devuelve | Para qué sirve |
|---|---|---|
| **`strict`** | `recorded_at <= fecha` **y** `collected_at <= fecha` **y** sin backfills | Reconstruir lo que realmente se conocía. Único modo que puede llamarse backtest point-in-time. |
| **`retrospective`** | `recorded_at <= fecha` **y** (`collected_at <= fecha` **o** es backfill) | Aprovechar la historia descargada después. Es una reconstrucción, **no** un backtest estricto. |

En ambos, por cada observación se elige una sola versión: la captura en vivo antes que el backfill, y dentro de cada tipo la más reciente. La función acepta filtros opcionales (perfume, región, métrica, desde) para acotar la consulta; no se garantiza que aprovechen los índices con ese patrón, así que hay que medirla con `EXPLAIN (ANALYZE, BUFFERS)` con datos reales (si pesa, se reescribe con SQL dinámico). Un modo o una fecha `NULL` se rechazan con error, para que una consulta mal llamada no devuelva cero filas en silencio.

**Cómo se registra el modo (no basta con recordarlo):**
- `fragrance_features_daily.temporal_mode`: cómo se calculó cada fila.
- `model_versions.temporal_mode`: con qué modo se entrenó cada modelo.
- Entrenar y evaluar filtrando **un solo modo**; nunca comparar resultados de ambos como si fueran equivalentes. Una tabla puede tener filas `retrospective` para el pasado importado y `strict` para lo recolectado desde el inicio; el filtro las separa.
- **Límite conocido:** la clave primaria de `fragrance_features_daily` es `(fragrance_id, region_code, as_of_date)`, es decir, una sola fila por perfume, región y fecha. No se pueden guardar a la vez las versiones `strict` y `retrospective` de una misma fecha. Como la tabla es derivada (se recalcula desde `signals`), para comparar ambos modos sobre las mismas fechas basta reconstruirla en cada modo; si algún día hace falta tenerlos juntos, se incorpora el modo a la clave en una migración.

**Fechas y zona horaria:** convertir siempre con `(recorded_at AT TIME ZONE 'America/Bogota')::date`; nunca `recorded_at::date`, porque el resultado cambia según la zona horaria de la sesión.

**Cómo guarda la fecha `trends_fetcher.py` (Fase 2):** Google entrega cada día a las 00:00 UTC (la librería lo rotula así y no convierte nada). El código toma la fecha de Google tal cual y guarda `recorded_at` como la medianoche de Bogotá de esa fecha, para que `(recorded_at AT TIME ZONE 'America/Bogota')::date` devuelva el mismo día que muestra Google. Es una normalización de la etiqueta, no una hora de medición. `collected_at` es la hora real de la descarga (UTC) y nunca se falsea. No se usa el parámetro `tzs`: se probó (300 y el valor por defecto) y Google devolvió las mismas fechas con datos diarios.

**Google Trends y el backtest estricto:** Google recalcula retroactivamente los valores históricos, así que un dato descargado hoy no prueba qué se habría observado hace seis meses. El backtest estricto de Trends empieza el día que comienzas a guardar capturas. Al guardar cada captura, conserva en `raw_payloads` el término, los demás términos de esa misma consulta, el ancla, la región y el intervalo pedido.

---

## 6b. Tendencias y oportunidades (clasificación por reglas)

**Qué es y qué no es.** Clasifica lo que **ya ocurrió**; no predice. Es el primer entregable útil del proyecto: funciona con reglas simples antes de que XGBoost esté listo, y es la base contra la que se compara el modelo (`baseline_rules.py`).

**Etapas** (`fragrance_trend_status.stage`):

| Etapa | Significado |
|---|---|
| `emerging` | Sube desde un nivel bajo o medio, con aceleración. |
| `accelerating` | Nivel alto en subida, con aceleración y varias fuentes al alza. |
| `stable` | Pendiente cercana a cero y baja volatilidad. |
| `declining` | Pendiente negativa sostenida. |
| `insufficient_data` | Poca historia o pocas fuentes: **no se clasifica**, para no inventar certezas. |

**`possible_fad` es una bandera de riesgo, no una etapa.** Marca picos bruscos, una sola fuente o alta volatilidad, y puede coexistir con `accelerating` (un pico pasajero se ve como aceleración). Saber que algo fue pasajero requiere haberlo visto pasar; por ahora es una hipótesis.

**Qué miran las reglas (todo sale de `fragrance_features_daily`):** nivel (percentil), pendiente (cambio a 7 y 14 días), aceleración (esta semana frente a la anterior), amplitud (`social_sources_up`), volatilidad y calidad del dato (`history_days`, `n_sources_used`).

**Umbrales: no están definidos todavía, a propósito.** Se fijan mirando la distribución de datos reales, se versionan en `rules_version` y se validan: de los perfumes clasificados como `emerging`, ¿qué fracción creció de verdad en los 14 días siguientes? Cambiar un umbral implica una versión nueva y recalcular. Las razones de cada clasificación (métricas y umbrales que la dispararon) quedan en `reasons`.

**Oportunidades por cliente** (`tenant_opportunities`, la escribe `decisions/opportunities.py` una vez al día):

| Tendencia | Inventario del cliente | Acción (`action`) |
|---|---|---|
| `emerging` / `accelerating` | Sin stock | `candidate_to_stock`: candidato a comprar |
| `emerging` / `accelerating` | Cobertura baja | `evaluate_restock`: evaluar reposición |
| `emerging` / `accelerating` | Stock alto | `hold`: mantener, no comprar más |
| `stable` | Normal | `restock_normal`: reposición habitual |
| `declining` | Bajo | `do_not_restock`: no reponer |
| `declining` o `possible_fad` | Alto | `overstock_risk`: **riesgo de inventario parado** |
| `insufficient_data` u otros | Cualquiera | `watch`: observar |

Incluye perfumes que el cliente **no tiene** en inventario (`product_id` nulo), que suelen ser la oportunidad más valiosa. Los umbrales de "bajo" y "alto" (cobertura en días o unidades) también se definen con datos reales.

**Por qué es una tabla con RLS y no una vista.** Se probó: una vista normal que lee una tabla con RLS corre con los permisos de su dueño y se salta la política. El rol de la API, sin declarar cliente, veía 0 filas en la tabla directa y **3 filas a través de la vista**, es decir, los datos de todos los clientes. `security_invoker = true` lo corrige, pero solo existe desde PostgreSQL 15, y el esquema se diseñó cuando el mínimo era 14. Hoy el mínimo es 16, pero se mantiene la tabla con RLS: no depende de una opción de la vista y es la solución ya probada. Una prueba (`tests/test_schema.sql`, sección 8) falla si alguien crea una vista, normal o materializada, sobre una tabla con RLS.

**Limitaciones que hay que tener presentes:**
- Clasificar no es predecir: "acelerada" describe el pasado; si seguirá subiendo lo mide el modelo.
- Con poca historia o una sola fuente (Trends en Colombia tiene poco volumen y ruido), las etapas serán frágiles. Más fuentes, mejor.
- El inventario hay que alimentarlo: sin stock registrado no hay cruce. Los días de cobertura necesitan ventas; sin ellas, solo se compara el stock.
- No presentar las etapas a futuros suscriptores como certezas: son un indicador cuya tasa de acierto hay que medir antes.

---

## 7. Multi-cliente y seguridad (Row Level Security)

- Las ocho tablas privadas (`tenants`, `sales_events`, `inventory`, `buy_recommendations`, `recommendation_actions`, `alerts`, `tenant_product_features_daily`, `tenant_opportunities`) tienen RLS con la política `tenant_isolation`.
- `tenant_id` **no tiene valor por defecto**: la aplicación debe enviarlo siempre.
- Roles: `demand_radar_api` (permisos, sin login) y, creado en el despliegue, `demand_radar_app` (con login, miembro del anterior, sin superusuario ni `BYPASSRLS`, y que no sea dueño de las tablas). La contraseña no va en `schema.sql`.
- El dueño de las tablas y los superusuarios no pasan por RLS: los scripts del pipeline ven todo; la protección es para la API.
- RLS protege contra errores del código (una consulta sin filtro de cliente), no contra una inyección SQL.

**Protocolo obligatorio de la API**, dentro de cada transacción:

```sql
BEGIN;
SELECT set_config('app.current_tenant', '<id>', true);   -- true = solo esta transacción
-- ... consultas ...
COMMIT;
```

1. El `<id>` sale de la identidad **autenticada** en el backend, nunca de un valor enviado por el cliente.
2. La declaración y las consultas van en la misma transacción; no se consulta nada protegido antes.
3. Nunca usar `SET` a nivel de sesión (tercer parámetro `false`): con un pool de conexiones, una petición hereda el cliente de la anterior.
4. Si no se declara el cliente, las consultas devuelven **cero filas**, sin error: el código de la API debe verificar que quedó declarado.
5. Los permisos de lectura de tablas globales son iguales para todos los planes; limitar por plan (por ejemplo, top 5 al plan gratis) lo hace la API.
6. **Nunca crear vistas (normales o materializadas) sobre tablas con RLS**: filtran los datos de todos los clientes (sección 6b). Los resultados por cliente van en tablas con RLS. La API tiene `SELECT` sobre `tenant_opportunities` y `tenant_product_features_daily`, no escritura.

---

## 8. Reglas para el código (no se pueden expresar en SQL)

1. **Etiquetas futuras en `NULL`, nunca `FALSE`.** Entrenar solo con filas cuya etiqueta ya exista.
2. **Un solo `temporal_mode` por entrenamiento y evaluación**, registrado en `model_versions`.
3. **Demanda = `sale + presale - return`; excluir `purchase`.** Comprar más mercancía no significa más consumidores.
4. **Ventas propias fuera del modelo global.** Viven en `tenant_product_features_daily` y solo ajustan cantidades en `decisions/`.
5. **Piso en los denominadores y recorte de extremos** en porcentajes y ratios (Google Trends devuelve muchos ceros).
6. **Validar cada fila del scraper** (precio > 0, valores razonables); registrar y descartar las malas sin tumbar el lote. Los `CHECK` son la última defensa.
7. **Señales versionadas:** insertar con `ON CONFLICT (fragrance_id, source_id, region_code, metric, recorded_at, collected_at) DO NOTHING`; insertar una versión nueva solo si el valor cambió; recapturar solo una ventana reciente (30 a 90 días) cada día. La historia guardada nunca se recorta.
8. **Carga histórica:** `collected_at` = momento real de la descarga e `is_backfill = TRUE`.
9. **Alias:** normalizar (espacios, mayúsculas, acentos, puntuación); no registrar nombres genéricos ("sauvage", "oud"); usar marca + nombre + concentración. Ante la duda, no asignar: dejar en `discovery_candidates` o `match_status = 'pending'`. `UNIQUE(alias_norm)` es intencional.
10. **Tamaños:** normalizar a `size_ml` antes de insertar.
11. **Recomendaciones:** `basis = 'model'` exige `prediction_id`; la base verifica que el producto sea del mismo perfume que la predicción. `basis = 'baseline_rule'` se usa con la regla simple.
    - `decisions/` debe validar antes de insertar que `model_version` y `horizon_days` de la recomendación coincidan con los de su predicción (la base no lo garantiza todavía).
    - La **región no tiene por qué coincidir**: la predicción se calcula sobre `CO` nacional y la recomendación puede ser de la región del cliente (por ejemplo `CO-CAU`). No forzar esa igualdad.
12. **Definir "tendencia" por escrito** antes de calcular etiquetas (ejemplo: media futura al menos 25% mayor que la pasada, más un piso absoluto de búsqueda para no confundir ruido con tendencia).
13. **Validación por corte de tiempo**, nunca aleatoria, y siempre comparando contra la regla simple.
14. **Identificar clientes por `tenant_slug`**, nunca suponer ids (los ids no son consecutivos).
15. **Las etapas se calculan con reglas versionadas** (`rules_version`). Cambiar un umbral = versión nueva y recalcular. No presentar las etapas como predicciones.
16. **Usar `insufficient_data`** cuando `history_days` o `n_sources_used` no alcancen un mínimo (definirlo con datos reales). Nunca clasificar con poca evidencia.
17. **`possible_fad` es una bandera, no una etapa:** marcarla por pico brusco, una sola fuente o alta volatilidad, y llamarla "posible" en cualquier interfaz.
18. **`tenant_opportunities` la escribe solo el proceso diario** (rol dueño). La API la lee con el cliente declarado. Incluir perfumes sin inventario (`product_id` nulo).
19. **Si no hay ventas, `days_of_cover` queda `NULL`** y la acción se decide solo con el stock; no inventar un valor.
20. **Fechas:** `(recorded_at AT TIME ZONE 'America/Bogota')::date`, nunca `recorded_at::date` (cambia según la zona de la sesión).

---

## 8b. Reglas de recolección de fuentes externas

1. **Respetar cuotas, `Retry-After` y 429:** esperar, reducir el ritmo o detenerse; nunca insistir.
2. **Identificarse con honestidad:** un solo cliente con nombre y contacto real; nunca fingir ser un navegador o una persona.
3. **Conexión estable:** sin rotar proxies ni cambiar de identidad para esquivar límites.
4. **Detenerse ante CAPTCHA o bloqueo** y registrar la falla; no resolverlo ni rodearlo.
5. **Leer `robots.txt` y los términos de uso** antes de automatizar una fuente; si la prohíben (TikTok), no se automatiza.
6. **Una captura diaria por fuente** y sin repetir corridas manuales el mismo día.
7. **Guardar solo lo necesario** y mantener los datos de terceros fuera de git (`datos_privados/`).
8. **Descarga fallida no es dato:** no se anota como agotado ni como "no encontrado"; la corrida queda `partial` o `failed` en `scrape_runs`.
9. **Revisar antes de cada commit** (el repo es público) que no haya claves ni correos reales: `git grep --cached`.

---

## 9. Decisiones de diseño y su razón

1. **Señales crudas, normalización en Python con ventanas móviles.** Normalizar al insertar fija una ventana y puede filtrar información del futuro.
2. **Ranking como percentil, no como posición**: la posición cambia al agregar productos al catálogo. Un salto de percentil en 7 días suele predecir mejor que el score absoluto.
3. **Probabilidad calibrada en vez de "confianza".** XGBoost entrega una probabilidad; la calidad del dato se mide con `n_sources_used` e `history_days`.
4. **Datos globales vs. privados**, con `tenant_id` y RLS desde el inicio.
5. **Vista materializada** del último estado, refrescada una vez por batch (`REFRESH MATERIALIZED VIEW CONCURRENTLY fragrance_latest_features;`; la primera vez sin `CONCURRENTLY`). Si cambian columnas de `fragrance_features_daily`, hay que recrearla en una migración.
6. **Término ancla** en toda consulta de Google Trends, para que los valores sean comparables entre grupos. Se eligió **`lociones`** tras probar siete candidatos (`perfume`, `perfumes`, `locion`, `lattafa`, `fragancia`, `perfumes arabes` y `lociones`) con una sola ventana de 90 días y pocos perfumes; es una foto de un día, no una validación definitiva. Vive en `sources.config` (`anchor_term`) y el código la lee de ahí. Su valor diario queda solo en `raw_payloads`: no es un perfume, así que no va en `signals`. Trends compara máximo 5 términos por consulta: con el ancla quedan 4 perfumes por petición. Limitaciones vistas: el ancla puede caer a cero algunos días (se vio en una captura de la web, sin verificar en los datos guardados), puede subir en diciembre y, al ser pequeña, Google la redondea a enteros y mete ruido.
7. **Medir en `CO` nacional**, usar `CO-CAU` para ventas propias: a nivel de departamento Trends tiene poco volumen y mucho ruido.
8. **`calibrated_demand` reservada en `NULL`** hasta validar la calibración con el ancla (volumen ≈ score del producto / score del ancla × volumen absoluto del ancla, solo si van en la misma consulta).
9. **`supplier_prices.recorded_at` = momento del scraping**, no una vigencia publicada; por eso no hay `collected_at` ahí.
10. **Etapas por reglas antes que por modelo.** Son explicables ("sube porque aceleró y tiene tres fuentes al alza"), no dependen de entrenar nada y sirven de línea base para medir si XGBoost aporta.
11. **`possible_fad` como bandera y no como etapa**, porque un pico pasajero y una tendencia real se ven iguales hasta que pasa el tiempo.
12. **Oportunidades como tabla con RLS, no como vista** (ver 6b).
13. **El estado de tendencia es una fila por perfume, región y fecha** (se sobrescribe al reclasificar). Como es derivado, comparar dos versiones de reglas se hace recalculando; si algún día hace falta conservar ambas, se incorpora `rules_version` a la clave.
14. **Sin "perfume vigilado" en el esquema.** Qué se descarga de Trends lo decide la lista `db/seleccion_inicial.txt` (49 perfumes desde el 11-dic-2026; YouTube usa `db/seleccion_youtube.txt`, copia de la misma lista), no una columna; cambiar la lista no exige migrar nada.
15. **Reglas de la captura de Trends (`trends_fetcher.py`):** un grupo (4 perfumes + ancla) guarda su crudo y sus señales en una sola transacción; se descartan las filas parciales (el último día aún cambia) y se guardan los ceros (Google no distingue "sin dato" de 0); solo se reintentan los errores de red o de Google (`RequestException`, esperas de 60, 120 y 240 s), y un error de código detiene la corrida; pausa de 60 s entre grupos y `request_delay` de 2,0. Cron diario a las 21:00: `python -m ingestion.trends_fetcher`.
16. **Precios del mayorista fuera de git desde el 4-dic-2026.** `db/cargar_catalogo.sql` (122 precios de Fragancias Colombia del 27-nov) se dejó de seguir con `git rm --cached` y está en `.gitignore`, igual que `datos_privados/`. Las versiones anteriores siguen en el historial de commits; el dueño lo acepta y queda pendiente de consultar con un abogado.
17. **Cruce de proveedores estricto.** Un artículo se asigna solo si marca + nombre coinciden palabra por palabra con un alias; el tamaño, (Decant) y (Tester) se guardan aparte. Si sobra una palabra, va a `discovery_candidates` como duda, nunca se asigna solo. La cobertura se amplía con alias, no aflojando la regla. Sets, estuches, body sprays y cremas no se cruzan solos. RapidFuzz solo podría sugerir candidatos; embeddings descartados por ahora.
18. **Un cruce guardado no se corrige solo:** `persistir_en_postgres` conserva el `product_id` previo, así que al cambiar la regla hay que volver a evaluar lo ya guardado (se hizo el 14-dic-2026 con un recruce completo).
19. **Mayorista y venta al público son proveedores distintos.** Los precios al por mayor viven en `Fragancias Colombia Mayorista` (según la bitácora del 14-15 dic); las tiendas web y La Riviera van aparte, para no mezclar costo con precio de calle.
20. **Una sola captura diaria por tienda** y un precio por producto, tienda y día para el modelo. Una descarga fallida nunca cuenta como agotado.
21. **TikTok no se automatiza:** sus condiciones lo prohíben sin permiso y la API de investigación es solo académica. Se registra a mano una vez por semana desde el Creative Center en `datos_privados/tiktok_manual.csv`.
22. **`supplier_prices` solo recibe datos nuevos.** Única excepción: el 14-dic-2026 se rehicieron las 5 cargas del 13 y 14-dic con los cruces corregidos (autorizado por el dueño, con respaldo).

---

## 10. Qué NO está todavía (y cuándo se agrega)

| Pendiente | Por qué se deja | Se agrega cuando... |
|---|---|---|
| **Migraciones con Alembic** | Aún no hay datos que proteger. Ejecutar el esquema dos veces no migra tablas ni vistas existentes. | Haya datos reales: desde entonces, cada cambio de esquema es una migración. Mientras tanto, borrar y recrear la base. |
| **Particionar `raw_payloads`** por mes | Aún sin volumen. Es el mejor candidato: se eliminan particiones enteras al aplicar retención. | Empiece a crecer; mientras tanto, borrar en lotes de unas 10.000 filas. |
| **Particionar `signals` y `sales_events`** | ~10.000 filas/día de `signals` (3 a 4 millones al año). Particionar complica las claves. | Decenas de millones de filas; medir antes con `EXPLAIN (ANALYZE, BUFFERS)`. |
| **Tabla `fragrance_search_volumes`** (fuente, región, término, fecha) | Hoy es un dato manual, mensual y de una región. | Integres varias fuentes o regiones de Ahrefs/SEMrush. |
| **`valid_from` / `valid_until` en `supplier_prices`** | Ningún mayorista publica vigencias hoy. | Algún proveedor las publique. |
| **Índice único `(supplier_id, supplier_sku)`** | El scraper ya existe y los SKU de Shopify llegan, pero un mismo SKU puede repetirse entre tiendas y no se ha medido. | Revises los duplicados reales en `supplier_products`. |
| **`feature_version`** en features | No hay lógica de features que haya cambiado. | Antes del primer reentrenamiento tras cambiar el cálculo. |
| **`target_ratio_7d`** | Aún no se entrena a 7 días. | Entrenes el modelo de 7 días (con el umbral de tendencia definido). |
| **`dedupe_key` en `alerts`** | Las alertas van a la CLI. | Antes de WhatsApp (cada mensaje cuesta). |
| **Varias ubicaciones de inventario** (`locations`) | Una tienda por cliente basta. | Vendas desde varias tiendas o bodegas; decidirlo antes de desarrollar la API. |
| **Tabla de componentes de sets** | Sin sets en el catálogo aún. | Necesites el detalle de lo que contiene un set. |
| **FK compuesta `(model_version, horizon_days)`** | Una versión = un horizonte; basta nombrarlas distinto y validar en el pipeline. | Quieras que PostgreSQL lo garantice. |
| **FK compuesta recomendación → predicción** (versión de modelo y horizonte) | Se valida en `decisions/`; la región se deja libre a propósito. | Quieras que PostgreSQL también lo garantice (por ejemplo, eliminando las copias de `model_version` y `horizon_days` cuando `basis = 'model'`). |
| **`prediction_runs`, `prediction_outcomes`** | El `UNIQUE` actual da idempotencia diaria; el crecimiento real ya está en `target_ratio_14d`. | Necesites varias ejecuciones el mismo día o métricas de error por predicción. |
| **Umbrales de las etapas y de stock bajo/alto** | Dependen de la distribución de datos reales. | Tras una o dos semanas de capturas: fijarlos, registrarlos en `rules_version` y validar contra lo que pasó 14 días después. |
| **`possible_fad` como clase validada** | Hoy es una hipótesis. | Haya historia suficiente para ver qué picos resultaron pasajeros. |
| **Estado de cada oportunidad** (vista, descartada, accionada) | Basta con regenerar a diario. | Los clientes necesiten marcar lo que ya atendieron. |
| **Celery + Redis** | Un cron con `run_daily.py` alcanza para cientos de productos. | Muchos usuarios o scraping pesado en paralelo. |
| **API FastAPI y WhatsApp** | La CLI cubre el uso actual. WhatsApp exige la API oficial de Meta (plantillas aprobadas, costo por conversación). | Empiece la app; la API lee `model_predictions` y `buy_recommendations`. |
| **Agentes conectados a la base de cada cliente** | Cada cliente guarda sus datos distinto. | Fase muy posterior. |
| **TikTok e Instagram** | TikTok: decidido, no se automatiza (ver decisión 21); se usa el Creative Center a mano cada semana. Instagram: API limitada y scraping viola términos. | TikTok: solo si logras permiso por escrito. Instagram: solo si hace falta. |
| **Ahrefs / SEMrush por API** | De pago y caras. | Se mantienen manuales una vez al mes. |
| **Catálogo de métricas de `signals`**, fuentes relacionales de `discovery_candidates`, `rows_failed` en `scrape_runs`, `region_code` en `discovery_candidates`, valores permitidos de `fragrances.category` | Mejoras de comodidad sin urgencia. | Haya muchas fuentes o aparezcan errores de escritura. |

---

## 11. Riesgos conocidos

- **Pocos datos para XGBoost.** Con cientos de perfumes y poca historia puede memorizar el pasado. Bajar 12 meses de Google Trends, validar por corte de tiempo y comparar siempre contra `baseline_rules.py`. Si XGBoost no le gana a la regla, usar la regla.
- **Tendencia no es ganancia.** Un perfume que sube con margen bajo o 3 semanas de entrega puede no convenir: por eso existe `decisions/`.
- **El backtest estricto necesita tiempo.** Solo cuenta lo recolectado desde que empiezas a guardar capturas; la historia importada sirve para análisis retrospectivo.
- **Las etapas pueden dar una falsa sensación de certeza.** Con poca historia o una sola fuente son frágiles; medir su tasa de acierto antes de mostrarlas a terceros.
- **El cruce con inventario depende de que el inventario esté actualizado.** Un stock desactualizado produce oportunidades y riesgos equivocados.
- **Una vista sobre tablas con RLS filtra datos entre clientes** (comprobado). Hay una prueba que lo impide, pero depende de ejecutarla.
- **Las librerías de Google Trends (`pytrends`, `trendspy`) no son oficiales** y pueden bloquearse o romperse sin aviso: pausas, reintentos, registro de cada corrida y no depender de una sola fuente. La decisión de la fuente se toma en la Fase 2 (ver `PENDIENTES.md`). En la práctica (corridas 4, 6, 7 y 8, del 1 al 5 de diciembre de 2026) Google respondió 429 en 5, 5, 2 y 0 de los 10 grupos; los reintentos lo resolvieron salvo un grupo de la corrida 6, que se rindió y se recuperó en la siguiente. Es una muestra pequeña. La librería recomienda `request_delay=4.0` (hoy 2,0); no se cambió durante la semana de evaluación.
- **Google corrige valores de días ya pasados.** En la corrida 5, de 149 filas nuevas, 37 eran días nuevos y 112 eran valores corregidos. El versionado lo absorbe, pero hay que usar `signals_latest` y desconfiar de los últimos días. Aún no se midió qué tan grandes son las correcciones.
- **Capturas perdidas por PC apagado o suspendido.** Cron corre en el PC del usuario: si está apagado a las 21:00, esa corrida no ocurre y cron no la repite. Los valores de Trends se recuperan en la siguiente corrida (ventana de 90 días), pero se pierde el `collected_at` de ese día. Ya pasó más de una vez entre el 3 y el 5 de diciembre de 2026 y se recuperó a mano. Opciones sin decidir: otra hora, evitar la suspensión, `anacron` o un servidor pequeño.
- **Bloqueos 429 de las tiendas.** El 14-dic la corrida de las 20:15 falló en ambas tiendas desde la página 1 y no leyó productos. Una descarga fallida no debe guardarse como agotado ni como "no encontrado", y no se debe repetir la corrida el mismo día.
- **Cruce de nombres.** Flankers y variantes (VIP, Intense, Cloud Pink) se parecen al perfume base y cambian el producto. Por eso el cruce es exacto y lo dudoso queda en `discovery_candidates`; sin embargo, un cruce ya guardado no se corrige solo (decisión 18).
- **Precio al por mayor frente al de la web.** Se mezclaban y producían dispersiones de 1.4 veces o más; se separaron en proveedores distintos (decisión 19). Hay 108 filas del mayorista con el tamaño sin confirmar.
- **YouTube cuenta solo "ayer".** Si el cron no corre antes de medianoche, ese día no se recupera.
- **Corridas colgadas:** si el proceso muere, quedan en `running`. Además del `try/finally`, marcar como `failed` las corridas viejas al inicio (el SQL está comentado en `schema.sql`).
- **División entre cero** en features por los ceros de Trends.
- **El riesgo real del proyecto no es la base de datos sino las features, el emparejamiento de nombres y la definición de las etiquetas.** El esfuerzo restante se reparte aproximadamente 20% base de datos y 80% ingeniería de features, emparejamiento y backtest.
- **`signals_as_of` sin filtros recorre toda la tabla, y con filtros no se garantiza el uso de índices.** Usar siempre los filtros opcionales y medir con `EXPLAIN (ANALYZE, BUFFERS)` con datos reales; el rendimiento no se ha medido.
- **PgBouncer:** el patrón de la sección 7 funciona en modo transacción; si se usan sentencias preparadas (algunos drivers asíncronos), revisar la configuración de PgBouncer.

---

## 12. Instalación, migraciones y pruebas realizadas

**Instalar:** `psql -d <base> -f db/schema.sql` (PostgreSQL 16 o superior). Se puede ejecutar de nuevo sin errores, pero **no migra** tablas existentes ni redefine vistas ya creadas. Después, `psql -d <base> -f tests/verify_install.sql` debe dar 17 filas OK y un RESUMEN OK.

**Migraciones:** con la base vacía o experimental, borrar y recrear. Cuando haya datos reales, cambios solo mediante migraciones (Alembic), incluida la recreación de la vista materializada.

**Confirmado en el PC del usuario (27-nov-2026):** instalación en Ubuntu 24.04 con PostgreSQL 16.15 y `verify_install.sql` con 17 de 17 chequeos OK. Esto prueba que la estructura existe, no que las reglas funcionen.

**Confirmado en el PC del usuario (Fase 2, 1 al 5 de diciembre de 2026):** la captura diaria con cron (corrida 5, 2 de dic), una corrida parcial por límites de Google (corrida 6) y corridas manuales de recuperación (7 y 8, con 153 y 179 filas según lo que imprimió el script; aún sin confirmar con una consulta a `scrape_runs`). `rows_inserted` coincide con las filas de `signals` y los registros de `raw_payloads` coinciden con los grupos descargados en las corridas 2 a 6. La comparación con la web de Google Trends se hizo solo para `lattafa yara` y coincide. Respaldo hecho el 4-dic y verificado por su cierre; no se ha probado restaurarlo.

**Confirmado en el PC del usuario (Fase 2, 12 al 15 de diciembre de 2026):** YouTube corre de punta a punta (corrida 26, 49 filas nuevas). Las tiendas se cargaron con `--bd`. El 14-dic se volvieron a evaluar todos los cruces con la regla exacta (247 correctos, ninguno por cambiar, 2872 pendientes) y se rehicieron los precios de las 5 cargas del 13 y 14-dic (344 a 793 precios), con respaldos en `datos_privados/`. **No verificado por quien redacta:** la limpieza SQL, el cron de las 20:15 y los chequeos de calidad que reporta la bitácora del 14-15 dic.

**Pruebas hechas sobre la v5.2 en el entorno de pruebas del asistente** (PostgreSQL 16). **Aún sin correr en el PC del usuario:** `test_schema.sql`, `test_rls.py` y `run_tests.sh`. Los scripts están en `tests/` (ver `tests/README.md`), son auto-verificables (fallan con error si algo no se cumple) y se repiten con `bash tests/run_tests.sh`:

- Instalación en base limpia, dos ejecuciones seguidas, sin errores.
- Catálogo: tres tamaños de un perfume; "100 ml" escrito distinto no se duplica gracias a `size_ml`; `size_ml = 0` se rechaza.
- Señales: versiones múltiples de una observación; `signals_as_of` en `strict` (50 con la captura conocida, 58 tras la corrección, sin backfills) y en `retrospective` (incluye el backfill y prefiere la captura en vivo); modo inválido, modo `NULL` y fecha `NULL` rechazados; `signals_latest` coherente con ambos.
- `temporal_mode` obligatorio en `model_versions` y en `fragrance_features_daily`.
- Recomendaciones: la base rechaza un producto de otro perfume que la predicción, un `fragrance_id` que no corresponde, y `basis = 'model'` sin `prediction_id`; acepta la regla simple sin predicción; borrar un perfume cascadea sin romper.
- Estado de tendencia y oportunidades: etapa inexistente rechazada; `possible_fad` no es una etapa; `insufficient_data` permitido; oportunidad de un perfume sin inventario aceptada y duplicada rechazada; un producto de otro perfume, una acción inexistente, un stock negativo y una oportunidad sin cliente se rechazan; alertas de oportunidad y de riesgo aceptadas.
- Guardia de seguridad: falla si existe una vista (normal o materializada) que lea tablas con RLS. Se comprobó creando una vista peligrosa a propósito: la guardia la detectó.
- Zonas horarias: `signals_as_of` devuelve lo mismo con la sesión en UTC, Bogotá y Tokio; `recorded_at::date` cambia según la zona y `AT TIME ZONE 'America/Bogota'` es estable.
- RLS con una conexión real de un rol con login, sin superusuario ni `BYPASSRLS`: sin declarar cliente no ve filas; con `set_config(..., true)` solo las suyas; no hereda el cliente en la transacción siguiente; no consulta, modifica ni borra filas de otro cliente; no inserta en otro cliente; no escribe en tablas globales.
- **PgBouncer 1.22 en modo transacción, 9 clientes concurrentes sobre 2 conexiones reales, 2.700 transacciones:** 0 filas de otro cliente y 0 filas visibles sin declarar cliente. Como control, el patrón `set_config(..., false)` (a nivel de sesión) filtró datos en el 100% de las transacciones de verificación: confirma que la prueba es sensible y que solo el patrón transaccional es seguro.

**Hallazgos de las pruebas:** una vista normal sobre una tabla con RLS filtraba los datos de todos los clientes al rol de la API (3 filas visibles sin declarar cliente, 0 en la tabla directa), por eso las oportunidades son una tabla y existe la guardia; `signals_latest` preferiría un backfill reciente sobre una captura en vivo (corregido: usa el mismo criterio que `signals_as_of`); los ids de `tenants` no son consecutivos porque cada ejecución del esquema consume un valor de la secuencia (por eso se identifica por `tenant_slug`).

---

## 13. Orden de trabajo recomendado

1. ~~Ejecutar `schema.sql` en tu máquina y verificarlo.~~ **Hecho** (Fase 0, 17 de 17 OK).
2. Cargar catálogo (`fragrances`, `products` con `size_ml`), alias y término de búsqueda por perfume. **Hecho** (Fase 1: 125 perfumes con precios del mayorista).
3. `core/db.py` y `trends_fetcher.py`: descarga histórica (marcada `is_backfill`) y **capturas diarias desde el primer día**, con término ancla probado (`lociones`) y la fuente de Trends decidida (Fase 2). **Paso actual:** captura diaria con cron a las 21:00 desde el 2-dic; la decisión sobre `trendspy` se toma tras la semana de evaluación.
4. `build_features.py` y `classify_trends.py` (etapas por reglas, `baseline_rules.py`) en modo `retrospective` para la historia y `strict` para lo nuevo. Con una o dos semanas de datos, fijar los umbrales y versionarlos.
5. `decisions/opportunities.py`: cruzar las etapas con tu inventario y generar oportunidades y riesgos de inventario parado. Backtest: ¿habría ganado más siguiendo la regla que comprando a ojo? Reportar siempre el modo usado.
6. Solo entonces XGBoost, con probabilidades calibradas.
7. Compras pequeñas de los 3 a 5 primeros del ranking para validar en la práctica.
8. **Hecho o en curso:** YouTube (hecho), tiendas Fragancias Colombia y Disfragancias (en curso: cruce, limpieza y cron), TikTok manual (pendiente de crear el CSV). Después: Reddit y La Riviera.

**Recomendación:** congelar el esquema en esta versión y dejar que los datos reales muestren lo que falta. Una semana de capturas enseñará más que otra ronda de revisión del SQL.
