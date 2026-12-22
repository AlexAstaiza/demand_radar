"""
scripts/tareas.py — lista de tareas de demand_radar con prioridad y estado.

Se guarda en datos_privados/tareas.json (no en la base ni en git). Se edita desde el
dashboard (pestaña "Tareas") o por terminal:

    python scripts/tareas.py sembrar             # crea la lista inicial (solo la primera vez)
    python scripts/tareas.py top                 # las 5 siguientes
    python scripts/tareas.py listar [--estado pendiente] [--area TikTok]
    python scripts/tareas.py estado 12 hecho     # pendiente | en curso | hecho
    python scripts/tareas.py prioridad 12 1
    python scripts/tareas.py agregar "Título" -p 2 -a TikTok -e S -n "notas"
    python scripts/tareas.py lote <<'EOF'        # agrega tareas nuevas desde un bloque JSON (no duplica)
    [{"clave": "algo_unico", "titulo": "...", "prioridad": 2, "area": "TikTok", "esfuerzo": "S", "notas": ""}]
    EOF

Prioridad: 1 = esta semana (riesgo o bloquea), 2 = próximas semanas, 3 = más adelante.
Esfuerzo:  S = menos de una hora, M = una sesión, L = varias sesiones.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

RUTA = Path(os.getenv("DEMAND_RADAR_TAREAS")
            or Path(__file__).resolve().parent.parent / "datos_privados" / "tareas.json")
TZ = ZoneInfo("America/Bogota")
ESTADOS = ("pendiente", "en curso", "hecho")
PRIORIDADES = (1, 2, 3)
ESFUERZOS = ("S", "M", "L")
CAMPOS_EDITABLES = ("titulo", "area", "prioridad", "esfuerzo", "estado", "notas", "solucion")


def hoy() -> str:
    return datetime.now(TZ).date().isoformat()


# ----------------------------------------------------------------------------- almacenamiento
def cargar() -> list[dict]:
    if not RUTA.exists():
        return []
    try:
        return [{"solucion": "", **t} for t in json.loads(RUTA.read_text(encoding="utf-8"))]
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{RUTA} está dañado ({exc}). La copia anterior es {RUTA}.bak") from exc


def guardar(tareas: list[dict]) -> None:
    RUTA.parent.mkdir(parents=True, exist_ok=True)
    if RUTA.exists():
        shutil.copy2(RUTA, str(RUTA) + ".bak")
    tmp = RUTA.with_suffix(".tmp")
    tmp.write_text(json.dumps(tareas, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, RUTA)
    copiar_a_bd(tareas)


def copiar_a_bd(tareas: list[dict]) -> None:
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from dotenv import load_dotenv
        load_dotenv(Path(__file__).resolve().parent.parent / ".env")
        from core.db import get_conn
        campos = ["id", "clave", "titulo", "area", "prioridad", "esfuerzo", "estado",
                  "notas", "solucion", "creada", "actualizada", "hecha"]
        with get_conn() as c:
            cur = c.cursor()
            cur.execute("""CREATE TABLE IF NOT EXISTS tareas (id int, clave text PRIMARY KEY,
                titulo text, area text, prioridad int, esfuerzo text, estado text, notas text,
                solucion text, creada date, actualizada date, hecha date)""")
            sql = ("INSERT INTO tareas (" + ", ".join(campos) + ") VALUES (" + ", ".join(["%s"] * len(campos))
                   + ") ON CONFLICT (clave) DO UPDATE SET "
                   + ", ".join(f"{k} = EXCLUDED.{k}" for k in campos if k != "clave"))
            for t in tareas:
                cur.execute(sql, [t.get(k) if t.get(k) != "" else None for k in campos])
            c.commit()
        print(f"Copiadas {len(tareas)} tareas a la base")
    except Exception as exc:
        print(f"AVISO: no se copió a la base: {exc}")


def _texto(v) -> str:
    return "" if v is None or (isinstance(v, float) and v != v) else str(v).strip()


def ordenar(tareas: list[dict]) -> list[dict]:
    return sorted(tareas, key=lambda t: (int(t["prioridad"]), ESFUERZOS.index(t["esfuerzo"]), int(t["id"])))


# ----------------------------------------------------------------------------- operaciones
def agregar(titulo: str, *, clave: str = "", prioridad: int = 2, area: str = "General",
            esfuerzo: str = "M", notas: str = "", estado: str = "pendiente", hecha: str = "",
            tareas: list[dict] | None = None, guardar_ya: bool = True) -> bool:
    """Agrega una tarea. Si ya existe la misma `clave`, no hace nada y devuelve False."""
    lista = cargar() if tareas is None else tareas
    titulo = _texto(titulo)
    if not titulo:
        raise ValueError("La tarea necesita un título")
    prioridad, esfuerzo, estado = int(prioridad), _texto(esfuerzo).upper() or "M", _texto(estado) or "pendiente"
    if prioridad not in PRIORIDADES or esfuerzo not in ESFUERZOS or estado not in ESTADOS:
        raise ValueError(f"Valores no válidos: prioridad={prioridad}, esfuerzo={esfuerzo}, estado={estado}")
    clave = _texto(clave) or re.sub(r"[^a-z0-9]+", "_", titulo.lower())[:40].strip("_") + "_" + hoy().replace("-", "")
    if any(t["clave"] == clave for t in lista_o(lista)):
        return False
    nuevo_id = max((int(t["id"]) for t in lista), default=0) + 1
    lista.append({
        "id": nuevo_id, "clave": clave, "titulo": titulo, "area": _texto(area) or "General",
        "prioridad": prioridad, "esfuerzo": esfuerzo, "estado": estado, "notas": _texto(notas),
        "creada": hoy(), "actualizada": hoy(), "hecha": (hecha or hoy()) if estado == "hecho" else "",
    })
    if tareas is None and guardar_ya:
        guardar(lista)
    return True


def lista_o(lista):  # pequeña ayuda de legibilidad
    return lista


def aplicar_cambios(cambios: list[dict]) -> int:
    """Aplica ediciones hechas en una tabla (cada fila lleva su `id`). Devuelve cuántas tareas cambiaron."""
    lista = cargar()
    por_id = {int(t["id"]): t for t in lista}
    cambiadas = 0
    for fila in cambios:
        t = por_id.get(int(fila["id"]))
        if not t:
            continue
        antes = dict(t)
        for campo in CAMPOS_EDITABLES:
            if campo not in fila:
                continue
            valor = _texto(fila[campo])
            if campo == "prioridad":
                valor = int(float(valor)) if valor else t["prioridad"]
                if valor not in PRIORIDADES:
                    continue
            elif campo == "esfuerzo":
                valor = valor.upper()
                if valor not in ESFUERZOS:
                    continue
            elif campo == "estado" and valor not in ESTADOS:
                continue
            elif campo == "titulo" and not valor:
                continue
            t[campo] = valor
        if t != antes:
            t["actualizada"] = hoy()
            if t["estado"] == "hecho" and antes["estado"] != "hecho":
                t["hecha"] = hoy()
            elif t["estado"] != "hecho":
                t["hecha"] = ""
            cambiadas += 1
    if cambiadas:
        guardar(lista)
    return cambiadas


def cambiar(id_: int, *, estado: str | None = None, prioridad: int | None = None) -> bool:
    fila = {"id": id_}
    if estado is not None:
        fila["estado"] = estado
    if prioridad is not None:
        fila["prioridad"] = prioridad
    return aplicar_cambios([fila]) > 0


def agregar_lote(items: list[dict]) -> tuple[int, int]:
    """Agrega las tareas nuevas de un bloque JSON. Devuelve (agregadas, ya existían)."""
    lista = cargar()
    nuevas = repetidas = 0
    for it in items:
        ok = agregar(it["titulo"], clave=it.get("clave", ""), prioridad=it.get("prioridad", 2),
                     area=it.get("area", "General"), esfuerzo=it.get("esfuerzo", "M"),
                     notas=it.get("notas", ""), estado=it.get("estado", "pendiente"),
                     hecha=it.get("hecha", ""), tareas=lista)
        nuevas += ok
        repetidas += not ok
    if nuevas:
        guardar(lista)
    return nuevas, repetidas


# ----------------------------------------------------------------------------- lista inicial
# (clave, prioridad, área, esfuerzo, estado, título, notas, fecha_hecha)
SEMILLA = [
    # ---- Prioridad 1: esta semana
    ("riviera_terminos", 1, "Legal", "S", "pendiente", "Leer los términos de uso de La Riviera",
     "Las páginas /policies/ dan 404; buscarlos en el pie del sitio. Decide si se sigue con la captura diaria.", ""),
    ("fc_sin_precios", 1, "Tiendas", "S", "pendiente", "Investigar por qué Fragancias Colombia no guarda precios desde el 14-dic",
     "Las corridas salen ok (32 en 14 días), pero su último precio es del 14-dic; Disfragancias y La Riviera llegan hasta el 19. Puede ser un fallo silencioso o que no hubo cambios: revisar scrape_runs.rows_inserted por día y raw_payloads.", ""),
    ("ventas_propias", 1, "Negocio", "S", "pendiente", "Empezar a anotar tus ventas por perfume (hoja simple)",
     "Sin ventas propias no se puede comprobar si las señales sirven para decidir qué comprar, y el pasado no se recupera.", ""),
    ("revisar_fuentes", 1, "Datos y calidad", "S", "pendiente", "Revisar con Claude la calidad de Trends, YouTube y tiendas (capturas de Cobertura, Salud y Revisión)",
     "Hasta ahora solo se vio el inventario; faltan las series y los cruces de las tiendas.", ""),
    ("build_features_min", 1, "Modelo", "M", "pendiente", "Escribir un build_features.py mínimo, empezando por Trends",
     "Trends tiene 49 perfumes y 109 días: ya alcanza para una primera regla de tendencia. Luego YouTube (11 días) y TikTok: leer hashtag_views:<hashtag>, sumar cambios por hashtag, usar horas reales de collected_at, ignorar *_total y usar AT TIME ZONE 'America/Bogota'.", ""),
    # ---- Prioridad 2: próximas semanas
    ("tiendas_alias_bd", 2, "Tiendas", "M", "pendiente", "Que las tiendas Shopify también lean los alias desde la base",
     "Hoy solo La Riviera lo hace (cargar_alias_catalogo). Disfragancias tiene 3.559 pending y 36 cruces; Fragancias Colombia, 743 pending. Hay que ver wholesaler_scraper.py para replicar el cambio.", ""),
    ("triage_pending", 2, "Tiendas", "M", "pendiente", "Ordenar la cola de pending (4.359) antes de revisarla a mano",
     "3.559 son de Disfragancias, muchos decants. Priorizar por marcas o perfumes de interés; match_status admite 'ignored' para sets, aceites y similares.", ""),
    ("lote_perfumes_1", 2, "Catálogo", "M", "pendiente", "Agregar un primer lote (~20) de perfumes nuevos desde La Riviera",
     "Elegirlos con TikTok como filtro. Un alias mal escrito se multiplica con cada perfume nuevo. Concentración (EDT, EDP, parfum, extrait, cologne, other) y subcategoría (arab, designer, niche, clone) tienen valores permitidos.", ""),
    ("filtro_tiktok_riviera", 2, "TikTok", "S", "pendiente", "Consultar en TikTok los hashtags de las fichas sin cruce de La Riviera y ordenarlas por videos",
     "Variante de descubrir_hashtags.py que parte de los nombres de La Riviera; cuesta unos $0,05.", ""),
    ("form_agregar_perfumes", 2, "Dashboard", "L", "pendiente", "Formulario en Pending para agregar perfumes desde el dashboard",
     "Tablas: fragrances (brand, fragrance_name y concentration obligatorios), products (presentation_type, size_ml), product_aliases (alias_norm único). Requiere conexión de escritura aparte, confirmación y registro de cambios. El alias se calcula con la función del scraper; los títulos de La Riviera vienen en dos formatos.", ""),
    ("politica_hashtags", 2, "TikTok", "S", "pendiente", "Decidir la política de hashtags (uno o varios por perfume)",
     "Khamrah ya tiene dos series separadas. Los genéricos (#khamrah, #yara) recogen más conversación pero pueden mezclar temas. Probar variantes con --probar.", ""),
    ("segundo_descubrimiento", 2, "TikTok", "S", "pendiente", "Segundo descubrimiento de hashtags para ampliar cobertura (hoy 30 de 137 perfumes)",
     "Probar marca antes o después, sin marca y variantes de ortografía. --registrar vuelve a consultar todo: conviene reutilizar el CSV.", ""),
    ("rotacion_trends", 2, "Trends y YouTube", "M", "pendiente", "Rotación Top-N en Trends: ~40 perfumes a diario y el resto en 7 días",
     "Con 137 perfumes serían 35 consultas al día; con rotación, unas 14. Medir antes cuántos grupos fallan por 429 tras los reintentos. Hay que ver trends_fetcher.py (líneas 1-45 y 190-260).", ""),
    ("cerrar_eval_trendspy", 2, "Trends y YouTube", "S", "pendiente", "Cerrar la evaluación de trendspy como fuente de Trends",
     "En evaluación desde el 2-dic. Definir el criterio (por ejemplo, cuántos grupos fallan por semana) y decidir si se sigue o se prueba otra fuente.", ""),
    ("costo_apify", 2, "TikTok", "S", "pendiente", "Comparar el costo real de Apify con la estimación de $0,001 por hashtag",
     "Ver Usage en la consola de Apify después de unas corridas.", ""),
    ("precios_repetidos", 2, "Datos y calidad", "S", "pendiente", "Decidir cómo guardar los precios repetidos (hoy una fila por corrida)",
     "Dataset del modelo: un precio por producto, tienda y día. La Riviera tiene 27 filas en 7 productos. La pestaña Revisión muestra los productos con varias lecturas el mismo día.", ""),
    ("salud_diaria", 2, "Operación", "M", "pendiente", "Aviso automático cuando una corrida falle", "Hoy hay que mirar scrape_runs o la pestaña Salud.", ""),
    ("cron_a_systemd", 2, "Operación", "S", "pendiente", "Pasar las tareas de cron a temporizadores de systemd con Persistent=true",
     "Recupera corridas perdidas al encender el PC; ya funciona con TikTok (la corrida 60 salió a las 12:51).", ""),
    ("una_corrida_tiendas", 2, "Operación", "S", "pendiente", "Dejar una sola corrida diaria de las tiendas (revisar crontab -l)",
     "Hay 32 corridas de tiendas en 14 días, más de 2 por día.", ""),
    ("nube", 2, "Operación", "L", "pendiente", "Capturas en la nube o en un equipo siempre encendido",
     "La base también tendría que moverse (no se abre el puerto 5432). Riesgo de IP en Trends y tiendas; el .env se crea a mano en el servidor; respaldos programados; el dashboard necesitaría contraseña y HTTPS.", ""),
    ("legal_tiktok_apify", 2, "Legal", "M", "pendiente", "Consultar al abogado el uso de TikTok vía Apify antes de ofrecer datos a terceros",
     "Contradice la decisión del 15-dic (TikTok manual); el motivo, los términos de uso, sigue sin resolverse.", ""),
    ("fecha_bogota", 2, "Datos y calidad", "S", "pendiente", "Usar AT TIME ZONE 'America/Bogota' en inventario_bd.py y las consultas de crecimiento",
     "Hoy usan recorded_at::date, contra la regla de la sección 8 de PENDIENTES.md.", ""),
    ("alias_riiffs", 2, "Base de datos", "S", "pendiente", "Corregir el alias 'riiffs freeze & flame' (el & impide el cruce)",
     "Comando entregado el 19-dic; sin confirmar que se ejecutó.", ""),
    ("contacto_tiendas", 2, "Tiendas", "S", "pendiente", "Usar el correo real en el agente HTTP de todos los scrapers de tiendas",
     "riviera_scraper.py lo lee de la variable DEMAND_RADAR_CONTACTO; verificar que quede permanente y que los demás scrapers hagan lo mismo.", ""),
    ("disfragancias_cobertura", 2, "Tiendas", "S", "pendiente", "Confirmar que Disfragancias se lee completo",
     "Antes se leían 3 páginas de un catálogo mayor; ahora hay 3.595 productos registrados.", ""),
    ("riviera_cruces_perdidos", 2, "La Riviera", "S", "pendiente", "Revisar 2 posibles cruces perdidos: Tous More More Pink y Swiss Arabian Heritage Vanilla 01",
     "Ambos aparecen como candidatos en discovery_candidates; si son el mismo perfume del catálogo, ajustar la limpieza del título (cuando viene como NOMBRE, MARCA, CÓDIGO el nombre se toma como marca).", ""),
    ("git_grep", 2, "Git y orden", "S", "pendiente", "Antes de cada commit: git grep --cached por claves o correos (repo público)",
     "Revisar también logs/, scripts/run_tiktok.sh, inventario_bd.py y las copias .bak/.ok/.v1.", ""),
    # ---- Prioridad 3: más adelante
    ("mover_inventario", 3, "Git y orden", "S", "pendiente", "Mover inventario_bd.py a scripts/", "Hoy está en la raíz del proyecto.", ""),
    ("chance_tendre", 3, "Catálogo", "S", "pendiente", "Revisar Chance Eau Tendre y agregar los alias pendientes de Disfragancias", "", ""),
    ("casamorati", 3, "Negocio", "S", "pendiente", "Pedir al mayorista la lista con ml y el precio de Casamorati Lira de 30 ml", "", ""),
    ("size_ml_decimales", 3, "Tiendas", "S", "pendiente", "Confirmar el arreglo de decimales en extraer_size_ml y arreglar_descarga_fallida.py", "", ""),
    ("scripts_recruzar", 3, "Git y orden", "S", "pendiente", "Decidir dónde guardar recruzar_v2.py y reconstruir_precios.py", "Hoy están en datos_privados/.", ""),
    ("limpieza_respaldos", 3, "Git y orden", "S", "pendiente", "Borrar las copias .bak, .ok y .v1 cuando todo esté estable",
     "db/schema.sql.bak, ingestion/tiktok_fetcher.py.v1, ingestion/riviera_scraper.py.ok y .pre_B.", ""),
    ("gate_riviera", 3, "La Riviera", "S", "pendiente", "Adaptar _gate_rechaza al formato real de evaluar_gate_politicas",
     "Devuelve un diccionario de RegistroPolitica con estado 'ok' o 'no_encontrado'; hoy solo avisa y continúa.", ""),
    ("riviera_tipo_vendedor", 3, "Base de datos", "M", "pendiente", "Marcar los precios de La Riviera como venta al público (supplier_type y list_price)",
     "Se guardan bajo suppliers 'La Riviera Retail' y fuente wholesalers; no mezclar con costos de compra. El precio tachado solo queda en el CSV.", ""),
    ("candidatos_limpios", 3, "Base de datos", "S", "pendiente", "Limpiar los términos de discovery_candidates (marca y nombre duplicados)",
     "Ejemplo: 'lattafa lattafa yara moi edp latt 021 100ml'. Limpiar antes de usarlos como alias.", ""),
    ("umbral_riviera", 3, "La Riviera", "S", "pendiente", "Decidir el umbral del filtro de La Riviera",
     "Con 0,6 y los alias de la base pasan 59 fichas y 7 cruzan; subirlo a 0,8 ahorra peticiones pero puede perder perfumes.", ""),
    ("tiktok_manual", 3, "TikTok", "S", "pendiente", "Decidir qué hacer con tiktok_manual.csv", "Probablemente ya no hace falta.", ""),
    ("filas_total_viejas", 3, "TikTok", "S", "pendiente", "Decidir si borrar las filas hashtag_*_total (formato anterior)",
     "Contadas el 19-dic: 31 + 31 = 62. No molestan; build_features debe ignorarlas.", ""),
    ("series_key", 3, "Base de datos", "L", "pendiente", "Columna propia para la serie en signals (series_key)",
     "Hoy el hashtag va dentro del nombre de la métrica. Hacerlo en un solo paso planificado, con pg_dump previo; afecta a signals_latest y signals_as_of.", ""),
    ("cobertura_trends_youtube", 3, "Trends y YouTube", "M", "pendiente", "Ampliar Trends y YouTube más allá de 49 perfumes (88 sin cobertura)", "Depende de la rotación Top-N.", ""),
    ("actor_trends", 3, "Trends y YouTube", "M", "pendiente", "Probar un actor de Apify para Trends solo si siguen los 429 tras la rotación",
     "Las unidades de cobro difieren (por término, por reporte, por resultado). Probar con unos 10 términos durante una semana y comparar con tus datos. No elimina el tema de términos de uso.", ""),
    ("decisiones_negocio", 3, "Negocio", "M", "pendiente", "Decisiones de negocio abiertas: tiendas a vigilar, inventario, una o varias tiendas, venta en línea", "", ""),
    # ---- Hechas
    ("h_decisiones_base", 3, "Base de datos", "S", "hecho", "Decisiones iniciales: Linux, PostgreSQL 16, ancla 'lociones', repositorio público, catálogo inicial",
     "Ver secciones 2 y 3 de PENDIENTES.md.", "2026-12-15"),
    ("h_metric80", 2, "Base de datos", "S", "hecho", "Ampliar signals.metric a 80 caracteres y recrear signals_latest",
     "Respaldo de la vista en datos_privados/signals_latest_respaldo.sql; db/schema.sql alineado.", "2026-12-17"),
    ("h_tiktok_fetcher", 1, "TikTok", "L", "hecho", "TikTok con Apify: una serie por hashtag, en lotes, funcionando",
     "Actor neverempty/tiktok-hashtag-stats-scraper; 30 perfumes y 31 hashtags.", "2026-12-17"),
    ("h_descubrir", 2, "TikTok", "M", "hecho", "Descubrimiento de hashtags: 136 candidatos, 108 con lectura, 29 registrados", "", "2026-12-17"),
    ("h_timer_tiktok", 2, "Operación", "S", "hecho", "Temporizador de TikTok con systemd probado", "La corrida 60 se recuperó a las 12:51 al encender el PC.", "2026-12-18"),
    ("h_respaldo", 2, "Operación", "S", "hecho", "Respaldo de la base del 18-dic",
     "~/respaldos/respaldo_demand_radar_2026-12-18.sql (111 MB). La restauración no se ha probado.", "2026-12-18"),
    ("h_riviera_v2", 1, "La Riviera", "L", "hecho", "Scraper de La Riviera v2 escrito y probado",
     "Precios con decimales, JSON-LD, escritura incremental, parada ante 403/429, filtro por proporción de palabras.", "2026-12-18"),
    ("h_codigo_interno", 3, "La Riviera", "S", "hecho", "Arreglo de los códigos internos en el título (LATT-011, COD. BBY-007)",
     "Ya aplicado en _limpiar_titulo_para_alias.", "2026-12-18"),
    ("h_riviera_completa", 1, "La Riviera", "M", "hecho", "Corrida completa de La Riviera guardada y comprobada",
     "Al 19-dic: 7 productos auto, 57 pending y 27 filas de precio.", "2026-12-19"),
    ("h_riviera_alias_bd", 1, "La Riviera", "M", "hecho", "La Riviera lee los alias desde la base (opción B)",
     "137 alias; pasan 59 fichas; Trends y YouTube siguen con sus archivos.", "2026-12-19"),
    ("h_dashboard", 2, "Dashboard", "M", "hecho", "Dashboard v2 en localhost con pestaña de documentación", "", "2026-12-18"),
    ("h_inventario", 3, "Datos y calidad", "S", "hecho", "Inventario de la base ejecutado",
     "137 perfumes, 310 presentaciones; Trends 49 perfumes y 109 días; YouTube 49 y 11; TikTok 30 y 3.", "2026-12-19"),
    ("h_contacto_riviera", 3, "La Riviera", "S", "hecho", "Correo real en la corrida de La Riviera", "Usado en la corrida del 19-dic.", "2026-12-19"),
]


# Correcciones a la lista base (hallazgos del 19 y 20-dic) y tareas que surgieron después
AJUSTES = {
    "fc_sin_precios": {"estado": "hecho", "hecha": "2026-12-19",
        "titulo": "Investigar por qué Fragancias Colombia no guarda precios desde el 14-dic (causa: HTTP 429)",
        "notas": "Causa: Cloudflare responde 429 con Retry-After 60 incluso a una sola petición. El arreglo sigue en 'tiendas_429'."},
    "una_corrida_tiendas": {"estado": "hecho", "hecha": "2026-12-19",
        "notas": "Solo hay una corrida nocturna de tiendas; las 3 corridas por noche son Disfragancias, Fragancias Colombia y La Riviera (misma fuente 'wholesalers')."},
    "cron_a_systemd": {"prioridad": 1,
        "titulo": "Instalar el temporizador nocturno (systemd, Persistent) y quitar las 4 líneas de cron",
        "notas": "Scripts listos: scripts/run_nocturno.sh y scripts/instalar_timer_nocturno.sh. Probar con systemctl --user start demand-radar-nocturno.service antes de tocar el crontab. Las tiendas quedan en pausa (INCLUIR_TIENDAS=0)."},
    "nube": {"prioridad": 3,
        "notas": "Primero el temporizador. La nube no arregla los 429 de las tiendas (Cloudflare) y puede empeorarlos. La base también tendría que moverse (no se abre el puerto 5432); el .env se crea a mano en el servidor; respaldos programados; el dashboard necesitaría contraseña y HTTPS."},
}

EXTRAS = [
    ("peek_datos_senales", 1, "Modelo", "S", "pendiente", "Pegar a Claude el resumen de datos de Trends y YouTube (región, métrica, rangos) para escribir build_features",
     "Consulta de resumen entregada el 20-dic; con eso se hace build_features y una pestaña Señales.", ""),
    ("lista_mayorista", 1, "Negocio", "S", "pendiente", "Pedirle al mayorista la lista de precios en archivo (Excel/PDF o catálogo) en vez de leer su web",
     "Fragancias Colombia Mayorista ya tiene 120 productos cargados a mano (27-nov). Es la vía que no depende de IP ni de términos de uso.", ""),
    ("cadencia_fuentes", 2, "Operación", "S", "pendiente", "Cadencia por fuente: La Riviera y tiendas lunes y jueves; Trends, YouTube y TikTok a diario",
     "Implementado en run_nocturno.sh (DIAS_RIVIERA, DIAS_TIENDAS). Si el equipo estaba apagado, se recupera pasados 4,5 días.", ""),
    ("tiendas_429", 2, "Tiendas", "M", "pendiente", "Las tiendas Shopify devuelven 429: esperar, probar una petición y bajar el ritmo",
     "Con limit=1 ambas devuelven 429 con Retry-After 60 (Cloudflare), aunque el scraper ya espera 30-45 s. No usar proxies para esquivarlo. Causa probable no confirmada: pruebas intensivas del 13 y 14-dic.", ""),
    ("prueba_tiendas_lunes", 2, "Tiendas", "S", "pendiente", "El lunes: UNA petición de prueba a Fragancias Colombia; si da 200, poner INCLUIR_TIENDAS=1",
     "curl -s -o /dev/null -D - 'https://fraganciascolombia.com/products.json?limit=1' | grep -i -E '^HTTP|retry-after'", ""),
    ("run_ok_enganoso", 2, "Operación", "M", "pendiente", "Marcar la corrida como parcial o fallida cuando una descarga falla (hoy siempre dice ok)",
     "persistir_en_postgres cierra scrape_runs con status ok sin condiciones; un 429 total o parcial no se ve en Salud. Hay que ver ejecutar_scraping_shopify.", ""),
    ("salud_por_tienda", 2, "Dashboard", "M", "pendiente", "Mostrar en Salud la última captura de precios por tienda y alertar si pasan más de 2 días",
     "La pestaña Precios ya muestra dias_sin_actualizar; falta la alerta. scrape_runs solo registra corridas que persisten.", ""),
    ("ultimo_precio_del_dia", 2, "Modelo", "S", "pendiente", "En build_features: tomar el último precio del día por producto y tienda (hora de Bogotá)",
     "El guardado es solo de agregar, una fila por corrida; se deja así para conservar historial.", ""),
    ("medir_cambio_precios", 2, "Datos y calidad", "S", "pendiente", "Revisar en 2 o 3 semanas la frecuencia de cambio de precios (Revisión, puntos 5 y 6)",
     "Si casi nada cambia, bajar la frecuencia; si cambia mucho, subirla. Cuidado: el día de la semana es cuando lo detectó la captura.", ""),
    ("apify_shopify_planb", 3, "Tiendas", "M", "pendiente", "Plan B: actor de Apify para Shopify (solo si el mayorista no da la lista y el 429 sigue)",
     "Unos $0,50 a $1,40 por 1.000 productos: ~$2 a $6 por corrida con 4.500 productos; semanal ~$10 a $28 al mes. Preferir uno que use el feed público sin proxy. Estimación sin comprobar la unidad de cobro.", ""),
]


def sembrar() -> tuple[int, int]:
    base = {c: dict(clave=c, prioridad=p, area=a, esfuerzo=e, estado=s, titulo=t, notas=n, hecha=h)
            for c, p, a, e, s, t, n, h in SEMILLA}
    for clave, cambios in AJUSTES.items():
        base[clave].update(cambios)
    extras = [dict(clave=c, prioridad=p, area=a, esfuerzo=e, estado=s, titulo=t, notas=n, hecha=h)
              for c, p, a, e, s, t, n, h in EXTRAS]
    return agregar_lote(list(base.values()) + extras)


# ----------------------------------------------------------------------------- pestaña de Streamlit
def pestana_streamlit() -> None:
    """Pestaña "Tareas" del dashboard (se importa con `import tareas; tareas.pestana_streamlit()`)."""
    import pandas as pd
    import streamlit as st

    def tabla(df, **kw):
        try:
            return st.data_editor(df, width="stretch", **kw)
        except TypeError:
            return st.data_editor(df, use_container_width=True, **kw)

    st.session_state.setdefault("v_tareas", 0)
    st.subheader("Tareas")
    st.caption(f"Se guardan en {RUTA} (no en la base). Edita la tabla y pulsa Guardar.")
    lista = cargar()
    if not lista:
        st.info("Aún no hay tareas. Crea la lista inicial con: `python scripts/tareas.py sembrar`")
    else:
        df = pd.DataFrame(lista)
        pend = df[df["estado"] != "hecho"]
        c = st.columns(5)
        c[0].metric("Prioridad 1", int((pend["prioridad"] == 1).sum()))
        c[1].metric("Prioridad 2", int((pend["prioridad"] == 2).sum()))
        c[2].metric("Prioridad 3", int((pend["prioridad"] == 3).sum()))
        c[3].metric("En curso", int((df["estado"] == "en curso").sum()))
        c[4].metric("Hechas", int((df["estado"] == "hecho").sum()))

        st.markdown("**Siguientes 5** (prioridad primero y, a igual prioridad, menor esfuerzo)")
        for t in ordenar(pend.to_dict("records"))[:5]:
            st.write(f"**P{t['prioridad']}** · {t['area']} · esfuerzo {t['esfuerzo']} — {t['titulo']}")

        f1, f2, f3, f4 = st.columns([1.4, 1.4, 1, 2])
        estados = f1.multiselect("Estado", list(ESTADOS), default=["pendiente", "en curso"])
        areas = f2.multiselect("Área", sorted(df["area"].unique()))
        prios = f3.multiselect("Prioridad", list(PRIORIDADES))
        buscar = f4.text_input("Buscar en título o notas")
        vista = df[df["estado"].isin(estados)] if estados else df
        if areas:
            vista = vista[vista["area"].isin(areas)]
        if prios:
            vista = vista[vista["prioridad"].isin(prios)]
        if buscar.strip():
            q = buscar.strip().lower()
            vista = vista[vista["titulo"].str.lower().str.contains(q, regex=False)
                          | vista["notas"].str.lower().str.contains(q, regex=False)]
        vista = pd.DataFrame(ordenar(vista.to_dict("records")), columns=df.columns)
        cols = ["id", "prioridad", "estado", "titulo", "solucion", "notas", "area", "esfuerzo"]
        editado = tabla(
            vista[cols], hide_index=True, key=f"editor_tareas_{st.session_state['v_tareas']}",
            disabled=["id"],
            column_config={
                "prioridad": st.column_config.SelectboxColumn("P", options=list(PRIORIDADES), required=True, width="small"),
                "esfuerzo": st.column_config.SelectboxColumn("Esf.", options=list(ESFUERZOS), required=True, width="small"),
                "estado": st.column_config.SelectboxColumn("Estado", options=list(ESTADOS), required=True),
                "titulo": st.column_config.TextColumn("Tarea", width="large", required=True),
                "notas": st.column_config.TextColumn("Notas", width="large"),
                "solucion": st.column_config.TextColumn("Qué se hizo", width="large"),
            })
        st.caption(f"{len(vista)} tareas en la vista")
        if st.button("💾 Guardar cambios"):
            n = aplicar_cambios(editado.to_dict("records"))
            st.session_state["v_tareas"] += 1
            st.success(f"{n} tareas actualizadas." if n else "No había cambios.")
            st.rerun()

    with st.expander("➕ Agregar tarea"):
        with st.form("nueva_tarea", clear_on_submit=True):
            titulo = st.text_input("Título")
            a, b, d = st.columns(3)
            area = a.text_input("Área", value="General")
            prioridad = b.selectbox("Prioridad", list(PRIORIDADES), index=1)
            esfuerzo = d.selectbox("Esfuerzo", list(ESFUERZOS), index=1)
            notas = st.text_area("Notas")
            if st.form_submit_button("Agregar") and titulo.strip():
                agregar(titulo, prioridad=prioridad, area=area, esfuerzo=esfuerzo, notas=notas)
                st.session_state["v_tareas"] += 1
                st.rerun()


# ----------------------------------------------------------------------------- terminal
def _imprimir(tareas: list[dict]) -> None:
    for t in tareas:
        print(f"[{t['id']:>3}] P{t['prioridad']} {t['esfuerzo']} {t['estado']:<9} {t['area']:<16} {t['titulo']}")
    print(f"({len(tareas)} tareas)")


def main() -> None:
    p = argparse.ArgumentParser(description="Tareas de demand_radar")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("sembrar")
    s = sub.add_parser("top"); s.add_argument("n", nargs="?", type=int, default=5)
    s = sub.add_parser("listar"); s.add_argument("--estado", choices=ESTADOS); s.add_argument("--area")
    s = sub.add_parser("estado"); s.add_argument("id", type=int); s.add_argument("valor", choices=ESTADOS)
    s = sub.add_parser("prioridad"); s.add_argument("id", type=int); s.add_argument("valor", type=int, choices=PRIORIDADES)
    s = sub.add_parser("agregar"); s.add_argument("titulo")
    s.add_argument("-p", "--prioridad", type=int, default=2, choices=PRIORIDADES)
    s.add_argument("-a", "--area", default="General"); s.add_argument("-e", "--esfuerzo", default="M", choices=ESFUERZOS)
    s.add_argument("-n", "--notas", default="")
    sub.add_parser("lote")
    a = p.parse_args()

    if a.cmd == "sembrar":
        n, r = sembrar(); print(f"Agregadas {n} tareas; {r} ya existían. Archivo: {RUTA}")
    elif a.cmd == "top":
        _imprimir(ordenar([t for t in cargar() if t["estado"] != "hecho"])[:a.n])
    elif a.cmd == "estado":
        print("Actualizada" if cambiar(a.id, estado=a.valor) else "Sin cambios (¿id correcto?)")
    elif a.cmd == "prioridad":
        print("Actualizada" if cambiar(a.id, prioridad=a.valor) else "Sin cambios (¿id correcto?)")
    elif a.cmd == "agregar":
        agregar(a.titulo, prioridad=a.prioridad, area=a.area, esfuerzo=a.esfuerzo, notas=a.notas); print("Agregada")
    elif a.cmd == "lote":
        n, r = agregar_lote(json.load(sys.stdin)); print(f"Agregadas {n}; ya existían {r}")
    else:  # listar (por defecto: pendientes y en curso)
        lista = cargar()
        estado = getattr(a, "estado", None)
        lista = [t for t in lista if (t["estado"] == estado if estado else t["estado"] != "hecho")]
        if getattr(a, "area", None):
            lista = [t for t in lista if t["area"].lower() == a.area.lower()]
        _imprimir(ordenar(lista))


if __name__ == "__main__":
    main()
