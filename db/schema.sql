-- =====================================================================
-- Perfume Trend Model (demand_radar) - schema v5.2 (PostgreSQL 16+)
-- Unidad de ANÁLISIS = perfume (fragrances); unidad de NEGOCIO = presentación (products).
-- Capas: A) catálogo  B) ingesta  C) negocio  D) features/modelo
--        E) datos por cliente (tenant)  F) triggers y mantenimiento
--        G) seguridad multi-cliente (Row Level Security)
-- "Idempotente" = se puede ejecutar de nuevo sin errores (IF NOT EXISTS). NO migra tablas existentes
-- ni redefine vistas ya creadas. Base vacía/experimental: DROP DATABASE y recrear.
-- Base con datos reales: migraciones controladas (Alembic).
-- =====================================================================

-- ---------------------------------------------------------------------
-- A) CATÁLOGO
-- ---------------------------------------------------------------------

-- A1. Regiones (única fuente de verdad para region_code)
CREATE TABLE IF NOT EXISTS regions (
    region_code  VARCHAR(16) PRIMARY KEY,           -- 'CO', 'CO-CAU', 'CO-ANT'
    name         VARCHAR(80) NOT NULL,
    parent_code  VARCHAR(16) REFERENCES regions(region_code)
);
INSERT INTO regions (region_code, name, parent_code) VALUES
    ('CO',     'Colombia', NULL),
    ('CO-CAU', 'Cauca',    'CO'),
    ('CO-ANT', 'Antioquia','CO')
ON CONFLICT DO NOTHING;

-- A1b. Clientes / tenants (tú eres el tenant 1; luego serán los suscriptores)
CREATE TABLE IF NOT EXISTS tenants (
    tenant_id           SERIAL PRIMARY KEY,
    tenant_slug         VARCHAR(40) NOT NULL UNIQUE
                        CHECK (tenant_slug ~ '^[a-z0-9_-]+$'),   -- identificador estable ('owner', 'sandbox'...)
    name                VARCHAR(120) NOT NULL,
    whatsapp_number     VARCHAR(24),
    default_region_code VARCHAR(16) NOT NULL DEFAULT 'CO' REFERENCES regions(region_code),
    plan                VARCHAR(16) NOT NULL DEFAULT 'owner'
                        CHECK (plan IN ('owner','free','basic','pro')),
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- El owner se identifica por su slug, nunca por tener id = 1.
INSERT INTO tenants (tenant_slug, name, default_region_code)
VALUES ('owner', 'owner', 'CO-CAU')
ON CONFLICT (tenant_slug) DO NOTHING;
-- Para experimentar con otro usuario:
--   INSERT INTO tenants (tenant_slug, name, default_region_code, plan)
--   VALUES ('sandbox', 'Pruebas', 'CO-ANT', 'free');

-- A2. Perfumes: unidad de ANÁLISIS. Aquí cuelgan alias, señales, features y predicciones.
-- Un perfume = categoría + marca + nombre + concentración (Sauvage EDT y Sauvage EDP son perfumes distintos).
-- Los tamaños y presentaciones NO son perfumes: son productos (A2b).
CREATE TABLE IF NOT EXISTS fragrances (
    fragrance_id       SERIAL PRIMARY KEY,
    category           VARCHAR(32)  NOT NULL DEFAULT 'perfume',
    subcategory        VARCHAR(16)  CHECK (subcategory IN ('arab','designer','niche','clone')),
    brand              VARCHAR(120) NOT NULL,
    fragrance_name     VARCHAR(200) NOT NULL,
    concentration      VARCHAR(16)  NOT NULL DEFAULT 'other'
                       CHECK (concentration IN ('EDT','EDP','parfum','extrait','cologne','other')),
    gender             VARCHAR(10)  CHECK (gender IN ('male','female','unisex')),
    olfactive_family   VARCHAR(40),                  -- dulce, amaderado, cítrico, oriental...
    price_tier         VARCHAR(10)  CHECK (price_tier IN ('low','mid','high','luxury')),
    launch_date        DATE,
    monthly_search_vol INT          NOT NULL DEFAULT 0 CHECK (monthly_search_vol >= 0),  -- ancla manual Ahrefs/SEMrush
    search_vol_updated DATE,
    is_active          BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at         TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at         TIMESTAMPTZ  NOT NULL DEFAULT NOW(),   -- mantenido por trigger (sección F)
    UNIQUE (category, brand, fragrance_name, concentration)
);
CREATE INDEX IF NOT EXISTS idx_fragrances_brand ON fragrances (brand);

-- A2b. Productos = presentaciones vendibles de un perfume (30 ml, 100 ml, decant, tester...).
-- Aquí cuelgan inventario, ventas, precios de mayoristas y recomendaciones de compra.
-- La unicidad usa size_ml (numérico), nunca el texto: normalizar siempre a ml al insertar.
-- Sets: size_ml = volumen total. Si algún día se necesita el detalle de componentes, tabla aparte.
CREATE TABLE IF NOT EXISTS products (
    product_id        SERIAL PRIMARY KEY,
    fragrance_id      INT NOT NULL REFERENCES fragrances(fragrance_id) ON DELETE CASCADE,
    presentation_type VARCHAR(10) NOT NULL DEFAULT 'bottle'
                      CHECK (presentation_type IN ('bottle','tester','decant','set')),
    size_ml           NUMERIC(8,2) NOT NULL CHECK (size_ml > 0),   -- volumen TOTAL en ml (sets: suma de contenidos)
    variant_size      VARCHAR(40),                                  -- etiqueta libre para mostrar ('100 ml', 'set 3x30')
    is_active         BOOLEAN     NOT NULL DEFAULT TRUE,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),   -- mantenido por trigger (sección F)
    UNIQUE (fragrance_id, presentation_type, size_ml),
    CONSTRAINT uq_products_id_fragrance UNIQUE (product_id, fragrance_id)   -- habilita FK compuesta (recomendaciones)
);
CREATE INDEX IF NOT EXISTS idx_products_fragrance ON products (fragrance_id);

-- A3. Alias del PERFUME para unir fuentes ("khamrah", "lattafa khamrah", "#khamrah").
-- Un mismo alias sirve para todas las presentaciones del perfume.
-- UNIQUE(alias_norm) es intencional: cada alias registrado debe ser inequívoco. Reglas para el matcher:
-- no registrar nombres genéricos ('sauvage', 'oud'); usar marca + nombre + concentración; ante la duda
-- NO asignar automáticamente (dejar en discovery_candidates / supplier_products.match_status='pending').
CREATE TABLE IF NOT EXISTS product_aliases (
    alias_id         BIGSERIAL PRIMARY KEY,
    fragrance_id     INT NOT NULL REFERENCES fragrances(fragrance_id) ON DELETE CASCADE,
    alias_norm       VARCHAR(200) NOT NULL,            -- minúsculas, sin tildes
    alias_type       VARCHAR(16) NOT NULL DEFAULT 'name'
                     CHECK (alias_type IN ('name','hashtag','misspelling')),
    is_search_term   BOOLEAN NOT NULL DEFAULT FALSE,   -- término exacto que se envía a Google Trends
    match_confidence NUMERIC(4,3) NOT NULL DEFAULT 1   -- 1 = manual; <1 = asignado por fuzzy matching
                     CHECK (match_confidence BETWEEN 0 AND 1),
    UNIQUE (alias_norm)
);
-- como máximo un término de búsqueda por perfume
-- (si algún día necesitas uno por región o idioma, se cambia este índice en esa migración)
CREATE UNIQUE INDEX IF NOT EXISTS uq_alias_search_term
    ON product_aliases (fragrance_id) WHERE is_search_term;

-- A4. Candidatos: nombres que aparecen en redes y NO están en el catálogo
CREATE TABLE IF NOT EXISTS discovery_candidates (
    candidate_id          BIGSERIAL PRIMARY KEY,
    term_norm             VARCHAR(200) NOT NULL,
    first_seen            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen             TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    mentions_total        INT NOT NULL DEFAULT 1 CHECK (mentions_total >= 0),
    sources_seen          TEXT[] NOT NULL DEFAULT '{}',
    status                VARCHAR(12) NOT NULL DEFAULT 'new'
                          CHECK (status IN ('new','reviewing','promoted','ignored')),
    promoted_fragrance_id INT REFERENCES fragrances(fragrance_id),
    UNIQUE (term_norm)
);

-- ---------------------------------------------------------------------
-- B) INGESTA (fuentes, corridas, crudo, señales)
-- ---------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS sources (
    source_id     SERIAL PRIMARY KEY,
    name          VARCHAR(40) UNIQUE NOT NULL,
    signal_kind   VARCHAR(12) NOT NULL CHECK (signal_kind IN ('search','social','seo','price')),
    refresh_hours INT NOT NULL DEFAULT 24,
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    config        JSONB NOT NULL DEFAULT '{}'::jsonb   -- parámetros por fuente (término ancla, geo, etc.)
);
INSERT INTO sources (name, signal_kind, refresh_hours, config) VALUES
    -- anchor_term: término fijo incluido en TODA consulta para hacer comparables los valores.
    -- Elige uno con volumen similar al de tus perfumes (este valor es un placeholder).
    ('google_trends','search',24,'{"anchor_term":"perfume","geo":"CO"}'),
    ('tiktok','social',24,'{}'),
    ('instagram','social',24,'{}'),
    ('reddit','social',12,'{}'),
    ('youtube','social',24,'{}'),
    ('ahrefs','seo',720,'{}'),
    ('semrush','seo',720,'{}'),
    ('wholesalers','price',24,'{}')
ON CONFLICT (name) DO NOTHING;

CREATE TABLE IF NOT EXISTS scrape_runs (
    run_id        BIGSERIAL PRIMARY KEY,
    source_id     INT NOT NULL REFERENCES sources(source_id),
    started_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at   TIMESTAMPTZ,
    status        VARCHAR(10) NOT NULL DEFAULT 'running'
                  CHECK (status IN ('running','ok','partial','failed')),
    rows_inserted INT NOT NULL DEFAULT 0,
    error         TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_source_time ON scrape_runs (source_id, started_at DESC);

-- Corridas de las etapas internas (features, modelo, refresh de la vista, alertas)
CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id       BIGSERIAL PRIMARY KEY,
    stage        VARCHAR(16) NOT NULL
                 CHECK (stage IN ('ingest','features','refresh_view','train','predict','evaluate','decisions','alerts')),
    started_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at  TIMESTAMPTZ,
    status       VARCHAR(10) NOT NULL DEFAULT 'running'
                 CHECK (status IN ('running','ok','partial','failed')),
    details      JSONB,
    error        TEXT
);
CREATE INDEX IF NOT EXISTS idx_pipeline_runs_stage_time ON pipeline_runs (stage, started_at DESC);

-- Crudo sin procesar: permite reparsear sin volver a scrapear.
-- OJO: es la tabla que más rápido crece. Definir retención (ver sección F).
CREATE TABLE IF NOT EXISTS raw_payloads (
    payload_id   BIGSERIAL PRIMARY KEY,
    run_id       BIGINT REFERENCES scrape_runs(run_id) ON DELETE SET NULL,
    source_id    INT NOT NULL REFERENCES sources(source_id),
    fetched_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    url          TEXT,
    payload      JSONB NOT NULL,
    processed    BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS idx_raw_unprocessed
    ON raw_payloads (source_id, fetched_at) WHERE processed = FALSE;

-- Señales en formato largo y VERSIONADAS: nunca se actualiza una fila, se inserta una captura nueva.
-- Una misma observación (perfume, fuente, región, métrica, recorded_at) puede tener varias versiones
-- con distinto collected_at (Google Trends corrige valores históricos). Reglas para el código:
--   * insertar con ON CONFLICT (fragrance_id, source_id, region_code, metric, recorded_at, collected_at) DO NOTHING
--   * insertar una versión nueva solo si el valor cambió respecto a la última conocida (evita basura)
--   * recapturar solo una ventana reciente (30-90 días), no todo el historial
--   * carga histórica inicial: collected_at = momento REAL de la descarga (nunca falsearlo) e
--     is_backfill = TRUE. Solo signals_as_of en modo 'retrospective' usa esas filas.
-- Se guarda el valor CRUDO; la normalización se hace con ventanas móviles en build_features.py.
-- Particionado por mes (PARTITION BY RANGE (recorded_at)): diferido hasta decenas de millones de filas.
CREATE TABLE IF NOT EXISTS signals (
    signal_id    BIGSERIAL PRIMARY KEY,
    fragrance_id INT NOT NULL REFERENCES fragrances(fragrance_id) ON DELETE CASCADE,
    source_id    INT NOT NULL REFERENCES sources(source_id),
    region_code  VARCHAR(16) NOT NULL DEFAULT 'CO' REFERENCES regions(region_code),
    metric       VARCHAR(40) NOT NULL,   -- interest, views, posts, comments, upvotes, search_vol
    value        NUMERIC(16,2) NOT NULL,
    recorded_at  TIMESTAMPTZ NOT NULL,                -- cuándo ocurrió / se publicó el dato
    collected_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),  -- cuándo lo conoció tu sistema (anti-fuga temporal)
    is_backfill  BOOLEAN NOT NULL DEFAULT FALSE,      -- TRUE = observación histórica importada; collected_at conserva el momento real de la descarga
    raw_ref      TEXT,                   -- URL o id del post/video
    run_id       BIGINT REFERENCES scrape_runs(run_id) ON DELETE SET NULL,
    UNIQUE (fragrance_id, source_id, region_code, metric, recorded_at, collected_at)
);
CREATE INDEX IF NOT EXISTS idx_signals_lookup
    ON signals (fragrance_id, source_id, metric, recorded_at DESC, collected_at DESC);
CREATE INDEX IF NOT EXISTS idx_signals_region_time
    ON signals (region_code, recorded_at DESC);

-- Última versión conocida HOY de cada observación (para consultas normales).
-- Misma preferencia que signals_as_of: captura en vivo antes que backfill; luego la más reciente.
CREATE OR REPLACE VIEW signals_latest AS
SELECT DISTINCT ON (fragrance_id, source_id, region_code, metric, recorded_at) *
FROM signals
ORDER BY fragrance_id, source_id, region_code, metric, recorded_at, is_backfill ASC, collected_at DESC;

-- Lo que el sistema sabía en un instante dado. Dos modos con definición exacta:
--   'strict'        : recorded_at <= fecha  Y  collected_at <= fecha  Y  sin backfills.
--                     Único modo que reconstruye lo que realmente se conocía.
--   'retrospective' : recorded_at <= fecha  Y  (collected_at <= fecha  O  es backfill).
--                     Usa la historia descargada después; NO es un backtest point-in-time.
-- En ambos, por cada (perfume, fuente, región, métrica, recorded_at) se elige UNA versión:
-- se prefiere la captura en vivo sobre el backfill y, dentro de cada tipo, la más reciente.
-- Filtros opcionales (perfume, región, métrica, desde) para ACOTAR la consulta. No se garantiza que usen
-- índices con el patrón "param IS NULL OR col = param": medir con EXPLAIN (ANALYZE, BUFFERS) con datos reales
-- y, si pesa, reescribir con SQL dinámico. Un modo o una fecha NULL se rechazan con error:
--   SELECT * FROM signals_as_of('2026-09-01+00', 'strict', p_fragrance_id => 1);
CREATE OR REPLACE FUNCTION signals_as_of(
    p_as_of        TIMESTAMPTZ,
    p_mode         TEXT DEFAULT 'strict',
    p_fragrance_id INT  DEFAULT NULL,
    p_region_code  VARCHAR DEFAULT NULL,
    p_metric       VARCHAR DEFAULT NULL,
    p_since        TIMESTAMPTZ DEFAULT NULL
) RETURNS SETOF signals AS $$
BEGIN
    IF p_as_of IS NULL THEN
        RAISE EXCEPTION 'p_as_of no puede ser NULL';
    END IF;
    IF p_mode IS NULL OR p_mode NOT IN ('strict','retrospective') THEN
        RAISE EXCEPTION 'modo invalido: % (usar strict o retrospective)', p_mode;
    END IF;
    RETURN QUERY
    SELECT DISTINCT ON (s.fragrance_id, s.source_id, s.region_code, s.metric, s.recorded_at) s.*
    FROM signals s
    WHERE s.recorded_at <= p_as_of
      AND (p_since        IS NULL OR s.recorded_at >= p_since)
      AND (p_fragrance_id IS NULL OR s.fragrance_id = p_fragrance_id)
      AND (p_region_code  IS NULL OR s.region_code  = p_region_code)
      AND (p_metric       IS NULL OR s.metric       = p_metric)
      AND (   (p_mode = 'strict'        AND NOT s.is_backfill AND s.collected_at <= p_as_of)
           OR (p_mode = 'retrospective' AND (s.collected_at <= p_as_of OR s.is_backfill)))
    ORDER BY s.fragrance_id, s.source_id, s.region_code, s.metric, s.recorded_at,
             s.is_backfill ASC, s.collected_at DESC;
END;
$$ LANGUAGE plpgsql STABLE;

-- ---------------------------------------------------------------------
-- C) NEGOCIO (mayoristas, ventas, calendario)
-- ---------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id    SERIAL PRIMARY KEY,
    name           VARCHAR(80) UNIQUE NOT NULL,   -- 'Fragancias Colombia', 'Fragancias Medellín'...
    city           VARCHAR(60),
    url            TEXT,
    min_order      NUMERIC(12,2) CHECK (min_order >= 0),
    lead_time_days INT CHECK (lead_time_days >= 0),
    is_active      BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS supplier_prices (
    id             BIGSERIAL PRIMARY KEY,
    product_id     INT NOT NULL REFERENCES products(product_id) ON DELETE CASCADE,
    supplier_id    INT NOT NULL REFERENCES suppliers(supplier_id) ON DELETE CASCADE,
    price          NUMERIC(12,2) NOT NULL CHECK (price > 0),   -- validar en Python: descartar filas con precio 0/basura
    currency       CHAR(3) NOT NULL DEFAULT 'COP',
    fx_rate        NUMERIC(14,4) CHECK (fx_rate > 0),                -- COP por 1 unidad de currency al momento; NULL si es COP
    in_stock       BOOLEAN,
    is_new_listing BOOLEAN NOT NULL DEFAULT FALSE,
    recorded_at    TIMESTAMPTZ NOT NULL,
    UNIQUE (product_id, supplier_id, recorded_at)
);
CREATE INDEX IF NOT EXISTS idx_supplier_prices_lookup
    ON supplier_prices (product_id, supplier_id, recorded_at DESC);

-- Cómo llama cada mayorista a cada producto (el scraper usa esto para mapear filas)
CREATE TABLE IF NOT EXISTS supplier_products (
    id             BIGSERIAL PRIMARY KEY,
    supplier_id    INT NOT NULL REFERENCES suppliers(supplier_id) ON DELETE CASCADE,
    supplier_sku   VARCHAR(80),
    supplier_name  VARCHAR(250) NOT NULL,       -- nombre tal cual aparece en su catálogo
    supplier_url   TEXT,
    product_id     INT REFERENCES products(product_id) ON DELETE SET NULL,  -- NULL = sin mapear aún
    match_status   VARCHAR(10) NOT NULL DEFAULT 'pending'
                   CHECK (match_status IN ('pending','auto','manual','ignored')),
    first_seen     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),   -- mantenido por trigger (sección F)
    UNIQUE (supplier_id, supplier_name)
);
CREATE INDEX IF NOT EXISTS idx_supplier_products_product ON supplier_products (product_id);
CREATE INDEX IF NOT EXISTS idx_supplier_products_pending
    ON supplier_products (supplier_id) WHERE match_status = 'pending';

-- Eventos reales de negocio por cliente. Una devolución se registra como 'return' con quantity > 0.
-- Particionado por event_date: diferido (tabla mucho más pequeña que signals).
CREATE TABLE IF NOT EXISTS sales_events (
    event_id     BIGSERIAL PRIMARY KEY,
    tenant_id    INT NOT NULL REFERENCES tenants(tenant_id),
    product_id   INT NOT NULL REFERENCES products(product_id) ON DELETE CASCADE,
    region_code  VARCHAR(16) NOT NULL DEFAULT 'CO-CAU' REFERENCES regions(region_code),
    event_type   VARCHAR(10) NOT NULL CHECK (event_type IN ('presale','purchase','sale','return')),
    channel      VARCHAR(20) CHECK (channel IN ('whatsapp','instagram','store','web','other')),
    quantity     INT NOT NULL CHECK (quantity > 0),
    unit_price   NUMERIC(12,2) CHECK (unit_price >= 0),
    unit_cost    NUMERIC(12,2) CHECK (unit_cost >= 0),
    event_date   DATE NOT NULL DEFAULT CURRENT_DATE,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_sales_tenant_product_date
    ON sales_events (tenant_id, product_id, event_date DESC);

-- Estacionalidad (Amor y Amistad, Día de la Madre, Navidad...)
CREATE TABLE IF NOT EXISTS calendar_events (
    event_date   DATE NOT NULL,
    region_code  VARCHAR(16) NOT NULL DEFAULT 'CO' REFERENCES regions(region_code),
    event_name   VARCHAR(80) NOT NULL,
    weight       NUMERIC(5,2) NOT NULL DEFAULT 1 CHECK (weight >= 0),
    PRIMARY KEY (event_date, region_code, event_name)
);

-- ---------------------------------------------------------------------
-- D) FEATURES, MODELO Y EVALUACIÓN
-- ---------------------------------------------------------------------

-- D1. Historia de features de MERCADO por perfume y día + etiquetas (entrena XGBoost).
-- Solo señales globales. Lo privado de cada cliente vive en tenant_product_features_daily.
-- Las columnas de mayoristas agregan todas las presentaciones del perfume.
-- Porcentajes y ratios en NUMERIC(12,4). Aun así, en Python: piso en el denominador
-- (Google Trends devuelve muchos ceros) y recorte de valores extremos.
CREATE TABLE IF NOT EXISTS fragrance_features_daily (
    fragrance_id          INT NOT NULL REFERENCES fragrances(fragrance_id) ON DELETE CASCADE,
    region_code           VARCHAR(16) NOT NULL REFERENCES regions(region_code),
    as_of_date            DATE NOT NULL,
    temporal_mode         VARCHAR(14) NOT NULL         -- cómo se construyó ESTA fila (signals_as_of)
                          CHECK (temporal_mode IN ('strict','retrospective')),

    -- búsqueda (Google Trends)
    gt_score              NUMERIC(6,2) CHECK (gt_score BETWEEN 0 AND 100),
    gt_delta_7d           NUMERIC(8,2),
    gt_pct_change_7d      NUMERIC(12,4),
    gt_pct_change_14d     NUMERIC(12,4),
    gt_ratio_baseline     NUMERIC(12,4),
    gt_volatility_14d     NUMERIC(12,4),
    -- RESERVADA: dejar en NULL hasta validar la calibración con término ancla.
    -- Google Trends da un índice relativo, no un volumen; multiplicarlo por monthly_search_vol
    -- NO es una estimación fiable. Si se valida, renombrar a estimated_search_volume.
    calibrated_demand     NUMERIC(14,2),

    -- ranking relativo dentro del catálogo (percentil 0-1, no posición absoluta)
    gt_rank_pct           NUMERIC(6,4) CHECK (gt_rank_pct BETWEEN 0 AND 1),
    gt_rank_pct_change_7d NUMERIC(7,4),         -- salto de percentil en 7 días
    composite_rank_pct    NUMERIC(6,4) CHECK (composite_rank_pct BETWEEN 0 AND 1),  -- percentil, todas las fuentes

    -- social (valores agregados y su cambio)
    tiktok_views_7d       NUMERIC(16,2),
    tiktok_growth_7d      NUMERIC(12,4),
    reddit_mentions_7d    NUMERIC(12,2),
    reddit_growth_7d      NUMERIC(12,4),
    youtube_views_7d      NUMERIC(16,2),
    youtube_growth_7d     NUMERIC(12,4),
    social_sources_up     SMALLINT,             -- cuántas fuentes suben a la vez

    -- mayoristas (agregado de todas las presentaciones del perfume)
    suppliers_in_stock    SMALLINT,
    stockout_flag         BOOLEAN,
    price_change_7d       NUMERIC(12,4),
    is_new_listing        BOOLEAN,

    -- contexto
    days_to_next_event    INT,
    next_event_weight     NUMERIC(5,2),
    fragrance_age_days    INT,

    -- calidad del dato (qué tanta fe merece la fila)
    n_sources_used        SMALLINT,
    history_days          INT,

    -- etiquetas (se llenan cuando pasa el horizonte; NULL = futuro aún desconocido, NUNCA FALSE)
    label_up_7d           BOOLEAN,
    label_up_14d          BOOLEAN,
    target_ratio_14d      NUMERIC(12,4),        -- media futura 14d / media pasada 14d

    computed_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (fragrance_id, region_code, as_of_date)
);
CREATE INDEX IF NOT EXISTS idx_features_date ON fragrance_features_daily (as_of_date DESC);

-- D2. Último estado por perfume (vista materializada: lectura instantánea).
-- Columnas explícitas y SIN etiquetas (en la fila más reciente son NULL por definición).
-- Si cambias columnas de fragrance_features_daily hay que DROP + CREATE esta vista (migración).
-- Refresco tras build_features.py:
--     REFRESH MATERIALIZED VIEW CONCURRENTLY fragrance_latest_features;
-- (la primera vez, sin CONCURRENTLY).
CREATE MATERIALIZED VIEW IF NOT EXISTS fragrance_latest_features AS
SELECT DISTINCT ON (fragrance_id, region_code)
    fragrance_id, region_code, as_of_date, temporal_mode,
    gt_score, gt_delta_7d, gt_pct_change_7d, gt_pct_change_14d,
    gt_ratio_baseline, gt_volatility_14d, calibrated_demand,
    gt_rank_pct, gt_rank_pct_change_7d, composite_rank_pct,
    tiktok_views_7d, tiktok_growth_7d,
    reddit_mentions_7d, reddit_growth_7d,
    youtube_views_7d, youtube_growth_7d, social_sources_up,
    suppliers_in_stock, stockout_flag, price_change_7d, is_new_listing,
    days_to_next_event, next_event_weight, fragrance_age_days,
    n_sources_used, history_days,
    computed_at
FROM fragrance_features_daily
ORDER BY fragrance_id, region_code, as_of_date DESC;

CREATE UNIQUE INDEX IF NOT EXISTS uq_latest_features
    ON fragrance_latest_features (fragrance_id, region_code);

-- D2b. Estado de tendencia por perfume: clasificación por REGLAS sobre las features (global y derivada).
-- Clasificar describe lo que YA ocurrió; no predice. Los umbrales se definen mirando datos reales y se
-- versionan en rules_version. Se recalcula siempre desde fragrance_features_daily (una fila por perfume/región/fecha).
--   emerging          sube desde un nivel bajo/medio, con aceleración
--   accelerating      nivel alto en subida, con aceleración y varias fuentes al alza
--   stable            pendiente cercana a cero, baja volatilidad
--   declining         pendiente negativa sostenida
--   insufficient_data poca historia o pocas fuentes: NO se clasifica (evita inventar certezas)
-- possible_fad NO es una clase sino una bandera de RIESGO (hipótesis): pico brusco, una sola fuente o alta
-- volatilidad. Puede coexistir con 'accelerating'. Saber que algo fue pasajero requiere haberlo visto pasar.
CREATE TABLE IF NOT EXISTS fragrance_trend_status (
    fragrance_id   INT NOT NULL REFERENCES fragrances(fragrance_id) ON DELETE CASCADE,
    region_code    VARCHAR(16) NOT NULL REFERENCES regions(region_code),
    as_of_date     DATE NOT NULL,
    temporal_mode  VARCHAR(14) NOT NULL
                   CHECK (temporal_mode IN ('strict','retrospective')),   -- heredado de las features usadas
    stage          VARCHAR(18) NOT NULL
                   CHECK (stage IN ('emerging','accelerating','stable','declining','insufficient_data')),
    possible_fad   BOOLEAN NOT NULL DEFAULT FALSE,
    reasons        JSONB NOT NULL DEFAULT '{}'::jsonb,   -- métricas y umbrales que dispararon la clasificación
    n_sources_used SMALLINT,
    history_days   INT,
    rules_version  VARCHAR(40) NOT NULL,                 -- versión de reglas/umbrales usada
    computed_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (fragrance_id, region_code, as_of_date)
);
CREATE INDEX IF NOT EXISTS idx_trend_status_date ON fragrance_trend_status (as_of_date DESC, stage);

-- Último estado por perfume. Es una vista normal porque la tabla es GLOBAL (sin RLS).
CREATE OR REPLACE VIEW fragrance_latest_trend_status AS
SELECT DISTINCT ON (fragrance_id, region_code) *
FROM fragrance_trend_status
ORDER BY fragrance_id, region_code, as_of_date DESC;

-- D3. Versiones de modelo
CREATE TABLE IF NOT EXISTS model_versions (
    model_version  VARCHAR(40) PRIMARY KEY,
    trained_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    horizon_days   INT NOT NULL CHECK (horizon_days > 0),
    temporal_mode  VARCHAR(14) NOT NULL                -- con qué modo se construyeron las features de entrenamiento
                   CHECK (temporal_mode IN ('strict','retrospective')),
    train_from     DATE,
    train_to       DATE,
    params         JSONB,
    metrics        JSONB,                     -- auc, precision@10, calibración por tramos, etc.
    notes          TEXT
);

-- D4. Predicciones POR PERFUME (iguales para todos los clientes; lo específico por cliente está en buy_recommendations)
CREATE TABLE IF NOT EXISTS model_predictions (
    prediction_id         BIGSERIAL PRIMARY KEY,
    run_date              DATE NOT NULL DEFAULT CURRENT_DATE,
    region_code           VARCHAR(16) NOT NULL DEFAULT 'CO' REFERENCES regions(region_code),
    fragrance_id          INT NOT NULL REFERENCES fragrances(fragrance_id) ON DELETE CASCADE,
    horizon_days          INT NOT NULL DEFAULT 14 CHECK (horizon_days > 0),
    model_version         VARCHAR(40) NOT NULL REFERENCES model_versions(model_version),
    momentum_score        NUMERIC(8,4) NOT NULL,
    predicted_demand_prob NUMERIC(6,4) NOT NULL CHECK (predicted_demand_prob BETWEEN 0 AND 1),  -- CALIBRADA
    rank_in_run           INT,
    n_sources_used        SMALLINT,                -- calidad del dato detrás de la predicción
    history_days          INT,
    actual_outcome        BOOLEAN,                 -- se llena después para medir precisión
    evaluated_at          TIMESTAMPTZ,
    UNIQUE (run_date, region_code, fragrance_id, horizon_days, model_version),
    CONSTRAINT uq_predictions_id_fragrance UNIQUE (prediction_id, fragrance_id)   -- habilita FK compuesta
);
CREATE INDEX IF NOT EXISTS idx_predictions_lookup
    ON model_predictions (run_date DESC, region_code, horizon_days, predicted_demand_prob DESC);

-- ---------------------------------------------------------------------
-- E) DATOS POR CLIENTE (tenant): inventario, recomendaciones, acciones, alertas
-- ---------------------------------------------------------------------

-- E1. Inventario actual por cliente y producto (foto actual, no historial)
CREATE TABLE IF NOT EXISTS inventory (
    inventory_id       BIGSERIAL PRIMARY KEY,
    tenant_id          INT NOT NULL REFERENCES tenants(tenant_id),
    product_id         INT NOT NULL REFERENCES products(product_id) ON DELETE CASCADE,
    stock_qty          INT NOT NULL DEFAULT 0 CHECK (stock_qty >= 0),      -- unidades físicas
    reserved_qty       INT NOT NULL DEFAULT 0 CHECK (reserved_qty >= 0),   -- separadas / preventas
    available_qty      INT GENERATED ALWAYS AS (stock_qty - reserved_qty) STORED,  -- vendibles
    unit_cost          NUMERIC(12,2) CHECK (unit_cost >= 0),  -- costo promedio
    last_purchase_date DATE,
    reorder_point      INT CHECK (reorder_point >= 0),        -- opcional: mínimo antes de recomprar
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),   -- mantenido por trigger (sección F)
    UNIQUE (tenant_id, product_id),
    CONSTRAINT chk_reserved_le_stock CHECK (reserved_qty <= stock_qty)
);

-- E1b. Features PRIVADAS por cliente y presentación (ventas e inventario). No entran al modelo global de tendencias;
-- se usan en decisions/ para ajustar cantidades de compra.
CREATE TABLE IF NOT EXISTS tenant_product_features_daily (
    tenant_id           INT NOT NULL REFERENCES tenants(tenant_id),
    product_id          INT NOT NULL REFERENCES products(product_id) ON DELETE CASCADE,
    region_code         VARCHAR(16) NOT NULL REFERENCES regions(region_code),
    as_of_date          DATE NOT NULL,
    units_sold_7d       INT CHECK (units_sold_7d >= 0),
    units_sold_30d      INT CHECK (units_sold_30d >= 0),
    sales_velocity_7d   NUMERIC(12,4) CHECK (sales_velocity_7d >= 0),
    sales_velocity_30d  NUMERIC(12,4) CHECK (sales_velocity_30d >= 0),
    stock_available     INT CHECK (stock_available >= 0),
    stock_reserved      INT CHECK (stock_reserved >= 0),
    days_of_cover       NUMERIC(8,2) CHECK (days_of_cover >= 0),
    avg_unit_margin     NUMERIC(12,2),        -- sin CHECK: un margen negativo es un dato real
    computed_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, product_id, region_code, as_of_date)
);
CREATE INDEX IF NOT EXISTS idx_tenant_features_date
    ON tenant_product_features_daily (tenant_id, as_of_date DESC);

-- E2. Recomendación de compra por cliente (cruza predicción + inventario + margen)
CREATE TABLE IF NOT EXISTS buy_recommendations (
    rec_id                BIGSERIAL PRIMARY KEY,
    tenant_id             INT NOT NULL REFERENCES tenants(tenant_id),
    region_code           VARCHAR(16) NOT NULL DEFAULT 'CO' REFERENCES regions(region_code),
    run_date              DATE NOT NULL DEFAULT CURRENT_DATE,
    product_id            INT NOT NULL REFERENCES products(product_id) ON DELETE CASCADE,
    fragrance_id          INT NOT NULL REFERENCES fragrances(fragrance_id) ON DELETE CASCADE,
    prediction_id         BIGINT,                 -- predicción que originó la recomendación
    basis                 VARCHAR(14) NOT NULL    -- 'baseline_rule' = regla simple, sin predicción de modelo
                          CHECK (basis IN ('model','baseline_rule')),
    supplier_id           INT REFERENCES suppliers(supplier_id),
    model_version         VARCHAR(40) REFERENCES model_versions(model_version),
    horizon_days          INT NOT NULL DEFAULT 14 CHECK (horizon_days > 0),
    predicted_demand_prob NUMERIC(6,4) CHECK (predicted_demand_prob BETWEEN 0 AND 1),
    days_of_cover         NUMERIC(8,2),           -- stock disponible / ventas por día
    recommended_units     INT NOT NULL DEFAULT 0 CHECK (recommended_units >= 0),
    expected_unit_margin  NUMERIC(12,2),
    expected_margin       NUMERIC(12,2),
    reason                TEXT,
    UNIQUE (tenant_id, region_code, run_date, product_id, horizon_days),
    CONSTRAINT uq_buyrec_rec_tenant UNIQUE (rec_id, tenant_id),   -- habilita la FK de recommendation_actions
    CONSTRAINT chk_model_basis_has_prediction CHECK (basis <> 'model' OR prediction_id IS NOT NULL),
    -- coherencia garantizada por la base: la predicción y el producto son del MISMO perfume
    FOREIGN KEY (prediction_id, fragrance_id) REFERENCES model_predictions (prediction_id, fragrance_id),
    FOREIGN KEY (product_id, fragrance_id)    REFERENCES products (product_id, fragrance_id)
);
CREATE INDEX IF NOT EXISTS idx_buyrec_lookup
    ON buy_recommendations (tenant_id, run_date DESC, expected_margin DESC);
CREATE INDEX IF NOT EXISTS idx_buyrec_prediction ON buy_recommendations (prediction_id);

-- E2b. Qué hizo el cliente con cada recomendación (cierra el ciclo para medir si el sistema genera ventas)
CREATE TABLE IF NOT EXISTS recommendation_actions (
    action_id      BIGSERIAL PRIMARY KEY,
    tenant_id      INT NOT NULL REFERENCES tenants(tenant_id),
    rec_id         BIGINT NOT NULL,
    action_type    VARCHAR(10) NOT NULL
                   CHECK (action_type IN ('accepted','rejected','modified','ignored')),
    units_ordered  INT CHECK (units_ordered >= 0),
    supplier_id    INT REFERENCES suppliers(supplier_id),
    unit_cost      NUMERIC(12,2),
    action_date    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    notes          TEXT,
    -- la acción debe pertenecer al mismo cliente que la recomendación
    FOREIGN KEY (rec_id, tenant_id) REFERENCES buy_recommendations (rec_id, tenant_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_rec_actions_rec ON recommendation_actions (rec_id);

-- E2c. Oportunidades y riesgos por cliente: cruza el estado de tendencia (global) con el inventario del cliente.
-- Es una TABLA con RLS que escribe el proceso diario (decisions/opportunities.py), NO una vista: una vista normal
-- sobre tablas con RLS corre con los permisos de su dueño y filtra los datos de todos los clientes al rol de la API
-- (comprobado en pruebas). La API solo lee. product_id NULL = perfume que el cliente aún no tiene en inventario.
--   candidate_to_stock  tendencia emerging/accelerating y sin stock       -> candidato a comprar
--   evaluate_restock    emerging/accelerating y cobertura baja            -> evaluar reposición
--   hold                emerging/accelerating y stock alto                -> mantener, no comprar más
--   restock_normal      stable                                            -> reposición habitual
--   do_not_restock      declining y stock bajo                            -> no reponer
--   overstock_risk      declining o possible_fad con stock alto           -> riesgo de inventario parado
--   watch               insufficient_data u otros casos sin regla clara   -> observar
-- Los umbrales de "bajo" y "alto" se definen con datos reales (ver ARQUITECTURA.md).
CREATE TABLE IF NOT EXISTS tenant_opportunities (
    opportunity_id  BIGSERIAL PRIMARY KEY,
    tenant_id       INT NOT NULL REFERENCES tenants(tenant_id),
    region_code     VARCHAR(16) NOT NULL REFERENCES regions(region_code),
    run_date        DATE NOT NULL DEFAULT CURRENT_DATE,
    fragrance_id    INT NOT NULL REFERENCES fragrances(fragrance_id) ON DELETE CASCADE,
    product_id      INT REFERENCES products(product_id) ON DELETE CASCADE,
    stage           VARCHAR(18) NOT NULL
                    CHECK (stage IN ('emerging','accelerating','stable','declining','insufficient_data')),
    possible_fad    BOOLEAN NOT NULL DEFAULT FALSE,
    stock_available INT CHECK (stock_available >= 0),            -- NULL = sin inventario registrado
    days_of_cover   NUMERIC(8,2) CHECK (days_of_cover >= 0),     -- NULL si no hay ventas para calcularlo
    action          VARCHAR(20) NOT NULL
                    CHECK (action IN ('candidate_to_stock','evaluate_restock','hold','restock_normal',
                                      'do_not_restock','overstock_risk','watch')),
    reasons         JSONB NOT NULL DEFAULT '{}'::jsonb,
    temporal_mode   VARCHAR(14) NOT NULL CHECK (temporal_mode IN ('strict','retrospective')),
    rules_version   VARCHAR(40) NOT NULL,
    computed_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- el producto debe ser una presentación del mismo perfume
    FOREIGN KEY (product_id, fragrance_id) REFERENCES products (product_id, fragrance_id)
);
-- una oportunidad por cliente, región, día, perfume y producto (product_id NULL cuenta como un solo valor)
CREATE UNIQUE INDEX IF NOT EXISTS uq_opportunity
    ON tenant_opportunities (tenant_id, region_code, run_date, fragrance_id, COALESCE(product_id, 0));
CREATE INDEX IF NOT EXISTS idx_opps_lookup ON tenant_opportunities (tenant_id, run_date DESC, action);

-- E3. Alertas a enviar (CLI hoy, WhatsApp mañana)
CREATE TABLE IF NOT EXISTS alerts (
    alert_id     BIGSERIAL PRIMARY KEY,
    tenant_id    INT NOT NULL REFERENCES tenants(tenant_id),
    product_id   INT REFERENCES products(product_id) ON DELETE CASCADE,        -- alertas de stock/precio
    fragrance_id INT REFERENCES fragrances(fragrance_id) ON DELETE CASCADE,    -- alertas de tendencia
    alert_type   VARCHAR(20) NOT NULL
                 CHECK (alert_type IN ('trend_up','low_stock','stockout_risk','new_listing','price_drop','supplier_stockout',
                                       'opportunity','overstock_risk')),
    severity     VARCHAR(8) NOT NULL DEFAULT 'info' CHECK (severity IN ('info','warning','high')),
    message      TEXT NOT NULL,
    payload      JSONB,
    channel      VARCHAR(10) NOT NULL DEFAULT 'cli' CHECK (channel IN ('cli','whatsapp','email')),
    status       VARCHAR(10) NOT NULL DEFAULT 'pending'
                 CHECK (status IN ('pending','sent','failed','dismissed')),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sent_at      TIMESTAMPTZ,
    CHECK (product_id IS NOT NULL OR fragrance_id IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS idx_alerts_pending ON alerts (tenant_id, created_at) WHERE status = 'pending';

-- ---------------------------------------------------------------------
-- F) TRIGGERS Y MANTENIMIENTO
-- ---------------------------------------------------------------------

-- updated_at automático (DEFAULT NOW() solo llena al insertar; el trigger cubre los UPDATE)
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_products_updated ON products;
CREATE TRIGGER trg_products_updated BEFORE UPDATE ON products
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS trg_fragrances_updated ON fragrances;
CREATE TRIGGER trg_fragrances_updated BEFORE UPDATE ON fragrances
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS trg_supplier_products_updated ON supplier_products;
CREATE TRIGGER trg_supplier_products_updated BEFORE UPDATE ON supplier_products
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

DROP TRIGGER IF EXISTS trg_inventory_updated ON inventory;
CREATE TRIGGER trg_inventory_updated BEFORE UPDATE ON inventory
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ---- Mantenimiento (NO se ejecuta aquí; correr desde run_daily.py) ----
-- 1) Corridas colgadas por caída del proceso (correr al INICIO de cada ejecución):
--    UPDATE scrape_runs   SET status='failed', finished_at=NOW(), error='proceso interrumpido'
--     WHERE status='running' AND started_at < NOW() - INTERVAL '6 hours';
--    UPDATE pipeline_runs SET status='failed', finished_at=NOW(), error='proceso interrumpido'
--     WHERE status='running' AND started_at < NOW() - INTERVAL '6 hours';
-- 2) Retención del crudo (ajustar días según el espacio disponible):
--    DELETE FROM raw_payloads WHERE processed AND fetched_at < NOW() - INTERVAL '90 days';

-- ---------------------------------------------------------------------
-- F2. DOCUMENTACIÓN DE COLUMNAS CON SEMÁNTICA TEMPORAL O DELICADA
-- ---------------------------------------------------------------------
COMMENT ON COLUMN signals.recorded_at IS
  'Momento al que corresponde el dato (publicación u observación).';
COMMENT ON COLUMN signals.collected_at IS
  'Momento real en que el sistema obtuvo el dato. Nunca se falsea; las versiones corregidas se insertan como filas nuevas.';
COMMENT ON COLUMN signals.is_backfill IS
  'TRUE = carga histórica importada. Solo entra en signals_as_of modo retrospective.';
COMMENT ON COLUMN supplier_prices.recorded_at IS
  'Momento en que el sistema hizo scraping y registró el precio (no una fecha de vigencia publicada por el proveedor).';
COMMENT ON COLUMN model_versions.temporal_mode IS
  'strict o retrospective: modo con el que se construyeron las features de entrenamiento. Los resultados de ambos modos no son equivalentes.';
COMMENT ON COLUMN fragrance_features_daily.temporal_mode IS
  'Modo con el que se calculó esta fila. Entrenar y evaluar filtrando por un solo modo.';
COMMENT ON COLUMN fragrance_features_daily.calibrated_demand IS
  'RESERVADA: dejar NULL hasta validar la calibración con término ancla.';
COMMENT ON COLUMN products.size_ml IS
  'Volumen total en ml. Clave de unicidad; variant_size es solo una etiqueta.';
COMMENT ON COLUMN buy_recommendations.basis IS
  'model = originada por una predicción (prediction_id obligatorio); baseline_rule = regla simple.';
COMMENT ON COLUMN fragrance_trend_status.stage IS
  'Clasificación por reglas de lo ya ocurrido (no es una predicción). insufficient_data = no se clasifica.';
COMMENT ON COLUMN fragrance_trend_status.possible_fad IS
  'Bandera de riesgo (hipótesis), no una clase: pico brusco, una sola fuente o alta volatilidad.';
COMMENT ON COLUMN tenant_opportunities.product_id IS
  'NULL = perfume que el cliente aún no tiene en inventario (candidato a comprar).';
COMMENT ON COLUMN tenant_opportunities.action IS
  'Acción sugerida (stage x inventario). Los umbrales de stock bajo/alto se definen con datos reales.';

-- ---------------------------------------------------------------------
-- G) SEGURIDAD MULTI-CLIENTE (Row Level Security)
-- ---------------------------------------------------------------------
-- La API declara su cliente DENTRO DE CADA TRANSACCIÓN (no a nivel de sesión), derivándolo siempre
-- de la identidad autenticada en el backend (nunca de un valor libre enviado por el frontend):
--     BEGIN;
--     SELECT set_config('app.current_tenant', '<id>', true);   -- true = solo esta transacción
--     ... consultas ...
--     COMMIT;                                                   -- al terminar, el valor desaparece
-- Así, con un pool de conexiones, una petición nunca hereda el cliente de la anterior.
-- Sin ese valor, el rol de la API no ve ni inserta nada en las tablas privadas.
--
-- IMPORTANTE:
--  * RLS NO se aplica a superusuarios, a roles con BYPASSRLS ni al dueño de las tablas (quien ejecuta
--    este archivo). Los scripts del pipeline ven todo; la protección es para la API.
--  * demand_radar_api es un rol de permisos (NOLOGIN). La API necesita un rol de CONEXIÓN que sea
--    miembro de él. La contraseña no va en este archivo; crearlo en el despliegue:
--      CREATE ROLE demand_radar_app LOGIN PASSWORD '...' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
--      GRANT demand_radar_api TO demand_radar_app;
--  * RLS protege contra errores del código (una consulta sin filtro de cliente), no contra inyección SQL:
--    quien ejecute SQL arbitrario con ese rol puede cambiar la variable.
--  * NUNCA crear vistas (normales o materializadas) sobre tablas con RLS: corren con los permisos de su dueño
--    y filtran los datos de todos los clientes. Los resultados por cliente se guardan en TABLAS con RLS
--    (como tenant_opportunities). tests/test_schema.sql falla si aparece una vista así.
CREATE OR REPLACE FUNCTION current_tenant_id() RETURNS INT AS $$
    SELECT NULLIF(current_setting('app.current_tenant', true), '')::INT
$$ LANGUAGE sql STABLE;

DO $$
DECLARE t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['tenants','sales_events','inventory','buy_recommendations',
                             'recommendation_actions','alerts','tenant_product_features_daily',
                             'tenant_opportunities']
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON %I
                        USING (tenant_id = current_tenant_id())
                        WITH CHECK (tenant_id = current_tenant_id())', t);
    END LOOP;
END $$;

-- Rol para la API: lee datos globales y opera solo sobre su propio cliente.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'demand_radar_api') THEN
        CREATE ROLE demand_radar_api NOLOGIN;
    END IF;
    GRANT USAGE ON SCHEMA public TO demand_radar_api;
    GRANT SELECT ON regions, fragrances, products, product_aliases, calendar_events, suppliers, supplier_prices,
                    model_versions, model_predictions, fragrance_latest_features,
                    fragrance_trend_status, fragrance_latest_trend_status,
                    tenants, tenant_product_features_daily, tenant_opportunities TO demand_radar_api;
    GRANT SELECT, INSERT, UPDATE, DELETE ON sales_events, inventory, buy_recommendations,
                    recommendation_actions, alerts TO demand_radar_api;
    GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO demand_radar_api;
EXCEPTION WHEN insufficient_privilege THEN
    RAISE NOTICE 'Sin permisos para crear/otorgar roles: configurar demand_radar_api a mano.';
END $$;
