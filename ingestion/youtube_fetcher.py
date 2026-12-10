import os
import time
import requests


from datetime import datetime, timedelta, timezone
from core.db import get_conn
from ingestion.trends_fetcher import (
    BOGOTA, RAIZ, buscar_fragrance_ids, buscar_source_id,
    cerrar_corrida, leer_seleccion, medianoche_bogota,
)
from dotenv import load_dotenv
from psycopg2.extras import Json


def ventana_ayer(ahora=None):
    """Devuelve (ayer, desde, hasta): el día de ayer en Bogotá, con las horas en UTC."""
    ahora = ahora or datetime.now(BOGOTA)
    hoy = ahora.astimezone(BOGOTA).date()
    ayer = hoy - timedelta(days=1)
    formato = "%Y-%m-%dT%H:%M:%SZ"
    desde = medianoche_bogota(ayer).astimezone(timezone.utc).strftime(formato)
    hasta = medianoche_bogota(hoy).astimezone(timezone.utc).strftime(formato)
    return ayer, desde, hasta

load_dotenv()
URL = "https://www.googleapis.com/youtube/v3/search"
ESPERAS = [60, 120]   


def pedir_youtube(alias, desde, hasta, esperas=ESPERAS):
    """Busca la frase exacta entre dos fechas y devuelve el JSON."""
    clave = os.getenv("YOUTUBE_API_KEY")
    if not clave:
        raise RuntimeError("No hay YOUTUBE_API_KEY en el .env")
    params = {"part": "snippet", "q": f'"{alias}"', "type": "video",
              "publishedAfter": desde, "publishedBefore": hasta, "maxResults": 50}
    ultimo_error = None
    for espera in [0] + esperas:
        if espera:
            time.sleep(espera)
        try:
            r = requests.get(URL, params=params, timeout=30,
                             headers={"X-Goog-Api-Key": clave})
            if r.status_code >= 500:
                r.raise_for_status()
        except requests.exceptions.RequestException as e:
            ultimo_error = e
            print("Fallo:", type(e).__name__)
            continue
        if not r.ok:
            raise RuntimeError(f"YouTube respondió {r.status_code}: {r.text[:200]}")
        return r.json()
    raise ultimo_error

def guardar_crudo(cur, run_id, source_id, alias, desde, hasta, respuesta):
    """Guarda en raw_payloads lo que se pidió y lo que respondió YouTube."""
    payload = {"alias": alias, "desde": desde, "hasta": hasta,
               "respuesta": respuesta}
    cur.execute(
        "INSERT INTO raw_payloads (run_id, source_id, payload) VALUES (%s, %s, %s)",
        (run_id, source_id, Json(payload)),
    )

METRICA = "posts"
REGION = "GLOBAL"

def insertar_signal(cur, run_id, source_id, fid, recorded_at, valor, collected_at):
    """Guarda el conteo del día si es nuevo o cambió. Devuelve 1 si insertó, 0 si no."""
    cur.execute(
        "SELECT value FROM signals WHERE fragrance_id=%s AND source_id=%s "
        "AND region_code=%s AND metric=%s AND recorded_at=%s "
        "ORDER BY collected_at DESC LIMIT 1",
        (fid, source_id, REGION, METRICA, recorded_at),
    )
    previo = cur.fetchone()
    if previo is not None and float(previo[0]) == valor:
        return 0
    cur.execute(
        "INSERT INTO signals (fragrance_id, source_id, region_code, metric, "
        "value, recorded_at, collected_at, is_backfill, run_id) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) "
        "ON CONFLICT (fragrance_id, source_id, region_code, metric, "
        "recorded_at, collected_at) DO NOTHING",
        (fid, source_id, REGION, METRICA, valor, recorded_at,
         collected_at, False, run_id),
    )
    return cur.rowcount

RUTA_YOUTUBE = RAIZ / "db" / "seleccion_youtube.txt"
PAUSA = 1.0


def main(max_perfumes=None):
    with get_conn() as c:
        cur = c.cursor()
        sid = buscar_source_id(cur, "youtube")
        alias = leer_seleccion(RUTA_YOUTUBE)
        ids = buscar_fragrance_ids(cur, alias)
        cur.execute(
            "INSERT INTO scrape_runs (source_id) VALUES (%s) RETURNING run_id", (sid,)
        )
        run_id = cur.fetchone()[0]
    faltan = [a for a in alias if a not in ids]
    lista = [a for a in alias if a in ids]
    if max_perfumes:
        lista = lista[:max_perfumes]
    ayer, desde, hasta = ventana_ayer()
    recorded_at = medianoche_bogota(ayer)
    print(f"Corrida {run_id}: {len(lista)} perfumes, día {ayer}, "
          f"alias sin base: {len(faltan)}")
    insertadas, fallos, error_codigo = 0, [], None
    try:
        for i, a in enumerate(lista, 1):
            try:
                respuesta = pedir_youtube(a, desde, hasta)
                collected_at = datetime.now(timezone.utc)
                valor = float(len(respuesta.get("items", [])))
                with get_conn() as c:
                    cur = c.cursor()
                    guardar_crudo(cur, run_id, sid, a, desde, hasta, respuesta)
                    n = insertar_signal(cur, run_id, sid, ids[a],
                                        recorded_at, valor, collected_at)
                insertadas += n
                print(f"{i}/{len(lista)} {a}: {int(valor)} videos, nuevas: {n}")
            except requests.exceptions.RequestException as e:
                fallos.append(f"{a}: {type(e).__name__}")
                print("  FALLO", a, "-", type(e).__name__)
            time.sleep(PAUSA)
    except Exception as e:
        error_codigo = f"{type(e).__name__}: {str(e)[:200]}"
        raise
    finally:
        estado = cerrar_corrida(
            run_id, insertadas, len(lista), fallos, faltan, error_codigo
        )
        print(f"Corrida {run_id} terminada: {estado}, filas nuevas: {insertadas}")


if __name__ == "__main__":
    main()

