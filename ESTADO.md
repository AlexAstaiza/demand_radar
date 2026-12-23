# Estado de demand_radar (21-dic-2026)
Preferencias: español, respuestas cortas, pasos copiables, sin crear archivos de más.
Avisar antes de gastar saldo y decir qué no está verificado.

## Orden de trabajo
1. Revisar fuentes (hecho)  2. Arreglar fallas (por confirmar)  3. Más perfumes (hecho en TikTok)
4. Filtro y ranking (sigue)  5. Modelo (todavía no)

## Fuentes
- Trends: 49 perfumes, con dato el 21-dic. 97 % de ceros.
- YouTube: 49 perfumes, con dato el 21-dic; la corrida 82 falló con 429 (probable doble corrida).
- TikTok: 109 hashtags, 108 perfumes. Primera captura completa: 22-dic 07:00. Meter saldo en Apify.
- La Riviera: guardó precios el 21-dic.
- Tiendas Shopify: pausadas (INCLUIR_TIENDAS=0); correrán lunes y jueves tras una petición de prueba con 200.

## Programación
- Temporizador nocturno 20:15: Trends y YouTube a diario; La Riviera lunes y jueves.
- Temporizador TikTok 07:00.
- Cron: debe quedar todo en #PAUSA (sin confirmar con crontab -l).

## Hecho el 21-dic
- tiktok_fetcher.py reconstruido y probado (corrida 81 ok).
- Git: archivos preparados para commit (confirmar commit y push con git status -sb).

## Siguiente paso (22-dic)
1. tail -n 4 logs/tiktok_20261222.log  (debe terminar ok)
2. Después de las 21:30: tail -n 12 logs/nocturno.log, y cada fuente una sola vez.
3. crontab -l | grep -E "PAUSA|^[0-9]"
4. sudo -u postgres psql -d demand_radar -P pager=off < scripts/ranking.sql

## Pendiente
Cambiar clave de la base; revisar términos de La Riviera y uso de TikTok vía Apify;
pedir lista de precios al mayorista; actualizar ARQUITECTURA.md (TikTok sí se automatiza).

## Cambios
- 2026-12-21: embudo: TikTok vigila 108; el 29-dic elegir 40-50 por crecimiento y pasarlos a Trends y YouTube
- 2026-12-21: sin perfumes fijos: entra por crecimiento en TikTok (con minimo de videos), sale tras 2 semanas flojo, max 10 cambios
- 2026-12-21: respaldo del 18-dic restaurado en base de prueba (ok) y respaldo nuevo creado

## Hecho el 22-dic
- Limpieza: borradas pruebas y copias viejas.
- La Riviera guarda sus archivos en datos_privados/la_riviera/ (sin probar con una corrida).
- Pendiente: pasar lo importante de PENDIENTES.md a este archivo antes de borrarlo.
- Pendiente: corregir status 'error', Retry-After y res.error en los scrapers.
