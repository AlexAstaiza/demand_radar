# demand_radar: bitácora del 4 de diciembre de 2026

Continúa `BITACORA_3_12_2026.md`. El detalle técnico de la fase está en `Fases/FASE_2_AVANCE.md`.

## Índice

- [Objetivo](#objetivo)
- [Qué se hizo](#qué-se-hizo)
- [Decisiones del día](#decisiones-del-día)
- [Resultados del día](#resultados-del-día)
- [Problemas del día](#problemas-del-día)
- [Sin verificar al cierre del día](#sin-verificar-al-cierre-del-día)
- [Pendientes](#pendientes)

## Objetivo

Cerrar la parte de seguridad (respaldo y precios del mayorista en el repositorio), recuperar la captura que no corrió y definir en qué fuente seguir mientras avanza la semana de evaluación de Trends.

## Qué se hizo

1. **Auditoría de `scrape_runs`** con una consulta que cruza cada corrida con sus registros crudos y sus señales: `rows_inserted` coincide con las filas reales de `signals` en las 6 corridas, y `raw_payloads` tiene 10, 10 y 9 registros en las corridas 4, 5 y 6 (el 9 es por el grupo 4 que falló). La corrida 3 salió `ok`, con 0 filas, 0 crudos y 2 min 34 s de duración.
2. **Búsqueda de límites de otras fuentes** (la de YouTube, TikTok y Semrush ya está en la bitácora del 3). Se sumó **Reddit**: el acceso gratis se anuncia con 100 consultas por minuto por cliente, pero Reddit exige un acuerdo aparte para uso comercial, y su definición de "comercial" incluye el uso por una empresa. Los precios del nivel comercial no coinciden entre fuentes.
3. **Respaldo de la base:** se creó `~/respaldos/respaldo_demand_radar_2026-12-04.sql` (1,1 MB, fuera de la carpeta del proyecto). Verificado: 26 líneas `COPY` (las 26 tablas del esquema, incluidas las vacías), línea `PostgreSQL database dump complete` y cierre `\unrestrict`. Se hizo antes de la corrida 7, así que no incluye sus filas.
4. **Revisión del repositorio antes de abrirlo al público:**
   - `git log --all -- .env` no devolvió nada: el `.env` nunca estuvo en git.
   - `git ls-files` mostró 21 archivos. `db/cargar_catalogo.sql` contiene el catálogo con **122 precios de Fragancias Colombia** (lista del 27 de nov).
   - Una búsqueda de cifras con `$` o `COP` en los demás archivos guardados no devolvió nada.
5. **Cambio de seguridad (commit `e3409c4`):** se agregaron `db/cargar_catalogo.sql` y `datos_privados/` al `.gitignore` y se sacó el archivo del seguimiento con `git rm --cached` (el archivo sigue en el PC). Después se guardó la bitácora del 3 de diciembre y se hizo `git push`.
6. **Captura que no corrió:** según el dueño, el PC estaba apagado a la hora de cron y no hubo corrida programada. `scrape_runs` no mostraba ninguna corrida posterior a la 6.
7. **Corrida 7 a mano** (`python -m ingestion.trends_fetcher`): terminó `ok` con **153 filas**. Los 10 grupos se descargaron; Google dio 429 en los grupos 5 y 9 y se recuperaron con reintentos. El grupo 4 pasó esta vez (21 filas), así que `lattafa asad` y otros 3 perfumes quedaron al día.

## Decisiones del día

- **Repositorio público** (para portafolio y reclutadores). Los precios del mayorista dejan de subirse desde ahora; **las versiones anteriores del archivo quedan en el historial de commits y el dueño acepta eso**.
- **Respaldo en el PC**, sin copia externa por ahora (riesgo aceptado por el dueño).
- **Contraseña de `postgres`:** no se cambia por ahora.
- La **hoja de precios del mayorista** espera: las fotos quedan en el chat de WhatsApp. **Ventas e inventario** esperan hasta comprar el primer lote.
- **Semrush y Ahrefs** (a mano) se aplazan hasta saber qué perfumes están en tendencia.
- **Reddit:** solo para aprender o una prueba pequeña; no puede ser fuente del producto sin resolver el tema comercial (a confirmar con el abogado).
- Orden acordado: seguridad, luego actualizar `ARQUITECTURA.md` y `PENDIENTES.md`, luego YouTube.
- No se cambió el esquema (v5.2) ni el código de `trends_fetcher.py`.

## Resultados del día

| Qué | Dato |
|---|---|
| Corrida 7 (manual) | `ok`, 153 filas, 10 grupos |
| Grupos con 429 | 5 y 9, recuperados |
| Corridas en `scrape_runs` | 7 (5 ok, 1 partial, 1 failed) |
| Respaldo | 1,1 MB, 26 tablas, completo |
| Archivos en git | 21 antes del cambio; `cargar_catalogo.sql` ya no se sigue |

**Lectura:**
- La captura que falló la noche del 3 (grupo 4) se recuperó con la corrida 7.
- Con 3 corridas completas observadas (4, 6 y 7), los 429 fueron en 5, 5 y 2 grupos de 10. Muestra pequeña.
- Ya van dos capturas programadas que no corren por tener el PC apagado o suspendido; el método actual depende de que el PC esté prendido.

## Problemas del día

- Se pegaron comandos con caracteres raros (`^[[200~` al inicio y `~` al final), lo que hizo fallar `head` y `cut`. Se acordó pegar con `Ctrl+Shift+V` y correr los comandos de a uno.
- La primera vez que se intentó la corrida manual, la 7 no apareció en `scrape_runs`. Al repetirla el comando funcionó; la causa de la primera vez no se identificó.
- Errores del asistente: llamó "corrida de anoche (la 7)" a la que era la 6; dijo que `pg_dump` no listaría tablas vacías (sí las lista); estimó "varios MB" para el respaldo (salió 1,1 MB).

## Sin verificar al cierre del día

- La corrida 7 no se confirmó con la consulta de `scrape_runs` (se esperan 10 crudos y 153 señales). Solo se vio el resumen que imprime el script.
- No se separaron las 153 filas entre días nuevos y correcciones.
- Qué fue la corrida 3 (la hipótesis de "repetición sin datos" quedó descartada: una repetición habría dejado crudos).
- Que el respaldo se pueda restaurar.
- Que el commit de la bitácora del 3 de diciembre haya subido (el `git push` se hizo, pero no se pegó su resultado).
- El estado actual del repositorio en GitHub (público o privado) no se verificó desde la web.
- No se probó que `git grep` de asignaciones de contraseña con valor literal esté limpio. Solo se vio que `.env` nunca estuvo en git, y que `core/config.py` mencionaba la palabra en la línea 10 (sin revisar).
- Las 18 coincidencias de "password/contraseña" parecen ser texto de documentos, sin comprobar una por una.
- Los datos y límites de Reddit salen de páginas que no coinciden entre sí.

## Pendientes

### Mañana (5 de diciembre)
1. Confirmar la corrida 7 con la consulta de `scrape_runs` (10 crudos y 153 señales).
2. Subir `ARQUITECTURA.md` y `PENDIENTES.md` para actualizarlos (ancla `lociones`, fecha a medianoche de Bogotá, sin `tzs`, sin "perfume vigilado", cron a las 21:00, `cargar_catalogo.sql` fuera del repositorio).
3. Decidir qué medir en YouTube (videos nuevos por perfume en 7 días, o también vistas) y crear el proyecto y la clave de la API en Google Cloud (la clave va en el `.env`, no se pega en el chat).

### Para cerrar la Fase 2
1. Cada noche después de las 21:30: consulta de `scrape_runs` y anotar cuántos grupos fallan.
2. Comparar 1 o 2 perfumes más con la web (por ejemplo `burberry her` y `ariana grande cloud`, con su grupo completo + `lociones`).
3. Prueba de la ventana de 12 meses con un script aparte que no escriba en `signals`.
4. Medir el tamaño de las correcciones de Google.
5. Dejar correr 7 días y revisar corridas, días con dato por perfume y versiones nuevas.
6. Decidir: seguir con `trendspy`, subir `request_delay` a 4,0 y la pausa entre grupos, probar nombres más cortos o ventana de 12 meses, pagar un servicio, o dar más peso a Reddit y YouTube.
7. Escribir el informe de cierre de la Fase 2.

### Seguridad y mantenimiento
- Buscar contraseñas con valor literal en los archivos guardados (`git grep` de asignaciones) y revisar `core/config.py` línea 10 sin imprimir claves.
- Confirmar en GitHub (Settings) la visibilidad del repositorio.
- Dejar una versión de `cargar_catalogo.sql` sin precios (solo marcas, nombres y tamaños) para quien clone el repositorio, y decidir dónde se guarda el original (`datos_privados/`).
- Probar la restauración del respaldo en una base de prueba, y hacer un respaldo nuevo después de varias corridas.
- Copia del respaldo fuera del PC (riesgo aceptado por ahora; reconsiderar).
- Revisar qué fue la corrida 3 de `scrape_runs`.
- Evaluar cómo evitar capturas perdidas por PC apagado o suspendido (otra hora, evitar suspensión, o `anacron`). Sin decidir.
- Ordenar los `import` de `trends_fetcher.py` (después de la semana de evaluación, para no tocar el script).
- Actualizar `Fases/FASE_2_AVANCE.md` con lo del 2, 3 y 4 de diciembre.
- Recuperar y correr los archivos de `tests/`; decidir si rotar `logs/trends.log`.
- Explicar (o dejar como duda abierta) el cambio de `lattafa asad` entre capturas.

### Negocio
- Hoja de precios del mayorista a partir de las fotos del grupo de WhatsApp, guardada en `datos_privados/`. Comprobar que las fotos se descarguen en el teléfono (si no, pueden dejar de estar disponibles).
- Registrar ventas e inventario cuando se compre el primer lote.
- Preguntar a 5 o 10 vendedores si pagarían antes de pensar en una app.
- Semrush y Ahrefs a mano, con los perfumes en tendencia (prueba de 3 perfumes).

### Ideas de producto por decidir
- App para minoristas y para mayoristas (requiere tipo de cliente y otra lógica de recomendación).
- Decants con control de los ml que quedan del frasco abierto (requiere inventario en ml).

### Riesgos abiertos
- Cron no corre con el PC apagado o suspendido (la siguiente corrida recupera los valores, pero se pierde el `collected_at`).
- Google frena (429) con frecuencia; un grupo puede quedar sin datos varias noches.
- Con ventana de 90 días y nombre exacto, la señal diaria puede estar subestimada.
- El ancla `lociones` puede caer a cero algunos días o subir en diciembre.
- Los precios del mayorista siguen en el historial público de git (decisión aceptada por el dueño); consultar con el abogado.
- Respaldo solo en el PC.

### Más adelante
- Reddit (solo si se resuelve el tema comercial), TikTok (tras revisar con el abogado), captura de precios del mayorista con historial, etapas de tendencia, similares, verificador de descuentos, modelo solo si supera la regla simple, y la app.
- Considerar Claude Pro (subagentes de Claude Code) cuando empiece YouTube o Reddit.
- Legal (abogado): "similar a [marca]", precios de terceros (incluido lo que ya está en el historial), datos personales, términos de uso del scraping, "decant de [marca]", uso de las fotos de precios del grupo de WhatsApp, datos de Semrush o Ahrefs en un producto para terceros, y condiciones comerciales de Reddit.
