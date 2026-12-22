"""ingestion/descubrir_hashtags.py

Genera hashtags candidatos desde los alias de nombre (alias_type = 'name'), los consulta
en Apify por lotes y los ordena por videos. NO escribe en la base salvo con --registrar.

Uso:
    python -m ingestion.descubrir_hashtags                   # solo muestra y guarda un CSV
    python -m ingestion.descubrir_hashtags --max 20          # prueba barata
    python -m ingestion.descubrir_hashtags --registrar --min-videos 500
"""
import argparse
import csv
import re
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from core.db import get_conn
from ingestion.tiktok_fetcher import COSTO_ESTIMADO, leer_item, pedir_en_lotes

load_dotenv()
DIR_SALIDA = Path("datos_privados")


def candidatos(cur):
    """{hashtag: fragrance_id} para perfumes que aún no tienen hashtag registrado."""
    cur.execute("SELECT DISTINCT fragrance_id FROM product_aliases WHERE alias_type = 'hashtag'")
    con_hashtag = {r[0] for r in cur.fetchall()}
    cur.execute("SELECT fragrance_id, alias_norm FROM product_aliases WHERE alias_type = 'name' "
                "ORDER BY fragrance_id, alias_norm")
    salida = {}
    for fid, alias in cur.fetchall():
        if fid in con_hashtag:
            continue
        h = re.sub(r"[^a-z0-9]", "", alias.lower())
        if len(h) >= 3:
            salida.setdefault(h, fid)
    return salida


def main(maximo, registrar, min_videos):
    with get_conn() as c:
        cands = candidatos(c.cursor())
    hashtags = sorted(cands)[:maximo] if maximo else sorted(cands)
    print(f"{len(hashtags)} candidatos. Costo estimado: ~${len(hashtags) * COSTO_ESTIMADO:.3f} USD")
    items, errores = pedir_en_lotes(hashtags)
    lecturas = {}
    for item in items:
        r = leer_item(item)
        if r:
            lecturas[r[0]] = (r[1], r[2])
    filas = sorted(((h, cands[h], *lecturas[h]) for h in hashtags if h in lecturas), key=lambda f: -f[3])
    sin = [h for h in hashtags if h not in lecturas]

    DIR_SALIDA.mkdir(exist_ok=True)
    ruta = DIR_SALIDA / f"hashtags_candidatos_{datetime.now():%Y%m%d_%H%M%S}.csv"
    with ruta.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["hashtag", "fragrance_id", "vistas", "videos", "corto"])
        for h, fid, vistas, videos in filas:
            w.writerow([h, fid, int(vistas), int(videos), "si" if len(h) < 6 else ""])
    print(f"\n{'hashtag':32}{'videos':>10}{'vistas':>16}")
    for h, fid, vistas, videos in filas[:40]:
        print(f"{h:32}{int(videos):>10,}{int(vistas):>16,}{'  (corto: revisar)' if len(h) < 6 else ''}")
    print(f"\nCon lectura: {len(filas)} | sin lectura o inexistentes: {len(sin)} | lotes con error: {len(errores)}")
    print("CSV:", ruta)

    if registrar:
        elegidos = [(h, fid) for h, fid, _, videos in filas if videos >= min_videos]
        with get_conn() as c:
            cur = c.cursor()
            for h, fid in elegidos:
                cur.execute("INSERT INTO product_aliases (fragrance_id, alias_norm, alias_type) "
                            "VALUES (%s, %s, 'hashtag') ON CONFLICT DO NOTHING", (fid, "#" + h))
        print(f"Registrados {len(elegidos)} hashtags con al menos {min_videos} videos.")
    else:
        print("No se registró nada. Revisa el CSV y repite con --registrar --min-videos N.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Descubre hashtags de TikTok para tus perfumes")
    p.add_argument("--max", type=int, help="máximo de candidatos a consultar")
    p.add_argument("--registrar", action="store_true", help="inserta los hashtags elegidos")
    p.add_argument("--min-videos", type=int, default=500, help="mínimo de videos para registrar")
    a = p.parse_args()
    main(a.max, a.registrar, a.min_videos)
