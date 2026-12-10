# demand_radar: bitácora del 9 de diciembre de 2026

Continúa `BITACORA_7_12_2026.md`. Incluye también lo hecho el 8 de diciembre, que no tuvo bitácora propia. El detalle técnico de la fase está en `Fases/FASE_2_AVANCE.md`.

## Índice

- [Objetivo](#objetivo)
- [Qué se hizo](#qué-se-hizo)
- [Decisiones](#decisiones)
- [Resultados](#resultados)
- [Problemas](#problemas)
- [Sin verificar al cierre](#sin-verificar-al-cierre)
- [Comandos usados](#comandos-usados)
- [Pendientes](#pendientes)

## Objetivo

Escribir el recolector de YouTube (`ingestion/youtube_fetcher.py`) y hacer la primera captura de los 37 perfumes.

## Qué se hizo

1. Se agregó la región `GLOBAL` a `regions` (`INSERT 0 1`).
2. Se creó `ingestion/youtube_fetcher.py` función por función:
   - `ventana_ayer`: el día de ayer en hora de Bogotá, con las horas convertidas a UTC.
   - `pedir_youtube`: hace la búsqueda con frase exacta. La clave va en el encabezado `X-Goog-Api-Key`, no en la dirección. Reintenta con esperas de 60 y 120 s si falla la red o el servidor (500 o más); con otros errores se detiene.
   - `guardar_crudo`: guarda lo pedido y lo recibido en `raw_payloads`.
   - `insertar_signal`: guarda el conteo del día como `posts`, región `GLOBAL`, sin `UPDATE`: solo inserta si es nuevo o cambió.
   - `main`: une todo. Guarda el crudo y la señal de cada perfume en una sola transacción, registra la corrida en `scrape_runs` y la cierra con `cerrar_corrida`.
3. Se reutilizaron de `trends_fetcher.py`: `BOGOTA`, `RAIZ`, `leer_seleccion`, `buscar_source_id`, `buscar_fragrance_ids`, `medianoche_bogota` y `cerrar_corrida`.
4. Se comprobó que `signals` no limita los nombres de métrica (solo llaves y referencias), así que acepta `posts`.
5. Prueba con un perfume (corrida 13) y captura completa de los 37 (corrida 14).

## Decisiones

- YouTube se guarda como señal `GLOBAL`, separada de Colombia. La "alerta temprana" sigue como hipótesis, sin entrar a las reglas de tendencia.
- Métrica: `posts` = videos publicados en el día calendario de ayer (Bogotá), contados desde los videos devueltos (máximo 50; 50 significa "50 o más"), no `totalResults`.
- Se cuenta la familia completa que devuelve la frase exacta.
- No se pasa `regionCode` en la búsqueda.
- Las políticas de YouTube indican guardar los datos obtenidos con clave API como máximo 30 días. **Decisión del dueño:** seguir sin borrado a los 30 días, por ser un proyecto de uso propio y de portafolio. Los datos crudos de YouTube no se suben a git ni se publican.
- Primero se prueba con los 37 perfumes; los nuevos se suman cuando estén en el catálogo.
- Sin cambios de esquema (v5.2).

## Resultados

| Qué | Dato |
|---|---|
| `lattafa yara`, 7 de diciembre (prueba de `pedir_youtube`) | 22 videos |
| Corrida 13 | `ok`; `afnan 9pm`: 17 videos; 1 fila nueva |
| Fila verificada en la base | `GLOBAL`, `posts`, 17, `recorded_at` 8-dic 00:00 (Bogotá), `collected_at` 9-dic 21:07, crudo con alias correcto |
| Corrida 14 | `ok`; 37 perfumes; 36 filas nuevas (`afnan 9pm` ya existía con el mismo valor) |

**Videos publicados el 8 de diciembre (corrida 14):**
- Más altos: `lattafa asad` 22, `lattafa yara` 21, `afnan 9pm` 17, `lattafa khamrah qahwa` 13 y `burberry her` 13.
- 11 perfumes con 0 videos y 8 con 1 video.
- Ninguno llegó al tope de 50.

## Problemas

- `ModuleNotFoundError: No module named 'ingestion.youtube_fetcher'`: el archivo no se había guardado en `ingestion/`. Se resolvió volviendo a abrirlo y guardándolo.
- Confusión sobre `.venv`: `.venv/bin/python` es solo el programa que ejecuta el código; el archivo va en `ingestion/`.

## Sin verificar al cierre

- Resultado de los crons de Trends del 8 y 9 de diciembre y de las corridas 10 a 12.
- En qué campos busca YouTube la frase exacta (probablemente título, descripción y etiquetas).
- Qué región usa YouTube por defecto al no pasar `regionCode`.
- Cuota real de YouTube y restricción de la clave.
- Si los videos de ayer tardan en aparecer en la búsqueda (retraso de indexación).
- Si las políticas de YouTube sobre guardar datos y métricas calculadas alcanzan a los conteos diarios (pendiente con el abogado).

## Comandos usados

| Comando | Para qué sirve |
|---|---|
| `code ingestion/youtube_fetcher.py` | Abrir (o crear) el archivo en VS Code |
| `.venv/bin/python -c "from ingestion.youtube_fetcher import ventana_ayer; print(ventana_ayer())"` | Probar `ventana_ayer`: imprime ayer y sus horas en UTC |
| `ls -l ingestion/` | Ver los archivos de la carpeta y comprobar que el nuevo no estaba |
| `find ~ -name "youtube_fetcher*"` | Buscar el archivo por nombre en toda la carpeta personal |
| `.venv/bin/python -c "from ingestion.youtube_fetcher import ventana_ayer, pedir_youtube; _, d, h = ventana_ayer(); print(len(pedir_youtube('lattafa yara', d, h)['items']))"` | Probar `pedir_youtube`: una búsqueda real e imprimir cuántos videos llegaron |
| `sudo -u postgres psql -d demand_radar -c "INSERT INTO regions (region_code, name) VALUES ('GLOBAL','Global') ON CONFLICT DO NOTHING;"` | Agregar la región `GLOBAL` |
| `sudo -u postgres psql -d demand_radar -P pager=off -c "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = 'signals'::regclass;"` | Ver las reglas de la tabla `signals` |
| `.venv/bin/python -c "from ingestion.youtube_fetcher import main; main(max_perfumes=1)"` | Correr el flujo completo con un solo perfume |
| `sudo -u postgres psql -d demand_radar -P pager=off -c "SELECT s.fragrance_id, ... WHERE s.run_id = 13;"` | Comprobar la señal y el crudo guardados por la corrida 13 |
| `.venv/bin/python -m ingestion.youtube_fetcher` | Correr la captura completa de los 37 perfumes |
| `crontab -l` | Ver las tareas programadas (indicado, falta ejecutar) |
| `git status -s` | Ver archivos nuevos o cambiados (indicado, falta ejecutar) |
| `git add ingestion/youtube_fetcher.py db/seleccion_youtube.txt Fases/Bitacoras/BITACORA_7_12_2026.md Fases/Bitacoras/BITACORA_9_12_2026.md` | Marcar solo esos archivos para el commit (indicado, falta ejecutar) |
| `git commit -m "..."` | Guardar lo marcado en el historial local (indicado, falta ejecutar) |
| `git push origin main` | Subir el commit a GitHub (indicado, falta ejecutar) |

## Pendientes

### Inmediatos
1. Hacer el commit del recolector, la lista de YouTube y las bitácoras del 7 y 9 de diciembre.
2. Programar el cron de YouTube (propuesta: 21:30, para no coincidir con Trends) sin pisar la línea de Trends.
3. Borrar `prueba_youtube.py`, `prueba_youtube_2.py` y `explorar_youtube.py`, y los archivos de `datos_privados/youtube_muestra.*` si ya no hacen falta.
4. Agregar `GLOBAL` a `db/schema.sql`.
5. Agregar los cerca de 18 perfumes nuevos al catálogo (falta la concentración de cada uno).

### YouTube
- Confirmar cuota y restricción de la clave.
- Probar el retraso de indexación repitiendo algunos días.
- Resolver que `youtube_views_7d` del esquema mide vistas y se capturan videos.
- Tras unas dos semanas de datos, comparar con Trends Colombia.

### Otras fuentes
- Explorar TikTok y las tiendas grandes (stock y disponibilidad) a mano antes de construir nada, para conocer los límites y revisar términos de uso.

### Fase 2 y mantenimiento
- Confirmar corridas 7 en adelante en `scrape_runs`.
- Probar la ventana de 12 meses de Trends con un script que no escriba en `signals`.
- Actualizar `FASE_2_AVANCE.md` y escribir el informe de cierre.
- Siguen abiertos los pendientes de seguridad, negocio y riesgos de la bitácora del 6 de diciembre.
