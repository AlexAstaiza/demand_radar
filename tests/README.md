# tests/

Pruebas que cualquiera puede repetir para verificar el esquema. `run_tests.sh` no modifica tu base real: crea y borra una base desechable (`radar_test`) y un rol de prueba (`demand_radar_app_test`). `verify_install.sql` es de solo lectura y sí se puede correr sobre tu base real.

## Requisitos
- PostgreSQL 16 o superior, con `psql`, `createdb` y `dropdb`.
- Python 3 y `pip install psycopg2-binary` (solo para `test_rls.py`).
- Un usuario de PostgreSQL con permiso para crear bases y roles (en local suele bastar tu usuario administrador).
- Para la parte de RLS: autenticación por contraseña en `127.0.0.1` (el valor por omisión de `pg_hba.conf` en la mayoría de instalaciones).
- `run_tests.sh` es un script de bash: necesita Linux, macOS o WSL.
- Opcional, para la prueba de pool: PgBouncer.

## Verificar tu instalación (lo primero que debes correr)
Sobre tu base real, después de cargar `db/schema.sql`. Es de solo lectura y no cambia nada:
```bash
sudo -u postgres psql -d demand_radar -f /tmp/verify_install.sql
```
Debe devolver 17 filas con `OK` y un `RESUMEN OK`. (El usuario `postgres` no puede leer tu carpeta personal: copia antes el archivo a `/tmp`.)

## Ejecutar las pruebas completas
```bash
SCHEMA=db/schema.sql bash tests/run_tests.sh
```
Usa su propia base `radar_test`; no toca `demand_radar`. Al final debe decir `TODAS LAS PRUEBAS DE RLS PASARON`.

## Qué cubre
| Archivo | Qué prueba |
|---|---|
| `verify_install.sql` | 17 chequeos de solo lectura: las 26 tablas, 2 vistas, vista materializada y 3 funciones; los 23 índices con nombre; los 4 triggers; RLS en las 8 tablas privadas y su política; que `tenant_id` no tenga valor por defecto; que ninguna vista lea tablas con RLS; datos iniciales (regiones, cliente `owner`, 8 fuentes); y el rol `demand_radar_api` con sus permisos. Todo debe decir OK. Es lo único que se puede correr sobre tu base real. |
| `run_tests.sh` | Instala el esquema dos veces seguidas, ejecuta `verify_install.sql` y orquesta el resto. |
| `test_schema.sql` | Catálogo (perfume/presentación, `size_ml`, alias), señales versionadas, ambos modos de `signals_as_of` (incluido rechazar modo/fecha `NULL`), `temporal_mode`, coherencia de recomendaciones, restricciones de negocio, trigger `updated_at`, estado de tendencia y oportunidades por cliente, una **guardia de seguridad** que falla si alguna vista lee tablas con RLS, y el manejo de zonas horarias (UTC, Bogotá y Tokio). Cada prueba falla con error si no se cumple lo esperado. |
| `rls_fixture.sql` | Datos de tres clientes y el rol de conexión de prueba. |
| `test_rls.py` | Con una conexión real (sin superusuario ni `BYPASSRLS`): sin cliente declarado no ve filas; con `set_config(..., true)` solo las suyas (inventario y oportunidades); no hereda el cliente en la transacción siguiente; no consulta, modifica ni borra filas de otro cliente; no inserta en otro cliente; no escribe en tablas globales ni en oportunidades; reutilización de conexiones en un pool. Si hay `POOL_PORT`, repite con 9 clientes concurrentes a través de PgBouncer. |

## Prueba con PgBouncer (opcional)
1. Archivo `pgbouncer.ini`:
```ini
[databases]
radar_test = host=127.0.0.1 port=5432 dbname=radar_test
[pgbouncer]
listen_addr = 127.0.0.1
listen_port = 6432
auth_type = scram-sha-256
auth_file = /ruta/userlist.txt
pool_mode = transaction
default_pool_size = 2
max_client_conn = 100
```
2. `userlist.txt` con una sola línea: `"demand_radar_app_test" "pw_prueba"`
3. Arrancar PgBouncer y ejecutar: `POOL_PORT=6432 bash tests/run_tests.sh`

## Cuidados
- **Nunca ejecutes `test_schema.sql` ni `rls_fixture.sql` en `demand_radar`:** insertan datos de prueba y borran un perfume. Solo corren en la base desechable, y `run_tests.sh` ya lo hace por ti.
- `rls_fixture.sql` crea un rol de prueba con una contraseña de ejemplo (`pw_prueba`). Es solo para pruebas locales; nunca la uses en un servidor real.

## Límites
- Prueban el esquema, no el código Python del pipeline (que aún no existe).
- No miden rendimiento: `signals_as_of` con millones de filas debe medirse aparte con `EXPLAIN (ANALYZE, BUFFERS)`.
- La prueba de PgBouncer usa una configuración local y un driver sin sentencias preparadas.
- **Estado en el PC del proyecto (27-nov-2026):** solo `verify_install.sql` se ha ejecutado allí (17 de 17 OK). `test_schema.sql`, `test_rls.py` y `run_tests.sh` se probaron en el entorno de pruebas del asistente y están pendientes de correrse en el PC.
