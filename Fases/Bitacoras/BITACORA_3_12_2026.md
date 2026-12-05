# demand_radar: bitácora del 3 de diciembre de 2026

Continúa `BITACORA_2_12_2026.md`. El detalle técnico de la fase está en `Fases/FASE_2_AVANCE.md`.

## Índice

- [Objetivo](#objetivo)
- [Qué se hizo](#qué-se-hizo)
- [Decisiones del día](#decisiones-del-día)
- [Resultados del día](#resultados-del-día)
- [Problemas del día](#problemas-del-día)
- [Sin verificar al cierre del día](#sin-verificar-al-cierre-del-día)
- [Pendientes](#pendientes)

## Objetivo

Acomodar la hora de cron, revisar la primera corrida programada, comparar los datos guardados con la web de Google Trends y decidir qué otras fuentes explorar.

## Qué se hizo

1. **Cron a las 7 a. m. no se ejecutó:** el PC estaba apagado a esa hora (el dueño salió a trabajar temprano). `scrape_runs` lo confirma: no hay corrida entre la 5 (2 de dic, 20:58) y la 6 (3 de dic, 21:00).
2. Se cambió la línea de cron a **`0 21 * * *`** (21:00 todos los días). Confirmado con `crontab -l`; la zona del PC es `-05`.
3. Se comprobó el estado de git: `HEAD` y `origin/main` están en el mismo commit (`14580b4`), sin cambios pendientes. Las bitácoras ahora viven por día en `Fases/Bitacoras/` (`BITACORA_30y1_12_2026.md`, `BITACORA_2_12_2026.md` y esta).
4. Se investigaron otras fuentes, buscando límites y condiciones en la web:
   - **YouTube Data API:** según la documentación consultada hoy, cada proyecto tiene 100 llamadas diarias de búsqueda (`search.list`, 1 de cuota cada una) y 10.000 unidades diarias para el resto. Con 37 perfumes, una búsqueda por perfume cabe en el día.
   - **TikTok Creative Center:** es público y Colombia aparece entre los países del tablero de hashtags, pero no tiene API oficial. Existen scrapers de terceros en Apify, cuyo proveedor deja el cumplimiento de los términos de TikTok en manos de quien los usa.
   - **Semrush por API:** exige plan de pago; las cifras de precio consultadas no coinciden entre fuentes.
   - **Semrush y Ahrefs a mano (gratis):** Semrush gratis permite 10 consultas al día en total, y una página suya dice que el reporte gratis es solo mundial y sin historial (sin confirmar). El generador de palabras clave de Ahrefs permite elegir país y muestra volumen aproximado, a veces como rango.
5. Se abrió Ahrefs y apareció la pantalla de *Webmaster Tools* (solo para sitios propios). Se indicó saltarla (`skip and do this later`) y no conectar Google Search Console.
6. Se habló de la **hoja de precios del mayorista**: los precios del grupo de WhatsApp llegan como **fotos** con nombre y precio (no texto). Se definió anotar a mano `fecha, nombre_en_la_foto, tamaño_ml, precio_cop`, solo para los perfumes de la selección y los nuevos. No se inició todavía.
7. **Corrida 6** (cron, 21:00:03 a 21:29:12): `partial`, 145 filas. El grupo 4 falló con `HTTPError 429` tras los 3 reintentos (esperas de 60, 120 y 240 s).
8. Se leyó `logs/trends.log` con `grep`. Muestra 429 también en los grupos 6, 7, 8 y 9, que se recuperaron con reintentos (el 8 necesitó los tres).
9. **Comparación con la web de Google Trends** (grupo 5: `lattafa bayaan`, `lattafa khamrah qahwa`, `lattafa yara`, `lattafa rave now` + `lociones`):
   - En la base, `lattafa yara` tiene 14 días seguidos con dato (20 de nov a 3 de dic, valores de 10 a 15) y 5 días sueltos de 22 a 28 en septiembre y octubre.
   - En la web con "Últimos 90 días" se ve lo mismo: casi todo en cero con picos sueltos, y una línea continua de 10 a 14 desde fines de noviembre. **Los datos guardados coinciden con la web para este perfume.**
   - En la web con "Últimos 12 meses" la misma curva aparece continua todo el año, en unos 8 a 14 (valores leídos de una captura, aproximados).
   - Se vio que `lociones` (el ancla) cae a cero un par de días a mediados de septiembre en la vista de 90 días, y que tuvo un pico de 100 a fines de 2025.

## Decisiones del día

- Cron queda a las **21:00** con el comando de la corrida completa. El PC debe estar encendido y despierto de 21:00 a 21:30.
- **No cambiar `trends_fetcher.py` durante la semana de evaluación**, para que la medición quede limpia (criterio de trabajo, no regla del proyecto). Si Google bloquea demasiadas noches, se revisa.
- Se **aplaza Semrush y Ahrefs** (a mano, no por API) hasta saber qué perfumes están más en tendencia, para gastar las 10 consultas diarias solo en esos.
- TikTok queda para después, y solo tras revisar con el abogado.
- Ventas e inventario propios se aplazan: aún no se ha comprado nada para vender. La hoja de precios del mayorista sí sigue vigente.
- Próxima fuente a desarrollar: **YouTube**.
- No se cambió el esquema (v5.2) ni el código.

## Resultados del día

| Qué | Dato |
|---|---|
| Corrida 6 (cron 21:00) | `partial`, 145 filas, duró unos 29 min |
| Grupo que falló | 4: `dumont nitro red`, `initio oud for greatness`, `juliette has a gun not a perfume`, `lattafa asad` |
| Causa | 429 de Google, 3 reintentos agotados |
| Corridas en `scrape_runs` | 6 (4 ok, 1 partial, 1 failed) |

**Lectura:**
- Cron funciona solo con la hora nueva.
- En las dos corridas completas revisadas (4 y 6) Google frenó en 5 de 10 grupos. Muestra pequeña, pero sugiere que a este ritmo frena de forma habitual.
- El pipeline guarda lo que muestra la web (comprobado con `lattafa yara`).
- Hipótesis, sin comprobar: a escala diaria Google redondea a cero los volúmenes muy bajos, mientras que la ventana de 12 meses (puntos semanales) sí los muestra. Si es cierto, "días con dato" subestima la señal, y 15 perfumes en cero podrían deberse a la ventana de 90 días y no a falta de interés.

## Problemas del día

- El PC apagado a las 7 a. m. dejó ese día sin corrida programada.
- Google frenó con 429 en 5 de 10 grupos; uno se rindió y esta noche faltan los datos de `lattafa asad` y otros 3 perfumes.
- Confusión inicial por el nombre de los archivos de bitácora: se separaron por día en `Fases/Bitacoras/`, y se corrigió el plan para no editar archivos históricos.
- Dos errores del asistente: dijo que había que corregir "7 a. m." en un archivo que es historia, y afirmó que la base mostraba "ruido de Google" antes de ver la captura de 12 meses. Se corrigió con la comparación de ambas ventanas.

## Sin verificar al cierre del día

- Cuántas filas insertó cada grupo de la corrida 6, y cuántas de las 145 son días nuevos y cuántas correcciones.
- Si los grupos 1 a 3 de la corrida 6 también tuvieron 429 (el `grep` mostró solo algunas líneas).
- Que la caída del ancla a cero en septiembre exista en los datos guardados (solo se vio en la captura de la web, no en `raw_payloads`).
- La hipótesis de la ventana de 12 meses: es un perfume y una captura.
- Una captura no permite leer valores exactos; los de este día son aproximados.
- Límites y condiciones de YouTube, TikTok, Semrush y Ahrefs: salen de páginas consultadas hoy y pueden cambiar. La cuota real de YouTube se confirma al crear la clave.
- Si Semrush gratis da el volumen de Colombia, y si Ahrefs muestra rangos para estos perfumes: no se probó.
- Los datos guardados se compararon con la web para un solo perfume.
- El tamaño de las 112 correcciones de la corrida 5.

## Pendientes

### Para cerrar la Fase 2 (en este orden)
1. Cada noche después de las 21:30: `SELECT run_id, status, rows_inserted FROM scrape_runs ORDER BY run_id DESC LIMIT 3;` y anotar cuántos grupos fallan (dato clave para decidir sobre `trendspy`).
2. Comparar 1 o 2 perfumes más con la web (con el mismo grupo de 4 + `lociones`), por ejemplo `burberry her` (grupo 2) y `ariana grande cloud` (grupo 1).
3. Prueba de la ventana de 12 meses con un **script aparte** que no escriba en `signals`, para ver si cambian los días con dato por perfume.
4. Medir el tamaño de las correcciones de Google (diferencia entre versión vieja y nueva).
5. Dejar correr 7 días y revisar corridas, días con dato por perfume y versiones nuevas.
6. Decidir: seguir con `trendspy`, probar nombres más cortos o ventana de 12 meses, aumentar pausas (`request_delay` 4,0 y pausa entre grupos), pagar un servicio, o dar más peso a Reddit y YouTube.
7. Escribir el informe de cierre de la Fase 2.

### Mañana (4 de diciembre)
- **Seguridad:** respaldo con `pg_dump` guardado fuera del PC; confirmar que el repositorio de GitHub es privado; cambiar la contraseña de `postgres` por una nueva y distinta.
- **YouTube:** crear el proyecto y la clave de la API en Google Cloud (la clave va en el `.env`; no se pega en el chat), confirmar la cuota real, y decidir qué medir (las vistas de un video son acumuladas, no diarias).

### Mantenimiento del proyecto
- Actualizar `ARQUITECTURA.md` y `PENDIENTES.md` (ancla `lociones`, fecha a medianoche de Bogotá, sin `tzs`, sin "perfume vigilado", cron a las 21:00).
- Actualizar `Fases/FASE_2_AVANCE.md` con lo del 2 y 3 de diciembre (cron, corridas 5 y 6, comparación con la web).
- Revisar qué fue la corrida 3 de `scrape_runs`.
- Ordenar los `import` de `trends_fetcher.py`.
- Recuperar y correr los archivos de `tests/` (`test_schema.sql`, `test_rls.py`, `run_tests.sh`).
- `logs/trends.log` crece con cada corrida; decidir si rotarlo.
- Explicar (o dejar como duda abierta) el cambio de `lattafa asad` entre capturas.

### Negocio
- Hoja de precios del mayorista a partir de las fotos del grupo de WhatsApp (`fecha, nombre_en_la_foto, tamaño_ml, precio_cop`), con las fotos guardadas por fecha fuera de la carpeta del proyecto.
- Registrar ventas e inventario propios cuando se compre el primer lote.
- Preguntar a 5 o 10 vendedores si pagarían antes de pensar en una app.
- Semrush y Ahrefs a mano, con los perfumes que salgan en tendencia: empezar con una prueba de 3 perfumes.

### Ideas de producto por decidir
- App para minoristas y para mayoristas (requiere tipo de cliente y otra lógica de recomendación).
- Decants con control de los ml que quedan del frasco abierto (requiere inventario en ml).

### Riesgos abiertos
- Cron no corre con el PC apagado o suspendido (la siguiente corrida recupera los valores, pero se pierde el `collected_at` de ese día).
- Google frena (429) con frecuencia; el grupo 4 puede quedar sin datos varias noches.
- Con ventana de 90 días y nombre exacto, la señal diaria puede estar subestimada.
- El ancla `lociones` puede caer a cero algunos días y subir en diciembre, lo que rompe cualquier razón perfume/ancla sin un piso en el denominador.
- Google cambia valores de días pasados: usar siempre `signals_latest`.

### Más adelante
- Reddit, TikTok (tras revisar con el abogado), captura de precios del mayorista con historial, etapas de tendencia, similares, verificador de descuentos, modelo solo si supera la regla simple, y la app.
- Considerar Claude Pro (subagentes de Claude Code) cuando empiece Reddit o YouTube.
- Legal (abogado): "similar a [marca]", afirmaciones sobre precios de terceros, datos personales, términos de uso del scraping, "decant de [marca]", uso de las fotos de precios del grupo de WhatsApp y de los datos de Semrush o Ahrefs en un producto para terceros.
