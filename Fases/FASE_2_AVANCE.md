# demand_radar: informe de avance de la Fase 2

Fecha: 1 de diciembre de 2026 (las primeras pruebas fueron el 30 de noviembre). Fase 2 = captura diaria de señales de Google Trends. **Actualizado el 15 de diciembre de 2026:** las secciones 1 a 14 describen el estado del 1 de diciembre (solo Trends); lo posterior está en la sección 15.

Este documento cuenta **lo que se hizo, lo que se decidió y por qué, lo que falló y cómo se resolvió, y lo que falta**. No reemplaza al `README.md` (que describe el proyecto en general) ni a `ARQUITECTURA.md` (que describe el diseño). Es la bitácora de la fase, igual que `FASE_1_INFORME.md`.

## 1. Resultado

**La Fase 2 sigue en curso.** El pipeline ya funciona de punta a punta: pide los datos a Google Trends, guarda la respuesta original, valida cada fila, inserta en `signals` con versionado y registra cada corrida en `scrape_runs`. Se hizo una carga completa real con los 37 perfumes.

**Lo que falta para cerrar la fase:** programar `cron`, dejar correr la semana de evaluación y decidir si se sigue con `trendspy`. Ahí se escribe el informe de cierre.

| Qué | Cantidad |
|---|---|
| Perfumes en la selección inicial | 37 |
| Grupos por corrida (4 perfumes + ancla) | 10 |
| Filas en `signals` tras la primera carga | 3.369 |
| Perfumes con datos en `signals` | 37 |
| Filas marcadas como backfill | 3.367 |
| Versiones nuevas (valor cambiado) | 2 |
| Corridas registradas en `scrape_runs` | 4 (3 ok, 1 failed) |

## 2. Qué se hizo

| Paso | Estado |
|---|---|
| Elegir 37 perfumes y guardarlos en `db/seleccion_inicial.txt` | Hecho |
| Probar el ancla en Google Trends (código y web) | Hecho: ancla `lociones` |
| Instalar `psycopg2-binary`, `python-dotenv`, `trendspy`; crear `requirements.txt` | Hecho |
| Crear `.env`, `core/config.py`, `core/db.py`; probar conexión (`(125,)`) | Hecho |
| `ingestion/trends_fetcher.py`: 12 funciones (sección 3) | Hecho |
| Probar cada función por separado | Hecho |
| Cambiar la fuente `google_trends` en `sources.config` de `perfume` a `lociones` | Hecho (cambio de datos, no del esquema) |
| Primera corrida con un grupo (corrida 2) | Hecho: 364 filas |
| Primera corrida completa con los 10 grupos (corrida 4) | Hecho: 3.005 filas, estado `ok` |
| Perfilar la calidad de la señal por perfume | Hecho (sección 6) |
| Programar `cron` | **Pendiente** |
| Semana de evaluación de la fuente | **Pendiente** |

## 3. Código creado

Archivos nuevos: `core/__init__.py`, `core/config.py`, `core/db.py`, `ingestion/__init__.py`, `ingestion/trends_fetcher.py`, `requirements.txt`, `db/seleccion_inicial.txt`.

`core/config.py` lee el `.env` y arma el diccionario de conexión. `core/db.py` abre la conexión con `commit` si todo sale bien, `rollback` si algo falla y cierre siempre.

Funciones de `ingestion/trends_fetcher.py`:

| Función | Qué hace |
|---|---|
| `leer_seleccion()` | Lee `db/seleccion_inicial.txt`: limpia espacios, pasa a minúsculas, quita vacíos y repetidos |
| `armar_grupos(alias, ancla)` | Divide los alias en grupos de 4 y agrega el ancla a cada uno (máximo 5 términos por consulta) |
| `pedir_trends(terminos, raw)` | Pide un grupo a Google con pausa de 2 s entre peticiones y reintentos de 60, 120 y 240 s. Solo reintenta errores de red o de Google |
| `buscar_source_id(cur)` | Busca el id de `google_trends` en `sources` |
| `leer_ancla(cur)` | Lee el ancla de `sources.config` (`anchor_term`): una sola fuente de verdad |
| `guardar_crudo(...)` | Guarda en `raw_payloads` la respuesta original más términos, ancla, región y ventana |
| `validar_fila(valor, parcial)` | Devuelve `None` si la fila sirve, o el motivo de descarte: `parcial`, `nulo`, `no numerico`, `fuera de rango` |
| `buscar_fragrance_ids(cur, alias)` | Convierte alias en `fragrance_id` usando `product_aliases` |
| `medianoche_bogota(fecha)` | Convierte la fecha de Google en las 00:00 de Bogotá |
| `insertar_signals(...)` | Inserta en `signals` con versionado (sección 4) |
| `cerrar_corrida(...)` | Cierra la corrida en `scrape_runs` con estado, filas y errores |
| `main(max_grupos=None)` | Une todo: abre la corrida, recorre los grupos con 60 s de pausa y cierra |

Constantes: `GEO = "CO"`, `VENTANA = "today 3-m"`, `TAMANO_GRUPO = 4`, `PAUSA_ENTRE_GRUPOS = 60`, `ESPERAS_REINTENTO = [60, 120, 240]`, `METRICA = "interest"`, `REGION = "CO"`.

Se ejecuta con `python -m ingestion.trends_fetcher`. Con `main(max_grupos=1)` corre solo el primer grupo (útil para pruebas).

## 4. Decisiones tomadas

| Decisión | Por qué |
|---|---|
| **Ancla = `lociones`** | Tiene dato casi todos los días (89 de 92) y es lo bastante pequeña para no aplastar a los perfumes. Es una categoría aparte, así que no contiene a los perfumes. Se probó con una sola ventana (90 días) y pocos perfumes |
| **El ancla vive en `sources.config` y el código la lee de ahí** | Evita dos fuentes de verdad. Antes estaba `perfume` en la base y `lociones` en el código |
| **El valor diario del ancla queda solo en `raw_payloads`, no en `signals`** | `signals` exige un `fragrance_id` y el ancla no es un perfume. Ya estaba así en `ARQUITECTURA.md`. No se cambia el esquema |
| **No usar el parámetro `tzs`** | Se probó `tzs=300` y el valor por defecto: Google devolvió las mismas fechas. Con datos diarios ignora la zona horaria |
| **`recorded_at` = medianoche de Bogotá de la fecha que entrega Google** | Con tu regla `AT TIME ZONE 'America/Bogota'` cada dato cae en la fecha que dice Google. Es una normalización de etiqueta, no una hora de medición inventada |
| **`collected_at` = hora real de la descarga (UTC)** | Nunca se falsea. Es lo que evita la fuga de datos del futuro |
| **Descartar filas parciales (`isPartial = True`)** | El último día no está cerrado y su valor aún cambia |
| **Guardar los valores válidos, incluidos los ceros** | Google no distingue "sin dato" de 0. Son unas 90 filas por perfume, no pesa |
| **Insertar solo si el día no existe o su valor cambió; nunca `UPDATE` en `signals`** | Versionado inmutable de tu diseño. Con `ON CONFLICT DO NOTHING` como seguro final |
| **`is_backfill = TRUE` en la primera carga de cada perfume** | Lo decide el código perfume por perfume. Después, las capturas son en vivo |
| **Crudo y señales de un grupo se guardan en una sola transacción** | Si algo falla, ese grupo no deja datos a medias y los demás siguen |
| **Un error de código detiene la corrida; un error de Google solo falla ese grupo** | Un `TypeError` no se arregla esperando. Solo se reintenta `RequestException` |
| **Una consulta a Google por grupo** | El crudo se convierte a tabla con el conversor de `trendspy`, sin pedir dos veces |
| **Sin "perfume vigilado" en el esquema** | Decisión de la Fase 1: la lista vive en `db/seleccion_inicial.txt` |
| **Esquema v5.2 sin cambios** | Todo lo de esta fase cabe en el diseño congelado |
| **Forma de trabajo: el código se entiende, no solo se pega** | El proyecto es para el portafolio: cada función se explica antes de pegarla |

## 5. Qué se descubrió de la fuente (Google Trends)

**El índice es relativo a cada consulta.** Google reescala para que el término más grande llegue a 100. Por eso un mismo perfume da números muy distintos según con quién se pida: `lattafa asad` tuvo máximo 2 junto a `perfume` y máximo 78 junto a otros perfumes. Sin ancla no se pueden comparar grupos.

**Pruebas de ancla (Colombia, 90 días, 92 días de datos):**

| Candidato | Días con dato | Resultado |
|---|---|---|
| `perfume` | 92 | Promedio 67. Demasiado grande: dejó a los perfumes en 0 o 1 |
| `perfumes` | 90 | Más grande que `lociones` (18,8 contra 5,2 en otra prueba) |
| `locion` | 91 | Promedio 68,6. Más grande que `lociones` (17,4) en el mismo grupo |
| `lattafa` | 90 | Es una marca: probablemente incluye "lattafa yara", "lattafa asad". Deducción, no comprobada |
| `fragancia` | muchos ceros | La captura de la web mostró caídas a 0. No sirve |
| `perfumes arabes` | 18 | Casi no tiene dato |
| **`lociones`** | **89** | **Elegida** |

Con `lociones` en el grupo, los perfumes tuvieron los mismos días con dato que sin ancla (21, 15, 14 y 1 días): el ancla no borra señal. Los ceros vienen de que esos perfumes casi no se buscan por nombre exacto.

**Estabilidad:** repetir la misma consulta dio promedios casi idénticos (por ejemplo `club de nuit` pasó de 0,1 a 0,2). Google no inventa números distintos cada vez.

**Zona horaria:** la librería rotula el índice como UTC y no convierte nada. Los días llegan a las 00:00 UTC (7 p. m. del día anterior en Bogotá).

**Límite de consultas (429):** en la corrida completa Google limitó en 5 de los 10 grupos (1, 2, 3, 5 y 8). Los reintentos con espera creciente los resolvieron todos.

**El último día cambia:** en la corrida 4, dos valores del 1 de diciembre cambiaron respecto a la corrida 2:

| Perfume | Valor anterior | Valor nuevo |
|---|---|---|
| `al haramain amber oud gold edition` | 0 | 2 |
| `ariana grande thank u next` | 1 | 0 |

Quedaron las dos versiones (la vieja con `is_backfill = t`, la nueva con `f`). Es un ejemplo real de por qué las señales son versionadas. Hipótesis (no verificada): Google sigue ajustando el último día aunque ya no lo marque como parcial.

## 6. Calidad de la señal por perfume (corrida 4, `signals_latest`)

| Días con valor > 0 (de unos 91) | Perfumes |
|---|---|
| 30 o más | 0 |
| 10 a 29 | 7 |
| 1 a 9 | 15 |
| 0 | 15 |

**Con nombre exacto, Trends da señal usable solo para 7 de 37 perfumes (19 %).**

| Perfume | Días con dato | Máximo |
|---|---|---|
| burberry her | 18 | 35 |
| lattafa yara | 18 | 35 |
| ariana grande cloud | 16 | 28 |
| chanel chance | 14 | 5 |
| lattafa asad | 14 | 11 |
| valentino donna born in roma | 13 | 3 |
| afnan 9pm | 12 | 3 |
| ariana grande thank u next | 6 | 3 |
| montale intense cafe | 6 | 33 |
| armaf club de nuit intense man | 5 | 30 |
| sabrina carpenter sweet tooth | 4 | 3 |
| armaf odyssey mandarin sky | 2 | 2 |
| diesel plus plus masculine | 2 | 44 |
| montale vanilla cake | 2 | 26 |
| al haramain amber oud gold edition | 1 | 2 |
| ariana grande god is a woman | 1 | 2 |
| calvin klein ck in2u her | 1 | 23 |
| creed viking | 1 | 26 |
| juliette has a gun not a perfume | 1 | 20 |
| maison alhambra philos opus noir | 1 | 33 |
| mancera hindu kush | 1 | 2 |
| viktor rolf spicebomb | 1 | 25 |
| 15 perfumes con 0 días | 0 | 0 |

Los 15 perfumes sin dato: dumont nitro red, initio oud for greatness, lattafa ana abiyedh rouge, lattafa bayaan, lattafa khamrah qahwa, lattafa rave now, mancera roses greedy, philipp plein fatale, rasasi hawas viper, swiss arabian shaghaf men, swiss arabian vanilla 01, tous more more pink, voet sacred tonka, xerjoff casamorati lira y zakat world cup.

**Lectura (interpretación, no verificada):**
- La señal depende del perfume, no del tipo de marca: entre los 7 mejores hay árabes y de diseñador, y entre los vacíos hay árabes populares.
- Varios perfumes con 1 solo día (valores de 20 a 33 y el resto en 0) parecen ruido de muestreo de Google, no demanda real. Una regla de "emergente" debe exigir varios días seguidos con dato.
- Los perfumes con más días tienen valores de 1 a 3: Google redondea a enteros y con un ancla de promedio 55 quedan casi planos.
- La selección de 37 la armó el asistente por variedad, no por demanda. Que 15 salgan vacíos puede reflejar esa selección y no la fuente.

**Esto es una foto de un día con una configuración** (nombre exacto, ancla `lociones`, 90 días). No es el veredicto sobre Trends: ese sale de la semana de evaluación.

## 7. Corridas registradas en `scrape_runs`

| Corrida | Estado | Filas | Nota |
|---|---|---|---|
| 1 | failed | 0 | `NameError: name 'timezone' is not defined` (falta de un import). Se dejó como registro real |
| 2 | ok | 364 | Primera carga real, un grupo |
| 3 | ok | 0 | No se revisó qué fue. Probablemente una repetición de los mismos datos, lo que confirmaría la idempotencia. Es suposición |
| 4 | ok | 3.005 | Corrida completa de 10 grupos |

Detalle de la corrida 4: grupo 1 insertó 2 filas (esos 4 perfumes ya estaban cargados y solo entraron los 2 valores cambiados), grupos 2 a 9 insertaron 364 cada uno (2.912), grupo 10 insertó 91 (un solo perfume). Total 2 + 2.912 + 91 = 3.005. Con las 364 de la corrida 2 suman 3.369.

## 8. Qué salió mal y cómo se resolvió

| Problema | Causa | Solución |
|---|---|---|
| El asistente propuso escribir el script sin preguntar si querías aprender | Error del asistente: el proyecto es para portafolio | Se cambió el reparto: cada función se explica y se entiende antes de usarla |
| El asistente preguntó dónde vive el ancla cuando ya estaba en `ARQUITECTURA.md` | No revisó los documentos antes de preguntar | Se leyó `ARQUITECTURA.md` y `schema.sql`: el ancla va en `raw_payloads` y `sources.config` |
| `python -c "..."` dejó la terminal con `>` | Faltó la comilla de cierre al copiar | Ctrl+C y se repitió con `python - <<'EOF'` |
| `ModuleNotFoundError: No module named 'ingestion'` | La carpeta y el archivo aún no existían | Se crearon con `mkdir`, `touch` y `cat > archivo` |
| `TypeError ... unexpected keyword argument 'raw'` | El archivo tenía `raw=raw` en vez de `return_raw=raw` (se perdió al copiar) | Corrección con `sed` |
| Ese `TypeError` esperó 7 minutos para nada | `except Exception` reintentaba hasta errores de código | Se cambió a `except requests.exceptions.RequestException` |
| `SELECT ...: no se encontró la orden` | SQL escrito en la terminal de Linux | SQL se corre en DBeaver o con `sudo -u postgres psql -d demand_radar -c "..."` |
| El `c.rollback()` salió pegado a `EOF` en una prueba | Pegado de varias líneas en la terminal | Se verificó con `SELECT` que `raw_payloads` tenía 0 filas: el rollback sí corrió |
| Pegar `insertar_signals()` en la terminal salió mezclado | La terminal corta o mezcla pegados largos | Al revisar, el archivo había quedado correcto. Para código largo se usa VS Code |
| Error 429 de Google en la prueba de `insertar_signals()` | Límite de consultas de Google | Se confirmó el tipo de error (`HTTPError`), se agregó `request_delay=2.0` y reintentos más largos |
| El asistente dijo que `tzs` "parecía no enviarse" | Lectura equivocada del código | Corregido: la URL real traía `tz=360`, el valor por defecto de la librería. Con 300 o 360 Google devuelve lo mismo |
| `NameError: name 'timezone'` en `main()` | Se usó `timezone` sin importarlo; las pruebas anteriores lo importaban por su cuenta | Se cambió el import a `from datetime import datetime, timezone`. `main()` cerró la corrida como `failed` y quedó registrada |
| El visor `(END)` de `psql` se quedó esperando | `psql` pagina resultados largos | Tecla `q`, y desde entonces `psql -P pager=off` |
| Contraseña de `sudo` mal escrita | Tipeo | Sin consecuencias |

## 9. Qué NO se hizo o no está verificado

- **Cron no está programado.** Sin eso no hay captura diaria.
- **No se compararon los datos guardados con la web de Google Trends.** Solo se comprobó que el código funciona, no que los números coincidan con lo que muestra Google. Hay que hacerlo con 2 o 3 perfumes.
- **La rama "valor cambiado" de `insertar_signals()` se vio solo con 2 filas.** Es muestra muy pequeña.
- **No se explicó por qué `lattafa asad` cambió tanto entre tus capturas de la web** (unos 15 con `fragancia`, 1 a 2 con `perfume` y `locion`). Google reescala por consulta, pero los tres anclas tenían tamaños parecidos, así que no lo explica todo. Duda abierta.
- **Corrida 3 sin revisar.** No se sabe con certeza qué fue.
- **No se verificó el conteo final de `raw_payloads`** después de la corrida 4 (se esperan una fila por grupo cargado).
- **Los commits de git de las últimas funciones no se confirmaron.** Revisar con `git status` y `git log`.
- **No se confirmó que `db/ancla_decision.txt` se haya creado y subido.**
- **`ARQUITECTURA.md` y `PENDIENTES.md` no incluyen aún** el ancla `lociones`, la fecha a medianoche de Bogotá, la decisión sobre `tzs` ni la ausencia de "perfume vigilado".
- Siguen pendientes de la Fase 1: `test_schema.sql`, `test_rls.py` y `run_tests.sh` no se han corrido en el PC; no hay respaldo nuevo guardado fuera del PC; no se confirmó que el repositorio de GitHub sea privado; la contraseña de `postgres` debe ser una nueva y distinta.

## 10. Riesgos y datos a tener en cuenta

- **Google limita (429) con frecuencia.** En una corrida de 10 grupos pasó en 5. La librería recomienda subir `request_delay` a 4,0; no se cambió.
- **Trends no es oficial.** `trendspy` usa endpoints no oficiales y puede romperse si Google cambia su formato.
- **Pocos perfumes con señal.** Ver sección 6. Reddit, YouTube y precios del mayorista pesan más en el diseño si esto se mantiene.
- **El último día guardado es el menos fiable** (sección 5).
- **Cambiar la composición de un grupo puede cambiar el valor de un perfume** sin que cambie su demanda, y crear versiones falsas. El ancla estabiliza la escala, pero no lo garantiza.
- **`lociones` puede subir en diciembre** (regalos) y mover la razón perfume/ancla.
- **Ancla pequeña = ruido de redondeo** (Google redondea a enteros).
- **El último grupo trae un solo perfume** y gasta una consulta entera.
- **Cron no corre con el PC apagado o suspendido.** Ese día no hay captura de ese momento. La ventana de 90 días recupera los valores de Trends en la siguiente corrida, pero se pierde cuándo se conoció cada dato (`collected_at`).
- **Legal:** sigue abierto consultar con un abogado los términos de uso del scraping, "similar a [marca]" y afirmaciones sobre precios de terceros.

## 11. Pendientes

### Para cerrar la Fase 2
1. Verificar la zona horaria del PC: `date +"%H:%M %Z %z"` (debe decir `-05 -0500`).
2. Programar cron con `crontab -e`. Primero con la hora actual más 3 minutos, para probar; luego a las 7 a. m. (`0 7 * * *`):
   `23 14 * * * cd $HOME/Proyectos/demand_radar && .venv/bin/python -m ingestion.trends_fetcher >> logs/trends.log 2>&1`
3. Comparar 2 o 3 perfumes con la web de Google Trends.
4. Dejar correr 7 días y revisar (consultas en la sección 12).
5. Decidir: seguir con `trendspy`, probar nombres más cortos o ventana de 12 meses, pagar un servicio, o dar más peso a Reddit y YouTube.
6. Escribir el informe de cierre de la Fase 2.

### Mantenimiento del proyecto
- Actualizar `ARQUITECTURA.md` y `PENDIENTES.md` con las decisiones de la sección 4.
- Ordenar los `import` de `trends_fetcher.py` (quedaron repartidos por el archivo).
- Hacer el commit de lo último y confirmar que el repositorio es privado.
- Respaldo nuevo con `pg_dump`, guardado fuera del PC.
- Recuperar y correr los archivos de `tests/`.
- Cambiar la contraseña de `postgres` por una nueva y distinta.

### Más adelante
- Reddit y YouTube (YouTube: verificar la cuota real), TikTok vía Creative Center, captura de precios del mayorista con historial, etapas de tendencia con 1 a 2 semanas de datos, similares, verificador de descuentos, modelo solo si supera la regla simple, y la app.

## 12. Consultas útiles

Todas con `sudo -u postgres psql -P pager=off -d demand_radar -c "..."`.

```sql
-- Estado de las corridas
SELECT run_id, status, rows_inserted, left(error, 80) FROM scrape_runs ORDER BY run_id;

-- Cuántas corridas salieron ok, partial o failed
SELECT status, count(*) FROM scrape_runs GROUP BY status;

-- Totales en signals
SELECT count(*), count(DISTINCT fragrance_id),
       count(*) FILTER (WHERE is_backfill) AS backfill FROM signals;

-- Cuántos perfumes tienen señal usable
SELECT CASE WHEN d >= 30 THEN '30 o mas dias' WHEN d >= 10 THEN '10 a 29 dias'
            WHEN d >= 1 THEN '1 a 9 dias' ELSE '0 dias' END AS dias_con_dato,
       count(*) AS perfumes
FROM (SELECT fragrance_id, count(*) FILTER (WHERE value > 0) AS d
      FROM signals_latest WHERE source_id = 1 GROUP BY 1) x
GROUP BY 1 ORDER BY 1;

-- Valores que cambiaron (versiones)
SELECT a.alias_norm, (s.recorded_at AT TIME ZONE 'America/Bogota')::date AS dia,
       s.value, s.is_backfill, s.run_id
FROM signals s JOIN product_aliases a USING (fragrance_id)
WHERE (s.fragrance_id, s.recorded_at) IN
      (SELECT fragrance_id, recorded_at FROM signals GROUP BY 1,2 HAVING count(*) > 1)
ORDER BY 1, 2, s.collected_at;
```

## 13. Qué puedes explicar en una entrevista

- **Ingestión por capas:** cruda (`raw_payloads`), limpia (`signals`) y lista para modelar (`fragrance_features_daily`).
- **Idempotencia:** correr el script dos veces no duplica datos (`ON CONFLICT DO NOTHING` y comparación con el valor anterior). Probado: la segunda inserción dio 0.
- **Datos versionados y dos relojes:** `recorded_at` (a qué día corresponde) y `collected_at` (cuándo se supo). Evita la fuga de datos del futuro. Ejemplo real: los 2 valores del 1 de diciembre que cambiaron.
- **Datos relativos y ancla:** Trends da un índice por consulta, no volúmenes. Se necesita un término común para comparar grupos, y se eligió con pruebas.
- **Límites de tasa y reintentos:** espera creciente, y reintentar solo errores que valen la pena (no errores de código).
- **Calidad de datos:** descartar filas parciales o inválidas y contar los motivos.
- **Observabilidad:** `scrape_runs` registra cada corrida, incluida la fallida.
- **Transacciones:** un grupo se guarda completo o no se guarda.
- **Perfilar una fuente antes de construir sobre ella:** el resultado de la sección 6 (7 de 37 con señal) es un hallazgo, no un fracaso.
- **Honestidad sobre los límites:** qué se probó y qué no (secciones 9 y 10).

## 14. Siguiente paso

Programar `cron` (sección 11, pasos 1 y 2) y empezar la semana de evaluación. Comparar con la web de Google Trends mientras tanto.


## 15. Actualización del 15 de diciembre de 2026: YouTube y tiendas

La Fase 2 ya no es solo Trends. Detalle en `Fases/Bitacoras/BITACORA_15_12_2026.md`; lo marcado "no verificado" viene de otro chat.

**Trends.** Cron a las 21:00. Desde el 10-dic corre con 13 grupos y la lista pasó de 37 a 49 perfumes el 11-dic. El PC estuvo apagado la noche del 13-dic y se corrió a mano la del 14.

**YouTube.** `youtube_fetcher.py` funciona de punta a punta: cuenta los videos publicados el día anterior (Bogotá) por frase exacta, métrica `posts`, región `GLOBAL`, tope de 50 por búsqueda. Cron a las 21:30 (corrida 26, 49 filas nuevas). Pendiente: cuota real y restricción de la clave.

**Tiendas.** Fragancias Colombia y Disfragancias (Shopify, `/products.json` público), con cruce estricto contra los alias y los dudosos en `discovery_candidates`. El 14-dic se volvieron a evaluar todos los cruces (247 correctos) y se rehicieron los precios de las 5 cargas del 13 y 14-dic (344 a 793). Se descubrió que un cruce guardado no se corrige solo, porque el guardado conserva el `product_id` previo.

**TikTok.** Decidido: no se automatiza; Creative Center a mano cada semana.

**Qué cambia en la sección 14.** El cron ya está programado, así que el "siguiente paso" de esa sección quedó superado. Lo que sigue está en `PENDIENTES.md`, sección 10.

**No verificado:** el cron de las 20:15 de las tiendas, el 429 del 14-dic, la limpieza SQL del otro chat y que la semana de evaluación de `trendspy` haya cerrado con una decisión.