import time
from trendspy import Trends
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
RUTA_SELECCION = RAIZ / "db" / "seleccion_inicial.txt"
ANCLA = "lociones"


def leer_seleccion(ruta=RUTA_SELECCION):
    alias = []
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        a = linea.strip().lower()
        if a and a not in alias:
            alias.append(a)
    return alias

TAMANO_GRUPO = 4
def armar_grupos(alias, tamano=TAMANO_GRUPO, ancla=ANCLA):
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
                