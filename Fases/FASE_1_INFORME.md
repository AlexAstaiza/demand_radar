# demand_radar: informe de cierre de la Fase 1

Fecha: 30 de noviembre de 2026. Fase 1 = catálogo inicial de perfumes, con la lista de precios del mayorista, cargado en la base y el proyecto subido a git.

## 1. Resultado

**Fase 1 terminada.** El catálogo quedó cargado en la base `demand_radar` del PC del usuario y el proyecto está en git. Conteos confirmados por el usuario en su PC:

| Qué | Cantidad |
|---|---|
| Perfumes (`fragrances`) | 125 |
| Presentaciones (`products`) | 129 |
| Alias de búsqueda (`product_aliases`) | 125 |
| Productos del mayorista (`supplier_products`) | 122 |
| Precios del mayorista (`supplier_prices`) | 122 |

El usuario también ejecutó una consulta en DBeaver y vio los datos (perfume, tamaño y precio).

## 2. Qué se hizo

| Paso | Estado |
|---|---|
| Recibir la lista de perfumes de Fragancias Colombia y la lista de precios (fotos de WhatsApp) | Hecho |
| Verificar la lista contra las imágenes (sprays, estuches y cremas ya habían sido quitados) | Hecho |
| Generar `db/cargar_catalogo.sql` desde los datos, con validación de duplicados | Hecho |
| Cargar el catálogo en el PC | Hecho (125 / 129 / 125 / 122 / 122) |
| Confirmar que el archivo cargado es la versión con los 3 precios nuevos | Hecho (`grep` dio 1; precios = 122) |
| Crear el repositorio git, corregir el `.gitignore` y subir a GitHub | Hecho |
| Conectar DBeaver a la base | Hecho |
| Actualizar `ARQUITECTURA.md`, `PENDIENTES.md`, `TABLAS.md` y `tests/README.md`; el usuario creó un README principal | Hecho |
| Decidir que no hace falta un "perfume vigilado" en el esquema | Hecho (ver sección 5) |

## 3. Qué salió bien

- La carga funcionó en el PC y el archivo se puede ejecutar de nuevo sin duplicar datos.
- El esquema congelado v5.2 no necesitó cambios para guardar catálogo, mayorista y precios.
- Los alias quedaron únicos y las 125 filas pasaron la validación de duplicados antes de generar el SQL.
- La lista del mayorista ya queda guardada con su nombre original en `supplier_products`, listo para el scraper futuro.
- El `.gitignore` evitó que el respaldo de la base se subiera a git.

## 4. Qué salió mal y cómo se resolvió

| Problema | Causa | Solución |
|---|---|---|
| Tres precios no se leían en la foto | El botón "2/3" de WhatsApp tapaba esas filas | El usuario dio los valores (840.000, 145.000 y 110.000) y se agregaron al archivo |
| El `.gitignore` salió mal | Se escribió `.gitignnore` (dos "n") y la entrada se cortó con Ctrl+C | Se borró y se creó de nuevo con `printf` |
| `git remote add` falló | La dirección tenía un espacio ("Alex Astaiza") | Se usó el nombre de usuario real de GitHub, copiado desde el botón Code |
| La contraseña de `postgres` quedó escrita en el chat | Se tecleó como un comando dentro de `psql` | Se pidió cambiarla con `\password postgres`; debe usarse una contraseña distinta de la pegada |
| La contraseña no se había aplicado | `psql` la tomó como una sentencia, no como contraseña | Se rehízo con `\password postgres` |

## 5. Decisiones tomadas

- **Sin "perfume vigilado" en el esquema.** Es una configuración del recolector, no un concepto del negocio. Si hace falta, se agrega luego una columna (`is_tracked`) o una tabla de seguimiento mediante una migración.
- **La lista de qué descargar vive en `db/seleccion_inicial.txt`**, sin tocar el esquema. Se sabrá qué se mide por las filas que existan en `signals`.
- **La salida para el usuario es "Demand Radar decide qué vigilar":** cuatro listas (TOP emergentes, acelerándose, oportunidades y riesgos). El esquema ya lo soporta: `fragrance_trend_status` para emergentes y acelerándose, y `tenant_opportunities` (con RLS) para oportunidades y riesgos.

## 6. Qué NO se hizo o no está verificado

- **`db/seleccion_inicial.txt` todavía no existe** y el término ancla no se ha probado en Google Trends.
- **La fuente de Google Trends sigue sin decidir** (pytrends archivado según blogs; trendspy como alternativa frágil).
- **No se corrió en el PC `test_schema.sql`, `test_rls.py` ni `run_tests.sh`.** Esos archivos no se han recuperado en el PC (solo `verify_install.sql` y el `README.md` de `tests/`).
- **La versión final de `cargar_catalogo.sql` (con 122 precios) no se volvió a probar completa en el entorno de pruebas.** Se probó la versión anterior (119 precios, dos ejecuciones sin errores); después solo se cambiaron tres números. En el PC del usuario dio los conteos esperados.
- **No se sabe si se hizo el respaldo nuevo** (`respaldo_catalogo.sql`). El único confirmado, `respaldo_inicial.sql`, es de antes de cargar los perfumes.
- **No se sabe si el repositorio de GitHub quedó privado.** Debe serlo: contiene el catálogo y los precios de un mayorista.
- **No se revisó el README principal creado por el usuario.**
- **`PENDIENTES.md` y `ARQUITECTURA.md` no incluyen aún la decisión de la sección 5.**

## 7. Datos a tener en cuenta (calidad del catálogo)

- **Precios transcritos a mano** desde fotos. Conviene revisar unos 10 al azar en DBeaver contra la lista original.
- **Los precios son de un solo día** (27-nov-2026, 9:58 p. m., hora de Bogotá), precio por mayor, en COP. No son un historial.
- **3 perfumes no aparecen en la lista de precios:** Xerjoff Erba Pura, Jean Paul Gaultier Le Beau Le Parfum y Armaf Club de Nuit Precieux I.
- **Marcas dudosas:** la lista del mayorista parece decir "Ilmin" y "Matai"; el catálogo tiene "Imin" y "Matal".
- **Tamaños asumidos:** el precio de 9PM se asignó a 100 ml y el de Mandarin Sky a 100 ml. Los 150 ml de 9PM y los 200 ml de Mandarin Sky quedaron sin precio; el de 200 ml podría ser solo el spray.
- **La columna `subcategory` (tipo) quedó como la escribió el usuario** y parece poco confiable (por ejemplo, varias marcas como `niche`).
- **Los alias** son marca más nombre, en minúsculas y sin tildes ni puntos (por ejemplo `ariana grande r e m`). Pueden necesitar ajuste para Google Trends.
- **Nombres distintos entre el catálogo y el mayorista** (por ejemplo "Mod Vanilla" frente a "Mood Vanilla"): el catálogo conserva el nombre del usuario y `supplier_products` el del mayorista.

## 8. Pendientes por fase

Nada de esto bloquea el inicio de la Fase 2.

### Inicio de la Fase 2 (primeros pasos)
1. Elegir unos 30 a 40 perfumes y guardarlos en `db/seleccion_inicial.txt`.
2. Probar el término ancla a mano en Google Trends (Colombia, 90 días) con 2 o 3 candidatos.
3. Instalar las librerías, crear el `.env` y `core/config.py`, `core/db.py`.
4. Escribir `ingestion/trends_fetcher.py`: guardar el crudo en `raw_payloads`, registrar cada corrida en `scrape_runs`, insertar en `signals` solo si el valor cambió.
5. Probar con un grupo de 4 perfumes más el ancla y revisarlo en DBeaver.
6. Programar la corrida diaria con `cron` y evaluar la fuente tras una semana.

### Operación
- Hacer un respaldo nuevo después de cargar el catálogo y guardarlo fuera del PC.
- Recuperar los archivos de `tests/` que faltan y correrlos en el PC.
- Usar una contraseña nueva para `postgres` y no pegarla en ningún chat.

### Más adelante
- Reddit y YouTube como fuentes (YouTube: revisar la cuota real), TikTok vía Creative Center, captura de precios del mayorista con historial, etapas de tendencia con 1 o 2 semanas de datos, alternativas y similares, verificador de descuentos (60 a 90 días de historial), modelo solo si supera la regla simple, y la app.
- Legal (consultar con un abogado): "similar a [marca]", afirmaciones sobre precios de terceros, datos personales y términos de uso del scraping.

## 9. Siguiente paso

**Fase 2:** capturar señales de Google Trends cada día. Empieza por la lista de perfumes y el término ancla (pasos 1 y 2 de la sección 8).
