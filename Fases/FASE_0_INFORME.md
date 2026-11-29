# demand_radar: informe de cierre de la Fase 0

Fecha: 27 de noviembre de 2026. Fase 0 = instalar PostgreSQL, cargar el esquema y verificarlo en el PC del usuario.

## 1. Resultado

**Fase 0 terminada en lo esencial.** El esquema v5.2 quedó instalado en el PC del usuario (Ubuntu 24.04, PostgreSQL 16.15) y `verify_install.sql` dio **17 de 17 chequeos OK** (`RESUMEN OK: 0 fallo(s) de 17 chequeos`).

## 2. Qué se hizo

| Paso | Estado |
|---|---|
| Instalar PostgreSQL 16 | Hecho (16.15) |
| Entrar con el usuario `postgres` | Hecho (`sudo -u postgres`) |
| Recrear la base `demand_radar` | Hecho |
| Cargar `schema.sql` (26 tablas, 2 vistas, 1 vista materializada, 3 funciones) | Hecho, sin errores reportados |
| Ejecutar `verify_install.sql` | Hecho: 17 OK + RESUMEN OK |
| Corregir el requisito a PostgreSQL 16 en `schema.sql` y `verify_install.sql` | Hecho |
| Cambiar `config ? 'anchor_term'` por `jsonb_exists(...)` (evita problemas en DBeaver) | Hecho |

Lo que quedó confirmado por la verificación: 26 tablas, 2 vistas, vista materializada poblada, 3 funciones, 23 índices con nombre, 4 triggers, seguridad por fila (RLS) en 8 tablas con su política, ninguna vista lee tablas con RLS, datos iniciales (3 regiones, cliente `owner`, 8 fuentes) y rol `demand_radar_api` sin login ni BYPASSRLS con los permisos esperados. Zona horaria del servidor: America/Bogota.

## 3. Qué salió bien

- La instalación y la verificación pasaron a la primera.
- Los dos archivos corregidos funcionan en el PC real, no solo en el entorno de pruebas del asistente.
- La verificación de solo lectura sirve para repetir el chequeo cuando se quiera.

## 4. Qué salió mal y cómo se resolvió

| Problema | Causa | Solución |
|---|---|---|
| Se borró la carpeta del proyecto con los archivos del esquema | Los archivos se habían creado antes con otra IA y no había copia | `schema.sql` y `verify_install.sql` se regeneraron desde el texto del chat |
| `createdb` pedía contraseña y fallaba | El usuario de PostgreSQL del PC no tenía contraseña conocida | Se usó `sudo -u postgres` (no pide contraseña de base de datos) |
| `psql -1` daba error | Se escribió el número 1 en vez de la letra L (`-l`) | Se corrigió el comando |
| La base `demand_radar` ya existía | Quedó de una instalación anterior | Se borró y recreó antes de cargar el esquema |
| `verify_install.sql` llegó incompleto la primera vez | Entrega cortada de la otra IA | Se recibió completo después y se regeneró corregido |

## 5. Qué NO se hizo o no está verificado

- **No se ejecutaron en el PC** `test_schema.sql`, `test_rls.py` ni `run_tests.sh`. La verificación de 17 chequeos prueba que la estructura existe, no que las reglas funcionen (modos temporales, RLS con un rol real, etc.).
- **No hay respaldo** (`pg_dump`) todavía.
- **Se perdieron** `ARQUITECTURA.md`, `PENDIENTES.md`, `TABLAS.md` y el resto de `tests/` (`test_schema.sql`, `test_rls.py`, `rls_fixture.sql`, `run_tests.sh`, `README.md`). Recuperarlos del chat de la otra IA.
- `schema.sql` se reescribió desde el texto del chat; el resultado 17 OK sugiere que está completo, pero no se comparó línea por línea contra el original.

## 6. Pendientes, ordenados por la fase donde se atacan

Nada de esto bloquea la Fase 1. Se prioriza cuando llegue su fase.

### Fase 1: catálogo inicial (30 a 50 perfumes)
- Reunir por perfume: marca, nombre, concentración, tamaños en ml y alias de búsqueda (marca + nombre, minúsculas, sin tildes).
- Hacer un respaldo con `pg_dump` apenas haya perfumes cargados.

### Fase 2: captura de señales
- **Fuente de Google Trends sin decidir.** `pytrends` figura como archivado según blogs de terceros (no verificado). `trendspy` es una alternativa que usa los mismos endpoints no oficiales del sitio, así que puede fallar igual (error 429 o cambios de Google). `trendspyg` (con "g") es otro proyecto distinto. Opciones: probar trendspy una semana con pausas largas y contar fallos, API oficial alfa (por solicitud), servicio de pago, o apoyarse más en otras fuentes.
- **Término ancla** (hoy `perfume`, placeholder): probar 2 o 3 candidatos con perfumes ya cargados.
- **YouTube:** la API oficial tiene una cuota por defecto de 10.000 unidades por día y cada búsqueda (`search.list`) cuesta 100, es decir, unas 100 búsquedas al día. Una página de la documentación parece hablar además de un límite aparte de 100 búsquedas por día; las páginas no coinciden del todo. Verificar en la consola del proyecto antes de diseñar el recolector.
- **Reddit:** pendiente de revisar sus condiciones actuales de API.
- **TikTok:** API restringida; probar Creative Center (según las notas del proyecto). No verificado.
- **Instagram:** API limitada y el scraping viola términos. Dejar para el final o descartar.
- **Ahrefs y SEMrush:** son de pago; se mantienen manuales una vez al mes (el usuario los mencionó como apoyo).
- Guardar cada captura cruda en `raw_payloads` y registrar cada corrida en `scrape_runs`: un recolector roto no avisa solo.
- **Regla de fechas:** usar siempre `(recorded_at AT TIME ZONE 'America/Bogota')::date`; nunca `recorded_at::date`.

### Fase 3: precios de mayoristas
- Revisar `robots.txt` y términos de uso de cada mayorista antes de hacer scraping.
- Empezar pronto: lo no capturado no se recupera. El verificador de descuentos necesita 60 a 90 días de historial. Black Friday 2026 es hoy: no habrá historial para verificarlo este año.

### Fases 4 a 8
- Etapas de tendencia y umbrales: se fijan con 1 a 2 semanas de datos reales.
- Alternativas y "% de parecido": no existe una medida objetiva; mostrar siempre la base del cálculo.
- XGBoost solo si le gana a la regla simple.
- App, API y WhatsApp: WhatsApp exige la API oficial de Meta (plantillas y costo por conversación).

### Legal (consultar con un abogado)
"Similar a [marca]", afirmaciones sobre precios de terceros, datos personales de clientes (normativa colombiana), términos de uso del scraping.

### Documentación por corregir al recuperarla
- `ARQUITECTURA.md` y `tests/README.md` dicen "PostgreSQL 14 o superior": cambiar a 16.
- `tests/test_schema.sql` dice "v5.1" en el encabezado: cambiar a v5.2.
- `PENDIENTES.md`: agregar la regla de fechas con zona horaria; su fecha era 25 de noviembre.

### Operación
- Si la base vive en el PC, solo captura con el equipo encendido. Para captura diaria fiable puede hacer falta un equipo siempre encendido o un servidor pequeño.
- Respaldos periódicos fuera del PC (disco externo o nube) y probar restaurar una vez.
- El `.env` anterior se borró: recrearlo cuando llegue el código, sin compartir contraseñas.

## 7. Siguiente paso

**Fase 1:** armar el catálogo de 30 a 50 perfumes. Con 10 perfumes cargados ya se puede empezar a probar la fuente de Trends y el ancla.
