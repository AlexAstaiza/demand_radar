"""
ingestion/wholesaler_scraper.py

Recolector de precios y disponibilidad de mayoristas/tiendas de perfumería para demand_radar.
Cumple con el esquema v5.2:
- Append-only (nunca hace UPDATE sobre capturas previas).
- Normaliza alias (minúsculas, sin tildes) y tamaños a `size_ml` numérico.
- Guarda respuesta cruda (JSON/HTML) para auditoría (`raw_payloads`).
- Registra explícitamente productos no encontrados o errores de captura.
- Exporta CSV/JSONL en `datos_privados/` y opcionalmente inserta en PostgreSQL
  (`scrape_runs`, `raw_payloads`, `supplier_products`, `supplier_prices`).

Uso CLI:
    python -m ingestion.wholesaler_scraper --tienda fragancias_colombia --url https://fraganciascolombia.com
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import logging
import os
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin
from zoneinfo import ZoneInfo
from core.db import get_conn


from ingestion.descargador_web import (
    DescargadorWeb,
    evaluar_gate_politicas,
    politica_escalada_adaptativa,
)

log = logging.getLogger("demand_radar.wholesaler_scraper")

TZ_BOGOTA = ZoneInfo("America/Bogota")

CSV_COLUMNAS = [
    "fecha_captura",
    "hora_bogota",
    "hora_utc",
    "fuente",
    "alias_catalogo",
    "nombre_producto",
    "marca",
    "concentracion",
    "tipo_presentacion",
    "size_ml",
    "precio",
    "precio_normal",
    "precio_oferta",
    "moneda",
    "disponible",
    "estado_stock",
    "cantidad_stock",
    "estado_captura",
    "url",
    "sku_proveedor",
    "raw_ref",
    "detalle_error",
]


# ------------------------------------------------------------------ normalización (Reglas 9 y 10)
def normalizar_texto(texto: str) -> str:
    """Minúsculas, sin tildes, sin puntuación extra y espacios colapsados."""
    if not texto:
        return ""
    s = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    s = s.lower()
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return " ".join(s.split())


def extraer_size_ml(texto: str) -> tuple[float | None, str]:
    """Extrae volumen total en ml y tipo de presentación ('bottle', 'tester', 'decant', 'set')."""
    marcado = re.sub(r"(\d)[.,](\d)", r"\1qqq\2", texto)  # protege los decimales
    norm = normalizar_texto(marcado).replace("qqq", ".")

    tipo = "bottle"
    if "decant" in norm or "muestra" in norm or "sample" in norm:
        tipo = "decant"
    elif "tester" in norm or "probador" in norm:
        tipo = "tester"
    elif "set" in norm or "estuche" in norm or "kit" in norm or "cofre" in norm:
        tipo = "set"

    # Detectar sets tipo "3x30 ml" o "3 x 30ml"
    m_set = re.search(r"\b(\d+)\s*x\s*(\d+(?:[.,]\d+)?)\s*ml\b", norm)
    if m_set:
        unidades = int(m_set.group(1))
        vol = float(m_set.group(2).replace(",", "."))
        return round(unidades * vol, 2), "set"

    # Detectar volumen estándar en ml (ej. "100 ml", "100ml", "3.4 oz / 100 ml")
    m_ml = re.search(r"\b(\d+(?:[.,]\d+)?)\s*ml\b", norm)
    if m_ml:
        val = float(m_ml.group(1).replace(",", "."))
        if val > 0:
            return round(val, 2), tipo

    # Fallback en onzas líquidas (1 fl oz ≈ 29.57 ml -> estándar comercial 30/50/100 ml)
    m_oz = re.search(r"\b(\d+(?:[.,]\d+)?)\s*(?:fl\s*)?oz\b", norm)
    if m_oz:
        oz = float(m_oz.group(1).replace(",", "."))
        if oz > 0:
            return round(oz * 29.5735, 2), tipo

    return None, tipo

_NOMBRES_OPCION_TAMANO = ("tamano", "size", "ml", "volumen", "presentacion")


def _ml_desde_opciones(prod: dict, var: dict) -> float | None:
    """Busca el tamaño en las opciones estructuradas de Shopify (no en el texto libre)."""
    for idx, opt in enumerate(prod.get("options") or [], start=1):
        nombre_opt = normalizar_texto(str(opt.get("name") or ""))
        if not any(p in nombre_opt for p in _NOMBRES_OPCION_TAMANO):
            continue
        valor = var.get(f"option{idx}")
        if valor is None:
            continue
        con_unidad, _ = extraer_size_ml(str(valor))
        if con_unidad is not None:
            return con_unidad
        m = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*", str(valor))
        if m:
            val = float(m.group(1).replace(",", "."))
            if 5 <= val <= 500:
                return round(val, 2)
    return None


def extraer_concentracion(texto: str) -> str:
    norm = normalizar_texto(texto)
    if re.search(r"\bextrait\b", norm):
        return "extrait"
    if re.search(r"\b(?:edp|eau de parfum)\b", norm):
        return "EDP"
    if re.search(r"\b(?:edt|eau de toilette)\b", norm):
        return "EDT"
    if re.search(r"\b(?:parfum|elixir)\b", norm):
        return "parfum"
    if re.search(r"\b(?:edc|cologne|colonia)\b", norm):
        return "cologne"
    return "other"


# ------------------------------------------------------------------ estructuras de captura
@dataclass
class RegistroCaptura:
    fecha_captura: str          # YYYY-MM-DD (America/Bogota)
    hora_bogota: str            # ISO-8601 con offset -05:00
    hora_utc: str               # ISO-8601 UTC
    fuente: str
    alias_catalogo: str         # vacío si no cruzó con seleccion_inicial.txt
    nombre_producto: str
    marca: str
    concentracion: str
    tipo_presentacion: str
    size_ml: float | None
    precio: float | None
    precio_normal: float | None
    precio_oferta: float | None
    moneda: str
    disponible: str             # "si" | "no" | "desconocido"
    estado_stock: str           # "en_stock" | "ultimas_unidades" | "agotado" | "no_encontrado" | "error"
    cantidad_stock: int | None
    estado_captura: str         # "ok" | "no_encontrado" | "error" | "descartado_validacion"
    url: str
    sku_proveedor: str = ""
    alias_candidato: str = ""   # alias cercano cuando sobra algo (duda, no se asigna solo)
    raw_ref: str = ""
    detalle_error: str = ""
    raw_payload: dict[str, Any] = field(default_factory=dict, repr=False)


def cargar_seleccion_inicial(ruta: Path) -> list[str]:
    """Lee db/seleccion_inicial.txt y devuelve lista deduplicada de alias normalizados."""
    if not ruta.exists():
        log.warning("No se encontró %s; se recolectará catálogo sin filtro de lista.", ruta)
        return []
    alias_vistos: set[str] = set()
    salida: list[str] = []
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        limpia = linea.split("#", 1)[0].strip()
        if not limpia:
            continue
        norm = normalizar_texto(limpia)
        if norm and norm not in alias_vistos:
            alias_vistos.add(norm)
            salida.append(norm)
    return salida

# def _tokens_producto(nombre_producto: str, marca: str) -> set[str]:
#     """Tokens de marca + nombre, sin el tamaño (ya queda aparte en size_ml)."""
#     sin_tamano = re.sub(
#         r"\b\d+(?:[.,]\d+)?\s*(?:ml|(?:fl\.?\s*)?oz)\b", " ", nombre_producto, flags=re.IGNORECASE
#     )
#     return set(normalizar_texto(f"{marca} {sin_tamano}").split())
def _tokens_producto(nombre_producto: str, marca: str) -> set[str]:
    """Marca + nombre, sin tamaño ni etiqueta de presentación (se guardan aparte)."""
    limpio = re.sub(
        r"\(\s*(?:decant|tester)\s*\)|\b\d+(?:[.,]\d+)?\s*(?:ml|(?:fl\.?\s*)?oz)\b",
        " ", nombre_producto, flags=re.IGNORECASE,
    )
    return set(normalizar_texto(f"{marca} {limpio}").split())

def cruzar_alias(nombre_producto: str, marca: str, catalogo_alias: list[str]) -> str:
    """Emparejamiento EXACTO (Regla 9): solo asigna el alias si no sobra ni falta ningún token.

    Cualquier palabra de más ("VIP", "Aurora", "In Flames"...) puede ser un
    perfume distinto. Ante la duda, no se asigna solo: ver `candidato_alias`.
    """
    set_obj = _tokens_producto(nombre_producto, marca)
    for alias in catalogo_alias:
        if alias and set(alias.split()) == set_obj:
            return alias
    return ""


def candidato_alias(nombre_producto: str, marca: str, catalogo_alias: list[str]) -> str:
    """Alias contenido en el producto cuando a este le sobra algo ("candidato con duda").

    Nunca se usa para asignar product_id automáticamente.
    """
    set_obj = _tokens_producto(nombre_producto, marca)
    mejor_alias, mejor_largo = "", 0
    for alias in catalogo_alias:
        set_alias = set(alias.split())
        if set_alias and set_alias < set_obj and len(set_alias) > mejor_largo:
            mejor_alias, mejor_largo = alias, len(set_alias)
    return mejor_alias

# ------------------------------------------------------------------ parser Shopify (/products.json)
def parsear_productos_shopify(
    *,
    productos_json: list[dict[str, Any]],
    base_url: str,
    fuente: str,
    catalogo_alias: list[str],
    ahora_bogota: datetime,
    ahora_utc: datetime,
    raw_ref_base: str,
) -> list[RegistroCaptura]:
    """Convierte el payload JSON de Shopify en filas normalizadas por variante (presentación)."""
    registros: list[RegistroCaptura] = []
    fecha_iso = ahora_bogota.date().isoformat()
    bogota_iso = ahora_bogota.isoformat()
    utc_iso = ahora_utc.isoformat()

    for prod in productos_json:
        titulo = str(prod.get("title") or "").strip()
        marca = str(prod.get("vendor") or "").strip()
        handle = str(prod.get("handle") or "").strip()
        url_prod = urljoin(base_url.rstrip("/") + "/", f"products/{handle}") if handle else base_url
        alias_match = cruzar_alias(titulo, marca, catalogo_alias)
        alias_cand = "" if alias_match else candidato_alias(titulo, marca, catalogo_alias)
        concentracion = extraer_concentracion(titulo)
        variantes = prod.get("variants") or []

        if not variantes:
            size_ml, tipo_pres = extraer_size_ml(titulo)
            registros.append(
                RegistroCaptura(
                    fecha_captura=fecha_iso,
                    hora_bogota=bogota_iso,
                    hora_utc=utc_iso,
                    fuente=fuente,
                    alias_catalogo=alias_match,
                    alias_candidato=alias_cand,
                    nombre_producto=titulo,
                    marca=marca,
                    concentracion=concentracion,
                    tipo_presentacion=tipo_pres,
                    size_ml=size_ml,
                    precio=None,
                    precio_normal=None,
                    precio_oferta=None,
                    moneda="COP",
                    disponible="desconocido",
                    estado_stock="error",
                    cantidad_stock=None,
                    estado_captura="descartado_validacion",
                    url=url_prod,
                    raw_ref=raw_ref_base,
                    detalle_error="producto sin variantes en JSON",
                    raw_payload=prod,
                )
            )
            continue

        for var in variantes:
            var_titulo = str(var.get("title") or "").strip()
            nombre_completo = f"{titulo} - {var_titulo}" if var_titulo and var_titulo.lower() != "default title" else titulo
            size_ml, tipo_pres = extraer_size_ml(f"{titulo} {var_titulo}")
            if size_ml is None:
                size_ml = _ml_desde_opciones(prod, var)

            # Precios Shopify: `price` es el vigente; `compare_at_price` es el precio normal antes de oferta
            try:
                precio_vigente = float(var["price"]) if var.get("price") not in (None, "") else None
            except (ValueError, TypeError):
                precio_vigente = None

            try:
                precio_comp = (
                    float(var["compare_at_price"])
                    if var.get("compare_at_price") not in (None, "")
                    else None
                )
            except (ValueError, TypeError):
                precio_comp = None

            if precio_comp and precio_vigente and precio_comp > precio_vigente:
                precio_normal = precio_comp
                precio_oferta = precio_vigente
            else:
                precio_normal = precio_vigente
                precio_oferta = None

            disp_bool = var.get("available")
            inv_qty = var.get("inventory_quantity")
            cantidad = int(inv_qty) if isinstance(inv_qty, int) else None

            if disp_bool is True:
                disponible = "si"
                if cantidad is not None and 0 < cantidad <= 3:
                    estado_stock = "ultimas_unidades"
                else:
                    estado_stock = "en_stock"
            elif disp_bool is False:
                disponible = "no"
                estado_stock = "agotado"
            else:
                disponible = "desconocido"
                estado_stock = "en_stock"

            # Validación Regla 6: precio > 0
            if precio_vigente is None or precio_vigente <= 0:
                estado_captura = "descartado_validacion"
                detalle_err = f"precio inválido ({precio_vigente})"
            else:
                estado_captura = "ok"
                detalle_err = ""

            registros.append(
                RegistroCaptura(
                    fecha_captura=fecha_iso,
                    hora_bogota=bogota_iso,
                    hora_utc=utc_iso,
                    fuente=fuente,
                    alias_catalogo=alias_match,
                    alias_candidato=alias_cand,
                    nombre_producto=nombre_completo,
                    marca=marca,
                    concentracion=concentracion,
                    tipo_presentacion=tipo_pres,
                    size_ml=size_ml,
                    precio=precio_vigente,
                    precio_normal=precio_normal,
                    precio_oferta=precio_oferta,
                    moneda="COP",
                    disponible=disponible,
                    estado_stock=estado_stock,
                    cantidad_stock=cantidad,
                    estado_captura=estado_captura,
                    url=url_prod,
                    sku_proveedor=str(var.get("sku") or var.get("id") or ""),
                    raw_ref=raw_ref_base,
                    detalle_error=detalle_err,
                    raw_payload={"product": prod, "variant": var},
                )
            )

    return registros


# ------------------------------------------------------------------ persistencia append-only (archivos + PG)
def guardar_archivos_append_only(
    registros: list[RegistroCaptura],
    *,
    dir_salida: Path,
    fuente: str,
    ahora_bogota: datetime,
) -> tuple[Path, Path]:
    """Escribe crudo JSONL y filas CSV en modo append (nunca sobrescribe capturas previas)."""
    dir_salida.mkdir(parents=True, exist_ok=True)
    dir_raw = dir_salida / "raw_wholesalers" / fuente
    dir_raw.mkdir(parents=True, exist_ok=True)

    marca_tiempo = ahora_bogota.strftime("%Y%m%dT%H%M%S%z")
    ruta_raw = dir_raw / f"{marca_tiempo}.jsonl"
    with ruta_raw.open("w", encoding="utf-8") as f_raw:
        for reg in registros:
            linea = {
                "fecha_captura": reg.fecha_captura,
                "hora_bogota": reg.hora_bogota,
                "hora_utc": reg.hora_utc,
                "fuente": reg.fuente,
                "alias_catalogo": reg.alias_catalogo,
                "estado_captura": reg.estado_captura,
                "url": reg.url,
                "raw_payload": reg.raw_payload,
            }
            f_raw.write(json.dumps(linea, ensure_ascii=False) + "\n")

    ruta_csv = dir_salida / "wholesaler_snapshots.csv"
    escribir_header = not ruta_csv.exists() or ruta_csv.stat().st_size == 0
    with ruta_csv.open("a", encoding="utf-8", newline="") as f_csv:
        writer = csv.DictWriter(f_csv, fieldnames=CSV_COLUMNAS)
        if escribir_header:
            writer.writeheader()
        for reg in registros:
            fila = asdict(reg)
            fila.pop("raw_payload", None)
            fila.pop("alias_candidato", None)  # no cambia las columnas del CSV ya existente
            if not fila["raw_ref"]:
                fila["raw_ref"] = str(ruta_raw.relative_to(dir_salida))
            writer.writerow(fila)

    return ruta_csv, ruta_raw

_FAMILIAS_CACHE: set[str] | None = None


def _familias_varias_versiones() -> set[str]:
    """Alias (db/familias_concentracion.txt, opcional) de perfumes que existen en varias concentraciones."""
    global _FAMILIAS_CACHE
    if _FAMILIAS_CACHE is None:
        ruta = Path("db/familias_concentracion.txt")
        lineas = ruta.read_text(encoding="utf-8").splitlines() if ruta.exists() else []
        _FAMILIAS_CACHE = {normalizar_texto(l.split("#", 1)[0]) for l in lineas if l.split("#", 1)[0].strip()}
    return _FAMILIAS_CACHE


def _concentracion_compatible(ficha: str, catalogo: str | None, hermanos: bool = False) -> bool:
    """Decide si la concentración de la ficha es compatible con la del perfume del catálogo.

    - Si alguna no está definida, o son iguales: compatible.
    - Si la ficha dice 'other' (no la menciona): compatible.
    - Si el catálogo dice 'other' y la ficha una concreta: compatible solo si el perfume NO tiene hermanos.
    - Dos concentraciones concretas y distintas: no compatible (queda pending).
    """
    if not ficha or not catalogo or ficha == catalogo or ficha == "other":
        return True
    if catalogo == "other":
        return not hermanos
    return False


def persistir_en_postgres(
    registros: list[RegistroCaptura],
    *,
    fuente_nombre: str,
    base_url: str,
    ahora_utc: datetime,
) -> None:
    """Inserta la corrida en `scrape_runs`, `raw_payloads`, `supplier_products` y `supplier_prices`.

    Usa `core.db.get_conn()`, que ya lee DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD
    del .env (los mismos que usan trends_fetcher.py y youtube_fetcher.py).
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            # 1. Asegurar supplier y source
            cur.execute(
                """
                INSERT INTO suppliers (name, url)
                VALUES (%s, %s)
                ON CONFLICT (name) DO UPDATE SET url = EXCLUDED.url
                RETURNING supplier_id
                """,
                (fuente_nombre, base_url),
            )
            supplier_id = cur.fetchone()[0]

            cur.execute("SELECT source_id FROM sources WHERE name = 'wholesalers'")
            fila_src = cur.fetchone()
            source_id = fila_src[0] if fila_src else None

            run_id = None
            if source_id is not None:
                cur.execute(
                    """
                    INSERT INTO scrape_runs (source_id, started_at, status)
                    VALUES (%s, %s, 'running')
                    RETURNING run_id
                    """,
                    (source_id, ahora_utc),
                )
                run_id = cur.fetchone()[0]

            insertados_precios = 0
            for reg in registros:
                if source_id is not None and reg.raw_payload:
                    cur.execute(
                        """
                        INSERT INTO raw_payloads (run_id, source_id, fetched_at, url, payload, processed)
                        VALUES (%s, %s, %s, %s, %s::jsonb, FALSE)
                        """,
                        (run_id, source_id, ahora_utc, reg.url, json.dumps(reg.raw_payload, ensure_ascii=False)),
                    )

                if reg.estado_captura != "ok" or not reg.nombre_producto:
                    continue

                # 2. Buscar el product_id real (perfume + tamaño) solo si hay alias y size_ml.
                #    Si falta cualquiera de los dos, no se inventa nada: queda 'pending', como pide el esquema.
                product_id = None
                match_status = "pending"
                if reg.alias_catalogo and reg.size_ml:
                    cur.execute(
                        "SELECT pa.fragrance_id, f.concentration, EXISTS (SELECT 1 FROM fragrances g "
                        "WHERE g.brand = f.brand AND g.fragrance_name = f.fragrance_name "
                        "AND g.fragrance_id <> f.fragrance_id) "
                        "FROM product_aliases pa JOIN fragrances f ON f.fragrance_id = pa.fragrance_id "
                        "WHERE pa.alias_norm = %s",
                        (reg.alias_catalogo,),
                    )
                    fila_frag = cur.fetchone()
                    if fila_frag is not None and not _concentracion_compatible(
                        reg.concentracion, fila_frag[1],
                        bool(fila_frag[2]) or reg.alias_catalogo in _familias_varias_versiones(),
                    ):
                        log.info("Concentración distinta o ambigua (ficha %s, catálogo %s): queda pendiente: %s",
                                 reg.concentracion, fila_frag[1], reg.nombre_producto)
                        fila_frag = None
                    if fila_frag is not None:
                        fragrance_id = fila_frag[0]
                        tipo = reg.tipo_presentacion if reg.tipo_presentacion in (
                            "bottle", "tester", "decant", "set"
                        ) else "bottle"
                        cur.execute(
                            """
                            INSERT INTO products (fragrance_id, presentation_type, size_ml)
                            VALUES (%s, %s, %s)
                            ON CONFLICT (fragrance_id, presentation_type, size_ml) DO NOTHING
                            RETURNING product_id
                            """,
                            (fragrance_id, tipo, reg.size_ml),
                        )
                        fila_prod = cur.fetchone()
                        if fila_prod is None:
                            cur.execute(
                                "SELECT product_id FROM products WHERE fragrance_id=%s "
                                "AND presentation_type=%s AND size_ml=%s",
                                (fragrance_id, tipo, reg.size_ml),
                            )
                            fila_prod = cur.fetchone()
                        if fila_prod is not None:
                            product_id = fila_prod[0]
                            match_status = "auto"

                # Sin match exacto pero con una duda razonable: se anota para revisión manual
                if product_id is None and reg.alias_candidato:
                    termino = normalizar_texto(f"{reg.marca} {reg.nombre_producto}")[:200]
                    cur.execute(
                        """
                        INSERT INTO discovery_candidates (term_norm, sources_seen)
                        VALUES (%s, ARRAY[%s::text])
                        ON CONFLICT (term_norm) DO UPDATE
                            SET last_seen = NOW(),
                                mentions_total = discovery_candidates.mentions_total + 1,
                                sources_seen = CASE
                                    WHEN %s::text = ANY(discovery_candidates.sources_seen)
                                    THEN discovery_candidates.sources_seen
                                    ELSE array_append(discovery_candidates.sources_seen, %s::text)
                                END
                        """,
                        (termino, fuente_nombre, fuente_nombre, fuente_nombre),
                    )

                # 3. Registrar o actualizar la vista del producto en supplier_products
                cur.execute(
                    """
                    INSERT INTO supplier_products (
                        supplier_id, supplier_sku, supplier_name, supplier_url,
                        product_id, match_status, last_seen
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (supplier_id, supplier_name) DO UPDATE
                        SET last_seen = EXCLUDED.last_seen,
                            supplier_sku = COALESCE(NULLIF(EXCLUDED.supplier_sku, ''), supplier_products.supplier_sku),
                            supplier_url = COALESCE(NULLIF(EXCLUDED.supplier_url, ''), supplier_products.supplier_url),
                            product_id = COALESCE(supplier_products.product_id, EXCLUDED.product_id),
                            match_status = CASE
                                WHEN supplier_products.product_id IS NULL THEN EXCLUDED.match_status
                                ELSE supplier_products.match_status
                            END
                    RETURNING product_id
                    """,
                    (
                        supplier_id, reg.sku_proveedor or None, reg.nombre_producto[:250],
                        reg.url, product_id, match_status, ahora_utc,
                    ),
                )
                product_id = cur.fetchone()[0]

                # 4. Solo con product_id real y precio válido se guarda el precio (append-only)
                if product_id is not None and reg.precio is not None and reg.precio > 0:
                    in_stock = True if reg.disponible == "si" else (False if reg.disponible == "no" else None)
                    cur.execute(
                        """
                        INSERT INTO supplier_prices (
                            product_id, supplier_id, price, currency, in_stock, recorded_at
                        )
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT (product_id, supplier_id, recorded_at) DO NOTHING
                        """,
                        (product_id, supplier_id, reg.precio, reg.moneda, in_stock, ahora_utc),
                    )
                    insertados_precios += cur.rowcount

            fallos = [f"{r.url}: {r.detalle_error}" for r in registros if r.estado_captura == "error"]
            if run_id is not None:
                cur.execute(
                    "UPDATE scrape_runs SET finished_at = NOW(), status = %s, rows_inserted = %s, error = %s WHERE run_id = %s",
                    ("error" if fallos else "ok", insertados_precios, "; ".join(fallos)[:500] or None, run_id),
                )
        return insertados_precios
# ------------------------------------------------------------------ orquestador principal
async def ejecutar_scraping_shopify(
    *,
    fuente: str,
    base_url: str,
    ruta_seleccion: Path,
    dir_salida: Path,
    max_paginas: int = 20,
    guardar_bd: bool = False,
) -> list[RegistroCaptura]:
    ahora_utc = datetime.now(timezone.utc)
    ahora_bogota = ahora_utc.astimezone(TZ_BOGOTA)
    catalogo_alias = cargar_seleccion_inicial(ruta_seleccion)

    registros: list[RegistroCaptura] = []
    alias_encontrados: set[str] = set()

    async with DescargadorWeb(
        f"demand_radar/1.0 (+mailto:{os.getenv('DEMAND_RADAR_CONTACTO', 'tu-correo@ejemplo.com')})",
        por_sitio=1,
        pausa_min=30,
        pausa_max=45,
        politica_bloqueo=politica_escalada_adaptativa,
    ) as dl:
        # 1. Gate previo de robots.txt y políticas
        gate = await evaluar_gate_politicas(dl, base_url)
        for k, v in gate.items():
            log.info("Gate %s -> estado=%s codigo=%s sha256=%s", k, v.estado, v.codigo, v.sha256)

        # 2. Paginación sobre /products.json (estándar público de lectura en tiendas Shopify)
        for pagina in range(1, max_paginas + 1):
            endpoint = f"{base_url.rstrip('/')}/products.json?limit=250&page={pagina}"
            res = await dl.obtener(endpoint)
            if not res.ok:
                log.warning("Fallo al descargar %s: %s (%s)", endpoint, res.estado, res.detalle)
                registros.append(
                    RegistroCaptura(
                        fecha_captura=ahora_bogota.date().isoformat(),
                        hora_bogota=ahora_bogota.isoformat(),
                        hora_utc=ahora_utc.isoformat(),
                        fuente=fuente,
                        alias_catalogo="",
                        nombre_producto="",
                        marca="",
                        concentracion="other",
                        tipo_presentacion="bottle",
                        size_ml=None,
                        precio=None,
                        precio_normal=None,
                        precio_oferta=None,
                        moneda="COP",
                        disponible="desconocido",
                        estado_stock="error",
                        cantidad_stock=None,
                        estado_captura="error",
                        url=endpoint,
                        detalle_error=f"{res.estado}: {res.detalle}",
                        raw_payload={"status": res.estado, "codigo": res.codigo, "detalle": res.detalle},
                    )
                )
                break

            try:
                data = res.json()
            except Exception as exc:
                log.warning("JSON inválido en %s: %s", endpoint, exc)
                break

            productos = data.get("products") or []
            if not productos:
                break

            sha_pagina = hashlib.sha256(res.contenido).hexdigest()[:16]
            nuevos = parsear_productos_shopify(
                productos_json=productos,
                base_url=base_url,
                fuente=fuente,
                catalogo_alias=catalogo_alias,
                ahora_bogota=ahora_bogota,
                ahora_utc=ahora_utc,
                raw_ref_base=f"shopify_p{pagina}_{sha_pagina}",
            )
            for item in nuevos:
                if item.alias_catalogo:
                    alias_encontrados.add(item.alias_catalogo)
            registros.extend(nuevos)

    # 3. Registrar explícitamente los perfumes de seleccion_inicial.txt que NO aparecieron ese día
    for alias in catalogo_alias:
        if alias not in alias_encontrados:
            registros.append(
                RegistroCaptura(
                    fecha_captura=ahora_bogota.date().isoformat(),
                    hora_bogota=ahora_bogota.isoformat(),
                    hora_utc=ahora_utc.isoformat(),
                    fuente=fuente,
                    alias_catalogo=alias,
                    nombre_producto="",
                    marca="",
                    concentracion="other",
                    tipo_presentacion="bottle",
                    size_ml=None,
                    precio=None,
                    precio_normal=None,
                    precio_oferta=None,
                    moneda="COP",
                    disponible="no",
                    estado_stock="no_encontrado",
                    cantidad_stock=None,
                    estado_captura="no_encontrado",
                    url=base_url,
                    detalle_error="alias del catalogo no encontrado en la corrida del dia",
                    raw_payload={"alias_buscado": alias, "encontrado": False},
                )
            )

    ruta_csv, ruta_raw = guardar_archivos_append_only(
        registros,
        dir_salida=dir_salida,
        fuente=fuente,
        ahora_bogota=ahora_bogota,
    )
    log.info("Guardadas %d filas en %s (crudo en %s)", len(registros), ruta_csv, ruta_raw)

    if guardar_bd:
        insertados_precios = persistir_en_postgres(
            registros,
            fuente_nombre=fuente,
            base_url=base_url,
            ahora_utc=ahora_utc,
        )
        log.info(
            "Persistido en PostgreSQL para %s: %d nuevos precios insertados",
            fuente,
            insertados_precios,
        )

    return registros


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Scraper de mayoristas de perfumería para demand_radar")
    parser.add_argument("--fuente", default="Fragancias Colombia", help="Nombre del mayorista/fuente")
    parser.add_argument("--url", default="https://fraganciascolombia.com", help="URL base de la tienda")
    parser.add_argument("--seleccion", default="db/seleccion_inicial.txt", help="Ruta a seleccion_inicial.txt")
    parser.add_argument("--salida", default="datos_privados", help="Directorio de salida append-only")
    parser.add_argument("--max-paginas", type=int, default=20, help="Máximo de páginas a recorrer")
    parser.add_argument("--bd", action="store_true", help="Insertar también en PostgreSQL")
    args = parser.parse_args()

    asyncio.run(
        ejecutar_scraping_shopify(
            fuente=args.fuente,
            base_url=args.url,
            ruta_seleccion=Path(args.seleccion),
            dir_salida=Path(args.salida),
            max_paginas=args.max_paginas,
            guardar_bd=args.bd,
        )
    )


if __name__ == "__main__":
    main()