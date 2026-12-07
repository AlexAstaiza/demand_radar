# demand_radar: bitácora del 6 de diciembre de 2026

Continúa `BITACORA_5_12_2026.md`. El detalle técnico de la fase está en `Fases/FASE_2_AVANCE.md`.

## Índice

- [Objetivo](#objetivo)
- [Qué se hizo](#qué-se-hizo)
- [Decisiones del día](#decisiones-del-día)
- [Resultados del día](#resultados-del-día)
- [Problemas del día](#problemas-del-día)
- [Sin verificar al cierre del día](#sin-verificar-al-cierre-del-día)
- [Pendientes](#pendientes)

## Objetivo

Empezar la segunda fuente de datos, YouTube: crear la clave de la API y probar qué devuelve antes de escribir el recolector.

## Qué se hizo

1. **Cron corrió solo a las 21:00** (corrida 9, 21:00:02): terminó `ok` con **168 filas** y duró unos 13 minutos. Hubo **3 grupos con 429 (el 2, el 3 y el 5)**; cada uno se resolvió con un solo reintento de 60 s y ningún grupo se rindió. El cron de las 21:00 del 5 de diciembre se había perdido (PC apagado, según el dueño) y se recuperó con la corrida 8 a mano (22:34 del 5 de dic, `ok`, 179 filas, unos 9 minutos y medio).
2. **`ARQUITECTURA.md` y `PENDIENTES.md` actualizados** con las decisiones de la Fase 2 (ancla `lociones`, fecha a medianoche de Bogotá, sin `tzs`, cron a las 21:00, precios del mayorista fuera de git, riesgos medidos, ideas 1.3 y 1.4). El dueño los copió a su carpeta.
3. **Google Cloud:** se creó el proyecto `demand-radar`, se habilitó **YouTube Data API v3** y se creó una clave de API (`demand-radar-youtube`). Se indicó restringirla a esa API; no se confirmó que se hiciera. Se ignoró la oferta de créditos gratis (pide tarjeta).
4. **Guardar la clave en el `.env`:** tres intentos con `read -s` en la terminal escribieron líneas `YOUTUBE_API_KEY=` vacías (dos quedaron; se borraron con `sed`). Se guardó a mano desde VS Code: **una sola línea, 39 caracteres**. El `.env` sigue ignorado por git (`git check-ignore .env`). La clave no se pegó en el chat.
5. **Catálogo vs. lista nueva del dueño (24 perfumes):** una consulta a `fragrances` solo encontró 2 de los 24 nombres: `Khamrah Qahwa` y `Hawas Viper` (no `Khamrah` ni `Hawas for Him`). Ninguno aparece con dos concentraciones. Seis de los 24 ya estaban entre los 37 de Trends, así que son unos **18 perfumes nuevos** (total cercano a 55).
6. **Primera prueba de YouTube** (`prueba_youtube.py`, 3 búsquedas sin comillas, últimos 7 días): `lattafa yara` 666, `lattafa khamrah qahwa` 121 y `dior sauvage` 19.938 resultados estimados. Aparecieron títulos en portugués, inglés y tailandés, y un video de otro perfume (`Lattafa Khamrah Mira`).
7. **Segunda prueba** (`prueba_youtube_2.py`, frase exacta entre comillas):

| Perfume | 7 días | 1 día | 7 días + idioma `es` |
|---|---|---|---|
| lattafa yara | 133 | 13 (13 devueltos) | 133 |
| lattafa khamrah qahwa | 86 | 9 (8 devueltos) | 86 |
| dior sauvage | 8.090 | 67 (50 devueltos) | 8.089 |

   Cifras en la tabla: totales estimados por YouTube; se devuelven como máximo 50 videos por búsqueda.

## Decisiones del día

- **Ambigüedad EDT/EDP:** no se cambia el esquema. Regla: **un perfume por nombre conocido**, con la concentración que el dueño compra y vende. El alias es marca + nombre, sin siglas (`dior sauvage`). Si la gente los nombra distinto (`Sauvage Elixir`, `Le Male Le Parfum`), son perfumes distintos con su propia búsqueda. Solo si algún día se venden las dos concentraciones del mismo nombre se discute una columna que apunte al perfume principal (migración, esquema v5.3).
- **Lista de YouTube:** los 37 perfumes de Trends más los 24 propuestos por el dueño (unos 55). Va en un archivo aparte, `db/seleccion_youtube.txt`, para no tocar `seleccion_inicial.txt` mientras dura la evaluación de Trends.
- **Descubrir qué perfumes se publican más:** se deja para una segunda etapa, después de que funcione la lista fija. Alternativa manual: una vez por semana buscar "perfumes árabes" en YouTube con filtro "Esta semana" y anotar nombres que se repiten.
- **Diseño propuesto para la captura** (pendiente de aprobación del dueño): frase exacta entre comillas con el alias; el **día calendario completo de ayer en hora de Bogotá** (`publishedAfter` y `publishedBefore`); métrica `posts` en `signals` con la fuente `youtube`, versionada como las demás; tope de 50 (se guarda 50 y el crudo queda en `raw_payloads`); señal **global**, sin filtro de país ni de idioma; títulos con `html.unescape` antes de guardarlos.
- No se cambió el esquema (v5.2) ni el código de `trends_fetcher.py`.

## Resultados del día

| Qué | Dato |
|---|---|
| Corrida 9 (cron 21:00) | `ok`, 168 filas, 3 grupos con 429 recuperados |
| Corridas en `scrape_runs` | 9 (7 ok, 1 partial, 1 failed) |
| Perfumes de la lista nueva ya en el catálogo | 2 de 24 (con otros nombres) |
| Perfumes nuevos por agregar | unos 18 |

**Grupos con 429 por corrida completa (de 10):**

| Corrida | 4 | 6 | 7 | 8 | 9 |
|---|---|---|---|---|---|
| Grupos con 429 | 5 | 5 | 2 | 0 | 3 |

**Lectura:**
- La clave y la API funcionan: las 12 búsquedas de prueba pasaron sin error.
- YouTube sí devuelve videos para `lattafa khamrah qahwa`, que en Trends tuvo 0 días con dato. Aun así, parte puede ser ruido de otros perfumes de la misma marca.
- La frase exacta reduce mucho los números. Los totales de la primera prueba estaban muy inflados.
- En ventana de 1 día los conteos son pequeños y casi exactos; los perfumes muy populares se topan en 50.
- `regionCode=CO` y `relevanceLanguage=es` no filtran: salen videos de otros países e idiomas. La señal sería global.

## Problemas del día

- Guardar la clave con `read -s` falló tres veces sin causa clara; se resolvió pegándola a mano en el `.env` con VS Code.
- La primera búsqueda sin comillas mezcló perfumes y dio números inflados.
- Errores del asistente: dijo "entre 1 y 3" intentos fallidos en la corrida 9 (eran exactamente 3); su consulta del catálogo solo buscó en el nombre y no en la marca, y puede haber perfumes guardados con otro nombre.

## Sin verificar al cierre del día

- La **cuota real de YouTube** (pestaña "Cuotas y límites del sistema"): se usan unas 100 búsquedas al día según la documentación leída el 3 de diciembre. Hoy se gastaron 12.
- Que la clave quedara **restringida a YouTube Data API v3**.
- Que `ARQUITECTURA.md` y `PENDIENTES.md` quedaran guardados en un commit y subidos.
- Cuántas filas de las corridas 7, 8 y 9 son días nuevos y cuántas correcciones, y que cada una tenga 10 registros en `raw_payloads` (solo se vio `rows_inserted` en `scrape_runs`).
- Si `totalResults` es exacto: en la ventana de 1 día coincidió o casi con los videos devueltos, pero en ventanas más grandes no se pudo comprobar.
- Si la frase exacta pierde videos que escriben el nombre distinto (`Yara by Lattafa`).
- Si el catálogo tiene los 22 nombres restantes con otro formato (por ejemplo `Y` o `1 Million`).
- Qué concentración compra el dueño de cada perfume nuevo.

## Pendientes

### Mañana (7 de diciembre)
1. **YouTube:** aprobar el diseño de captura; confirmar la cuota en la consola y que la clave esté restringida; crear `db/seleccion_youtube.txt`; escribir el recolector función por función, con cada una explicada; borrar `prueba_youtube.py` y `prueba_youtube_2.py` (no se suben a git).
2. **Perfumes nuevos:** preguntar qué concentración compra el dueño de cada uno, verificar con una consulta mejor si ya están con otro nombre, y preparar un SQL con `ON CONFLICT DO NOTHING` para agregarlos al catálogo.
3. Confirmar las corridas 7, 8 y 9 con la consulta a `scrape_runs` (crudos y señales).
4. Guardar en git las bitácoras del 5 y 6 de diciembre y comprobar el commit de `ARQUITECTURA.md` y `PENDIENTES.md`.

### Para cerrar la Fase 2
1. Cada noche después de las 21:30: consulta de `scrape_runs` y anotar cuántos grupos fallan.
2. Comparar 1 o 2 perfumes más con la web (por ejemplo `burberry her` y `ariana grande cloud`, con su grupo completo + `lociones`).
3. Prueba de la ventana de 12 meses con un script aparte que no escriba en `signals`.
4. Medir el tamaño de las correcciones de Google.
5. Dejar correr 7 días y revisar corridas, días con dato por perfume y versiones nuevas.
6. Decidir: seguir con `trendspy`, subir `request_delay` a 4,0 y la pausa entre grupos, probar nombres más cortos o ventana de 12 meses, pagar un servicio, o dar más peso a Reddit y YouTube.
7. Subir la versión actual de `Fases/FASE_2_AVANCE.md` para actualizarla con las corridas 5 a 9, YouTube y las decisiones recientes, y escribir el informe de cierre.

### Seguridad y mantenimiento
- Buscar contraseñas con valor literal en los archivos guardados y revisar `core/config.py` sin imprimir claves.
- Confirmar en GitHub la visibilidad del repositorio.
- Dejar una versión de `cargar_catalogo.sql` sin precios para quien clone el repositorio, y decidir dónde se guarda el original (`datos_privados/`).
- Probar la restauración del respaldo, hacer uno nuevo y considerar una copia fuera del PC.
- Revisar qué fue la corrida 3 de `scrape_runs`.
- Evaluar cómo evitar capturas perdidas por PC apagado o suspendido (otra hora, evitar suspensión, `anacron` o servidor). Sin decidir.
- Cambiar `anchor_term` de `perfume` a `lociones` en el `INSERT` de `db/schema.sql` (decisión del dueño).
- Ordenar los `import` de `trends_fetcher.py` (después de la semana de evaluación).
- Recuperar y correr los archivos de `tests/`; decidir si rotar `logs/trends.log`.
- Explicar (o dejar como duda abierta) el cambio de `lattafa asad` entre capturas.

### Negocio
- Hoja de precios del mayorista a partir de las fotos del grupo de WhatsApp, guardada en `datos_privados/`. Comprobar que las fotos se descarguen en el teléfono.
- Registrar ventas e inventario cuando se compre el primer lote.
- Preguntar a 5 o 10 vendedores si pagarían antes de pensar en una app.
- Guardar la lista de "emergentes" del sistema durante 4 a 8 semanas para compararla con lo que de verdad subió.
- Semrush y Ahrefs a mano, con los perfumes en tendencia (prueba de 3 perfumes).

### Ideas de producto por decidir
- App para minoristas y para mayoristas (requiere tipo de cliente y otra lógica de recomendación).
- Decants con control de los ml que quedan del frasco abierto (requiere inventario en ml).
- Columna que apunte al perfume principal para EDT y EDP, solo si se venden las dos concentraciones.

### Riesgos abiertos
- Cron no corre con el PC apagado o suspendido (la siguiente corrida recupera los valores, pero se pierde el `collected_at`).
- Google frena (429) de forma irregular; un grupo puede quedar sin datos una noche.
- Con ventana de 90 días y nombre exacto, la señal diaria de Trends puede estar subestimada.
- El ancla `lociones` puede caer a cero algunos días o subir en diciembre.
- YouTube: la señal es global (no hay filtro confiable de Colombia), los perfumes muy populares se topan en 50 videos y la búsqueda puede traer videos de otros perfumes.
- La cuota diaria de YouTube (unas 100 búsquedas según la documentación leída) limita la lista a unos 100 perfumes, y falta confirmarla.
- La ventaja competitiva del proyecto no está demostrada; hoy solo 7 de 37 perfumes tienen señal usable en Trends.
- Los precios del mayorista siguen en el historial público de git (decisión aceptada por el dueño); consultar con el abogado.
- Respaldo solo en el PC.

### Más adelante
- Descubrimiento de perfumes en YouTube (qué se publica más), Reddit (solo si se resuelve el tema comercial), TikTok (tras revisar con el abogado), captura de precios del mayorista con historial, etapas de tendencia, similares, verificador de descuentos, modelo solo si supera la regla simple, y la app.
- Considerar Claude Pro (subagentes de Claude Code) cuando se construya más de una fuente nueva.
- Legal (abogado): "similar a [marca]", precios de terceros (incluido lo que ya está en el historial), datos personales, términos de uso del scraping, "decant de [marca]", uso de las fotos de precios del grupo de WhatsApp, datos de Semrush o Ahrefs en un producto para terceros, condiciones comerciales de Reddit y términos de uso de los datos de YouTube en un producto para terceros.
