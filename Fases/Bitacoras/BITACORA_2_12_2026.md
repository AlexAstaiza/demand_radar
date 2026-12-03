# demand_radar: bitácora

Registro día por día de lo que se hizo en el proyecto. Cada día tiene su apartado con lo hecho, y al final están los **pendientes vigentes**. Se actualiza cuando el dueño del proyecto lo pide.

La bitácora cuenta la historia en orden. El detalle técnico de cada fase está en su informe (por ejemplo `Fases/FASE_2_AVANCE.md`), y el diseño en `ARQUITECTURA.md`.

## Índice

- [Día 1: 30 de noviembre y 1 de diciembre de 2026](#día-1-30-de-noviembre-y-1-de-diciembre-de-2026)
- [Día 2: 2 de diciembre de 2026](#día-2-2-de-diciembre-de-2026)
- [Pendientes](#pendientes)

## Día 1: 30 de noviembre y 1 de diciembre de 2026

**Objetivo:** arrancar la Fase 2, la captura diaria de señales de Google Trends.

### Qué se hizo

1. Se cambió la forma de trabajo: el código se explica antes de pegarlo y se prueba paso a paso, para que el dueño del proyecto entienda cada parte (es un proyecto de portafolio).
2. Se vieron los 125 alias del catálogo en DBeaver y se eligió una selección de **37 perfumes** en `db/seleccion_inicial.txt`.
3. Se instalaron `psycopg2-binary`, `python-dotenv` y `trendspy`, y se creó `requirements.txt`.
4. Se creó el `.env`, `core/config.py` y `core/db.py`. La prueba de conexión devolvió `(125,)`.
5. Se leyó la ayuda de `trendspy` y se hizo la primera consulta real a Google Trends (Colombia, 90 días): 92 filas diarias, con el último día marcado como parcial.
6. Se probó el término ancla, en código y en la web de Google Trends: `perfume`, `perfumes`, `lociones`, `locion`, `lattafa`, `fragancia` y `perfumes arabes`. Se eligió **`lociones`**.
7. Se escribió `ingestion/trends_fetcher.py` función por función, probando cada una: `leer_seleccion`, `armar_grupos`, `pedir_trends`, `buscar_source_id`, `guardar_crudo`, `validar_fila`, `leer_ancla`, `buscar_fragrance_ids`, `medianoche_bogota`, `insertar_signals`, `cerrar_corrida` y `main`.
8. Se actualizó el ancla en `sources.config` (de `perfume` a `lociones`) y el código pasó a leerla de la base.
9. Se estudió la zona horaria: Google ignora el parámetro de zona con datos diarios. Se decidió guardar la fecha de Google como medianoche de Bogotá.
10. Se probó `insertar_signals()` con rollback: 364 filas la primera vez y 0 la segunda (idempotencia). Hubo un error 429 de Google, y se mejoraron los reintentos.
11. Se escribió `main()`. La primera corrida falló por un import faltante y quedó registrada como `failed`. La segunda cargó 364 filas, y la corrida completa de los 10 grupos cargó **3.005 filas**.
12. Se perfiló la calidad de la señal de los 37 perfumes.
13. Se redactó `Fases/FASE_2_AVANCE.md`.

### Decisiones del día

- Ancla `lociones`, leída desde `sources.config`.
- El valor del ancla queda solo en `raw_payloads`, no en `signals`.
- `recorded_at` es la medianoche de Bogotá de la fecha de Google. `collected_at` es la hora real de descarga.
- Se descartan las filas parciales y se guardan los ceros.
- Solo se reintentan errores de red o de Google. Un error de código detiene la corrida.
- Un grupo se guarda completo (crudo y señales) o no se guarda.
- El esquema v5.2 no se tocó.

### Problemas del día

Resumidos aquí; la tabla completa está en la sección 8 de `FASE_2_AVANCE.md`.

- Pegar bloques largos en la terminal mezcló el texto. Para código largo se usa VS Code.
- Un nombre de parámetro mal copiado (`raw` en vez de `return_raw`) y un `except` demasiado amplio hicieron esperar 7 minutos para nada. Se corrigió.
- Se usó `timezone` sin importarlo en `main()`.
- Google limitó (429) en 5 de los 10 grupos de la corrida completa. Los reintentos los resolvieron.
- Dos errores del asistente: preguntar dónde vivía el ancla cuando ya estaba en `ARQUITECTURA.md`, y decir mal que `tzs` no se enviaba.

### Resultados del día

| Qué | Cantidad |
|---|---|
| Filas en `signals` | 3.369 |
| Perfumes con datos | 37 |
| Filas en backfill | 3.367 |
| Versiones nuevas (valor cambiado) | 2 |
| Corridas en `scrape_runs` | 4 (3 ok, 1 failed) |
| Perfumes con 10 o más días con dato | 7 |
| Perfumes con 1 a 9 días | 15 |
| Perfumes con 0 días | 15 |

**Lectura:** con nombre exacto, Google Trends da señal usable solo para 7 de 37 perfumes. Es una foto de un día, no el veredicto sobre la fuente.

### Sin verificar al cierre del día

- Los datos guardados no se compararon con la web de Google Trends.
- No se revisó qué fue la corrida 3 de `scrape_runs`.
- No se confirmaron los commits de git de las últimas funciones.
- No se explicó el cambio de `lattafa asad` entre las capturas de la web.

## Día 2: 2 de diciembre de 2026

**Objetivo:** documentar el avance, revisar ideas de producto y programar la captura diaria con cron.

### Qué se hizo

1. Se rehízo `Fases/FASE_2_AVANCE.md` con índice y con los pendientes al final.
2. Se creó esta bitácora.
3. Se revisaron dos ideas nuevas contra el esquema actual:
   - **App para minoristas y mayoristas.** La capa de tendencias es global y sirve a ambos, y `tenants` con RLS separa los datos privados de cada cliente. Pero `tenants` solo tiene plan (`owner`, `free`, `basic`, `pro`), no tipo de cliente, y la recomendación cambia (pedido mínimo, escalas de precio, ventas por cliente).
   - **Decants con control del frasco abierto.** `products` ya admite el tipo `decant` con su tamaño en ml, pero `inventory` cuenta unidades enteras y no guarda cuántos ml quedan de un frasco abierto.
4. Ninguna de las dos se decidió: ambas requerirían migraciones y el esquema está congelado hasta que el dueño lo ordene.
5. Se conversó sobre **multiagentes**: se refiere a los subagentes de Claude Code (incluido en los planes Pro y Max; el uso se comparte con el chat). Copilot Free tiene una cuota mensual baja. Decisión: no pagar todavía; considerar Pro cuando empiece Reddit/YouTube.
6. Se conversó sobre **plazos** (suposiciones, no mediciones): primera lista de qué vigilar en 3 a 4 semanas; recomendaciones de cuánto comprar en 2 a 3 meses o más. No esperar a la app para empezar a vender: registrar ventas e inventario desde ya y capturar precios del mayorista.
7. Se revisaron **competidores**: existen herramientas para empresas grandes (WGSN, Heuritech, Trendalytics; Amazon Forecast ya no admite clientes nuevos) y de inventario para tiendas pequeñas desde unos 20 a 250 dólares al mes, que predicen con las ventas propias. No se encontró una específica de perfumes. Plan: seguir como herramienta propia 2 o 3 meses y preguntar a 5 o 10 vendedores si pagarían antes de hacer una app para otros.
8. Se verificó que el PC está en hora de Bogotá (`20:52 -05 -0500`), que el servicio `cron` está activo y que no había tareas programadas.
9. **Prueba de cron:** se programó la línea `58 20 * * * ...` (corrida completa de `trends_fetcher`). A las 20:58 cron la ejecutó: `pgrep` mostró el proceso vivo y `logs/trends.log` se creó a esa hora, vacío mientras corría.
10. La **corrida 5** (lanzada por cron a las 20:58:03) terminó `ok` con **149 filas**, todas con `is_backfill = f`.
11. Se desglosaron las 149: **37 días nuevos** (uno por perfume) y **112 correcciones** (días ya guardados cuyo valor cambió; se guardó una versión nueva sin borrar la anterior).
12. Se cambió la línea de cron a **`0 7 * * *`** (7:00 a. m. todos los días). Confirmado con `crontab -l`.
13. Se aclararon dudas del dueño: qué es cada fila de `signals`, que el script vuelve a pedir 90 días pero solo inserta lo nuevo o cambiado, que `429` es un código de error de Google y no una cantidad de peticiones, y que cron no corre con el PC apagado o suspendido.

### Decisiones del día

- Las dos ideas de producto quedan como pendientes por decidir, después de ver si Google Trends da señal suficiente.
- Cron queda a las **7:00 a. m.** con el comando de la corrida completa. Se mantiene el PC encendido a esa hora (opciones como `anacron` o un servidor en la nube quedan para más adelante).
- No agregar más perfumes a la selección (siguen los 37) hasta terminar la semana de evaluación. Si Trends sirve, se agregan por tandas de 10 o 20.
- Empezar ya a anotar los **precios del grupo de WhatsApp del mayorista** (fecha, perfume, tamaño, precio) en una hoja, para cargarlos luego a `supplier_prices`.

### Resultados del día

| Qué | Cantidad |
|---|---|
| Corrida 5 (cron, 20:58) | `ok`, 149 filas |
| Días nuevos en la corrida 5 | 37 |
| Correcciones de Google en la corrida 5 | 112 |
| Corridas en `scrape_runs` | 5 (4 ok, 1 failed) |

**Lectura:** cron funciona y el versionado hace lo esperado (no reescribe, agrega versiones). La sorpresa es que Google corrigió 112 valores de días ya pasados en un solo día. Hay que medir qué tan grandes son esas correcciones.

### Problemas del día

- El dueño ejecutó los comandos sin entender qué hacían. Desde ahora cada comando se explica antes (qué hace y para qué).
- Confusión con los números: 3.005 (filas de la corrida 4), 149 (filas guardadas, no peticiones) y `429` (error de Google, no cantidad). Aclarado.
- El log de cron estuvo vacío durante la corrida. Explicación probable (no comprobada): Python guarda lo que imprime en un buffer cuando la salida va a un archivo.

### Sin verificar al cierre del día

- No se revisó el contenido de `logs/trends.log` después de la corrida 5 (si hubo 429 o reintentos).
- No se midió el tamaño de las 112 correcciones (podrían ser de 1 punto, por redondeo, o saltos grandes).
- No se verificó la fecha exacta de los 37 días nuevos (se supone 2 de diciembre).
- No se probó que cron corra a las 7:00 a. m. (primera ejecución real: 3 de diciembre).
- Los datos guardados siguen sin compararse con la web de Google Trends.
- Los límites de Google Trends no se buscaron en la web; no se sabe cuánto aguanta antes de bloquear.
- Los plazos y los precios de competidores vienen de la conversación y no se volvieron a verificar.

## Pendientes

### Para cerrar la Fase 2 (en este orden)
1. ~~Verificar zona horaria del PC y programar cron~~ **Hecho el 2 de dic** (`0 7 * * *`).
2. Mañana (3 de dic), después de las 7 a. m.: confirmar que cron corrió solo. Revisar `scrape_runs` y `tail -n 20 logs/trends.log`.
3. Comparar 2 o 3 perfumes con la web de Google Trends (usar el mismo grupo de 4 perfumes + `lociones`; mirar la forma de la curva).
4. Medir el tamaño de las correcciones de Google (diferencia entre versión vieja y nueva) y repetirlo en la semana.
5. Dejar correr 7 días y revisar corridas (`SELECT status, count(*) FROM scrape_runs GROUP BY status;`), días con dato por perfume y versiones nuevas.
6. Decidir: seguir con `trendspy`, probar nombres más cortos o ventana de 12 meses, pagar un servicio, o dar más peso a Reddit y YouTube.
7. Escribir el informe de cierre de la Fase 2.

### Mantenimiento del proyecto
- Actualizar `ARQUITECTURA.md` y `PENDIENTES.md` con las decisiones de la Fase 2 (ancla `lociones`, fecha a medianoche de Bogotá, sin `tzs`, sin "perfume vigilado", cron a las 7 a. m.).
- Actualizar `Fases/FASE_2_AVANCE.md` con lo del 2 de diciembre (cron, corrida 5, 112 correcciones).
- Revisar qué fue la corrida 3 de `scrape_runs`.
- Ordenar los `import` de `trends_fetcher.py`.
- Confirmar los commits de git y que el repositorio de GitHub es privado.
- Respaldo nuevo con `pg_dump`, guardado fuera del PC.
- Recuperar y correr los archivos de `tests/` (`test_schema.sql`, `test_rls.py`, `run_tests.sh`).
- Cambiar la contraseña de `postgres` por una nueva y distinta.
- Explicar (o dejar documentado como duda abierta) el cambio de `lattafa asad` entre capturas.

### Negocio (empezar ya, sin código)
- Anotar los precios del grupo de WhatsApp de Fragancias Colombia en una hoja (fecha, perfume, tamaño, precio) para cargarlos luego a `supplier_prices`. Los perfumes nuevos que aparezcan son candidatos para `discovery_candidates`.
- Registrar ventas e inventario propios desde ya.
- Preguntar a 5 o 10 vendedores si pagarían por la herramienta antes de pensar en una app.

### Ideas de producto por decidir
- App para minoristas y para mayoristas (requiere tipo de cliente y otra lógica de recomendación).
- Decants con control de los ml que quedan del frasco abierto (requiere inventario en ml).

### Riesgos abiertos
- Cron no corre con el PC apagado o suspendido (la siguiente corrida recupera los valores, pero se pierde el `collected_at` de ese día).
- Google Trends no es oficial y limita (429). No depender de una sola fuente.
- Con nombre exacto solo 7 de 37 perfumes tienen señal.
- Google cambia valores de días pasados (112 correcciones en un día): usar siempre `signals_latest` y desconfiar de los últimos días.

### Más adelante
- Reddit y YouTube (YouTube: verificar la cuota real), TikTok vía Creative Center, captura de precios del mayorista con historial, etapas de tendencia con 1 a 2 semanas de datos, similares, verificador de descuentos, modelo solo si supera la regla simple, y la app.
- Considerar Claude Pro (subagentes de Claude Code) cuando empiece Reddit/YouTube.
- Legal (abogado): "similar a [marca]", afirmaciones sobre precios de terceros, datos personales, términos de uso del scraping, "decant de [marca]", y si se pueden usar los precios del grupo de WhatsApp.
