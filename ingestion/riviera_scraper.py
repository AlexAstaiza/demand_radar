"""
ingestion/riviera_scraper.py

Recolector de precios de referencia retail (PVP) para La Riviera (lariviera.co)
integrado con demand_radar. Reutiliza DescargadorWeb y las funciones/estructuras
de normalización y persistencia de ingestion.wholesaler_scraper.

Uso CLI:
    python -m ingestion.riviera_scraper --limite 5
    python -m ingestion.riviera_scraper --persistir
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import html as html_lib
import json
import logging
import os
import re
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse
from zoneinfo import ZoneInfo

from ingestion.descargador_web import (
    DescargadorWeb,
    evaluar_gate_politicas,
    politica_escalada_adaptativa,
)
from ingestion.wholesaler_scraper import (
    CSV_COLUMNAS,
    RegistroCaptura,
    candidato_alias,
    cargar_seleccion_inicial,
    cruzar_alias,
    extraer_concentracion,
    extraer_size_ml,
    normalizar_texto,
    persistir_en_postgres,
)

log = logging.getLogger("demand_radar.riviera_scraper")

TZ_BOGOTA = ZoneInfo("America/Bogota")
BASE_URL = "https://www.lariviera.co"
SITEMAP_PRODUCTOS_URL = f"{BASE_URL}/store-products-sitemap.xml"
RUTA_SELECCION = Path("db/seleccion_inicial.txt")
DIR_SALIDA = Path("datos_privados/la_riviera")

UMBRAL_COINCIDENCIA = 0.6
MAX_BLOQUEOS_SEGUIDOS = 3
STATUS_BLOQUEO = {403, 429}
STOPWORDS = {"para", "hombre", "mujer", "edp", "edt", "eau", "de", "parfum",
             "toilette", "ml", "oz", "the", "and"}


# ---------------------------------------------------------------- Sitemap y filtro

def extraer_urls_sitemap(xml_texto: str) -> list[str]:
    """Extrae URLs únicas de <loc> desde el XML del sitemap de productos."""
    urls = re.findall(r"<loc>\s*([^<]+?)\s*</loc>", xml_texto, flags=re.IGNORECASE)
    return list(dict.fromkeys(html_lib.unescape(u.strip()) for u in urls if u.strip()))


def _tokens(texto: str) -> set[str]:
    """Tokens relevantes: unifica '9 pm' y descarta tamaños, stopwords y palabras cortas."""
    norm = normalizar_texto(texto)
    norm = re.sub(r"\b9\s*p\s*m\b", "9pm", norm)
    norm = re.sub(r"\b\d+\s*ml\b", " ", norm)
    return {t for t in norm.split() if len(t) >= 3 and t not in STOPWORDS}


def filtrar_urls_por_catalogo(
    urls: list[str], alias_list: list[str], umbral: float = UMBRAL_COINCIDENCIA
) -> list[str]:
    """Conserva las URLs cuyo slug cubre al menos `umbral` de los tokens de algún alias."""
    grupos = [g for g in (_tokens(a) for a in alias_list) if g]
    if not grupos:
        return urls
    filtradas: list[str] = []
    for url in urls:
        slug = _tokens(unquote(urlparse(url).path.rsplit("/", 1)[-1]).replace("-", " "))
        if any(len(g & slug) / len(g) >= umbral for g in grupos):
            filtradas.append(url)
    return filtradas


# ---------------------------------------------------------------- Parseo

def _get(d: dict[str, Any], clave: str) -> Any:
    """Lee una clave sin distinguir mayúsculas (offers / Offers)."""
    clave = clave.lower()
    return next((v for k, v in d.items() if k.lower() == clave), None)


def _texto(valor: Any) -> str:
    return html_lib.unescape(str(valor or "")).strip()


def _parsear_json_ld_producto(raw_html: str) -> dict[str, Any]:
    """Devuelve el primer nodo JSON-LD de tipo Product."""
    for match in re.finditer(
        r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        raw_html,
        flags=re.DOTALL | re.IGNORECASE,
    ):
        try:
            # Sin unescape previo: un &quot; convertido en comilla rompería el JSON.
            data = json.loads(match.group(1).strip(), strict=False)
        except json.JSONDecodeError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if not isinstance(item, dict):
                continue
            graph = item.get("@graph")
            for nodo in graph if isinstance(graph, list) else [item]:
                if not isinstance(nodo, dict):
                    continue
                tipo = nodo.get("@type")
                if "Product" in (tipo if isinstance(tipo, list) else [tipo]):
                    return nodo
    return {}


def _extraer_meta_contenido(raw_html: str, propiedad: str) -> str:
    """Extrae el content de una etiqueta <meta property|name=...>."""
    for tag in re.findall(r"<meta\b[^>]*>", raw_html, flags=re.IGNORECASE):
        if re.search(rf'(?:property|name)=["\']{re.escape(propiedad)}["\']', tag, re.IGNORECASE):
            m = re.search(r'content=(["\'])(.*?)\1', tag, re.IGNORECASE | re.DOTALL)
            return _texto(m.group(2)) if m else ""
    return ""


def _parsear_precio_numero(valor_str: str) -> float | None:
    """Convierte '494900', '$ 494.900', '494,900.00' o '494.900,00' a float."""
    limpio = re.sub(r"[^\d.,]", "", valor_str or "").strip(".,")
    if not limpio:
        return None
    # Decimales = 1 o 2 dígitos finales; los demás puntos y comas son de miles.
    m = re.fullmatch(r"(.*?)(?:[.,](\d{1,2}))?", limpio)
    entero = re.sub(r"[.,]", "", m.group(1))
    if not entero:
        return None
    valor = float(f"{entero}.{m.group(2) or 0}")
    return round(valor, 2) if valor > 0 else None


def _extraer_precio_tachado(raw_html: str) -> float | None:
    """Precio anterior (tachado) de la ficha. Selector típico de Wix: VERIFICAR en el sitio."""
    m = re.search(r'data-hook=["\']formatted-secondary-price["\'][^>]*>([^<]+)<', raw_html)
    return _parsear_precio_numero(html_lib.unescape(m.group(1))) if m else None


def _extraer_marca_desde_nombre_o_slug(nombre: str, url: str) -> str:
    """Infiere la marca antes de la primera coma o del primer segmento del slug."""
    if "," in nombre:
        primera = nombre.split(",", 1)[0].strip()
        if 2 <= len(primera) <= 40:
            return primera
    slug = urlparse(url).path.rsplit("/", 1)[-1]
    partes = [p for p in slug.split("-") if p and not p.isdigit()]
    return partes[0].capitalize() if partes else ""


def _limpiar_titulo_para_alias(nombre: str) -> str:
    """Quita códigos internos (ej. H525-010) y concentraciones para cruzar alias."""
    s = re.sub(r"\b(?:COD\.\s*)?[A-Z]{1,5}\d{0,3}-\d{3}\b", " ", nombre)
    s = re.sub(r"\b(?:eau de parfum|eau de toilette|edp|edt|parfum|extrait|cologne|sp|spray)\b",
               " ", s, flags=re.IGNORECASE)
    s = re.sub(r"\b9\s*p\.?\s*m\b\.?", "9pm", s, flags=re.IGNORECASE)
    return " ".join(s.replace(",", " ").split())


def _titulo_con_concentracion(nombre: str) -> str:
    """Igual que _limpiar_titulo_para_alias pero conserva EDP/EDT/Parfum/Extrait (normalizados)."""
    s = re.sub(r"\b(?:COD\.\s*)?[A-Z]{1,5}\d{0,3}-\d{3}\b", " ", nombre)
    s = re.sub(r"\beau de parfum\b", "edp", s, flags=re.IGNORECASE)
    s = re.sub(r"\beau de toilette\b", "edt", s, flags=re.IGNORECASE)
    s = re.sub(r"\b(?:sp|spray)\b", " ", s, flags=re.IGNORECASE)
    s = re.sub(r"\b9\s*p\.?\s*m\b\.?", "9pm", s, flags=re.IGNORECASE)
    return " ".join(s.replace(",", " ").split())


def _resolver_alias(nombre: str, nombre_sin_conc: str, marca: str, catalogo_alias: list[str]) -> tuple[str, str]:
    """Primero busca un alias que incluya la concentración; si no, uno sin ella. Devuelve (alias, candidato)."""
    alias = (cruzar_alias(_titulo_con_concentracion(nombre), marca, catalogo_alias)
             or cruzar_alias(nombre_sin_conc, marca, catalogo_alias))
    candidato = "" if alias else candidato_alias(nombre_sin_conc, marca, catalogo_alias)
    return alias, candidato


# ---------------------------------------------------------------- Registros

def _marcas_de_tiempo(ahora_utc: datetime) -> dict[str, str]:
    bog = ahora_utc.astimezone(TZ_BOGOTA)
    return {
        "fecha_captura": bog.strftime("%Y-%m-%d"),
        "hora_bogota": bog.isoformat(timespec="seconds"),
        "hora_utc": ahora_utc.isoformat(timespec="seconds"),
    }


def _registro(url: str, fuente: str, ahora_utc: datetime, **campos: Any) -> RegistroCaptura:
    """RegistroCaptura con valores por defecto de error; `campos` los sobrescribe."""
    base: dict[str, Any] = dict(
        **_marcas_de_tiempo(ahora_utc),
        fuente=fuente, url=url, alias_catalogo="", nombre_producto="", marca="",
        concentracion="other", tipo_presentacion="bottle", size_ml=None,
        precio=None, precio_normal=None, precio_oferta=None, moneda="COP",
        disponible="desconocido", estado_stock="error", cantidad_stock=None,
        estado_captura="error",
    )
    base.update(campos)
    return RegistroCaptura(**base)


def parsear_ficha_riviera(
    raw_html: str,
    url: str,
    *,
    fuente: str,
    catalogo_alias: list[str],
    ahora_utc: datetime,
) -> RegistroCaptura:
    """Construye un RegistroCaptura a partir del HTML de una ficha de La Riviera."""
    prod = _parsear_json_ld_producto(raw_html)
    offers = _get(prod, "offers")
    if isinstance(offers, list):
        offers = offers[0] if offers else {}
    if not isinstance(offers, dict):
        offers = {}

    nombre = _texto(_get(prod, "name"))
    if not nombre:
        nombre = _extraer_meta_contenido(raw_html, "og:title").split("|", 1)[0].strip()
    descripcion = _texto(_get(prod, "description"))
    sku = _texto(_get(prod, "sku"))

    precio = _parsear_precio_numero(_extraer_meta_contenido(raw_html, "product:price:amount"))
    if precio is None:
        precio = _parsear_precio_numero(str(_get(offers, "price") or _get(offers, "lowPrice") or ""))
    moneda = (_texto(_get(offers, "priceCurrency"))
              or _extraer_meta_contenido(raw_html, "product:price:currency") or "COP")

    disponibilidad = _texto(_get(offers, "availability"))
    if "instock" in disponibilidad.lower():
        disponible, estado_stock = "si", "en_stock"
    elif "outofstock" in disponibilidad.lower():
        disponible, estado_stock = "no", "agotado"
    else:
        disponible, estado_stock = "desconocido", "desconocido"

    if not nombre or precio is None:
        return _registro(
            url, fuente, ahora_utc,
            nombre_producto=nombre, precio=precio, moneda=moneda, sku_proveedor=sku,
            disponible=disponible, estado_stock=estado_stock,
            detalle_error="No se pudo extraer título o precio de la ficha HTML.",
            raw_payload={"url": url, "has_ld_json": bool(prod)},
        )

    # Precio normal solo si hay evidencia de descuento; si no, queda en None.
    anterior = _extraer_precio_tachado(raw_html)
    hay_oferta = anterior is not None and anterior > precio

    # Nombre y slug primero; la descripción solo como respaldo.
    slug = unquote(urlparse(url).path.rsplit("/", 1)[-1])
    principal = f"{nombre} {slug}"
    size_ml, tipo = extraer_size_ml(principal)
    if size_ml is None:
        size_ml, tipo_desc = extraer_size_ml(descripcion)
        if tipo == "bottle":
            tipo = tipo_desc
    concentracion = extraer_concentracion(principal)
    if concentracion == "other":
        concentracion = extraer_concentracion(descripcion)

    marca = _extraer_marca_desde_nombre_o_slug(nombre, url)
    nombre_alias = _limpiar_titulo_para_alias(nombre)
    alias, candidato = _resolver_alias(nombre, nombre_alias, marca, catalogo_alias)

    # Si alias y ficha declaran concentraciones distintas, queda para revisión manual.
    if alias:
        conc_alias = extraer_concentracion(alias)
        if "other" not in (conc_alias, concentracion) and conc_alias != concentracion:
            alias, candidato = "", alias

    return _registro(
        url, fuente, ahora_utc,
        alias_catalogo=alias, alias_candidato=candidato, nombre_producto=nombre,
        marca=marca, concentracion=concentracion, tipo_presentacion=tipo, size_ml=size_ml,
        precio=precio,
        precio_normal=anterior if hay_oferta else None,
        precio_oferta=precio if hay_oferta else None,
        moneda=moneda, disponible=disponible, estado_stock=estado_stock,
        estado_captura="ok", sku_proveedor=sku,
        raw_payload={"source_type": "retail_pvp", "url": url, "sku": sku, "name": nombre,
                     "price": precio, "currency": moneda, "availability": disponibilidad},
    )


# ---------------------------------------------------------------- Ejecución

def _sin_payload(reg: RegistroCaptura) -> dict[str, Any]:
    datos = asdict(reg)
    datos.pop("raw_payload", None)
    return datos


def _gate_rechaza(gate: Any) -> bool:
    """Interpreta el gate. AJUSTAR según lo que devuelva evaluar_gate_politicas."""
    if isinstance(gate, bool):
        return not gate
    if isinstance(gate, dict) and "robots_txt" in gate:
        return getattr(gate["robots_txt"], "estado", "") != "ok"
    for clave in ("permitido", "permitir", "ok"):
        valor = gate.get(clave) if isinstance(gate, dict) else getattr(gate, clave, None)
        if isinstance(valor, bool):
            return not valor
    log.warning("Formato de gate no reconocido; se continúa: %r", gate)
    return False


def cargar_alias_catalogo() -> list[str]:
    """Alias de nombre de TODOS los perfumes desde la base; si falla, usa db/seleccion_inicial.txt."""
    try:
        from core.db import get_conn
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT alias_norm FROM product_aliases WHERE alias_type = 'name' ORDER BY alias_norm")
            alias = [r[0] for r in cur.fetchall() if r[0]]
        if alias:
            log.info("Alias del catálogo leídos de la base: %d", len(alias))
            return alias
    except Exception as exc:
        log.warning("No se pudieron leer los alias de la base (%s); se usa %s", exc, RUTA_SELECCION)
    return cargar_seleccion_inicial(RUTA_SELECCION)


async def ejecutar_riviera(
    *,
    fuente: str = "La Riviera Retail",
    limite: int | None = None,
    sin_filtro: bool = False,
    persistir: bool = False,
    pausa_min: float = 10.0,
    pausa_max: float = 14.0,
    umbral: float = UMBRAL_COINCIDENCIA,
) -> list[RegistroCaptura]:
    inicio = datetime.now(timezone.utc)
    catalogo_alias = cargar_alias_catalogo()
    from dotenv import load_dotenv
    load_dotenv()  # lee DEMAND_RADAR_CONTACTO del archivo .env del proyecto
    contacto = os.getenv("DEMAND_RADAR_CONTACTO")
    if not contacto:
        raise RuntimeError("Define DEMAND_RADAR_CONTACTO con tu correo antes de ejecutar.")

    DIR_SALIDA.mkdir(parents=True, exist_ok=True)
    stamp = inicio.astimezone(TZ_BOGOTA).strftime("%Y%m%d_%H%M%S")
    slug_fuente = normalizar_texto(fuente).replace(" ", "_") or "la_riviera_retail"
    ruta_csv = DIR_SALIDA / f"{slug_fuente}_{stamp}.csv"
    ruta_jsonl = DIR_SALIDA / f"{slug_fuente}_{stamp}.jsonl"
    registros: list[RegistroCaptura] = []

    async with DescargadorWeb(
        f"demand_radar/1.0 (+mailto:{contacto})",
        por_sitio=1,
        pausa_min=pausa_min,
        pausa_max=pausa_max,
        respetar_robots=True,
        politica_bloqueo=politica_escalada_adaptativa,
    ) as dl:
        gate = await evaluar_gate_politicas(dl, BASE_URL)
        log.info("Gate políticas La Riviera: %s", gate)
        if _gate_rechaza(gate):
            raise RuntimeError(f"El gate de políticas no permite continuar: {gate}")

        res_sm = await dl.obtener(SITEMAP_PRODUCTOS_URL)
        if not res_sm.ok or not res_sm.texto:
            raise RuntimeError(f"No se pudo descargar el sitemap ({res_sm.estado}): {res_sm.error}")

        urls = extraer_urls_sitemap(res_sm.texto)
        log.info("URLs en el sitemap: %d", len(urls))
        if not sin_filtro and catalogo_alias:
            urls = filtrar_urls_por_catalogo(urls, catalogo_alias, umbral)
            log.info("URLs tras filtrar por catálogo: %d", len(urls))
        if limite is not None and limite > 0:
            urls = urls[:limite]

        bloqueos = 0
        try:
            with ruta_jsonl.open("w", encoding="utf-8") as f_jsonl:
                for idx, url in enumerate(urls, start=1):
                    log.info("[%d/%d] %s", idx, len(urls), url)
                    status = None
                    try:
                        res = await dl.obtener(url)
                        status = getattr(res, 'codigo', None)
                        ahora = datetime.now(timezone.utc)
                        if res.ok and res.texto:
                            reg = parsear_ficha_riviera(
                                res.texto, url, fuente=fuente,
                                catalogo_alias=catalogo_alias, ahora_utc=ahora,
                            )
                        else:
                            reg = _registro(
                                url, fuente, ahora,
                                detalle_error=f"Estado={res.estado} HTTP={getattr(res, 'codigo', None)} Error={res.error}",
                            )
                    except Exception as exc:  # una ficha mala no tumba la corrida
                        log.exception("Error procesando %s", url)
                        reg = _registro(url, fuente, datetime.now(timezone.utc),
                                        detalle_error=repr(exc))

                    registros.append(reg)
                    f_jsonl.write(json.dumps(_sin_payload(reg), ensure_ascii=False) + "\n")
                    f_jsonl.flush()

                    bloqueos = bloqueos + 1 if status in STATUS_BLOQUEO else 0
                    if bloqueos >= MAX_BLOQUEOS_SEGUIDOS:
                        log.error("%d bloqueos seguidos: se detiene la corrida.", bloqueos)
                        break
        finally:
            # También se ejecuta si se interrumpe con Ctrl+C.
            with ruta_csv.open("w", newline="", encoding="utf-8") as f_csv:
                writer = csv.DictWriter(f_csv, fieldnames=CSV_COLUMNAS, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(asdict(r) for r in registros)
            log.info("Exportado CSV: %s | JSONL: %s", ruta_csv, ruta_jsonl)

    if persistir and registros:
        persistir_en_postgres(registros, fuente_nombre=fuente, base_url=BASE_URL, ahora_utc=inicio)
        log.info("Persistencia en PostgreSQL completada para '%s'.", fuente)

    return registros


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Scraper de precios retail para La Riviera")
    p.add_argument("--fuente", default="La Riviera Retail", help="Nombre de la fuente")
    p.add_argument("--limite", type=int, default=None, help="Máximo de fichas a descargar")
    p.add_argument("--sin-filtro", action="store_true", help="No filtrar por el catálogo")
    p.add_argument("--umbral", type=float, default=UMBRAL_COINCIDENCIA,
                   help="Proporción mínima de tokens de un alias presentes en el slug (0-1)")
    p.add_argument("--persistir", action="store_true", help="Inserta en PostgreSQL")
    p.add_argument("--pausa-min", type=float, default=10.0, help="Pausa mínima (s)")
    p.add_argument("--pausa-max", type=float, default=14.0, help="Pausa máxima (s)")
    return p


def main() -> None:
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    asyncio.run(ejecutar_riviera(**vars(_build_parser().parse_args())))


if __name__ == "__main__":
    main()
