"""
Dashboard interno de SOLO LECTURA para demand_radar (v2).

Uso (desde ~/Proyectos/demand_radar):
    source .venv/bin/activate
    streamlit run scripts/dashboard.py --server.address localhost

Opcional: crear un usuario de base de datos solo de lectura y ponerlo en el .env como
DASHBOARD_DB_USER / DASHBOARD_DB_PASSWORD. Si no existen, usa DB_USER / DB_PASSWORD.
"""
from __future__ import annotations

import os
import re
import sys
from contextlib import closing
from pathlib import Path

import pandas as pd
import psycopg2
import streamlit as st
from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tareas  # scripts/tareas.py: lista de tareas editable

st.set_page_config(page_title="demand_radar | Monitor Interno", page_icon="📡", layout="wide")

BASE_DIR = Path(__file__).resolve().parent.parent
if not (BASE_DIR / "PENDIENTES.md").exists():
    BASE_DIR = Path.cwd()
PENDIENTES_PATH = BASE_DIR / "PENDIENTES.md"


def buscar_documentos() -> dict[str, Path]:
    """Documentos del proyecto que el dashboard puede mostrar (raíz, docs/ o doc/)."""
    encontrados: dict[str, Path] = {}
    for nombre in ("PENDIENTES.md", "TABLAS.md", "ARQUITECTURA.md"):
        for carpeta in (BASE_DIR, BASE_DIR / "docs", BASE_DIR / "doc"):
            if (carpeta / nombre).exists():
                encontrados[nombre] = carpeta / nombre
                break
    return encontrados


def mostrar(df: pd.DataFrame) -> None:
    """st.dataframe compatible con versiones nuevas y viejas de Streamlit."""
    try:
        st.dataframe(df, width="stretch", hide_index=True)
    except TypeError:
        st.dataframe(df, use_container_width=True, hide_index=True)


# ---------------------------------------------------------------------------
# Conexión (solo lectura, y siempre se cierra)
# ---------------------------------------------------------------------------
def get_conn():
    usuario_ro = os.getenv("DASHBOARD_DB_USER")
    if usuario_ro:
        conn = psycopg2.connect(
            host=os.getenv("DB_HOST", "localhost"), port=int(os.getenv("DB_PORT", "5432")),
            dbname=os.getenv("DB_NAME", "demand_radar"),
            user=usuario_ro, password=os.getenv("DASHBOARD_DB_PASSWORD", ""))
    elif os.getenv("DATABASE_URL"):
        conn = psycopg2.connect(os.getenv("DATABASE_URL"))
    else:
        conn = psycopg2.connect(
            host=os.getenv("DB_HOST", "localhost"), port=int(os.getenv("DB_PORT", "5432")),
            dbname=os.getenv("DB_NAME", "demand_radar"),
            user=os.getenv("DB_USER", "postgres"), password=os.getenv("DB_PASSWORD", ""))
    conn.set_session(readonly=True, autocommit=True)   # el dashboard no puede escribir
    return conn


@st.cache_data(ttl=60, show_spinner=False)
def run_query(sql: str, params=None) -> pd.DataFrame:
    with closing(get_conn()) as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        columnas = [d[0] for d in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=columnas)


@st.cache_data(ttl=120, show_spinner=False)
def get_table_columns(table_name: str) -> set[str]:
    df = run_query("SELECT column_name FROM information_schema.columns "
                   "WHERE table_schema = 'public' AND table_name = %s", (table_name,))
    return set(df["column_name"].tolist())


@st.cache_data(ttl=120, show_spinner=False)
def table_exists(table_name: str) -> bool:
    df = run_query("SELECT EXISTS (SELECT 1 FROM information_schema.tables "
                   "WHERE table_schema = 'public' AND table_name = %s) AS ok", (table_name,))
    return bool(df.iloc[0]["ok"])


def parse_pendientes_md(path: Path) -> tuple[pd.DataFrame, str]:
    """Extrae los checkboxes - [ ] y - [x] con su sección."""
    if not path.exists():
        return pd.DataFrame(), ""
    texto = path.read_text(encoding="utf-8")
    seccion, filas = "General", []
    for num, linea in enumerate(texto.splitlines(), start=1):
        m_head = re.match(r"^(#{2,3})\s+(.*)", linea.strip())
        if m_head:
            seccion = m_head.group(2).strip()
            continue
        m_task = re.match(r"^[-*]\s+\[([ xX])\]\s+(.*)", linea.strip())
        if m_task:
            filas.append({
                "estado": "Hecho" if m_task.group(1).lower() == "x" else "Pendiente",
                "seccion": seccion,
                "tarea": re.sub(r"\*\*(.*?)\*\*", r"\1", m_task.group(2).strip()),
                "linea": num,
            })
    return pd.DataFrame(filas), texto


# ---------------------------------------------------------------------------
# Consultas de la pestaña Revisión (parámetros con %s)
# ---------------------------------------------------------------------------
Q_CRUCES_NUEVOS = """
    SELECT sup.name AS proveedor, sp.supplier_name AS nombre_en_proveedor,
           (SELECT string_agg(DISTINCT a.alias_norm, ' / ') FROM product_aliases a
             WHERE a.fragrance_id = p.fragrance_id AND a.alias_type = 'name') AS perfume_asignado,
           p.presentation_type AS tipo, p.size_ml AS ml, sp.match_status AS estado,
           (sp.first_seen AT TIME ZONE 'America/Bogota') AS primera_vez_bogota
    FROM supplier_products sp
    JOIN suppliers sup ON sup.supplier_id = sp.supplier_id
    JOIN products p ON p.product_id = sp.product_id
    WHERE sp.match_status = 'auto' AND sp.first_seen >= now() - (%s * interval '1 day')
    ORDER BY sp.first_seen DESC LIMIT 300"""

Q_SALTOS_PRECIO = """
    WITH t AS (
        SELECT pr.supplier_id, pr.product_id, pr.price, pr.recorded_at,
               LAG(pr.price) OVER w AS precio_anterior
        FROM supplier_prices pr
        WINDOW w AS (PARTITION BY pr.supplier_id, pr.product_id ORDER BY pr.recorded_at))
    SELECT sup.name AS proveedor,
           (SELECT string_agg(DISTINCT a.alias_norm, ' / ') FROM products p
              JOIN product_aliases a ON a.fragrance_id = p.fragrance_id AND a.alias_type = 'name'
             WHERE p.product_id = t.product_id) AS perfume,
           t.product_id, t.precio_anterior::bigint AS precio_anterior, t.price::bigint AS precio,
           round(100 * (t.price - t.precio_anterior) / t.precio_anterior, 1) AS cambio_pct,
           (t.recorded_at AT TIME ZONE 'America/Bogota') AS cuando_bogota
    FROM t JOIN suppliers sup ON sup.supplier_id = t.supplier_id
    WHERE t.precio_anterior > 0
      AND abs(100 * (t.price - t.precio_anterior) / t.precio_anterior) > %s
      AND t.recorded_at >= now() - (%s * interval '1 day')
    ORDER BY t.recorded_at DESC LIMIT 300"""

Q_LECTURAS_REPETIDAS = """
    SELECT sup.name AS proveedor, pr.product_id,
           (pr.recorded_at AT TIME ZONE 'America/Bogota')::date AS dia,
           COUNT(*) AS lecturas, MIN(pr.price)::bigint AS precio_min, MAX(pr.price)::bigint AS precio_max
    FROM supplier_prices pr JOIN suppliers sup ON sup.supplier_id = pr.supplier_id
    WHERE pr.recorded_at >= now() - (%s * interval '1 day')
    GROUP BY sup.name, pr.product_id, (pr.recorded_at AT TIME ZONE 'America/Bogota')::date
    HAVING COUNT(*) > 1 ORDER BY dia DESC, lecturas DESC LIMIT 200"""

Q_PENDING_ANTIGUEDAD = """
    SELECT sup.name AS proveedor, COUNT(*) AS pending,
           MIN(sp.first_seen AT TIME ZONE 'America/Bogota')::date AS el_mas_antiguo,
           COUNT(*) FILTER (WHERE sp.first_seen >= now() - interval '7 days') AS nuevos_7_dias
    FROM supplier_products sp JOIN suppliers sup ON sup.supplier_id = sp.supplier_id
    WHERE sp.match_status = 'pending' GROUP BY sup.name ORDER BY pending DESC"""


Q_CAMBIOS_PRECIO = """
    WITH d AS (
        SELECT supplier_id, product_id, (recorded_at AT TIME ZONE 'America/Bogota')::date AS dia,
               (array_agg(price ORDER BY recorded_at DESC))[1] AS precio
        FROM supplier_prices GROUP BY supplier_id, product_id, (recorded_at AT TIME ZONE 'America/Bogota')::date),
    c AS (
        SELECT supplier_id, product_id, dia, precio,
               LAG(precio) OVER w AS anterior, dia - LAG(dia) OVER w AS dias_entre
        FROM d WINDOW w AS (PARTITION BY supplier_id, product_id ORDER BY dia))
    SELECT sup.name AS proveedor,
           COUNT(DISTINCT c.product_id) AS productos,
           COUNT(*) FILTER (WHERE c.anterior IS NOT NULL) AS comparaciones,
           COUNT(*) FILTER (WHERE c.anterior IS NOT NULL AND c.precio <> c.anterior) AS cambios,
           round(100.0 * COUNT(*) FILTER (WHERE c.anterior IS NOT NULL AND c.precio <> c.anterior)
                 / NULLIF(COUNT(*) FILTER (WHERE c.anterior IS NOT NULL), 0), 1) AS pct_con_cambio,
           round(AVG(c.dias_entre) FILTER (WHERE c.anterior IS NOT NULL), 1) AS dias_entre_lecturas
    FROM c JOIN suppliers sup ON sup.supplier_id = c.supplier_id
    GROUP BY sup.name ORDER BY sup.name"""

Q_CAMBIOS_DIA_SEMANA = """
    WITH d AS (
        SELECT supplier_id, product_id, (recorded_at AT TIME ZONE 'America/Bogota')::date AS dia,
               (array_agg(price ORDER BY recorded_at DESC))[1] AS precio
        FROM supplier_prices GROUP BY supplier_id, product_id, (recorded_at AT TIME ZONE 'America/Bogota')::date),
    c AS (
        SELECT supplier_id, product_id, dia, precio, LAG(precio) OVER w AS anterior
        FROM d WINDOW w AS (PARTITION BY supplier_id, product_id ORDER BY dia))
    SELECT sup.name AS proveedor,
           (ARRAY['lunes','martes','miércoles','jueves','viernes','sábado','domingo'])[EXTRACT(isodow FROM c.dia)::int] AS dia_en_que_se_vio,
           COUNT(*) AS cambios
    FROM c JOIN suppliers sup ON sup.supplier_id = c.supplier_id
    WHERE c.anterior IS NOT NULL AND c.precio <> c.anterior
    GROUP BY sup.name, EXTRACT(isodow FROM c.dia)::int ORDER BY sup.name, EXTRACT(isodow FROM c.dia)::int"""

# ---------------------------------------------------------------------------
# Cabecera y controles
# ---------------------------------------------------------------------------
st.title("📡 demand_radar — Monitor Interno")
st.caption("Solo lectura · Fechas en America/Bogota · Se adapta al esquema y lee PENDIENTES.md en vivo")

with st.sidebar:
    st.header("Controles")
    if st.button("🔄 Recargar datos"):
        st.cache_data.clear()
        st.rerun()
    incluir_tiktok_legacy = st.checkbox(
        "Incluir métricas viejas TikTok (*_total)", value=False,
        help="Oculta hashtag_views_total y hashtag_videos_total (formato anterior al 17-dic).")
    dias_ventana = st.slider("Ventana reciente (días)", 7, 90, 14)
    sp_cols = get_table_columns("supplier_prices")
    sup_cols = get_table_columns("suppliers")
    sig_cols = get_table_columns("signals")
    st.divider()
    st.subheader("Estado del esquema")
    st.write(f"- `supplier_prices.list_price`: {'✅' if 'list_price' in sp_cols else '⏳ pendiente'}")
    st.write(f"- `suppliers.supplier_type`: {'✅' if 'supplier_type' in sup_cols else '⏳ pendiente'}")
    st.write(f"- `signals.series_key`: {'✅' if 'series_key' in sig_cols else '⏳ pendiente'}")

tab_salud, tab_pending, tab_cobertura, tab_precios, tab_revision, tab_tareas, tab_docs = st.tabs([
    "1. Salud y Corridas", "2. Productos Pending", "3. Cobertura y Señales",
    "4. Precios y Cruces", "5. Revisión", "6. Tareas", "7. Documentación"])

# ---------------------------------------------------------------------------
# TAB 1: Salud
# ---------------------------------------------------------------------------
with tab_salud:
    st.subheader("Corridas por fuente en la ventana")
    if table_exists("scrape_runs") and table_exists("sources"):
        sr_cols = get_table_columns("scrape_runs")
        col_inicio = "started_at" if "started_at" in sr_cols else ("created_at" if "created_at" in sr_cols else None)
        col_rows = "rows_inserted" if "rows_inserted" in sr_cols else None
        extra = []
        if col_inicio:
            extra.append(f"MAX(r.{col_inicio} AT TIME ZONE 'America/Bogota') AS ultima_corrida_bogota")
        if col_rows:
            extra.append(f"COALESCE(SUM(r.{col_rows}), 0) AS filas_periodo")
        filtro = (f"WHERE (r.{col_inicio} AT TIME ZONE 'America/Bogota')::date >= "
                  f"(NOW() AT TIME ZONE 'America/Bogota')::date - %s") if col_inicio else ""
        sql_runs = f"""
            SELECT s.name AS fuente, r.status AS estado, COUNT(*) AS corridas
                   {(', ' + ', '.join(extra)) if extra else ''}
            FROM scrape_runs r JOIN sources s ON s.source_id = r.source_id
            {filtro}
            GROUP BY s.name, r.status ORDER BY s.name, r.status"""
        df_runs = run_query(sql_runs, (dias_ventana,) if filtro else None)
        if df_runs.empty:
            st.info("No hay corridas en la ventana seleccionada.")
        else:
            malas = df_runs[df_runs["estado"] != "ok"]
            if not malas.empty:
                st.warning("Hay corridas que no terminaron en `ok`: " +
                           ", ".join(f"{r.fuente} ({r.estado}: {r.corridas})" for r in malas.itertuples()))
            mostrar(df_runs)
    else:
        st.warning("No se encontraron las tablas `scrape_runs` o `sources`.")

    st.subheader("Resumen de catálogo")
    try:
        n = lambda sql: int(run_query(sql).iloc[0]["n"])
        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Perfumes", n("SELECT COUNT(*) AS n FROM fragrances"))
        c2.metric("Presentaciones", n("SELECT COUNT(*) AS n FROM products"))
        c3.metric("Aliases", n("SELECT COUNT(*) AS n FROM product_aliases"))
        c4.metric("Perfumes con hashtag", n(
            "SELECT COUNT(DISTINCT fragrance_id) AS n FROM product_aliases WHERE alias_type = 'hashtag'"))
        c5.metric("Productos pending", n(
            "SELECT COUNT(*) AS n FROM supplier_products WHERE match_status = 'pending'"))
    except Exception as exc:
        st.error(f"Error consultando el catálogo: {exc}")

# ---------------------------------------------------------------------------
# TAB 2: Pending y candidatos
# ---------------------------------------------------------------------------
with tab_pending:
    st.subheader("Productos `pending` en proveedores")
    if table_exists("supplier_products") and table_exists("suppliers"):
        spc = get_table_columns("supplier_products")
        name_col = next((c for c in ("supplier_name", "raw_name", "product_name", "title", "name") if c in spc), None)
        sku_col = "supplier_sku" if "supplier_sku" in spc else None
        url_col = next((c for c in ("supplier_url", "url", "product_url") if c in spc), None)
        seen_col = next((c for c in ("last_seen", "last_seen_at", "updated_at") if c in spc), None)

        df_sup = run_query("SELECT name FROM suppliers ORDER BY name")
        c1, c2, c3 = st.columns([1.2, 2, 0.8])
        proveedor_sel = c1.selectbox("Proveedor", ["Todos"] + df_sup["name"].tolist())
        filtro_texto = c2.text_input("Buscar (ej. yara, khamrah, 9pm, elixir)")
        limite = c3.number_input("Máximo filas", 50, 2000, 300, 50)

        cols = ["sup.name AS proveedor", "sp.match_status"]
        if name_col: cols.append(f"sp.{name_col} AS nombre_proveedor")
        if sku_col: cols.append(f"sp.{sku_col} AS sku")
        if seen_col: cols.append(f"(sp.{seen_col} AT TIME ZONE 'America/Bogota') AS ultima_vista_bogota")
        if url_col: cols.append(f"sp.{url_col} AS url")
        where, params = ["sp.match_status = 'pending'"], []
        if proveedor_sel != "Todos":
            where.append("sup.name = %s"); params.append(proveedor_sel)
        if filtro_texto.strip() and name_col:
            where.append(f"LOWER(sp.{name_col}) LIKE %s"); params.append(f"%{filtro_texto.strip().lower()}%")
        orden = f"ORDER BY sp.{seen_col} DESC NULLS LAST" if seen_col else ""
        params.append(int(limite))
        df_pend = run_query(f"""SELECT {', '.join(cols)} FROM supplier_products sp
                                JOIN suppliers sup ON sup.supplier_id = sp.supplier_id
                                WHERE {' AND '.join(where)} {orden} LIMIT %s""", tuple(params))
        with st.expander("Resumen de cruces por proveedor (auto / manual / pending)"):
            mostrar(run_query("""SELECT sup.name AS proveedor, sp.match_status, COUNT(*) AS productos
                                 FROM supplier_products sp JOIN suppliers sup ON sup.supplier_id = sp.supplier_id
                                 GROUP BY 1, 2 ORDER BY 1, 2"""))
        st.caption(f"Mostrando {len(df_pend)} filas `pending`")
        mostrar(df_pend)
    else:
        st.warning("No se encontraron las tablas `supplier_products` o `suppliers`.")

    st.subheader("Candidatos de descubrimiento (perfumes posibles que aún no están en el catálogo)")
    if table_exists("discovery_candidates"):
        dc = get_table_columns("discovery_candidates")
        orden_dc = "ORDER BY last_seen DESC NULLS LAST" if "last_seen" in dc else ""
        mostrar(run_query(f"SELECT * FROM discovery_candidates {orden_dc} LIMIT 200"))
    else:
        st.info("No existe la tabla `discovery_candidates`.")

# ---------------------------------------------------------------------------
# TAB 3: Cobertura de señales
# ---------------------------------------------------------------------------
with tab_cobertura:
    st.subheader("Cobertura por fuente (fechas en America/Bogota)")
    if table_exists("signals") and table_exists("sources"):
        legacy = "" if incluir_tiktok_legacy else \
            "AND sig.metric NOT IN ('hashtag_views_total', 'hashtag_videos_total')"
        mostrar(run_query(f"""
            SELECT s.name AS fuente, COUNT(*) AS filas,
                   COUNT(DISTINCT sig.fragrance_id) AS perfumes_con_senal,
                   COUNT(DISTINCT (sig.recorded_at AT TIME ZONE 'America/Bogota')::date) AS dias_con_dato,
                   MIN((sig.recorded_at AT TIME ZONE 'America/Bogota')::date) AS desde,
                   MAX((sig.recorded_at AT TIME ZONE 'America/Bogota')::date) AS hasta
            FROM signals sig JOIN sources s ON s.source_id = sig.source_id
            WHERE 1=1 {legacy} GROUP BY s.name ORDER BY s.name"""))

        st.subheader("TikTok: top hashtags por última lectura de videos")
        fcols = get_table_columns("fragrances")
        fname = next((c for c in ("canonical_name", "display_name", "name") if c in fcols), None)
        join_f = f"LEFT JOIN fragrances f ON f.fragrance_id = u.fragrance_id" if fname else ""
        sel_f = f"f.{fname} AS perfume, " if fname else ""
        df_tt = run_query(f"""
            WITH u AS (
                SELECT DISTINCT ON (sig.fragrance_id, sig.metric)
                       sig.fragrance_id, sig.metric, sig.value,
                       (sig.recorded_at AT TIME ZONE 'America/Bogota')::date AS dia
                FROM signals sig JOIN sources s ON s.source_id = sig.source_id
                WHERE s.name = 'tiktok' AND sig.metric LIKE 'hashtag\\_videos:%'
                ORDER BY sig.fragrance_id, sig.metric, sig.collected_at DESC)
            SELECT {sel_f}u.metric AS hashtag, u.value::bigint AS videos, u.dia
            FROM u {join_f} ORDER BY u.value DESC NULLS LAST LIMIT 25""")
        if df_tt.empty:
            st.info("Aún no hay lecturas `hashtag_videos:*` de TikTok.")
        else:
            mostrar(df_tt)
    else:
        st.warning("No se encontraron las tablas `signals` o `sources`.")

# ---------------------------------------------------------------------------
# TAB 4: Precios
# ---------------------------------------------------------------------------
with tab_precios:
    st.subheader("Frescura de precios guardados por proveedor")
    if table_exists("supplier_prices") and table_exists("suppliers"):
        ts = "recorded_at" if "recorded_at" in sp_cols else "created_at"
        extra_sel = ", sup.supplier_type" if "supplier_type" in sup_cols else ""
        extra_list = ", COUNT(pr.list_price) AS con_precio_tachado" if "list_price" in sp_cols else ""
        try:
            mostrar(run_query(f"""
                SELECT sup.name AS proveedor{extra_sel},
                       COUNT(*) AS filas,
                       COUNT(DISTINCT pr.product_id) AS productos,
                       MIN((pr.{ts} AT TIME ZONE 'America/Bogota')::date) AS desde,
                       MAX((pr.{ts} AT TIME ZONE 'America/Bogota')::date) AS hasta,
                       ((NOW() AT TIME ZONE 'America/Bogota')::date
                         - MAX((pr.{ts} AT TIME ZONE 'America/Bogota')::date)) AS dias_sin_actualizar
                       {extra_list}
                FROM supplier_prices pr JOIN suppliers sup ON sup.supplier_id = pr.supplier_id
                GROUP BY sup.name{extra_sel} ORDER BY hasta DESC NULLS LAST"""))
        except Exception as exc:
            st.error(f"No se pudo consultar los precios: {exc}")
        st.caption("`productos` cuenta presentaciones cruzadas (con `product_id`). Los pendientes no tienen "
                   "precio guardado en esta tabla.")
    else:
        st.warning("No se encontraron las tablas `supplier_prices` o `suppliers`.")

# ---------------------------------------------------------------------------
# TAB 5: Revisión (lo nuevo y lo raro, sin tener que mirar todo)
# ---------------------------------------------------------------------------
with tab_revision:
    st.subheader("Qué revisar sin mirar todas las corridas")
    st.caption("El cruce es mecánico: lo que ya cruzó bien seguirá igual. Aquí solo aparece lo nuevo o lo raro.")
    r1, r2 = st.columns(2)
    dias_rev = r1.slider("Mirar los últimos (días)", 1, 60, 7)
    umbral_pct = r2.slider("Salto de precio a partir de (%)", 5, 100, 30)

    def revisar(titulo, sql, params, vacio):
        st.markdown(f"**{titulo}**")
        try:
            df = run_query(sql, params)
        except Exception as exc:  # una consulta fallida no tumba las demás
            st.error(f"No se pudo consultar: {exc}")
            return
        if df.empty:
            st.success(vacio)
        else:
            st.caption(f"{len(df)} filas")
            mostrar(df)

    if not (table_exists("supplier_products") and table_exists("supplier_prices")):
        st.warning("Faltan las tablas `supplier_products` o `supplier_prices`.")
    else:
        revisar("1. Cruces automáticos nuevos (comprueba que el perfume asignado sea el de la ficha)",
                Q_CRUCES_NUEVOS, (dias_rev,), "Sin cruces automáticos nuevos en la ventana.")
        revisar(f"2. Saltos de precio mayores a {umbral_pct} % entre dos lecturas seguidas",
                Q_SALTOS_PRECIO, (umbral_pct, dias_rev),
                "Sin saltos de precio sospechosos en la ventana.")
        revisar("3. Productos con varias lecturas de precio el mismo día (America/Bogota)",
                Q_LECTURAS_REPETIDAS, (dias_rev,), "Sin lecturas repetidas el mismo día.")
        revisar("4. Cola de pending por proveedor",
                Q_PENDING_ANTIGUEDAD, None, "No hay productos pending.")
        revisar("5. ¿Cada cuánto cambian los precios? (último precio de cada día; necesita varias semanas de datos)",
                Q_CAMBIOS_PRECIO, None, "Aún no hay productos con dos días de lectura.")
        revisar("6. ¿En qué día de la semana se ven los cambios? (el día en que lo detectó la captura, no el día en que la tienda lo cambió)",
                Q_CAMBIOS_DIA_SEMANA, None, "Aún no se ha visto ningún cambio de precio.")
        st.info("Un salto grande casi siempre indica un cruce equivocado, un tamaño mal leído o un cambio real "
                "de precio; ver la ficha del producto antes de decidir. `products` no distingue la concentración: "
                "una versión Extrait cruzada con una EDP del mismo tamaño se vería como un salto fuerte.")

# ---------------------------------------------------------------------------
# TAB 6: Tareas (editable, guardado en datos_privados/tareas.json)
# ---------------------------------------------------------------------------
with tab_tareas:
    tareas.pestana_streamlit()

# ---------------------------------------------------------------------------
# TAB 7: Documentación
# ---------------------------------------------------------------------------
with tab_docs:
    st.subheader("Documentación del proyecto")
    docs = buscar_documentos()
    if not docs:
        st.info("No se encontraron `PENDIENTES.md`, `TABLAS.md` ni `ARQUITECTURA.md`.")
    else:
        elegido = st.selectbox("Documento", list(docs))
        st.caption(f"Archivo: `{docs[elegido]}`")
        st.markdown(docs[elegido].read_text(encoding="utf-8"))
