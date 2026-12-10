# demand_radar: bitácora del 7 de diciembre de 2026

Continúa `BITACORA_6_12_2026.md`. El detalle técnico de la fase está en `Fases/FASE_2_AVANCE.md`.

## Índice

- [Objetivo](#objetivo)
- [Qué se hizo](#qué-se-hizo)
- [Decisiones del día](#decisiones-del-día)
- [Resultados del día](#resultados-del-día)
- [Problemas del día](#problemas-del-día)
- [Sin verificar al cierre del día](#sin-verificar-al-cierre-del-día)
- [Comandos usados](#comandos-usados)
- [Pendientes](#pendientes)

## Objetivo

Entender la respuesta de YouTube y decidir cómo usarla antes de escribir el recolector.

## Qué se hizo

1. Se guardó y subió la bitácora del 6 de diciembre (commit `6c6cb8f`). Los commits de las bitácoras 4 y 5, `ARQUITECTURA.md` y `PENDIENTES.md` ya estaban.
2. Se corrió `explorar_youtube.py` (`lattafa yara`, 7 días): JSON crudo y tabla CSV en `datos_privados/`.
3. Se revisó la estructura del JSON (`items`, `id.videoId`, `snippet`, `pageInfo`, `nextPageToken`) y su paso a tabla con `pandas.json_normalize`.
4. Se probó el país declarado por los canales de esos 50 videos.
5. Se probó en la web de Google Trends la búsqueda de YouTube en Colombia (90 días y 12 meses).
6. Se creó `db/seleccion_youtube.txt` como copia de los 37 perfumes.
7. Se revisaron `trends_fetcher.py`, `core/db.py`, `core/config.py` (sin claves escritas) y partes de `db/schema.sql`. La fuente `youtube` ya existe en `sources`.

## Decisiones del día

- YouTube se guardará como señal **`GLOBAL`**, separada de Colombia.
- Se medirá **cantidad de videos nuevos por día** (`posts`), no vistas ni `totalResults`.
- Se cuenta la familia completa que devuelva la frase exacta (por ejemplo, todos los Yara). Es una excepción, solo para YouTube, a la regla de perfumes aparte.
- Tope de 50 por búsqueda: 50 significa "50 o más".
- La "alerta temprana" es una **hipótesis**: no entra a las reglas de tendencia hasta comprobar si lo que sube afuera sube en Colombia 1 o 2 semanas después.
- Primero los 37 perfumes; los nuevos se agregan cuando el recolector funcione.
- Sin cambios de esquema (v5.2). La región `GLOBAL` se agregó con un `INSERT` de datos (`INSERT 0 1`).

## Resultados del día

| Prueba | Resultado |
|---|---|
| `lattafa yara`, 7 días | 50 videos devueltos, `totalResults` 334 (el 6-dic dio 133) |
| Títulos visibles revisados | 18 de 19 nombran Yara; hay español, inglés y árabe |
| País de los canales (50 videos) | sin dato 26, US 13, MX 3, IN 2, AR, CH, BR, ZA, AU y PE 1 cada uno; CO 0 |
| Trends YouTube Colombia, 90 días | `lattafa` y `perfumes arabes` en cero hasta cerca del 23-nov; `lattafa yara` en cero |
| Trends YouTube Colombia, 12 meses | `lattafa` continuo; los otros dos casi siempre en cero |

## Problemas del día

- `regionCode=CO` no limita los videos a Colombia.
- `totalResults` cambia demasiado para usarlo como métrica.
- A 90 días `lattafa` parecía aparecer de golpe y a 12 meses ya tenía datos: la ventana cambia lo que se ve.
- `explorar_youtube.py` podría mostrar la clave si falla la conexión. El recolector debe evitarlo y aceptar cero resultados.

## Sin verificar al cierre del día

- Estado y filas de la corrida de Trends hecha a mano, y si además corrió el cron de las 21:00.
- Cuota real de YouTube y restricción de la clave.
- Si los videos de ayer tardan en aparecer en la búsqueda.
- Si la ventana diaria de 90 días de la captura tiene saltos parecidos.

## Comandos usados

| Comando | Para qué sirve |
|---|---|
| `git status -s` | Ver archivos nuevos o cambiados |
| `git log -3 --stat --oneline` | Ver los últimos 3 commits y sus archivos |
| `git add Fases/Bitacoras/BITACORA_6_12_2026.md` | Marcar solo ese archivo para el commit |
| `git commit -m "Agrega bitácora del 6 de diciembre"` | Guardar el cambio en el historial local |
| `git push origin main` | Subir los commits a GitHub |
| `ls -l ~/Descargas/explorar_youtube.py` | Comprobar que el archivo existe |
| `cat ~/Descargas/explorar_youtube.py` | Leer el script antes de ejecutarlo |
| `mv ~/Descargas/explorar_youtube.py ~/Proyectos/demand_radar/` | Moverlo al proyecto |
| `.venv/bin/python explorar_youtube.py` | Hacer una búsqueda y guardar JSON y CSV |
| `code datos_privados/youtube_muestra.json` | Abrir el JSON en VS Code |
| `xdg-open datos_privados/youtube_muestra.csv` | Abrir la tabla en la hoja de cálculo |
| `.venv/bin/python - <<'EOF' ... EOF` | Código corto que consultó el país de los canales (`channels.list`) |
| `cp db/seleccion_inicial.txt db/seleccion_youtube.txt` | Crear la lista aparte de YouTube |
| `sudo -u postgres psql -d demand_radar -P pager=off -c "SELECT * FROM sources;"` | Ver las fuentes registradas |
| `cd ~/Proyectos/demand_radar && .venv/bin/python -m ingestion.trends_fetcher` | Correr la captura de Trends a mano |
| `sudo -u postgres psql -d demand_radar -c "INSERT INTO regions (region_code, name) VALUES ('GLOBAL','Global') ON CONFLICT DO NOTHING;"` | Agregar la región `GLOBAL` |

## Pendientes

### YouTube
1. Escribir `ingestion/youtube_fetcher.py` función por función.
2. Confirmar cuota y restricción de la clave antes de automatizar.
3. Probar el retraso de indexación repitiendo algunos días.
4. Borrar `prueba_youtube.py`, `prueba_youtube_2.py` y `explorar_youtube.py`; guardar en git `db/seleccion_youtube.txt`.
5. Agregar `GLOBAL` a `db/schema.sql` (cuando el dueño lo ordene).
6. Resolver que `youtube_views_7d` del esquema mide vistas y se capturarán videos.

### Fase 2 y Trends
- Confirmar las corridas 7 en adelante en `scrape_runs` (crudos y señales).
- Probar la ventana de 12 meses con un script que no escriba en `signals`.
- Comparar más perfumes con la web y medir las correcciones de Google.
- Actualizar `FASE_2_AVANCE.md` y escribir el informe de cierre.

### Catálogo y mantenimiento
- Agregar los cerca de 18 perfumes nuevos, con la concentración de cada uno.
- Siguen abiertos los pendientes de seguridad, mantenimiento, negocio y riesgos de la bitácora del 6 de diciembre.
