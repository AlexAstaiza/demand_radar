# Pendientes y cosas a tener en cuenta

Todo lo que **no está hecho todavía** pero conviene tener presente. Complementa a `ARQUITECTURA.md` (que describe lo que sí existe) y a `TABLAS.md` (qué hace cada tabla). Fecha de esta versión: 15 de diciembre de 2026 (la anterior era del 5 de diciembre). Nada de lo que está aquí se ha aplicado al esquema.

**Estado del proyecto:** Fase 0 terminada (esquema v5.2 instalado en el PC del usuario, Ubuntu 24.04 con PostgreSQL 16.15, 17 de 17 chequeos de `verify_install.sql` en OK). Ver `FASE_0_INFORME.md`. Fase 1 (catálogo de 125 perfumes) terminada. **Fase 2 en curso** (captura diaria con cron de Google Trends, YouTube y las tiendas Fragancias Colombia y Disfragancias; TikTok manual; ver `Fases/FASE_2_AVANCE.md` y `Fases/Bitacoras/`).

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

**Cómo se calcularía el veredicto (reglas a definir con datos reales).**
- **Descuento real:** el precio actual está entre los más bajos del historial del mismo vendedor (por ejemplo, por debajo del percentil 10 de los últimos 90 días) y la caída frente a la mediana supera un umbral.
- **Descuento inflado:** el precio subió en los días previos al evento, o el precio "antes" anunciado nunca aparece en el historial.
- **Sin historial suficiente:** no se emite veredicto (igual que `insufficient_data` en las tendencias).

**Black Friday: ten esto presente.** El Black Friday de 2026 cae el **viernes 27 de noviembre (hoy, en la fecha de esta versión)**. No hay historial suficiente para verificarlo este año. La verificación necesita **60 a 90 días de precios antes del evento**, así que empezar a guardar precios pronto permite verificar el Black Friday de 2027, además del Día de la Madre, Amor y Amistad y Navidad. Lo que se recoja *durante* este evento también servirá de historial.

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
- [ ] **Qué mayoristas y qué tiendas competidoras vigilar** (Fragancias Colombia, Fragancias Medellín y otras). **En curso (15-dic):** Fragancias Colombia y Disfragancias (Shopify, `/products.json` público) ya se capturan; La Riviera pendiente (no es Shopify: leer sitemap y términos antes); Fragancias Medellín y otras sin decidir.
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
- **TikTok:** API restringida (según las notas del proyecto). El Creative Center es público y Colombia aparece entre los países del tablero de hashtags, pero no tiene API oficial: hay scrapers de terceros (por ejemplo en Apify) y cumplir los términos de TikTok sería responsabilidad nuestra. Sospecha sin comprobar: el tablero solo muestra los hashtags más grandes y un perfume pequeño no aparecería. Revisar con el abogado antes de usarlo. **Decidido (15-dic):** no se automatiza (sus condiciones lo prohíben sin permiso escrito y la API de investigación es solo académica). Creative Center a mano una vez por semana, en `datos_privados/tiktok_manual.csv` (archivo aún por crear).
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
| Celery + Redis, API FastAPI, WhatsApp, agentes conectados a la base de cada cliente | Cuando exista la app de suscripción. |

---

## 5. Operación y seguridad

- **Respaldos.** Primer `pg_dump` hecho el 4 de diciembre de 2026 (`~/respaldos/respaldo_demand_radar_2026-12-04.sql`, 1,1 MB, 26 tablas, verificado por su cierre; es anterior a la corrida 7). **Sigue guardado solo en el PC** (decisión del usuario por ahora: sin copia externa) y **no se ha probado restaurarlo**. Las señales y los precios capturados no se pueden recuperar hacia atrás: repetir el respaldo cada cierto tiempo y, cuando se pueda, guardar una copia fuera del computador. El archivo contiene los precios del mayorista: no subirlo a git (está fuera de la carpeta del proyecto y `respaldo*.sql` está en `.gitignore`). **Actualización (15-dic):** el 14-dic se hizo otra copia completa antes de rehacer los cruces: `datos_privados/antes_cruces.sql` (34 MB, no se sube a git); tampoco se ha probado restaurarla.
- **Captura continua.** La captura corre con `cron` a las 21:00 (`0 21 * * * cd $HOME/Proyectos/demand_radar && .venv/bin/python -m ingestion.trends_fetcher >> logs/trends.log 2>&1`; antes estuvo a las 7 a. m.). Funciona (corrida 5, 2 de dic), pero **solo si el PC está encendido y despierto a esa hora**: ya falló varias veces (3 al 5 de dic) y se recuperó a mano con `python -m ingestion.trends_fetcher`. La siguiente corrida trae 90 días, pero se pierde el `collected_at` de ese día. Una corrida manual no escribe en `logs/trends.log`. Opciones sin decidir: otra hora, evitar la suspensión, `anacron` o un servidor pequeño en la nube. **Actualización (15-dic):** hoy hay tres corridas: tiendas a las 20:15 (`scripts/run_wholesalers.sh`, según la bitácora), Trends a las 21:00 y YouTube a las 21:30. Confirmar con `crontab -l` que no exista una segunda corrida de las tiendas (decisión: una por tienda al día).
- **Monitoreo.** Revisa `scrape_runs` y `pipeline_runs`: un scraper roto no avisa solo.
- **Credenciales.** El archivo `.env` va en `.gitignore`; nunca subas contraseñas a un repositorio ni las pegues en un chat. No abras el puerto de PostgreSQL (5432) a internet. El `.env` actual existe y nunca estuvo en git (verificado con `git log --all -- .env`). La contraseña del usuario `postgres` no se ha cambiado (decisión del usuario por ahora). **Actualización (15-dic):** la contraseña de la base (`DB_PASSWORD`) quedó visible un momento en pantalla; no aparece en `~/.bash_history`. Sin rotar por decisión del usuario por ahora.
- **Repositorio público.** Decisión del usuario (portafolio). `db/cargar_catalogo.sql` (122 precios de Fragancias Colombia del 27-nov) se dejó de seguir en git el 4 de diciembre de 2026 (commit `e3409c4`), junto con la carpeta `datos_privados/`; ambos están en `.gitignore`. **Las versiones anteriores siguen en el historial de commits**, visibles si el repositorio es público; el usuario lo acepta. Falta: confirmar en GitHub la visibilidad; buscar contraseñas con valor literal en los archivos guardados y revisar `core/config.py` sin imprimir claves; dejar una versión del catálogo sin precios para quien clone el repositorio.
- **`db/schema.sql` tiene `anchor_term` = `perfume`** en el `INSERT` de `sources`; la base real ya dice `lociones`. Quien cree la base desde cero quedaría con el ancla vieja. Es el cambio de un texto, no del esquema. Sin hacer, a la espera de la orden del usuario.
- **Rol de la aplicación.** El esquema no crea `demand_radar_app` porque necesita una contraseña propia; se crea en el despliegue (instrucciones en `ARQUITECTURA.md`, sección 7). Mientras desarrollas, usar el usuario administrador es aceptable; para la API real, no.
- **Pruebas en tu máquina.** La estructura quedó verificada en tu PC (`verify_install.sql`: 17 de 17 OK). **Siguen sin correrse en tu PC** `test_schema.sql`, `test_rls.py` y `run_tests.sh` (las reglas, la RLS con un rol real y PgBouncer); solo se ejecutaron en el entorno de pruebas del asistente. Recuperar esos archivos y correrlos es un pendiente.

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

---

## 7. Orden de fases sugerido

| Fase | Qué | Estado | Por qué en ese orden |
|---|---|---|---|
| 0 | Instalar PostgreSQL, cargar el esquema, verificar | **Hecha** (17 de 17 OK, 27-nov-2026) | Es la base de todo. |
| 1 | Catálogo inicial (30 a 50 perfumes) | **Hecha** (125 perfumes con precios del mayorista) | Sin catálogo no hay qué medir. |
| 2 | Decidir la fuente de Trends y el ancla; captura diaria de señales (y su historia) | **En curso** (ancla `lociones`; cron a las 21:00; semana de evaluación de `trendspy`; YouTube hecho el 15-dic) | **Lo que no se captura hoy no se recupera.** |
| 3 | Captura de precios de mayoristas y tiendas | **En curso** (desde el 13-dic: Fragancias Colombia y Disfragancias; cruce, limpieza y cron por cerrar) | También acumula valor con el tiempo; es la base del módulo 1.2. |
| 4 | Etapas de tendencia y oportunidades (con 1 a 2 semanas de datos) | Pendiente | Primer entregable útil, sin necesidad de IA. |
| 5 | Alternativas y similares (módulo 1.1) | Pendiente | Curación manual; se puede adelantar si la tienda lo necesita. |
| 6 | Verificador de descuentos (módulo 1.2) | Pendiente | Necesita 60 a 90 días de historial. |
| 7 | Modelo XGBoost, solo si le gana a la regla simple | Pendiente | Con datos reales y validación por corte de tiempo. |
| 8 | App por suscripción, API y WhatsApp | Pendiente | Al final, cuando el producto ya demuestre valor. |

**Fuentes adicionales:** YouTube ya está construido. TikTok: manual, una vez por semana. Reddit y Semrush o Ahrefs quedan aplazados (sección 3.2).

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
- [ ] La Riviera: leer el sitemap y los términos antes de escribir un scraper (proveedor aparte, venta al público).
- [ ] Revisar si Disfragancias se cubre completo (se leían 3 páginas de un catálogo mayor).
- [ ] Agregar contacto real al agente HTTP y crear `datos_privados/tiktok_manual.csv`.
- [ ] Decidir si los scripts `recruzar_v2.py` y `reconstruir_precios.py` se guardan en `scripts/` (hoy están en `datos_privados/`, sin versionar).
- [ ] Antes de cada commit: `git grep --cached` para buscar claves o correos reales (el repo es público).
- [ ] Dataset para el modelo: un precio por producto, tienda y día; distinguir "no mapeado" de "sin stock"; acumular varios días de corridas completas.