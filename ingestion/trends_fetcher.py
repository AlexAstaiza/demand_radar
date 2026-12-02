import time
import requests
from trendspy import Trends
from pathlib import Path
from core.db import get_conn
from trendspy.converter import TrendsDataConverter

RAIZ = Path(__file__).resolve().parent.parent
RUTA_SELECCION = RAIZ / "db" / "seleccion_inicial.txt"


def leer_seleccion(ruta=RUTA_SELECCION):
    alias = []
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        a = linea.strip().lower()
        if a and a not in alias:
            alias.append(a)
    return alias

TAMANO_GRUPO = 4
def armar_grupos(alias, ancla, tamano=TAMANO_GRUPO):
    grupos = []
    for i in range(0, len(alias), tamano):
        bloque = alias[i:i + tamano]
        grupos.append(bloque+[ancla])
    return grupos

GEO = "CO"
VENTANA = "today 3-m"
ESPERAS_REINTENTO = [60, 120, 240]

def pedir_trends(terminos, raw=False, esperas=ESPERAS_REINTENTO):
    tr = Trends(request_delay=2.0)
    ultimo_error = None
    for espera in [0] + esperas:
        if espera:
            print(f"Esperando {espera} s antes de reintentar")
            time.sleep(espera)
        try:
            return tr.interest_over_time(
                terminos, geo=GEO, timeframe=VENTANA, return_raw=raw
            )    
        except requests.exceptions.RequestException as e:
            ultimo_error = e
            print("Fallo:", type(e).__name__, str(e)[:80])
    raise ultimo_error
                

from psycopg2.extras import Json


def buscar_source_id(cur, nombre="google_trends"):
    cur.execute("SELECT source_id FROM sources WHERE name = %s", (nombre,))
    fila = cur.fetchone()
    if fila is None:
        raise RuntimeError(f"No existe la fuente {nombre} en sources")
    return fila[0]


def guardar_crudo(cur, run_id, source_id, terminos, ancla, crudo):
    payload = {
        "terminos": terminos,
        "ancla": ancla,
        "geo": GEO,
        "ventana": VENTANA,
        "respuesta": crudo,
    }
    cur.execute(
        "INSERT INTO raw_payloads (run_id, source_id, payload) "
        "VALUES (%s, %s, %s) RETURNING payload_id",
        (run_id, source_id, Json(payload)),
    )
    return cur.fetchone()[0]


import math


def validar_fila(valor, parcial):
    """Devuelve None si la fila sirve, o el motivo por el que se descarta."""
    if parcial:
        return "parcial"
    if valor is None:
        return "nulo"
    try:
        v = float(valor)
    except (TypeError, ValueError):
        return "no numerico"
    if math.isnan(v):
        return "nulo"
    if v < 0 or v > 100:
        return "fuera de rango"
    return None


def leer_ancla(cur, nombre="google_trends"):
    cur.execute(
        "SELECT config->>'anchor_term' FROM sources WHERE name = %s", (nombre,)
    )
    fila = cur.fetchone()
    if fila is None or not fila[0]:
        raise RuntimeError("sources.config no tiene anchor_term")
    return fila[0]


from datetime import datetime, timezone
from zoneinfo import ZoneInfo

BOGOTA = ZoneInfo("America/Bogota")
METRICA = "interest"
REGION = "CO"


def buscar_fragrance_ids(cur, alias):
    cur.execute(
        "SELECT alias_norm, fragrance_id FROM product_aliases "
        "WHERE alias_norm = ANY(%s)", (list(alias),)
    )
    return dict(cur.fetchall())


def medianoche_bogota(fecha):
    return datetime(fecha.year, fecha.month, fecha.day, tzinfo=BOGOTA)


def insertar_signals(cur, run_id, source_id, df, ids, collected_at):
    """Devuelve (filas_insertadas, descartes_por_motivo)."""
    insertadas = 0
    descartes = {}
    parciales = df["isPartial"] if "isPartial" in df.columns else [False] * len(df)
    for alias, fid in ids.items():
        if alias not in df.columns:
            continue
        base = (fid, source_id, REGION, METRICA)
        cur.execute(
            "SELECT EXISTS (SELECT 1 FROM signals WHERE fragrance_id=%s "
            "AND source_id=%s AND region_code=%s AND metric=%s)", base
        )
        es_backfill = not cur.fetchone()[0]
        filas = []
        for (fecha, valor), parcial in zip(df[alias].items(), parciales):
            motivo = validar_fila(valor, bool(parcial))
            if motivo:
                descartes[motivo] = descartes.get(motivo, 0) + 1
                continue
            filas.append((medianoche_bogota(fecha), float(valor)))
        if not filas:
            continue
        cur.execute(
            "SELECT DISTINCT ON (recorded_at) recorded_at, value FROM signals "
            "WHERE fragrance_id=%s AND source_id=%s AND region_code=%s "
            "AND metric=%s AND recorded_at = ANY(%s) "
            "ORDER BY recorded_at, collected_at DESC",
            base + ([r for r, _ in filas],),
        )
        previos = {r: float(v) for r, v in cur.fetchall()}
        for recorded_at, valor in filas:
            if recorded_at in previos and previos[recorded_at] == valor:
                continue
            cur.execute(
                "INSERT INTO signals (fragrance_id, source_id, region_code, metric, "
                "value, recorded_at, collected_at, is_backfill, run_id) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (fragrance_id, source_id, region_code, metric, "
                "recorded_at, collected_at) DO NOTHING",
                (fid, source_id, REGION, METRICA, valor, recorded_at,
                 collected_at, es_backfill, run_id),
            )
            insertadas += cur.rowcount
    return insertadas, descartes

PAUSA_ENTRE_GRUPOS = 60


def cerrar_corrida(run_id, insertadas, grupos_total, fallos, faltan, error_codigo):
    if error_codigo:
        estado = "failed"
    elif grupos_total and len(fallos) == grupos_total:
        estado = "failed"
    elif fallos or faltan:
        estado = "partial"
    else:
        estado = "ok"
    notas = list(fallos)
    if faltan:
        notas.append("alias sin fragrance_id: " + ", ".join(faltan))
    if error_codigo:
        notas.append(error_codigo)
    with get_conn() as c:
        c.cursor().execute(
            "UPDATE scrape_runs SET finished_at = NOW(), status = %s, "
            "rows_inserted = %s, error = %s WHERE run_id = %s",
            (estado, insertadas, "; ".join(notas) or None, run_id),
        )
    return estado


def main(max_grupos=None):
    with get_conn() as c:
        cur = c.cursor()
        sid = buscar_source_id(cur)
        ancla = leer_ancla(cur)
        alias = leer_seleccion()
        ids = buscar_fragrance_ids(cur, alias)
        cur.execute(
            "INSERT INTO scrape_runs (source_id) VALUES (%s) RETURNING run_id", (sid,)
        )
        run_id = cur.fetchone()[0]
    faltan = [a for a in alias if a not in ids]
    grupos = armar_grupos([a for a in alias if a in ids], ancla)
    if max_grupos:
        grupos = grupos[:max_grupos]
    print(f"Corrida {run_id}: {len(grupos)} grupos, ancla={ancla}, "
          f"alias sin base: {len(faltan)}")
    insertadas, fallos, error_codigo = 0, [], None
    try:
        for i, g in enumerate(grupos, 1):
            print(f"Grupo {i}/{len(grupos)}: {g[:-1]}")
            try:
                token, data = pedir_trends(g, raw=True)
                descargado = datetime.now(timezone.utc)
                df = TrendsDataConverter.interest_over_time(data, keywords=g)
                with get_conn() as c:
                    cur = c.cursor()
                    guardar_crudo(cur, run_id, sid, g, ancla, (token, data))
                    n, d = insertar_signals(cur, run_id, sid, df, ids, descargado)
                insertadas += n
                print("  insertadas:", n, "descartes:", d)
            except requests.exceptions.RequestException as e:
                fallos.append(f"grupo {i}: {type(e).__name__}")
                print("  FALLO del grupo", i, "-", type(e).__name__)
            if i < len(grupos):
                time.sleep(PAUSA_ENTRE_GRUPOS)
    except Exception as e:
        error_codigo = f"{type(e).__name__}: {str(e)[:200]}"
        raise
    finally:
        estado = cerrar_corrida(
            run_id, insertadas, len(grupos), fallos, faltan, error_codigo
        )
        print(f"Corrida {run_id} terminada: {estado}, filas nuevas: {insertadas}")


if __name__ == "__main__":
    main()