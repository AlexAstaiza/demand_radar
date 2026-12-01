import time
from trendspy import Trends
from pathlib import Path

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
    tr = Trends()
    ultimo_error = None
    for espera in [0] + esperas:
        if espera:
            print(f"Esperando {espera} s antes de reintentar")
            time.sleep(espera)
        try:
            return tr.interest_over_time(
                terminos, geo=GEO, timeframe=VENTANA, return_raw=raw
            )    
        except Exception as e:
            ultimo_error = e
            print("Fallo:", type(e).__name__, e)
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
