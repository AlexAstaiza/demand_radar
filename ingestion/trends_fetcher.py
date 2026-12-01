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