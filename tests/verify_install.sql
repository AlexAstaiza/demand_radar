-- =====================================================================
-- VERIFICACIÓN DE LA INSTALACIÓN (solo lectura; no modifica nada)
-- Ejecútalo DESPUÉS de cargar schema.sql, en la base donde lo cargaste:
--   psql -U postgres -d demand_radar -f verify_install.sql
-- o pégalo en DBeaver, selecciona TODO (Ctrl+A) y ejecuta con Ctrl+Enter.
-- Devuelve una fila por chequeo con OK o FALLO y un detalle. Todo debe decir OK.
-- No contiene líneas en blanco dentro de la consulta a propósito (DBeaver las toma como separador).
-- =====================================================================
WITH
exp_tables(t) AS (VALUES ('regions'),('tenants'),('fragrances'),('products'),('product_aliases'),('discovery_candidates'),('sources'),('scrape_runs'),('pipeline_runs'),('raw_payloads'),('signals'),('suppliers'),('supplier_prices'),('supplier_products'),('sales_events'),('calendar_events'),('fragrance_features_daily'),('fragrance_trend_status'),('model_versions'),('model_predictions'),('inventory'),('tenant_product_features_daily'),('buy_recommendations'),('recommendation_actions'),('tenant_opportunities'),('alerts')),
exp_views(v) AS (VALUES ('signals_latest'),('fragrance_latest_trend_status')),
exp_fn(f) AS (VALUES ('signals_as_of'),('current_tenant_id'),('set_updated_at')),
exp_idx(i) AS (VALUES ('idx_alerts_pending'),('idx_buyrec_lookup'),('idx_buyrec_prediction'),('idx_features_date'),('idx_fragrances_brand'),('idx_opps_lookup'),('idx_pipeline_runs_stage_time'),('idx_predictions_lookup'),('idx_products_fragrance'),('idx_raw_unprocessed'),('idx_rec_actions_rec'),('idx_runs_source_time'),('idx_sales_tenant_product_date'),('idx_signals_lookup'),('idx_signals_region_time'),('idx_supplier_prices_lookup'),('idx_supplier_products_pending'),('idx_supplier_products_product'),('idx_tenant_features_date'),('idx_trend_status_date'),('uq_alias_search_term'),('uq_latest_features'),('uq_opportunity')),
exp_rls(t) AS (VALUES ('tenants'),('sales_events'),('inventory'),('buy_recommendations'),('recommendation_actions'),('alerts'),('tenant_product_features_daily'),('tenant_opportunities')),
exp_trg(t) AS (VALUES ('fragrances'),('products'),('supplier_products'),('inventory')),
exp_src(s) AS (VALUES ('google_trends'),('tiktok'),('instagram'),('reddit'),('youtube'),('ahrefs'),('semrush'),('wholesalers')),
exp_sel(t) AS (VALUES ('regions'),('fragrances'),('products'),('product_aliases'),('calendar_events'),('suppliers'),('supplier_prices'),('model_versions'),('model_predictions'),('fragrance_latest_features'),('fragrance_trend_status'),('fragrance_latest_trend_status'),('tenants'),('tenant_product_features_daily'),('tenant_opportunities')),
exp_dml(t) AS (VALUES ('sales_events'),('inventory'),('buy_recommendations'),('recommendation_actions'),('alerts')),
exp_none(t) AS (VALUES ('signals'),('signals_latest'),('raw_payloads'),('scrape_runs'),('pipeline_runs'),('sources'),('discovery_candidates'),('supplier_products'),('fragrance_features_daily')),
api AS (SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'demand_radar_api') AS existe),
priv_viol AS (
  SELECT 'debe ser solo lectura' AS grupo, t FROM exp_sel
   WHERE CASE WHEN (SELECT existe FROM api) THEN
         NOT has_table_privilege('demand_radar_api','public.'||t,'SELECT')
         OR has_table_privilege('demand_radar_api','public.'||t,'INSERT')
         OR has_table_privilege('demand_radar_api','public.'||t,'UPDATE')
         OR has_table_privilege('demand_radar_api','public.'||t,'DELETE')
         ELSE TRUE END
  UNION ALL
  SELECT 'debe poder leer y escribir', t FROM exp_dml
   WHERE CASE WHEN (SELECT existe FROM api) THEN
         NOT (has_table_privilege('demand_radar_api','public.'||t,'SELECT')
          AND has_table_privilege('demand_radar_api','public.'||t,'INSERT')
          AND has_table_privilege('demand_radar_api','public.'||t,'UPDATE')
          AND has_table_privilege('demand_radar_api','public.'||t,'DELETE'))
         ELSE TRUE END
  UNION ALL
  SELECT 'no debe tener acceso', t FROM exp_none
   WHERE CASE WHEN (SELECT existe FROM api) THEN
         has_table_privilege('demand_radar_api','public.'||t,'SELECT')
         OR has_table_privilege('demand_radar_api','public.'||t,'INSERT')
         OR has_table_privilege('demand_radar_api','public.'||t,'UPDATE')
         OR has_table_privilege('demand_radar_api','public.'||t,'DELETE')
         ELSE TRUE END
),
checks(n, chequeo, ok, detalle) AS (
  SELECT 1, 'PostgreSQL 16 o superior', current_setting('server_version_num')::int >= 160000, current_setting('server_version')
  UNION ALL SELECT 2, 'Zona horaria del servidor (informativo)', TRUE, current_setting('TimeZone')
  UNION ALL SELECT 3, 'Las 26 tablas existen y no hay otras',
    NOT EXISTS (SELECT t FROM exp_tables EXCEPT SELECT tablename FROM pg_tables WHERE schemaname='public')
    AND NOT EXISTS (SELECT tablename FROM pg_tables WHERE schemaname='public' EXCEPT SELECT t FROM exp_tables),
    (SELECT count(*) FROM pg_tables WHERE schemaname='public') || ' tablas; faltan: '
      || COALESCE((SELECT string_agg(t, ', ') FROM (SELECT t FROM exp_tables EXCEPT SELECT tablename FROM pg_tables WHERE schemaname='public') x), 'ninguna')
  UNION ALL SELECT 4, 'Las 2 vistas existen',
    NOT EXISTS (SELECT v FROM exp_views EXCEPT SELECT viewname FROM pg_views WHERE schemaname='public'), 'signals_latest, fragrance_latest_trend_status'
  UNION ALL SELECT 5, 'La vista materializada existe y está poblada',
    EXISTS (SELECT 1 FROM pg_matviews WHERE schemaname='public' AND matviewname='fragrance_latest_features' AND ispopulated), 'fragrance_latest_features'
  UNION ALL SELECT 6, 'Las 3 funciones existen',
    NOT EXISTS (SELECT f FROM exp_fn EXCEPT SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='public'),
    'signals_as_of, current_tenant_id, set_updated_at'
  UNION ALL SELECT 7, 'Existen todos los índices con nombre (23)',
    NOT EXISTS (SELECT i FROM exp_idx EXCEPT SELECT indexname FROM pg_indexes WHERE schemaname='public'),
    'faltan: ' || COALESCE((SELECT string_agg(i, ', ') FROM (SELECT i FROM exp_idx EXCEPT SELECT indexname FROM pg_indexes WHERE schemaname='public') x), 'ninguno')
  UNION ALL SELECT 8, 'Los 4 triggers de updated_at existen',
    NOT EXISTS (SELECT t FROM exp_trg EXCEPT SELECT tgrelid::regclass::text FROM pg_trigger WHERE NOT tgisinternal)
    AND (SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal) = 4,
    (SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal) || ' triggers'
  UNION ALL SELECT 9, 'RLS activa exactamente en las 8 tablas privadas',
    NOT EXISTS (SELECT t FROM exp_rls EXCEPT SELECT tablename FROM pg_tables WHERE schemaname='public' AND rowsecurity)
    AND NOT EXISTS (SELECT tablename FROM pg_tables WHERE schemaname='public' AND rowsecurity EXCEPT SELECT t FROM exp_rls),
    (SELECT count(*) FROM pg_tables WHERE schemaname='public' AND rowsecurity) || ' tablas con RLS'
  UNION ALL SELECT 10, 'Existe la política tenant_isolation en cada tabla privada',
    NOT EXISTS (SELECT t FROM exp_rls EXCEPT SELECT tablename FROM pg_policies WHERE schemaname='public' AND policyname='tenant_isolation'),
    (SELECT count(*) FROM pg_policies WHERE schemaname='public' AND policyname='tenant_isolation') || ' políticas'
  UNION ALL SELECT 11, 'tenant_id no tiene valor por defecto (la app debe enviarlo siempre)',
    NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND column_name='tenant_id' AND table_name <> 'tenants' AND column_default IS NOT NULL),
    'sin DEFAULT 1'
  UNION ALL SELECT 12, 'Ninguna vista (normal o materializada) lee tablas con RLS',
    NOT EXISTS (
      SELECT 1 FROM pg_class v JOIN pg_rewrite r ON r.ev_class = v.oid
      JOIN pg_depend d ON d.objid = r.oid AND d.deptype = 'n' JOIN pg_class t ON t.oid = d.refobjid
      WHERE v.relkind IN ('v','m') AND v.relnamespace = 'public'::regnamespace AND t.relrowsecurity AND t.oid <> v.oid
        AND NOT (COALESCE(v.reloptions, '{}') @> ARRAY['security_invoker=true'])),
    'evita filtrar datos entre clientes'
  UNION ALL SELECT 13, 'Datos iniciales: regiones CO, CO-CAU y CO-ANT',
    (SELECT count(*) FROM regions WHERE region_code IN ('CO','CO-CAU','CO-ANT')) = 3, (SELECT count(*) FROM regions) || ' regiones'
  UNION ALL SELECT 14, 'Datos iniciales: cliente owner (por tenant_slug)',
    EXISTS (SELECT 1 FROM tenants WHERE tenant_slug='owner'), 'no depende de que su id sea 1'
  UNION ALL SELECT 15, 'Datos iniciales: las 8 fuentes y el término ancla de Google Trends',
    NOT EXISTS (SELECT s FROM exp_src EXCEPT SELECT name FROM sources)
    AND EXISTS (SELECT 1 FROM sources WHERE name='google_trends' AND jsonb_exists(config, 'anchor_term')),
    COALESCE((SELECT 'ancla = ' || (config->>'anchor_term') FROM sources WHERE name='google_trends'), 'sin Google Trends') || ' (placeholder: probar antes de usar)'
  UNION ALL SELECT 16, 'El rol demand_radar_api existe, sin login, sin superusuario y sin BYPASSRLS',
    (SELECT existe FROM api) AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname='demand_radar_api' AND NOT rolcanlogin AND NOT rolsuper AND NOT rolbypassrls),
    CASE WHEN (SELECT existe FROM api) THEN 'rol de permisos (la conexión de la API es otro rol con login, miembro de este)' ELSE 'NO existe: ¿faltaron permisos para crear roles? Créalo a mano (schema.sql, sección G)' END
  UNION ALL SELECT 17, 'Permisos del rol de la API: lectura, escritura y sin acceso donde corresponde',
    (SELECT existe FROM api) AND NOT EXISTS (SELECT 1 FROM priv_viol),
    COALESCE((SELECT string_agg(grupo || ': ' || t, '; ') FROM priv_viol), '15 objetos de lectura, 5 de lectura y escritura, 9 sin acceso')
)
SELECT * FROM (
  SELECT n, chequeo, CASE WHEN ok THEN 'OK' ELSE 'FALLO' END AS resultado, detalle FROM checks
  UNION ALL
  SELECT 999, 'RESUMEN', CASE WHEN bool_and(ok) THEN 'OK' ELSE 'FALLO' END,
         count(*) FILTER (WHERE NOT ok) || ' fallo(s) de ' || count(*) || ' chequeos' FROM checks
) r ORDER BY n;
