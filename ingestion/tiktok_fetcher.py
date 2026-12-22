"""ingestion/tiktok_fetcher.py

Mide las vistas y los videos TOTALES de los hashtags de cada perfume (actor de Apify
neverempty/tiktok-hashtag-stats-scraper) y los guarda en `signals`, fuente 'tiktok'.

Qué guarda (región GLOBAL, porque el hashtag no distingue país):
  - hashtag_views:<hashtag>   vistas acumuladas de ese hashtag
  - hashtag_videos:<hashtag>  videos acumulados de ese hashtag
Un perfume puede tener varios hashtags; cada uno es su propia serie (no se suman).
Son TOTALES: el crecimiento se calcula después restando un día de otro (build_features).
Los hashtags viven en product_aliases con alias_type = 'hashtag' y alias_norm = '#lattafayara'.

Uso:
    python -m ingestion.tiktok_fetcher --probar lattafayara     # prueba SIN tocar la base
    python -m ingestion.tiktok_fetcher                          # corrida real
    python -m ingestion.tiktok_fetcher --max 3                  # solo 3 perfumes
    python -m ingestion.tiktok_fetcher --modo diario --top 40   # los 40 de mayor actividad
    python -m ingestion.tiktok_fetcher --modo todos             # todos (semanal)
"""
import argparse
import json
import math
import os
import time
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv
from psycopg2.extras import Json

from core.db import get_conn
from ingestion.trends_fetcher import BOGOTA, buscar_source_id, cerrar_corrida, medianoche_bogota

load_dotenv()

ACTOR = "neverempty~tiktok-hashtag-stats-scraper"
URL = f"https://api.apify.com/v2/acts/{ACTOR}/run-sync-get-dataset-items"
CAMPO_ENTRADA = "hashtags"
CAMPOS_NOMBRE = ("hashtag", "hashtagName", "name", "challengeName", "input")
CAMPOS_VISTAS = ("viewCount", "views", "view_count", "totalViews")
CAMPOS_VIDEOS = ("videoCount", "videos", "video_count", "postCount", "totalVideos")
REGION = "GLOBAL"
PREFIJO_VISTAS = "hashtag_views:"
PREFIJO_VIDEOS = "hashtag_videos:"
COSTO_MAX_USD = 0.05
TAM_LOTE = 25
COSTO_ESTIMADO = 0.001
ESPERAS = [30, 60]
CAIDA_SOSPECHOSA = 0.5


def pedir_apify(hashtags, esperas=ESPERAS):
    token = os.getenv("APIFY_TOKEN")
    if not token:
        raise RuntimeError("No hay APIFY_TOKEN en el .env")
    ultimo_error = None
    for espera in [0] + esperas:
        if espera:
            time.sleep(espera)
        try:
            r = requests.post(
                URL,
                params={"maxTotalChargeUsd": COSTO_MAX_USD, "timeout": 300},
                headers={"Authorization": f"Bearer {token}"},
                json={CAMPO_ENTRADA: list(hashtags)},
                timeout=330,
            )
            if r.status_code >= 500 or r.status_code == 429:
                r.raise_for_status()
        except requests.exceptions.RequestException as e:
            ultimo_error = e
            print("Fallo:", type(e).__name__)
            continue
        if not r.ok:
            raise RuntimeError(f"Apify respondió {r.status_code}: {r.text[:200]}")
        datos = r.json()
        if not isinstance(datos, list):
            raise RuntimeError(f"Respuesta inesperada de Apify: {str(datos)[:200]}")
        return datos
    raise ultimo_error


def _primero(item, nombres):
    for n in nombres:
        if item.get(n) is not None:
            return item[n]
    return None


def _numero(valor):
    try:
        v = float(str(valor).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) and v >= 0 else None


def pedir_en_lotes(hashtags, tam=TAM_LOTE):
    filas, errores = [], []
    for i in range(0, len(hashtags), tam):
        lote = hashtags[i:i + tam]
        print(f"  Lote {i // tam + 1}/{-(-len(hashtags) // tam)}: {len(lote)} hashtags...", flush=True)
        try:
            filas.extend(pedir_apify(lote))
        except Exception as e:
            errores.append(f"lote {i // tam + 1} ({len(lote)} hashtags): {type(e).__name__}: {str(e)[:120]}")
            print("  Falló el lote", i // tam + 1, "-", errores[-1])
    return filas, errores


def elegir_perfumes(cur, sid, mapa, modo, top):
    perfumes = list(mapa.items())
    if modo != "diario":
        return perfumes
    cur.execute(
        "SELECT DISTINCT ON (fragrance_id, metric) fragrance_id, value FROM signals WHERE source_id=%s AND region_code=%s AND metric LIKE %s ORDER BY fragrance_id, metric, collected_at DESC",
        (sid, REGION, PREFIJO_VIDEOS + "%"))
    videos = {}
    for fid, v in cur.fetchall():
        videos[fid] = videos.get(fid, 0.0) + float(v)
    perfumes.sort(key=lambda p: (p[0] in videos, -videos.get(p[0], 0)))
    return perfumes[:top]


def leer_item(item):
    if not isinstance(item, dict) or item.get("error"):
        return None
    if item.get("status") not in (None, "ok") or item.get("hashtagMatchesInput") is False:
        return None
    nombre = _primero(item, CAMPOS_NOMBRE)
    vistas = _numero(_primero(item, CAMPOS_VISTAS))
    videos = _numero(_primero(item, CAMPOS_VIDEOS))
    if not nombre or vistas is None or videos is None:
        return None
    return str(nombre).strip().lstrip("#").lower(), vistas, videos


def leer_hashtags(cur):
    cur.execute(
        "SELECT alias_norm, fragrance_id FROM product_aliases WHERE alias_type = 'hashtag' ORDER BY fragrance_id, alias_norm")
    mapa = {}
    for alias, fid in cur.fetchall():
        h = alias.strip().lstrip("#").lower()
        if h:
            mapa.setdefault(fid, []).append(h)
    return mapa


def guardar_crudo(cur, run_id, source_id, hashtags, items):
    cur.execute(
        "INSERT INTO raw_payloads (run_id, source_id, url, payload) VALUES (%s,%s,%s,%s)",
        (run_id, source_id, URL, Json({"hashtags": hashtags, "items": items})))


def insertar_signal(cur, run_id, sid, fid, metrica, recorded_at, valor, collected_at, raw_ref):
    cur.execute(
        "SELECT value, recorded_at FROM signals WHERE fragrance_id=%s AND source_id=%s AND region_code=%s AND metric=%s ORDER BY collected_at DESC LIMIT 1",
        (fid, sid, REGION, metrica))
    ultimo = cur.fetchone()
    if ultimo is not None and float(ultimo[0]) > 0 and valor < CAIDA_SOSPECHOSA * float(ultimo[0]):
        return 0, 1
    cur.execute(
        "SELECT value FROM signals WHERE fragrance_id=%s AND source_id=%s AND region_code=%s AND metric=%s AND recorded_at=%s ORDER BY collected_at DESC LIMIT 1",
        (fid, sid, REGION, metrica, recorded_at))
    previo = cur.fetchone()
    if previo is not None and float(previo[0]) == valor:
        return 0, 0
    cur.execute(
        "INSERT INTO signals (fragrance_id, source_id, region_code, metric, value, recorded_at, collected_at, is_backfill, raw_ref, run_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (fragrance_id, source_id, region_code, metric, recorded_at, collected_at) DO NOTHING",
        (fid, sid, REGION, metrica, valor, recorded_at, collected_at, False, raw_ref, run_id))
    return cur.rowcount, 0


def main(max_perfumes=None, modo="todos", top=40):
    with get_conn() as c:
        cur = c.cursor()
        sid = buscar_source_id(cur, "tiktok")
        mapa = leer_hashtags(cur)
        perfumes = elegir_perfumes(cur, sid, mapa, modo, top)
        cur.execute("INSERT INTO scrape_runs (source_id) VALUES (%s) RETURNING run_id", (sid,))
        run_id = cur.fetchone()[0]
    if max_perfumes:
        perfumes = perfumes[:max_perfumes]
    hashtags = sorted({h for _, hs in perfumes for h in hs})
    hoy = datetime.now(BOGOTA).date()
    recorded_at = medianoche_bogota(hoy)
    print(f"Corrida {run_id} ({modo}): {len(perfumes)} perfumes, {len(hashtags)} hashtags, día {hoy}")
    print(f"Costo estimado: ~${len(hashtags) * COSTO_ESTIMADO:.3f} USD")
    insertadas, descartes, fallos, error_codigo = 0, 0, [], None
    try:
        if not perfumes:
            raise RuntimeError("No hay hashtags en product_aliases (alias_type = 'hashtag')")
        items, errores_lote = pedir_en_lotes(hashtags)
        fallos.extend(errores_lote)
        if not items and errores_lote:
            raise RuntimeError("Todos los lotes fallaron: " + errores_lote[0])
        collected_at = datetime.now(timezone.utc)
        lecturas = {}
        for item in items:
            r = leer_item(item)
            if r:
                lecturas[r[0]] = (r[1], r[2])
        if not lecturas:
            claves = sorted(items[0].keys()) if items and isinstance(items[0], dict) else []
            raise RuntimeError(f"Ninguna fila reconocible. Campos recibidos: {claves}")
        with get_conn() as c:
            guardar_crudo(c.cursor(), run_id, sid, hashtags, items)
        for fid, hs in perfumes:
            leidos = [h for h in hs if h in lecturas]
            faltan = [h for h in hs if h not in lecturas]
            if faltan:
                fallos.append(f"perfume {fid}: sin lectura de {', '.join(faltan)}")
            d_perfume = 0
            with get_conn() as c:
                cur = c.cursor()
                for h in leidos:
                    for prefijo, valor in ((PREFIJO_VISTAS, lecturas[h][0]), (PREFIJO_VIDEOS, lecturas[h][1])):
                        n, d = insertar_signal(cur, run_id, sid, fid, prefijo + h,
                                               recorded_at, valor, collected_at, h)
                        insertadas += n
                        d_perfume += d
            descartes += d_perfume
            marca = "  <- DESCARTADO (caída sospechosa)" if d_perfume else ""
            detalle = ", ".join(f"#{h}: {int(lecturas[h][0]):,} vistas / {int(lecturas[h][1]):,} videos" for h in leidos)
            print(f"  perfume {fid}: {detalle or 'sin lecturas'}{marca}")
        if descartes:
            fallos.append(f"{descartes} lecturas descartadas por caída sospechosa")
    except Exception as e:
        error_codigo = f"{type(e).__name__}: {str(e)[:200]}"
        raise
    finally:
        estado = cerrar_corrida(run_id, insertadas, len(perfumes), fallos, [], error_codigo)
        print(f"Corrida {run_id} terminada: {estado}, filas nuevas: {insertadas}")


def probar(hashtags):
    items = pedir_apify([h.strip().lstrip("#").lower() for h in hashtags])
    print(json.dumps(items, ensure_ascii=False, indent=2)[:4000])
    print("\nLo que el recolector entiende:")
    for item in items:
        print(" ", leer_item(item) or ("NO RECONOCIDA", sorted(item.keys()) if isinstance(item, dict) else item))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Hashtags de TikTok -> signals")
    p.add_argument("--probar", nargs="+", metavar="HASHTAG", help="prueba el actor sin tocar la base")
    p.add_argument("--max", type=int, help="máximo de perfumes")
    p.add_argument("--modo", choices=("todos", "diario"), default="todos",
                   help="todos = todos los perfumes; diario = los --top de mayor actividad")
    p.add_argument("--top", type=int, default=40, help="cuántos perfumes en modo diario")
    a = p.parse_args()
    probar(a.probar) if a.probar else main(a.max, a.modo, a.top)
