# Pendientes y cosas a tener en cuenta

Todo lo que **no está hecho todavía** pero conviene tener presente. Complementa a `ARQUITECTURA.md` (que describe lo que sí existe) y a `TABLAS.md` (qué hace cada tabla). Fecha de esta versión: 17 de diciembre de 2026 (la anterior era del 15 de diciembre). Nada de lo propuesto aquí se ha aplicado al esquema, **salvo un cambio hecho el 17-dic: `signals.metric` pasó de VARCHAR(40) a VARCHAR(80)** (ver sección 11). Los avances de ese día están resumidos en la sección 11.

**Estado del proyecto:** Fase 0 terminada (esquema v5.2 instalado en el PC del usuario, Ubuntu 24.04 con PostgreSQL 16.15, 17 de 17 chequeos de `verify_install.sql` en OK). Ver `FASE_0_INFORME.md`. Fase 1 (catálogo de 125 perfumes) terminada. **Fase 2 en curso** (captura diaria con cron de Google Trends, YouTube y las tiendas Fragancias Colombia y Disfragancias; TikTok diario con Apify y un temporizador de systemd desde el 17-dic, y La Riviera en prueba, ver sección 11; ver `Fases/FASE_2_AVANCE.md` y `Fases/Bitacoras/`).

---

## 1. Ideas nuevas para módulos futuros

Ambas ideas son de **línea de perfumes únicamente** y se acercan más a una tienda o catálogo que al radar de tendencias. No chocan con lo construido: comparten el catálogo (`fragrances`, `products`) y los precios de mayoristas (`supplier_prices`).

### 1.1 Alternativas y similares, con porcentaje de parecido

**Qué se quiere lograr.** Mostrar, junto a un perfume caro, su alternativa más económica y qué tan parecida es. Ejemplo planteado: Parfums de Marly Althaïr y una alternativa de menor precio con "97% de parecido". *Confirma los nombres reales antes de cargarlos: el dictado transcribió "Altair" y "Liquid Burn", y según entiendo los nombres comerciales son Althaïr (Parfums de Marly) y Liquid Brun (French Avenue).*

**Qué existe hoy.** Solo el catálogo de perfumes y los precios de mayoristas. No hay ninguna tabla de notas, similitud ni alternativas.

**Qué faltaría (propuesta, no aplicada).**

```sql
-- Notas olfativas de cada perfume (base para calcular el parecido)
CREATE TABLE fragrance_notes (
    fragrance_id INT NOT NULL REFERENCES fragrances(fragrance_id) ON DELETE CASCADE,
    note_norm    VARCHAR(80) NOT NULL,
    layer        VARCHAR(5)  NOT NULL CHECK (layer IN ('top','heart','base')),
    PRIMARY KEY (fragrance_id, note_norm, layer)
);

-- Alternativas: el perfume de referencia (el caro) y su alternativa
CREATE TABLE fragrance_alternatives (
    reference_fragrance_id   INT NOT NULL REFERENCES fragrances(fragrance_id) ON DELETE CASCADE,
    alternative_fragrance_id INT NOT NULL REFERENCES fragrances(fragrance_id) ON DELETE CASCADE,
    similarity_pct  NUMERIC(5,2) NOT NULL CHECK (similarity_pct BETWEEN 0 AND 100),
    basis           VARCHAR(16)  NOT NULL CHECK (basis IN ('notes_overlap','community_votes','manual')),
    evidence        JSONB,                       -- notas compartidas, número de votos, enlaces
    reviewed_by_human BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (reference_fragrance_id, alternative_fragrance_id),
    CHECK (reference_fragrance_id <> alternative_fragrance_id)
);
```

**De dónde sale el porcentaje (lo más importante).** No existe una medida objetiva de "97% parecido". Las opciones reales son:
- **Coincidencia de notas:** se puede calcular y explicar ("comparten 8 de 10 notas"), pero compartir notas no garantiza que huelan igual.
- **Votos de comunidades** (por ejemplo sitios y foros de fragancias): refleja opinión de usuarios; guarda cuántos votos hay.
- **Tu criterio manual,** marcado como revisado.

Los "97%" que circulan en tiendas suelen ser marketing, no una medición. Recomendación: mostrar siempre **con qué base** se calculó ("parecido por notas", "según N votos de la comunidad"), no un número sin origen.

**Cómo se conecta con el resto.**
- Con `supplier_prices` y `size_ml` se puede mostrar el ahorro: "Althaïr 100 ml cuesta $X; la alternativa cuesta $Y; ahorras Z%".
- Con el radar: si un perfume caro entra en tendencia, su alternativa económica podría subir también. Es una **hipótesis a probar con datos**, no un hecho.

**Cuidados.**
- No es lo mismo parecido que idéntico: la duración y la proyección pueden diferir. Conviene decirlo al cliente.
- *No soy abogado:* antes de publicar frases como "similar a [marca registrada]" o "clon de", revisa con un abogado las reglas de publicidad comparativa y de marcas.

**Cuándo.** No depende de series de tiempo, así que se puede hacer pronto con **curación manual** (30 a 50 pares) para la tienda, sin esperar semanas de datos.

### 1.2 Historial de precios, comparador y verificador de descuentos

**Qué se quiere lograr.**
1. Comparar quién vende más barato un mismo perfume (mismo tamaño y condición).
2. Guardar el historial de precios.
3. Verificar si un descuento es real comparándolo con ese historial (por ejemplo, detectar Black Fridays donde el precio sube antes de "rebajarse").

**Qué existe hoy.**
- `supplier_prices` guarda el precio de cada presentación en cada mayorista **a lo largo del tiempo** (historial).
- `products.size_ml` permite calcular el precio por mililitro y comparar tamaños distintos.
- `suppliers` y `supplier_products` mapean cada mayorista y cómo nombra sus productos.
- `calendar_events` permite marcar eventos como Black Friday.

**Qué faltaría (propuesta, no aplicada).**

| Falta | Para qué |
|---|---|
| `list_price` (precio "antes" anunciado), `is_on_sale` y descuento anunciado en `supplier_prices` | Comparar lo que el vendedor dice con lo que el historial muestra. |
| Tipo de vendedor en `suppliers` (`wholesaler`, `retailer`, `marketplace`) | Hoy `suppliers` está pensada para mayoristas (pedido mínimo, entrega). Para comparar precios al consumidor hay que incluir tiendas y marketplaces. |
| Envío e impuestos | Comparar el precio **final**, no solo el de lista. |
| Una tabla de verificaciones (veredicto por oferta y día, con la evidencia) | Guardar por qué se dijo "descuento real" o "inflado". |

**Actualización (17-dic).** La Riviera (venta al público) ya se captura con `ingestion/riviera_scraper.py` y se guarda como proveedor `La Riviera Retail` en `suppliers`, bajo la fuente `wholesalers`: es el primer vendedor al consumidor y confirma que falta el tipo de vendedor. El scraper detecta el precio tachado (en la prueba salió una oferta: 322.000 frente a 460.000 en Armaf Odyssey Mandarin Sky; el selector no está verificado en más fichas), pero `supplier_prices` no tiene columna `list_price`, así que ese dato solo queda en el CSV/JSONL de `datos_privados/`.

**Cómo se calcularía el veredicto (reglas a definir con datos reales).**
- **Descuento real:** el precio actual está entre los más bajos del historial del mismo vendedor (por ejemplo, por debajo del percentil 10 de los últimos 90 días) y la caída frente a la mediana supera un umbral.
- **Descuento inflado:** el precio subió en los días previos al evento, o el precio "antes" anunciado nunca aparece en el historial.
- **Sin historial suficiente:** no se emite veredicto (igual que `insufficient_data` en las tendencias).

**Black Friday: ten esto presente.** El Black Friday de 2026 cae el **viernes 27 de noviembre (ya pasó)**. No hay historial suficiente para verificarlo este año. La verificación necesita **60 a 90 días de precios antes del evento**, así que empezar a guardar precios pronto permite verificar el Black Friday de 2027, además del Día de la Madre, Amor y Amistad y Navidad. Lo que se recoja *durante* este evento también servirá de historial.

**Cuidados.**
- Revisar `robots.txt` y los términos de uso de cada tienda antes de hacer scraping, y no saturar sus servidores. Algunos sitios necesitan un navegador automatizado; los marketplaces suelen tener API oficial.
- Comparar solo lo comparable: mismo tamaño, mismo tipo (sellado, tester, decant) y, de ser posible, vendedores confiables (un precio muy bajo puede ser un producto no original).
- *No soy abogado:* si vas a publicar "precio más bajo" o "descuento falso" sobre una tienda concreta, revisa con un abogado las reglas de publicidad y de protección al consumidor.

**Cuándo.** Capturar precios **empieza a dar valor desde el primer día** y no se puede recuperar hacia atrás, igual que las señales de tendencia. Es de lo primero que conviene poner a correr después del catálogo.

### 1.3 App para minoristas y mayoristas

La capa de tendencias es global y sirve a ambos, y `tenants` con RLS separa los datos privados. Pero `tenants` solo tiene plan (`owner`, `free`, `basic`, `pro`), no tipo de cliente, y la recomendación cambia (pedido mínimo, escalas de precio, ventas por cliente). Requiere migraciones y lógica nueva; el esquema sigue congelado. **Sin decidir.** Plan: seguir como herramienta propia 2 o 3 meses y preguntar a 5 o 10 vendedores si pagarían antes de hacer una app para otros. Competidores vistos el 2 de diciembre de 2026 (sin volver a verificar): WGSN, Heuritech y Trendalytics para empresas grandes, y herramientas de inventario para tiendas pequeñas desde unos 20 a 250 dólares al mes que predicen con las ventas propias; no se encontró una específica de perfumes.

### 1.4 Decants con control del frasco abierto

`products` ya admite el tipo `decant` con su tamaño en ml, pero `inventory` cuenta unidades enteras y no guarda cuántos ml quedan de un frasco abierto. Requiere una migración. **Sin decidir.** Tema legal: "decant de [marca]" (sección 6).

---

## 2. Decisiones que dependen de ti

- [x] **Sistema operativo y dónde vivirá la base de datos:** decidido. Linux (Ubuntu 24.04) en tu PC, PostgreSQL 16.15. Pendiente: si necesitas captura continua, valorar un equipo siempre encendido o un servidor (ver sección 5). Ya hubo capturas programadas perdidas por tener el PC apagado (3 a 5 de diciembre de 2026) y se recuperaron a mano.
- [x] **Catálogo inicial:** hecho (Fase 1). 125 perfumes con sus tamaños y alias; 49 elegidos en `db/seleccion_inicial.txt` para Trends (37 originales + 12 del 11-dic); YouTube usa `db/seleccion_youtube.txt`, copia de la misma lista.
- [ ] **Fuente de Google Trends** (ver sección 3). **En evaluación** con `trendspy` desde el 2 de diciembre de 2026: se decide tras una semana de corridas (ver `Fases/FASE_2_AVANCE.md`).
- [x] **Término ancla** de Trends: decidido, `lociones` (probado con siete candidatos en una sola ventana de 90 días; se puede revisar si da problemas).
- [ ] **Qué mayoristas y qué tiendas competidoras vigilar** (Fragancias Colombia, Fragancias Medellín y otras). **En curso (15-dic):** Fragancias Colombia y Disfragancias (Shopify, `/products.json` público) ya se capturan; La Riviera con scraper escrito y probado el 17-dic en 10 fichas (2 precios guardados); **falta leer sus términos de uso** (las páginas `/policies/...` dieron 404) y lanzar la corrida completa; Fragancias Medellín y otras sin decidir.
- [ ] **Cómo registrarás inventario y ventas** (a mano, hoja de cálculo, desde WhatsApp...). Sin ellos no hay cruce con oportunidades ni días de cobertura. Aplazado hasta comprar el primer lote.
- [ ] **Una tienda o varias** (varias ubicaciones requieren una tabla nueva).
- [ ] **Si venderás también en línea** (cambia el peso de los módulos 1.1 y 1.2).
- [ ] **Precios del mayorista (historial):** llegan como fotos con nombre y precio en un grupo de WhatsApp. Aplazado: las fotos quedan en el chat (comprobar que se descarguen en el teléfono). Plan: una hoja en `datos_privados/` con fecha, nombre en la foto, tamaño en ml y precio. **Actualización (15-dic):** las tiendas web se capturan con scraper desde el 13-dic. La lista al por mayor sigue llegando por fotos y, según la bitácora del 14-15 dic, se carga como `Fragancias Colombia Mayorista`, con 108 filas de tamaño sin confirmar (no verificado aquí).
- [x] **Repositorio público:** decidido (portafolio). Los precios del mayorista dejaron de subirse el 4 de diciembre de 2026; el historial anterior sigue visible (ver sección 5).

---

## 3. Riesgos externos que aparecieron

Ninguno bloquea la Fase 1. Se priorizan cuando llegue la fase indicada.

### 3.1 Acceso a Google Trends (Fase 2)

La librería `pytrends`, que el plan original usaba, está **archivada** (según blogs de terceros, desde abril de 2025), con su última versión publicada en 2023. Una prueba independiente de septiembre de 2026 reportó que los métodos de series de interés (los que necesitamos) aún funcionaban, pero los de búsquedas en tendencia devolvían error 404. Google también limita con fuerza las consultas automáticas (errores 429). Existe una API oficial de Trends en estado alfa con acceso solo por solicitud, y servicios de pago que hacen el scraping por ti.
- *Esta información proviene de blogs de terceros; no la he verificado con Google ni con el repositorio de la librería.*
- **Alternativa `trendspy`:** librería no oficial que lee los mismos endpoints del sitio de Google Trends, por lo que puede fallar igual (bloqueos, error 429, cambios de Google). Según el README de un proyecto de terceros, el límite se aplica por "huella" del cliente y los proxies o VPN no ayudan. No se verificó si sigue mantenida (se vieron versiones en PyPI hasta la 0.1.5, sin fecha de la última). **`trendspyg`** (con "g") es otro proyecto distinto; parte de sus funciones requiere abrir Chrome.
- **Qué necesitamos de Trends:** solo la serie en el tiempo (`interest_over_time`). Las consultas relacionadas y los temas relacionados, según un proyecto de terceros, tienen cuota casi nula para clientes automatizados.
- **Volumen esperado:** con 30 a 50 perfumes y 4 perfumes más el ancla por consulta (máximo 5 términos), son unas 10 a 13 consultas al día. Es poco, pero puede fallar de un día para otro.
- **Opciones:** (a) probar trendspy una semana con pausas largas y contar cuántas consultas fallan por día; (b) solicitar acceso a la API oficial; (c) pagar un servicio externo; (d) no depender de una sola fuente: Reddit y YouTube tienen APIs oficiales.
- **Lo que protege el diseño:** `signals` no depende de ninguna fuente; el recolector es un adaptador que se puede cambiar sin tocar la base. Aun así, hay que decidir antes de construirlo.
- *Revisa los términos de uso de cada opción.*
- **Resultados de la Fase 2 hasta ahora (1 al 5 de diciembre de 2026):**
  - Con nombre exacto, 7 de 37 perfumes tuvieron 10 o más días con dato en 90 días; 15 tuvieron 0 (foto de un día).
  - Google respondió 429 en 5, 5, 2 y 0 de los 10 grupos en las corridas 4, 6, 7 y 8. Los reintentos (60, 120 y 240 s) lo resolvieron salvo un grupo de la corrida 6. Cada corrida usa unas 10 consultas (37 perfumes en grupos de 4 + ancla).
  - Google corrige valores de días ya pasados: en la corrida 5, 37 filas eran días nuevos y 112 eran valores corregidos.
  - Comparación con la web para `lattafa yara`: la base coincide con la ventana de 90 días. Con 12 meses (puntos semanales) la misma serie aparece continua. Hipótesis sin comprobar: a escala diaria Google redondea a cero los volúmenes muy bajos, así que "días con dato" puede subestimar la señal. Pendiente: probar la ventana de 12 meses con un script aparte que no escriba en `signals`.

### 3.2 Otras fuentes (Fase 2 en adelante)

- **YouTube (API oficial):** según la documentación consultada el 3 de diciembre de 2026, cada proyecto tiene 100 llamadas diarias de búsqueda (`search.list`, 1 de cuota cada una) y 10.000 unidades diarias para el resto de los endpoints. Versiones anteriores hablaban de 10.000 unidades en total y 100 por búsqueda, y las páginas no coinciden del todo: **verificar en la consola del proyecto** al crear la clave. Con 37 perfumes cabe una búsqueda por perfume al día. Pedir más cuota exige una auditoría de cumplimiento. **Es la siguiente fuente a construir.** Primero decidir qué medir: videos nuevos por perfume en 7 días; las vistas después, porque son acumuladas y no diarias. **Actualización (15-dic):** ya construido (`youtube_fetcher.py`, cron 21:30, corrida 26 con 49 filas nuevas). La cuota real diaria y la restricción de la clave en Google Cloud Console siguen sin verificar.
- **Reddit:** API oficial. Según páginas consultadas el 4 de diciembre de 2026, el acceso gratis permite unas 100 consultas por minuto por cliente, pero el uso comercial (que incluye el de una empresa) exige un acuerdo aparte y de precio alto; las cifras no coinciden entre fuentes. Sirve para aprender o probar a pequeña escala, y no debe ser fuente del producto sin resolver esto. Confirmar en la página oficial y con un abogado.
- **TikTok:** API restringida (según las notas del proyecto). El Creative Center es público y Colombia aparece entre los países del tablero de hashtags, pero no tiene API oficial: hay scrapers de terceros (por ejemplo en Apify) y cumplir los términos de TikTok sería responsabilidad nuestra. Sospecha sin comprobar: el tablero solo muestra los hashtags más grandes y un perfume pequeño no aparecería. Revisar con el abogado antes de usarlo. **Decidido (15-dic):** no se automatiza (sus condiciones lo prohíben sin permiso escrito y la API de investigación es solo académica). Creative Center a mano una vez por semana, en `datos_privados/tiktok_manual.csv` (archivo aún por crear). **Revisado el 17-dic:** se construyó de todos modos un recolector automático con un actor de Apify (`ingestion/tiktok_fetcher.py`) que corre a diario (sección 11). Esto contradice la decisión del 15-dic, y **el motivo de esa decisión (los términos de uso de TikTok) sigue sin resolverse**: consultar al abogado antes de usar estos datos en un producto para terceros. El archivo `tiktok_manual.csv` no se creó y puede que ya no haga falta: decidir.
- **Instagram:** API limitada y el scraping viola términos. Dejar para el final o descartar.
- **Ahrefs y SEMrush:** la API de Semrush es de pago y cara (las cifras de precio no coinciden entre fuentes), así que se mantienen **manuales, una vez al mes**. Prueba gratis por hacer cuando se sepa qué perfumes están en tendencia: Semrush gratis permite unas 10 consultas al día en total (una página suya dice que el reporte gratis es solo mundial y sin historial; sin confirmar si da Colombia), y el generador de palabras clave de Ahrefs permite elegir país y muestra un volumen aproximado, a veces como rango. Nada de esto se ha probado. (El usuario los mencionó como apoyo; en el dictado aparecieron como "ASRAP".)
- Guardar cada captura cruda en `raw_payloads` y registrar cada corrida en `scrape_runs`: un recolector roto no avisa solo.

### 3.3 Versión mínima de PostgreSQL

PostgreSQL 14 dejó de recibir correcciones el **12 de noviembre de 2026**. **Estado:** `schema.sql` y `verify_install.sql` ya exigen 16 (en el PC hay 16.15). **Pendiente:** `ARQUITECTURA.md` y `tests/README.md` aún dicen "14 o superior"; cambiarlos a 16 al recuperarlos. Al subir el mínimo, se podría simplificar alguna decisión de seguridad que hoy se evita por compatibilidad con 14 (por ejemplo, `security_invoker` en vistas, que existe desde la 15). No tocar el esquema congelado sin una razón.

---

## 4. Pendientes técnicos del esquema

Resumen de la sección 10 de `ARQUITECTURA.md`, con el momento en que conviene agregar cada uno:

| Pendiente | Cuándo |
|---|---|
| Migraciones con Alembic | Cuando haya datos reales. Mientras tanto, borrar y recrear la base. |
| Particionar `raw_payloads` por mes | Cuando empiece a crecer (es el mejor candidato; no `signals`). |
| Particionar `signals` y `sales_events` | Decenas de millones de filas; medir antes con `EXPLAIN (ANALYZE, BUFFERS)`. |
| Tabla `fragrance_search_volumes` (fuente, región, término, fecha) | Al integrar varias fuentes o regiones de Ahrefs/SEMrush. |
| `feature_version` en las features | Antes del primer reentrenamiento tras cambiar el cálculo. |
| `target_ratio_7d` | Al entrenar el modelo a 7 días, con el umbral de tendencia definido. |
| `dedupe_key` en `alerts` | Antes de WhatsApp. |
| `valid_from` / `valid_until` en `supplier_prices` | Si algún proveedor publica vigencias. |
| Índice único por SKU de mayorista | El scraper ya existe: medir duplicados reales de SKU en `supplier_products` y decidir. |
| Varias ubicaciones de inventario | Si vendes desde varias tiendas. |
| Tabla de componentes de sets (para sets con perfumes distintos) | Si vendes sets mixtos. Hoy solo caben sets de un perfume. |
| Clave foránea compuesta recomendación → predicción (versión y horizonte) | Si quieres que la base lo garantice en vez de validarlo en código. |
| Estado de cada oportunidad (vista, descartada, accionada) | Cuando los clientes necesiten marcar lo atendido. |
| `prediction_runs`, `prediction_outcomes` | Si necesitas varias ejecuciones el mismo día o métricas de error por predicción. |
| Umbrales de las etapas y de stock "alto" o "bajo" | Con una o dos semanas de datos reales. |
| Columna propia para la serie en `signals` (por ejemplo `series_key`), dentro de la restricción única | Hoy cada hashtag de TikTok va dentro del nombre de la métrica (`hashtag_views:<hashtag>`, desde el 17-dic). Es estable, pero una columna propia sería más limpio. Hacerlo en un solo paso planificado, con `pg_dump` previo; afecta a la vista `signals_latest` y a la función `signals_as_of`. |
| Celery + Redis, API FastAPI, WhatsApp, agentes conectados a la base de cada cliente | Cuando exista la app de suscripción. |

---

## 5. Operación y seguridad

- **Respaldos.** Primer `pg_dump` hecho el 4 de diciembre de 2026 (`~/respaldos/respaldo_demand_radar_2026-12-04.sql`, 1,1 MB, 26 tablas, verificado por su cierre; es anterior a la corrida 7). **Sigue guardado solo en el PC** (decisión del usuario por ahora: sin copia externa) y **no se ha probado restaurarlo**. Las señales y los precios capturados no se pueden recuperar hacia atrás: repetir el respaldo cada cierto tiempo y, cuando se pueda, guardar una copia fuera del computador. El archivo contiene los precios del mayorista: no subirlo a git (está fuera de la carpeta del proyecto y `respaldo*.sql` está en `.gitignore`). **Actualización (15-dic):** el 14-dic se hizo otra copia completa antes de rehacer los cruces: `datos_privados/antes_cruces.sql` (34 MB, no se sube a git); tampoco se ha probado restaurarla. **Actualización (17-dic):** el cambio de `signals.metric` se hizo **sin un `pg_dump` previo** (la transacción protegía, pero conviene el hábito); la copia anterior era la del 14-dic. **Respaldo nuevo hecho el 18-dic** (`~/respaldos/respaldo_demand_radar_2026-12-18.sql`, 111 MB, sin probar la restauración).
- **Captura continua.** La captura corre con `cron` a las 21:00 (`0 21 * * * cd $HOME/Proyectos/demand_radar && .venv/bin/python -m ingestion.trends_fetcher >> logs/trends.log 2>&1`; antes estuvo a las 7 a. m.). Funciona (corrida 5, 2 de dic), pero **solo si el PC está encendido y despierto a esa hora**: ya falló varias veces (3 al 5 de dic) y se recuperó a mano con `python -m ingestion.trends_fetcher`. La siguiente corrida trae 90 días, pero se pierde el `collected_at` de ese día. Una corrida manual no escribe en `logs/trends.log`. Opciones sin decidir: otra hora, evitar la suspensión, `anacron` o un servidor pequeño en la nube. **Actualización (15-dic):** hoy hay tres corridas: tiendas a las 20:15 (`scripts/run_wholesalers.sh`, según la bitácora), Trends a las 21:00 y YouTube a las 21:30. Confirmar con `crontab -l` que no exista una segunda corrida de las tiendas (decisión: una por tienda al día). **Actualización (17-dic):** TikTok no usa `cron`: corre con un temporizador de systemd de usuario (`demand-radar-tiktok.timer`, 07:00, `Persistent=true`), que debería recuperar una corrida perdida cuando el PC vuelva a encenderse; **no está probado con un apagado real** ni con una corrida automática de madrugada. Las demás fuentes siguen con `cron`.
- **Monitoreo.** Revisa `scrape_runs` y `pipeline_runs`: un scraper roto no avisa solo.
- **Credenciales.** El archivo `.env` va en `.gitignore`; nunca subas contraseñas a un repositorio ni las pegues en un chat. No abras el puerto de PostgreSQL (5432) a internet. El `.env` actual existe y nunca estuvo en git (verificado con `git log --all -- .env`). La contraseña del usuario `postgres` no se ha cambiado (decisión del usuario por ahora). **Actualización (15-dic):** la contraseña de la base (`DB_PASSWORD`) quedó visible un momento en pantalla; no aparece en `~/.bash_history`. Sin rotar por decisión del usuario por ahora. **Actualización (17-dic):** el `.env` tenía el ID de usuario de Apify en lugar del token (error 401); se reemplazó por un token real, que no se pegó en el chat. El ID de usuario (no es el token) apareció en una captura. Recomendado: rotar el token de Apify por precaución.
- **Repositorio público.** Decisión del usuario (portafolio). `db/cargar_catalogo.sql` (122 precios de Fragancias Colombia del 27-nov) se dejó de seguir en git el 4 de diciembre de 2026 (commit `e3409c4`), junto con la carpeta `datos_privados/`; ambos están en `.gitignore`. **Las versiones anteriores siguen en el historial de commits**, visibles si el repositorio es público; el usuario lo acepta. Falta: confirmar en GitHub la visibilidad; buscar contraseñas con valor literal en los archivos guardados y revisar `core/config.py` sin imprimir claves; dejar una versión del catálogo sin precios para quien clone el repositorio.
- **`db/schema.sql` tiene `anchor_term` = `perfume`** en el `INSERT` de `sources`; la base real ya dice `lociones`. Quien cree la base desde cero quedaría con el ancla vieja. Es el cambio de un texto, no del esquema. Sin hacer, a la espera de la orden del usuario. **Actualización (17-dic):** en este mismo archivo sí se cambió la línea de `signals.metric` a VARCHAR(80) (copia previa en `db/schema.sql.bak`); `anchor_term` sigue en `perfume`.
- **Rol de la aplicación.** El esquema no crea `demand_radar_app` porque necesita una contraseña propia; se crea en el despliegue (instrucciones en `ARQUITECTURA.md`, sección 7). Mientras desarrollas, usar el usuario administrador es aceptable; para la API real, no.
- **Pruebas en tu máquina.** La estructura quedó verificada en tu PC (`verify_install.sql`: 17 de 17 OK). **Siguen sin correrse en tu PC** `test_schema.sql`, `test_rls.py` y `run_tests.sh` (las reglas, la RLS con un rol real y PgBouncer); solo se ejecutaron en el entorno de pruebas del asistente. Recuperar esos archivos y correrlos es un pendiente. **Tras el cambio de `signals.metric` (17-dic) no se volvió a correr `verify_install.sql`:** comprobar que sigue en 17 de 17.

---

## 6. Cuidados legales y de negocio

*No soy abogado; esto es una lista de temas para consultar, no asesoría.*

- **Publicidad comparativa y marcas** al decir "similar a" o "clon de" una marca registrada (módulo 1.1).
- **Afirmaciones sobre precios y descuentos** de terceros (módulo 1.2).
- **Datos personales de clientes** (por ejemplo, números de WhatsApp de suscriptores): revisa la normativa colombiana de protección de datos personales antes de guardarlos y usarlos.
- **Términos de uso y `robots.txt`** de las tiendas, mayoristas y plataformas de las que se extraen datos.
- **WhatsApp Business:** exige la API oficial de Meta, plantillas aprobadas y tiene costo por conversación.
- **Precios del mayorista ya publicados en el historial de git** (122 precios de Fragancias Colombia, lista del 27-nov-2026): consultar si es un problema y si conviene reescribir el historial o crear un repositorio nuevo.
- **Fotos de precios del grupo de WhatsApp del mayorista:** si se pueden guardar y usar, y si se pueden usar en un producto para terceros.
- **Datos de Semrush o Ahrefs** (aunque se tomen a mano) en un producto para terceros, y **condiciones comerciales de la API de Reddit**.
- **"Decant de [marca]":** uso del nombre de una marca al vender decants.
- **TikTok vía Apify:** términos de uso de TikTok y de Apify para un recolector automático de totales de hashtags, sobre todo si los datos van a un producto para terceros (ver 3.2).
- **La Riviera:** sus términos de uso no se han leído (las URLs `/policies/...` que buscó el scraper dieron 404; hay que localizarlos en el sitio).

---

## 7. Orden de fases sugerido

| Fase | Qué | Estado | Por qué en ese orden |
|---|---|---|---|
| 0 | Instalar PostgreSQL, cargar el esquema, verificar | **Hecha** (17 de 17 OK, 27-nov-2026) | Es la base de todo. |
| 1 | Catálogo inicial (30 a 50 perfumes) | **Hecha** (125 perfumes con precios del mayorista) | Sin catálogo no hay qué medir. |
| 2 | Decidir la fuente de Trends y el ancla; captura diaria de señales (y su historia) | **En curso** (ancla `lociones`; cron a las 21:00; semana de evaluación de `trendspy`; YouTube hecho el 15-dic; TikTok automático con Apify desde el 17-dic) | **Lo que no se captura hoy no se recupera.** |
| 3 | Captura de precios de mayoristas y tiendas | **En curso** (desde el 13-dic: Fragancias Colombia y Disfragancias; cruce, limpieza y cron por cerrar; La Riviera en prueba desde el 17-dic) | También acumula valor con el tiempo; es la base del módulo 1.2. |
| 4 | Etapas de tendencia y oportunidades (con 1 a 2 semanas de datos) | Pendiente | Primer entregable útil, sin necesidad de IA. |
| 5 | Alternativas y similares (módulo 1.1) | Pendiente | Curación manual; se puede adelantar si la tienda lo necesita. |
| 6 | Verificador de descuentos (módulo 1.2) | Pendiente | Necesita 60 a 90 días de historial. |
| 7 | Modelo XGBoost, solo si le gana a la regla simple | Pendiente | Con datos reales y validación por corte de tiempo. |
| 8 | App por suscripción, API y WhatsApp | Pendiente | Al final, cuando el producto ya demuestre valor. |

**Fuentes adicionales:** YouTube ya está construido. TikTok: automático con Apify desde el 17-dic (la decisión del 15-dic era manual; ver 3.2). Reddit y Semrush o Ahrefs quedan aplazados (sección 3.2).

---

## 8. Reglas para el código futuro (pendientes de aplicar)

- **Fechas:** usar siempre `(recorded_at AT TIME ZONE 'America/Bogota')::date`; nunca `recorded_at::date`, porque el resultado cambia según la zona horaria de la sesión (probado en `tests/test_schema.sql`, sección 9, en el entorno del asistente).

---

## 9. Archivos por recuperar o corregir

Se perdieron en el PC del usuario al borrar la carpeta del proyecto. `schema.sql` y `verify_install.sql` ya se regeneraron.

- Ya recuperados (están en el repositorio): `ARQUITECTURA.md` y `TABLAS.md`. **Siguen sin recuperar:** `tests/run_tests.sh`, `tests/test_schema.sql`, `tests/test_rls.py` y `tests/rls_fixture.sql` (en `tests/` solo están `README.md` y `verify_install.sql`).
- Al recuperar los que faltan, corregir: "PostgreSQL 14 o superior" por 16 si aparece en `tests/README.md` (en `ARQUITECTURA.md` ya no aparece); "v5.1" por v5.2 en el encabezado de `tests/test_schema.sql`; mencionar `verify_install.sql` en `tests/README.md`.
- Hacer una copia de seguridad de la carpeta del proyecto antes de borrar nada.


---

## 10. Pendientes añadidos el 15 de diciembre de 2026

Vienen de `Fases/Bitacoras/BITACORA_15_12_2026.md`; varios dependen de lo reportado por otro chat y no están verificados.

- [ ] Dejar **una sola** corrida diaria de las tiendas (revisar `crontab -l`).
- [ ] Confirmar que están aplicados el arreglo de decimales en `extraer_size_ml` y `arreglar_descarga_fallida.py`; revisar el "rotando proxy" que aún sale en el log y que se respete `Retry-After`.
- [ ] Revisar **Chance Eau Tendre** (quedó desvinculado) y agregar los alias pendientes de Disfragancias.
- [ ] Pedir al mayorista la lista con ml y el precio de Casamorati Lira de 30 ml ($245.000 en la lista frente a $850.000 en la web).
- [ ] Revisar la consulta de capturas distintas el mismo día.
- [ ] La Riviera (**parcial**): sitemap (946 URLs de producto) y `robots.txt` leídos; scraper escrito, probado y corrido completo sobre 48 fichas (18-dic). **Términos de uso sin leer** (las páginas `/policies/...` dan 404; buscarlos en el pie del sitio).
- [ ] Revisar si Disfragancias se cubre completo (se leían 3 páginas de un catálogo mayor).
- [ ] Agregar contacto real al agente HTTP de los scrapers de tiendas. (`riviera_scraper.py` ya lo exige: lee la variable de entorno `DEMAND_RADAR_CONTACTO` y se detiene si falta; confirmar que contenga el correo real y no el de ejemplo.) `datos_privados/tiktok_manual.csv`: sin crear; puede que ya no haga falta (ver 3.2).
- [ ] Decidir si los scripts `recruzar_v2.py` y `reconstruir_precios.py` se guardan en `scripts/` (hoy están en `datos_privados/`, sin versionar).
- [ ] Antes de cada commit: `git grep --cached` para buscar claves o correos reales (el repo es público).
- [ ] Dataset para el modelo: un precio por producto, tienda y día; distinguir "no mapeado" de "sin stock"; acumular varios días de corridas completas.

---

## 11. Avances del 17 de diciembre de 2026

Resumen de la sesión de trabajo de ese día. **Verificado** = se vio la salida en pantalla. **Sin verificar** = el código o el comando se entregó, pero no se vio el resultado.

### 11.1 Hecho (verificado)

- [x] **Base de datos.** `signals.metric` ampliada de VARCHAR(40) a VARCHAR(80); `signals_latest` recreada con la misma definición (5.624 filas; respaldo de la definición en `datos_privados/signals_latest_respaldo.sql`). `db/schema.sql` (línea 207) alineado; la función `signals_as_of` devuelve `SETOF signals` y toma el ancho nuevo sola.
- [x] **Verificado en la base:** la región `GLOBAL` existe; `sources` tiene `1 google_trends, 2 tiktok, 3 instagram, 4 reddit, 5 youtube, 6 ahrefs, 7 semrush, 8 wholesalers` (otras notas suponían TikTok = 5; en la base real es 2 y YouTube es 5); `signals.raw_ref` es `text`.
- [x] **TikTok (Apify).** Actor `neverempty/tiktok-hashtag-stats-scraper`. Token real en el `.env` (la prueba con `--probar lattafayara` respondió bien). `ingestion/tiktok_fetcher.py` guarda **una serie por hashtag** con métricas `hashtag_views:<hashtag>` y `hashtag_videos:<hashtag>`, región `GLOBAL`, fuente `tiktok`; consulta en lotes de 25; modos `--modo todos` y `--modo diario --top N`; descarta lecturas con `status` distinto de `ok` y caídas a menos de la mitad.
- [x] **Descubrimiento.** `ingestion/descubrir_hashtags.py`: 136 candidatos generados desde alias de nombre, 108 con lectura y 28 sin lectura o inexistentes. Se registraron 29 hashtags con al menos 500 videos (`--registrar --min-videos 500`); `#lattafayara` y `#khamrah` se agregaron a mano. **Hoy: 30 perfumes con seguimiento (de 125) y 31 hashtags**; el perfume 135 (Khamrah) tiene `#khamrah` y `#lattafakhamrah`.
- [x] **Corridas de TikTok:** 56 a 59 en estado `ok` (56: 2 filas, 57: 60, 58: 62, 59: 34). La 59 la lanzó systemd a mano.
- [x] **Automatización de TikTok.** `scripts/run_tiktok.sh` (escribe en `logs/tiktok_AAAAMMDD.log`) y un temporizador de systemd de usuario a las 07:00 con `Persistent=true`; el temporizador aparece activo con la próxima ejecución programada.
- [x] **Respaldo de la base (18-dic):** `~/respaldos/respaldo_demand_radar_2026-12-18.sql` (111 MB; el del 4-dic pesaba 1,1 MB, probablemente por `raw_payloads`, sin comprobar). Restauración sin probar.
- [x] **La Riviera: cruces verificados (18-dic).** De 10 fichas, 3 cruzaron con su alias exacto (9 P.M. EDP, 9 PM Night Out, Yara EDP) y 7 quedaron sin alias con candidato: Elixir Intense, Rebel, Pour Femme, Yara Moi, Yara Tous, Odyssey Mandarin Sky y Her Blossom (son perfumes distintos, correcto). `supplier_prices` tiene 17 filas para La Riviera en solo 3 productos (6, 5 y 6 filas).
- [x] **Dashboard v2** (`scripts/dashboard.py`) funcionando en localhost; pestañas de pendientes y documentación probadas. Las pestañas de precios y de pending no se han revisado todavía.
- [x] **La Riviera.** `ingestion/riviera_scraper.py` reescrito: precios con decimales, JSON-LD sin romperse, claves `Offers` sin distinguir mayúsculas, hora real por ficha, escritura incremental del JSONL, un fallo no tumba la corrida, parada tras 3 respuestas 403 o 429 seguidas, filtro por proporción de palabras del alias (`--umbral`, 0,6 por defecto), tamaño y concentración desde nombre y slug antes que la descripción, y precio tachado si existe. Prueba de 10 fichas (`--umbral 1.0`): sin errores, 2 precios guardados (9 PM y 9 PM Night Out), una oferta detectada (Armaf Odyssey Mandarin Sky, 322.000 frente a 460.000) y disponibilidad leída (`si`).

### 11.2 Hecho a medias o sin verificar

- [x] **La Riviera: arreglo del código interno** (`LATT-011`, `COD. BBY-007`): ya estaba aplicado en `_limpiar_titulo_para_alias` (línea 171 del scraper, 18-dic). Con él, `Lattafa Yara EDP` cruza con su alias.
- [ ] **La Riviera: `_gate_rechaza` no reconoce el formato del gate** (`evaluar_gate_politicas` devuelve un diccionario de `RegistroPolitica` con `estado` `ok` o `no_encontrado`). Hoy solo avisa y continúa. Pendiente adaptarlo.
- [x] **La Riviera: corrida completa (18-dic).** Con el umbral normal (0,6) pasan 48 de 946 URLs. Resultado de las 48 fichas: 48 `ok`, 0 errores, 3 cruzadas con su alias exacto (9 P.M. EDP, 9 PM Night Out, Yara EDP) y 45 sin cruce. Los 3 cruces son correctos. Se asume que se corrió con `--persistir` (sin comprobar: ver 11.3).
- [ ] **La Riviera: los precios son de venta al público** y se guardan en `supplier_prices` bajo `La Riviera Retail` y la fuente `wholesalers`: no mezclar con costos de compra.
- [ ] **`inventario_bd.py`** (inventario de solo lectura de la base): entregado, **no se ha corrido**.
- [x] **Temporizador de TikTok probado (18-dic):** la corrida 60 (`ok`, 62 filas) arrancó a las 12:51, no a las 07:00, lo que encaja con que `Persistent=true` recuperó la corrida perdida al encender el PC. No se vio el arranque de las 07:00 en un día con el PC encendido.
- [ ] **Costo de Apify:** la estimación (unos $0,001 por hashtag, a partir de $0,007 por 7 hashtags) no se ha comparado con la pestaña Usage. Saldo mostrado: $0,32 de $5 usados el 17-dic; el usuario planea agregar saldo.
- [ ] **Filas con el formato anterior** (`hashtag_views_total` y `hashtag_videos_total`, de las corridas 56 y 57): se esperan 62; **no se contaron ni se decidió si borrarlas**.

### 11.3 Pendiente nuevo

- [ ] **Decisión: política de hashtags.** Qué perfumes llevan más de un hashtag y cuáles. Probar variantes con `--probar` cuesta unos $0,001 cada una. Consideraciones: un video con dos hashtags cuenta en ambos (sirve para tendencia, no como alcance real); los hashtags genéricos (`#yara`, `#khamrah`) pueden mezclar otros temas; las variantes de una misma línea (por ejemplo Ariana Grande) son perfumes distintos y cada uno necesita el suyo.
- [ ] **Segundo descubrimiento de hashtags** (otras formas de escribir: marca antes o después, sin marca, variantes de ortografía) para subir de 30 de 125 perfumes. Nota: `--registrar` vuelve a consultar los 136 candidatos (costo duplicado: se gastaron ~$0,136 dos veces); conviene reutilizar el CSV.
- [ ] **`build_features.py`** sigue sin existir. Debe: leer las métricas de TikTok por prefijo; calcular el crecimiento sumando los cambios diarios de cada hashtag (agregar un hashtag no genera salto); tolerar huecos (si el valor no cambia en un día no se inserta fila); ignorar `hashtag_*_total`; tratar el primer intervalo de TikTok como parcial (la primera lectura fue a las ~22:58 y la automática corre a las 07:00); usar `(recorded_at AT TIME ZONE 'America/Bogota')::date` según la sección 8. El temporizador no siempre corre a las 07:00 (la corrida 60 salió a las 12:51 tras encender el PC): calcular el crecimiento con las horas reales de `collected_at`.
- [ ] **Regla de fechas (sección 8):** `inventario_bd.py` y la consulta de crecimiento sugerida el 17-dic usan `recorded_at::date`; corregir antes de usarlos como base de nada.
- [ ] **Comprobar que la corrida completa de La Riviera se guardó:** contar `supplier_products` por `match_status` para `La Riviera Retail` (se esperan unas 45 filas `pending` más 3 cruzadas) y que `supplier_prices` pasó de 17 a unas 20 filas.
- [ ] **Revisar a mano 2 posibles cruces perdidos de La Riviera:** `TOUS MORE MORE PINK EDT VAPO` (candidato `tous more more pink`; el ruido `VAPO` y el nombre largo como marca pueden impedir el cruce exacto) y `Swiss Arabian Heritage Vanilla 01 EXT PARF` (candidato `swiss arabian vanilla 01`). Si son el mismo perfume del catálogo, ajustar la limpieza del título.
- [ ] **Decidir si ampliar el catálogo con lo que vende La Riviera.** 45 fichas sin cruce, casi todas de árabes: línea Armaf Club de Nuit (Precieux, Untold, Sillage, Intense Woman, Urban Elixir, Milestone, Imperiale, Iconic), Swiss Arabian (Shaghaf y Heritage), Rasasi Hawas (Eclat, Elixir, Black, For Men), Afnan 9 P.M. (Rebel, Pour Femme, Elixir), Lattafa Yara Moi y Tous, Odyssey Mandarin, Tous. Cada una es un perfume distinto: no se cruzan con un alias parecido.
- [ ] **Filtro de La Riviera con muchos falsos positivos:** con 0,6 pasan 48 fichas y solo 3 cruzan, porque las variantes de una misma línea comparten palabras con el alias. No es dañino (el cruce exige alias exacto), pero gasta peticiones. Decidir si subir el umbral (por ejemplo a 0,8) tras ver qué perfumes del catálogo se pierden.
- [ ] **`supplier_prices` acumula una fila por corrida.** Entre el 15 y el 18-dic, 3 productos tienen 5 o 6 filas cada uno. No se verificó si los precios cambiaron entre filas ni si hay varias el mismo día. El dataset del modelo necesita un precio por producto, tienda y día (sección 10): decidir si se inserta solo cuando el precio cambia o si se conserva todo y se resume al construir las variables.
- [ ] **Correo de contacto real.** La prueba del 18-dic se lanzó con el texto de ejemplo `TU_CORREO_REAL` en `DEMAND_RADAR_CONTACTO`, y eso viajó en el agente de usuario. Usar el correo real en cada corrida.
- [ ] **Capturas en la nube o en un equipo siempre encendido (prioridad).** Hoy dependen de que el PC esté encendido: 3 corridas con `cron` (tiendas 20:15, Trends 21:00, YouTube 21:30) y TikTok con temporizador de systemd (07:00). Solo estaba mencionado como "opción sin decidir" en la sección 5; aquí queda como tarea. Pasos propuestos: (1) **Mientras tanto,** pasar las tres tareas de `cron` a temporizadores de systemd con `Persistent=true`, como TikTok: recuperan una corrida perdida cuando el PC vuelve a encenderse (no ayuda si el PC está apagado todo el día). (2) **Decidir dónde vive la base.** Una captura en la nube necesita escribir en PostgreSQL, que hoy está en el PC y no debe exponerse a internet (puerto 5432): o se mueve la base al mismo servidor (VM pequeña con PostgreSQL, o una base administrada gratuita) y el PC pasa a ser solo cliente, o la nube no sirve. (3) **Elegir proveedor** (una VM pequeña o gratuita; revisar condiciones y límites vigentes de cada uno, no verificados aquí). (4) **Riesgo de IP:** Google Trends y algunas tiendas bloquean más las IP de centros de datos (ya hubo errores 429 desde casa); probar una semana antes de apagar la captura local. (5) **Secretos:** el `.env` se crea a mano en el servidor, nunca en git; respaldos con `pg_dump` programados y copia fuera del servidor. (6) **Dashboard:** si va a la nube, necesita contraseña y HTTPS antes de abrirlo.
- [ ] **Filtro por prioridad (Top-N) para controlar costos y cuotas.** Ya existe en TikTok (`--modo diario --top N`: los perfumes con más videos; los que aún no tienen lecturas van primero), pero hoy se usa `--modo todos` (30 perfumes, ~$0,03 por corrida). Falta: definir el criterio (más videos o más crecimiento, cuando haya 1 a 2 semanas de datos), el valor de N y el reparto diario/semanal; aplicar la misma idea a YouTube (100 búsquedas al día) y a Trends; y mostrar en el dashboard cuántas consultas y cuánto saldo se gastó por fuente.
- [ ] **Salud diaria:** aviso automático cuando una corrida falla (hoy hay que mirar `scrape_runs`).
- [ ] **Git (repositorio público):** carpetas y archivos nuevos que revisar antes del próximo commit: `logs/`, `scripts/run_tiktok.sh`, `inventario_bd.py` y las copias de respaldo `ingestion/*.ok`, `ingestion/*.v1`, `ingestion/*.bak`, `db/schema.sql.bak`. Confirmar que `logs/` está en `.gitignore` y repetir el `git grep --cached` de la sección 10.
- [ ] **Limpieza de copias de respaldo** cuando todo esté estable: `db/schema.sql.bak`, `ingestion/tiktok_fetcher.py.v1`, `ingestion/riviera_scraper.py.ok`.
- [ ] **Decisiones de negocio y legales** de TikTok y La Riviera: ver 3.2 y 6.

### 11.4 Para decidir

- [ ] Política de hashtags (uno por perfume o varios con serie propia).
- [ ] Preparar o no el segundo descubrimiento.
- [ ] Lanzar la corrida completa de La Riviera, después de leer sus términos de uso.
- [ ] Qué hacer con `tiktok_manual.csv` y con la decisión del 15-dic sobre TikTok (3.2).

### 11.5 Archivos nuevos o modificados

`ingestion/riviera_scraper.py` (reescrito), `ingestion/tiktok_fetcher.py` (nuevo), `ingestion/descubrir_hashtags.py` (nuevo), `scripts/run_tiktok.sh` (nuevo), `inventario_bd.py` (nuevo, sin correr), `db/schema.sql` (línea 207), `datos_privados/signals_latest_respaldo.sql` (respaldo de la vista) y, fuera del proyecto, `~/.config/systemd/user/demand-radar-tiktok.service` y `.timer`.
