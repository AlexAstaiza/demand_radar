"""
descargador_web.py: descarga páginas y APIs rápido, con buenos modales y sin caerse.

Versión mejorada de ResilientFetcher. Necesita Python 3.10 o más y httpx
(pip install httpx).

QUÉ HACE
- Usa un solo cliente HTTP y reutiliza las conexiones.
- Respeta robots.txt como pide el RFC 9309: la regla más específica gana, entiende
  los comodines * y $, y aplica Crawl-delay.
- Va a un ritmo por sitio: pausa con azar entre peticiones al mismo sitio y un
  máximo de descargas simultáneas por sitio y en total.
- Reintenta solo lo pasajero: cortes de red, tiempo agotado y los códigos 408, 429,
  500, 502, 503, 504 y 520 a 524. Un 404 o un 403 no se reintentan.
- Respeta Retry-After en segundos o como fecha, y la espera vale para todo el sitio.
- Se detiene ante bloqueos. Si el sitio pide verificación humana (CAPTCHA) o niega
  el acceso varias veces seguidas, no le vuelve a pedir nada en esta corrida y lo
  informa. No cambia de identidad ni de proxy para entrar.
- Pone tope de tiempo total y de tamaño a cada descarga.
- Hace peticiones condicionales: con el ETag o el Last-Modified de la vez anterior,
  si la página no cambió el servidor responde 304 y no se descarga de nuevo.
- Devuelve un Resultado con el estado, el código HTTP, la URL final, el contenido
  y el motivo de cada falla.

USO
    import asyncio
    from descargador_web import DescargadorWeb

    async def main():
        async with DescargadorWeb(agente="MiProyecto/1.0 (+mailto:tu-correo@ejemplo.com)") as d:
            r = await d.obtener("https://example.com/")
            if r.ok:
                print(r.texto[:200])
            else:
                print(r.estado, r.detalle)

            async for r in d.iterar(["https://example.com/", "https://example.org/"]):
                print(r.estado, r.codigo, r.url)

    asyncio.run(main())

ESTADOS DE UN RESULTADO
    ok                Se descargó.
    sin_cambios       304: no cambió desde la vez anterior (petición condicional).
    no_encontrado     404 o 410.
    bloqueado         401, 403, 451 o verificación humana. No se reintenta.
    robots            robots.txt no permite leer esa ruta.
    pausado           El sitio quedó en pausa en esta corrida; no se le pidió nada.
    error_http        Otro código HTTP, o una falla pasajera que siguió tras los reintentos.
    error_red         Corte de red o tiempo agotado tras los reintentos.
    demasiado_grande  Supera tamano_maximo.
    url_invalida      URL mal escrita o que no es http/https.
"""
from __future__ import annotations

import asyncio
import codecs
import email.utils
import json
import logging
import random
import re
import time
from dataclasses import dataclass, field
from datetime import timezone
from functools import cached_property
from typing import AsyncIterator, Iterable, NamedTuple
from urllib.parse import urljoin, urlsplit

import httpx

__all__ = ["DescargadorWeb", "Resultado", "ReglasRobots", "segundos_retry_after"]

log = logging.getLogger("descargador_web")

OK, SIN_CAMBIOS, NO_ENCONTRADO = "ok", "sin_cambios", "no_encontrado"
BLOQUEADO, ROBOTS, PAUSADO = "bloqueado", "robots", "pausado"
ERROR_HTTP, ERROR_RED = "error_http", "error_red"
DEMASIADO_GRANDE, URL_INVALIDA = "demasiado_grande", "url_invalida"

REINTENTABLES = frozenset({408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524})
REDIRECCIONES = frozenset({301, 302, 303, 307, 308})
# Títulos de páginas de verificación. Solo se miran en respuestas 403, 429 y 503:
# en una página normal (200) darían falsos positivos, como un formulario con reCAPTCHA.
TITULOS_DE_VERIFICACION = ("just a moment", "attention required", "captcha", "verify you are human")
ROBOTS_MAX_BYTES = 512 * 1024          # el RFC 9309 pide leer al menos 500 KiB
ROBOTS_VIGENCIA_S = 24 * 3600          # y no usar la copia guardada más de 24 horas
ROBOTS_VIGENCIA_FALLA_S = 10 * 60      # si no se pudo leer, se vuelve a intentar a los 10 min
CUERPO_ERROR_MAX = 64 * 1024           # de una respuesta de error basta el comienzo

_FIN, _REINTENTAR = "fin", "reintentar"


# ------------------------------------------------------------------ resultado
@dataclass
class Resultado:
    """Lo que pasó con una URL. `ok` es True solo si se descargó."""
    url: str
    estado: str
    codigo: int | None = None
    url_final: str | None = None
    contenido: bytes = field(default=b"", repr=False)
    tipo: str = ""
    codificacion: str = "utf-8"
    etag: str | None = None
    modificado: str | None = None
    intentos: int = 0
    segundos: float = 0.0
    detalle: str = ""

    @property
    def ok(self) -> bool:
        return self.estado == OK

    @cached_property
    def texto(self) -> str:
        return self.contenido.decode(self.codificacion, errors="replace")

    def json(self):
        return json.loads(self.contenido)


# ------------------------------------------------------------------ utilidades
def segundos_retry_after(valor: str | None) -> float | None:
    """Retry-After viene en segundos ("120") o como fecha HTTP. Devuelve segundos o None.
    A una fecha se le suma 1 s: no trae fracciones de segundo y no hay que llegar antes."""
    if not valor:
        return None
    valor = valor.strip()
    if valor.isdigit():
        return float(valor)
    try:
        fecha = email.utils.parsedate_to_datetime(valor)
    except (TypeError, ValueError, IndexError):
        return None
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=timezone.utc)
    return max(0.0, fecha.timestamp() - time.time()) + 1.0


def _codificacion(tipo: str, contenido: bytes) -> str:
    """Charset del encabezado, o el de <meta charset> en HTML; si no hay, UTF-8."""
    m = re.search(r"charset=[\"']?([\w.:-]+)", tipo, re.I)
    nombre = m.group(1) if m else None
    if nombre is None and "html" in tipo.lower():
        m = re.search(rb"<meta[^>]+charset=[\"']?([\w.:-]+)", contenido[:4096], re.I)
        nombre = m.group(1).decode("ascii", "ignore") if m else None
    try:
        nombre = codecs.lookup(nombre or "utf-8").name
    except LookupError:
        return "utf-8"
    # Como los navegadores: una página que dice ISO-8859-1 o ASCII se lee como windows-1252.
    return "cp1252" if nombre in ("iso8859-1", "ascii") else nombre


def _titulo(contenido: bytes) -> str:
    m = re.search(rb"<title[^>]*>(.*?)</title>", contenido[:16384], re.I | re.S)
    return m.group(1).decode("utf-8", "replace").strip().lower() if m else ""


class _Respuesta(NamedTuple):
    codigo: int
    encabezados: httpx.Headers
    contenido: bytes
    url: str


def _desafio(resp: _Respuesta) -> str:
    """Quién pidió verificación humana, o "" si la respuesta no es una página de verificación."""
    h = resp.encabezados
    if h.get("cf-mitigated", "").lower() == "challenge":          # documentado por Cloudflare
        return "Cloudflare"
    if h.get("x-amzn-waf-action", "").lower() in ("captcha", "challenge"):   # documentado por AWS WAF
        return "AWS WAF"
    if resp.codigo in (403, 429, 503):
        titulo = _titulo(resp.contenido)
        if any(t in titulo for t in TITULOS_DE_VERIFICACION):
            return "página de verificación"
    return ""


def _describir_error(e: BaseException) -> str:
    texto = str(e).strip()
    return f"falla de red ({type(e).__name__}{': ' + texto[:120] if texto else ''})"


# ------------------------------------------------------------------ robots.txt (RFC 9309)
_NO_RESERVADOS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


def _normalizar_ruta(ruta: str) -> str:
    """Decodifica %XX de caracteres no reservados y codifica lo que no es ASCII,
    para comparar ruta y regla octeto a octeto, como pide el RFC 9309."""
    def decodificar(m: re.Match) -> str:
        c = chr(int(m.group(1), 16))
        return c if c in _NO_RESERVADOS else "%" + m.group(1).upper()
    ruta = re.sub(r"%([0-9A-Fa-f]{2})", decodificar, ruta)
    return "".join(c if ord(c) < 128 else "".join(f"%{b:02X}" for b in c.encode("utf-8")) for c in ruta)


def _coincide(patron: str, ruta: str) -> bool:
    """¿La regla cubre el comienzo de la ruta? Entiende * y $ final.
    Recorre posiciones en vez de usar expresiones regulares, así un robots.txt
    malicioso no puede trabar el programa."""
    fin = patron.endswith("$")
    if fin:
        patron = patron[:-1]
    posiciones = [0]
    for c in patron:
        if c == "*":
            posiciones = list(range(posiciones[0], len(ruta) + 1))
        else:
            posiciones = [p + 1 for p in posiciones if p < len(ruta) and ruta[p] == c]
            if not posiciones:
                return False
    return posiciones[-1] == len(ruta) if fin else True


class ReglasRobots:
    """robots.txt de un sitio, ya filtrado para nuestro agente."""

    def __init__(self, reglas: Iterable[tuple[bool, str]] = (), retraso: float | None = None,
                 denegar_todo: bool = False, motivo: str = ""):
        self.reglas = list(reglas)          # (permitir, patrón normalizado)
        self.retraso = retraso              # Crawl-delay, en segundos
        self.denegar_todo = denegar_todo
        self.motivo = motivo

    @classmethod
    def desde_texto(cls, texto: str, token: str) -> "ReglasRobots":
        """Interpreta robots.txt y se queda con los grupos de `token` o, si no hay, con los de *."""
        grupos: list[dict] = []
        actual: dict | None = None
        leyendo_agentes = False
        for linea in texto.lstrip("﻿").splitlines():
            linea = linea.split("#", 1)[0].strip()
            if ":" not in linea:
                continue
            clave, valor = (s.strip() for s in linea.split(":", 1))
            clave = clave.lower()
            if clave == "user-agent":
                if not leyendo_agentes:
                    actual = {"agentes": set(), "reglas": [], "retraso": None}
                    grupos.append(actual)
                    leyendo_agentes = True
                m = re.match(r"\*|[A-Za-z_-]+", valor)
                if m:
                    actual["agentes"].add(m.group(0).lower())
            elif clave in ("allow", "disallow", "crawl-delay"):
                if actual is None:
                    continue                 # reglas antes de cualquier User-agent: no cuentan
                leyendo_agentes = False
                if clave == "crawl-delay":
                    try:
                        actual["retraso"] = float(valor)
                    except ValueError:
                        pass
                elif valor:                  # "Disallow:" vacío no prohíbe nada
                    patron = valor if valor.startswith(("/", "*")) else "/" + valor
                    actual["reglas"].append((clave == "allow", _normalizar_ruta(patron)))
        token = token.lower()
        propios = [g for g in grupos if token and token in g["agentes"]]
        elegidos = propios or [g for g in grupos if "*" in g["agentes"]]
        retrasos = [g["retraso"] for g in elegidos if g["retraso"] is not None]
        return cls([r for g in elegidos for r in g["reglas"]], max(retrasos) if retrasos else None)

    def permite(self, ruta: str) -> bool:
        """La regla con el patrón más largo decide; si empatan, gana Allow."""
        if self.denegar_todo:
            return False
        ruta = _normalizar_ruta(ruta or "/")
        if ruta == "/robots.txt":
            return True
        mejor: tuple[int, bool] | None = None
        for permitir, patron in self.reglas:
            if _coincide(patron, ruta):
                candidato = (len(patron), permitir)
                if mejor is None or candidato > mejor:
                    mejor = candidato
        return True if mejor is None else mejor[1]


# ------------------------------------------------------------------ estado por sitio
class _DemasiadoGrande(Exception):
    pass


class _SitioPausado(Exception):
    pass


@dataclass
class _Sitio:
    nombre: str
    sem: asyncio.Semaphore
    candado: asyncio.Lock = field(default_factory=asyncio.Lock)
    ultimo: float = float("-inf")        # cuándo empezó la última petición
    pausa_hasta: float = 0.0             # espera pedida por el sitio (Retry-After) o por fallas
    retraso: float = 0.0                 # Crawl-delay
    pausado_por: str = ""                # si no está vacío, no se le pide nada más
    fallos_seguidos: int = 0


# ------------------------------------------------------------------ descargador
class DescargadorWeb:
    """Descargador asíncrono con buenos modales. Úsalo con `async with`; si no, llama
    `await d.cerrar()` al terminar. Usa cada descargador dentro de un mismo asyncio.run()."""

    def __init__(
        self,
        agente: str,
        *,
        idioma: str = "es-CO,es;q=0.9,en;q=0.8",
        por_sitio: int = 2,
        total: int = 10,
        pausa_min: float = 1.0,
        pausa_max: float = 2.5,
        reintentos: int = 3,
        espera_base: float = 1.5,
        espera_maxima: float = 60.0,
        tiempo_conexion: float = 8.0,
        tiempo_lectura: float = 15.0,
        tiempo_total: float = 30.0,
        tamano_maximo: int = 10 * 1024 * 1024,
        respetar_robots: bool = True,
        tope_fallos_seguidos: int = 3,
        redirecciones: int = 5,
        proxy: str | None = None,
        transporte: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """
        agente               User-Agent que te identifica, con un contacto.
                             Ej.: "MiProyecto/1.0 (+mailto:tu-correo@ejemplo.com)".
        idioma               Accept-Language por defecto; cada petición puede cambiarlo.
        por_sitio, total     Descargas simultáneas por sitio y en total.
        pausa_min/pausa_max  Segundos entre el inicio de dos peticiones al mismo sitio (al azar).
        reintentos           Reintentos ante fallas pasajeras, además del primer intento.
        espera_base          Base de la espera creciente entre reintentos.
        espera_maxima        Si el sitio pide esperar más que esto, queda en pausa en la corrida.
        tiempo_*             Límites de conexión, de lectura y total por intento, en segundos.
        tamano_maximo        Bytes máximos por descarga, ya descomprimidos.
        respetar_robots      Déjalo en True. Ponlo en False solo con tus propios sitios o con
                             permiso escrito del dueño.
        tope_fallos_seguidos 403 o fallas agotadas seguidas que ponen el sitio en pausa.
        proxy                Un proxy fijo, si tu red lo necesita.
        transporte           Solo para pruebas (httpx.MockTransport).
        """
        if not agente or not agente.strip():
            raise ValueError("agente es obligatorio: identifica tu programa y pon un contacto")
        if pausa_min < 0 or pausa_max < pausa_min:
            raise ValueError("pausa_min debe ser >= 0 y pausa_max >= pausa_min")
        if not any(s in agente for s in ("@", "http", "mailto:")):
            log.warning("El agente no trae contacto. Agrega un correo o una web para que "
                        "el dueño del sitio pueda escribirte si algo le molesta.")
        self.agente = agente.strip()
        m = re.match(r"[A-Za-z_-]+", self.agente)
        self._token = m.group(0).lower() if m else ""      # nombre con el que se busca en robots.txt
        self.idioma = idioma
        self.por_sitio = max(1, por_sitio)
        self.total = max(1, total)
        self.pausa_min, self.pausa_max = pausa_min, pausa_max
        self.reintentos = max(0, reintentos)
        self.espera_base, self.espera_maxima = espera_base, espera_maxima
        self.tiempo_conexion, self.tiempo_lectura, self.tiempo_total = tiempo_conexion, tiempo_lectura, tiempo_total
        self.tamano_maximo = tamano_maximo
        self.respetar_robots = respetar_robots
        self.tope_fallos_seguidos = max(1, tope_fallos_seguidos)
        self.redirecciones = redirecciones
        self.proxy = proxy
        self._transporte = transporte
        self._cliente: httpx.AsyncClient | None = None
        self._sem_total: asyncio.Semaphore | None = None
        self._sitios: dict[str, _Sitio] = {}
        self._robots_cache: dict[str, tuple[float, ReglasRobots]] = {}
        self._robots_candados: dict[str, asyncio.Lock] = {}

    # ---------------------------------------------------------- ciclo de vida
    async def __aenter__(self) -> "DescargadorWeb":
        self._abrir()
        return self

    async def __aexit__(self, *_exc) -> None:
        await self.cerrar()

    def _abrir(self) -> None:
        if self._cliente is not None:
            return
        self._sem_total = asyncio.Semaphore(self.total)
        self._sitios.clear()
        self._robots_cache.clear()
        self._robots_candados.clear()
        opciones = dict(
            # Sin Accept-Encoding a mano: httpx anuncia solo las compresiones que sabe abrir.
            headers={"User-Agent": self.agente, "Accept-Language": self.idioma,
                     "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8"},
            timeout=httpx.Timeout(self.tiempo_lectura, connect=self.tiempo_conexion),
            limits=httpx.Limits(max_connections=self.total, max_keepalive_connections=self.total),
            follow_redirects=False,          # las redirecciones se siguen a mano, sitio por sitio
            max_redirects=self.redirecciones,
        )
        if self._transporte is not None:
            opciones["transport"] = self._transporte
        elif self.proxy:
            opciones["proxy"] = self.proxy
        self._cliente = httpx.AsyncClient(**opciones)

    async def cerrar(self) -> None:
        if self._cliente is not None:
            await self._cliente.aclose()
            self._cliente = None

    # ---------------------------------------------------------- uso público
    async def obtener(self, url: str, *, idioma: str | None = None, etag: str | None = None,
                      modificado: str | None = None, encabezados: dict | None = None) -> Resultado:
        """Descarga una URL. Nunca lanza excepciones por fallas de red o HTTP: mira `estado`.

        etag / modificado: el ETag y el Last-Modified que devolvió la descarga anterior.
        Si la página no cambió, el resultado queda en "sin_cambios" y no se descarga.
        """
        self._abrir()
        inicio = time.monotonic()
        res = Resultado(url=url, estado=ERROR_RED, etag=etag, modificado=modificado)
        extra = dict(encabezados or {})
        if idioma:
            extra["Accept-Language"] = idioma
        if etag:
            extra["If-None-Match"] = etag
        if modificado:
            extra["If-Modified-Since"] = modificado
        sitio = None
        for intento in range(1, self.reintentos + 2):
            res.intentos = intento
            accion, sitio = await self._un_intento(url, extra, res, intento)
            if accion == _FIN:
                break
        else:                                # se acabaron los reintentos
            if sitio is not None:
                self._anotar_fallo(sitio)
        res.segundos = round(time.monotonic() - inicio, 2)
        self._registrar(res)
        return res

    async def obtener_texto(self, url: str) -> str | None:
        """Igual que el fetch() de antes: el texto si se descargó, o None."""
        r = await self.obtener(url)
        return r.texto if r.ok else None

    async def iterar(self, urls: Iterable[str], **opciones) -> AsyncIterator[Resultado]:
        """Devuelve los resultados a medida que terminan. Sirve para listas largas:
        nunca hay más de `total` descargas en curso ni miles de tareas en memoria."""
        async for _, r in self._iterar(urls, opciones):
            yield r

    async def obtener_varios(self, urls: Iterable[str], **opciones) -> list[Resultado]:
        """Descarga todas y devuelve los resultados en el mismo orden de `urls`."""
        urls = list(urls)
        salida: list[Resultado | None] = [None] * len(urls)
        async for i, r in self._iterar(urls, opciones):
            salida[i] = r
        return salida  # type: ignore[return-value]

    # ---------------------------------------------------------- un intento (con redirecciones)
    async def _un_intento(self, url: str, extra: dict, res: Resultado, intento: int):
        actual, sitio = url, None
        for _ in range(self.redirecciones + 1):
            try:
                partes = urlsplit(actual)
                nombre = partes.hostname or ""
                if not re.fullmatch(r"[\w.-]+|[0-9A-Fa-f:.]+", nombre):   # p. ej. un espacio en el dominio
                    raise ValueError(nombre)
                host = nombre + (f":{partes.port}" if partes.port else "")
            except ValueError:
                partes, host = None, ""
            if partes is None or partes.scheme not in ("http", "https") or not host:
                res.estado, res.detalle = URL_INVALIDA, f"no es una URL http(s) válida: {actual[:200]}"
                return _FIN, sitio
            sitio = self._sitio(host)
            if sitio.pausado_por:
                res.estado, res.detalle = PAUSADO, sitio.pausado_por
                return _FIN, sitio
            try:
                if self.respetar_robots:
                    reglas = await self._robots(f"{partes.scheme}://{host}", sitio)
                    ruta = (partes.path or "/") + (f"?{partes.query}" if partes.query else "")
                    if not reglas.permite(ruta):
                        res.estado = ROBOTS
                        res.detalle = reglas.motivo or f"robots.txt no permite leer {ruta[:200]}"
                        return _FIN, sitio
                resp = await self._peticion_educada(sitio, actual, extra)
            except _SitioPausado as e:
                res.estado, res.detalle = PAUSADO, str(e)
                return _FIN, sitio
            except _DemasiadoGrande:
                res.estado, res.detalle = DEMASIADO_GRANDE, f"pesa más de {self.tamano_maximo:,} bytes"
                return _FIN, sitio
            except httpx.InvalidURL as e:
                res.estado, res.detalle = URL_INVALIDA, str(e)[:200]
                return _FIN, sitio
            except asyncio.TimeoutError:
                res.estado, res.detalle = ERROR_RED, f"no terminó en {self.tiempo_total:g} s"
                return self._reintentar_o_pausar(sitio, intento, None, res), sitio
            except httpx.RequestError as e:
                res.estado, res.detalle = ERROR_RED, _describir_error(e)
                return self._reintentar_o_pausar(sitio, intento, None, res), sitio
            res.codigo, res.url_final = resp.codigo, resp.url
            destino = resp.encabezados.get("location")
            if resp.codigo in REDIRECCIONES and destino:
                actual = urljoin(actual, destino)
                continue
            return self._clasificar(resp, sitio, res, intento), sitio
        res.estado, res.detalle = ERROR_HTTP, f"más de {self.redirecciones} redirecciones seguidas"
        return _FIN, sitio

    def _clasificar(self, resp: _Respuesta, sitio: _Sitio, res: Resultado, intento: int) -> str:
        h, c = resp.encabezados, resp.codigo
        res.tipo = h.get("content-type", "")
        quien = _desafio(resp)
        if quien:
            res.estado, res.detalle = BLOQUEADO, f"el sitio pidió verificación humana ({quien}); no se insiste"
            self._pausar(sitio, f"pidió verificación humana ({quien})")
            return _FIN
        if 200 <= c < 300 or c == 304:
            sitio.fallos_seguidos = 0
            res.detalle = f"tras {res.intentos - 1} reintento(s)" if res.intentos > 1 else ""
            if c == 304:
                res.estado = SIN_CAMBIOS
            else:
                res.estado = OK
                res.contenido = resp.contenido
                res.codificacion = _codificacion(res.tipo, resp.contenido)
            res.etag = h.get("etag") or res.etag
            res.modificado = h.get("last-modified") or res.modificado
            return _FIN
        if c in (404, 410):
            sitio.fallos_seguidos = 0
            res.estado, res.detalle = NO_ENCONTRADO, f"HTTP {c}"
            return _FIN
        if c in (401, 403, 451):
            res.estado = BLOQUEADO
            res.detalle = {401: "HTTP 401: pide iniciar sesión",
                           403: "HTTP 403: el sitio niega el acceso",
                           451: "HTTP 451: no disponible por razones legales"}[c]
            self._anotar_fallo(sitio)
            return _FIN
        res.estado, res.detalle = ERROR_HTTP, f"HTTP {c}"
        if c in REINTENTABLES:
            pedida = segundos_retry_after(h.get("retry-after")) if c in (429, 503) else None
            return self._reintentar_o_pausar(sitio, intento, pedida, res)
        return _FIN

    # ---------------------------------------------------------- esperas y pausas
    def _espera_creciente(self, intento: int) -> float:
        """Espera exponencial con azar: entre la mitad y el total de base * 2^(intento-1)."""
        tope = min(self.espera_maxima, self.espera_base * 2 ** (intento - 1))
        return tope / 2 + random.uniform(0, tope / 2)

    def _reintentar_o_pausar(self, sitio: _Sitio, intento: int, pedida: float | None, res: Resultado) -> str:
        """Programa la espera para todo el sitio. Si el sitio pide demasiado, lo pausa."""
        espera = pedida if pedida is not None else self._espera_creciente(intento)
        if espera > self.espera_maxima:
            self._pausar(sitio, f"pidió esperar {espera:.0f} s (Retry-After), más que espera_maxima")
            res.estado, res.detalle = PAUSADO, sitio.pausado_por
            return _FIN
        sitio.pausa_hasta = max(sitio.pausa_hasta, time.monotonic() + espera)
        return _REINTENTAR

    def _pausar(self, sitio: _Sitio, motivo: str) -> None:
        if not sitio.pausado_por:
            sitio.pausado_por = motivo
            log.warning("Sitio %s en pausa por el resto de la corrida: %s", sitio.nombre, motivo)

    def _anotar_fallo(self, sitio: _Sitio) -> None:
        sitio.fallos_seguidos += 1
        if sitio.fallos_seguidos >= self.tope_fallos_seguidos:
            self._pausar(sitio, f"{sitio.fallos_seguidos} fallas seguidas (403 o errores que no se arreglaron)")

    def _sitio(self, host: str) -> _Sitio:
        s = self._sitios.get(host)
        if s is None:
            s = self._sitios[host] = _Sitio(nombre=host, sem=asyncio.Semaphore(self.por_sitio))
        return s

    async def _esperar_turno(self, sitio: _Sitio) -> None:
        """Deja pasar una petición por sitio cada cierto tiempo, y respeta la espera pedida."""
        async with sitio.candado:
            hueco = max(random.uniform(self.pausa_min, self.pausa_max), sitio.retraso)
            while True:
                if sitio.pausado_por:
                    raise _SitioPausado(sitio.pausado_por)
                falta = max(sitio.ultimo + hueco, sitio.pausa_hasta) - time.monotonic()
                if falta <= 0:
                    break
                await asyncio.sleep(falta)
            sitio.ultimo = time.monotonic()

    # ---------------------------------------------------------- la petición
    async def _peticion_educada(self, sitio: _Sitio, url: str, extra: dict, *, seguir: bool = False,
                                limite: int | None = None, truncar: bool = False) -> _Respuesta:
        assert self._sem_total is not None
        falta = sitio.pausa_hasta - time.monotonic()
        if falta > 0:                        # espera larga del sitio: sin ocupar cupos de otros
            await asyncio.sleep(falta)
        async with sitio.sem:
            async with self._sem_total:
                await self._esperar_turno(sitio)
                return await asyncio.wait_for(
                    self._enviar(url, extra, seguir, limite or self.tamano_maximo, truncar),
                    timeout=self.tiempo_total)

    async def _enviar(self, url: str, extra: dict, seguir: bool, limite: int, truncar: bool) -> _Respuesta:
        assert self._cliente is not None
        async with self._cliente.stream("GET", url, headers=extra, follow_redirects=seguir) as resp:
            if not 200 <= resp.status_code < 300:
                limite, truncar = min(limite, CUERPO_ERROR_MAX), True
            largo = resp.headers.get("content-length", "")
            if not truncar and largo.isdigit() and int(largo) > limite:
                raise _DemasiadoGrande()
            trozos, leidos = [], 0
            async for trozo in resp.aiter_bytes():
                if leidos + len(trozo) > limite:
                    if not truncar:
                        raise _DemasiadoGrande()
                    trozos.append(trozo[: limite - leidos])
                    break
                trozos.append(trozo)
                leidos += len(trozo)
            return _Respuesta(resp.status_code, resp.headers, b"".join(trozos), str(resp.url))

    # ---------------------------------------------------------- robots.txt
    async def _robots(self, origen: str, sitio: _Sitio) -> ReglasRobots:
        guardado = self._robots_cache.get(origen)
        if guardado and guardado[0] > time.monotonic():
            return guardado[1]
        candado = self._robots_candados.setdefault(origen, asyncio.Lock())
        async with candado:                  # un solo pedido de robots.txt por sitio
            guardado = self._robots_cache.get(origen)
            if guardado and guardado[0] > time.monotonic():
                return guardado[1]
            reglas = await self._leer_robots(origen, sitio)
            vigencia = ROBOTS_VIGENCIA_FALLA_S if reglas.denegar_todo else ROBOTS_VIGENCIA_S
            self._robots_cache[origen] = (time.monotonic() + vigencia, reglas)
            if reglas.retraso:
                if reglas.retraso > self.espera_maxima:
                    self._pausar(sitio, f"robots.txt pide {reglas.retraso:g} s entre peticiones (Crawl-delay)")
                else:
                    sitio.retraso = max(sitio.retraso, reglas.retraso)
            return reglas

    async def _leer_robots(self, origen: str, sitio: _Sitio) -> ReglasRobots:
        motivo = ""
        for intento in (1, 2):
            try:
                resp = await self._peticion_educada(sitio, origen + "/robots.txt", {}, seguir=True,
                                                    limite=ROBOTS_MAX_BYTES, truncar=True)
            except httpx.TooManyRedirects:
                return ReglasRobots()        # RFC 9309: tras más de 5 redirecciones, se trata como inexistente
            except (httpx.RequestError, asyncio.TimeoutError) as e:
                motivo = _describir_error(e) if isinstance(e, httpx.RequestError) else "tiempo agotado"
            else:
                c = resp.codigo
                if 200 <= c < 300:
                    return ReglasRobots.desde_texto(resp.contenido.decode("utf-8", "replace"), self._token)
                if 400 <= c < 500 and c != 429:
                    return ReglasRobots()    # no tiene robots.txt: se puede leer todo
                motivo = f"HTTP {c}"
            if intento == 1:
                await asyncio.sleep(self._espera_creciente(1))
        log.warning("No se pudo leer %s/robots.txt (%s): por norma no se lee el sitio por ahora", origen, motivo)
        return ReglasRobots(denegar_todo=True,
                            motivo=f"no se pudo leer robots.txt ({motivo}); por norma no se lee el sitio")

    # ---------------------------------------------------------- varios a la vez
    async def _iterar(self, urls: Iterable[str], opciones: dict) -> AsyncIterator[tuple[int, Resultado]]:
        self._abrir()
        pendientes = list(enumerate(urls))
        if not pendientes:
            return
        cola: asyncio.Queue = asyncio.Queue()
        for par in pendientes:
            cola.put_nowait(par)
        salida: asyncio.Queue = asyncio.Queue()

        async def trabajador() -> None:
            while True:
                try:
                    i, url = cola.get_nowait()
                except asyncio.QueueEmpty:
                    return
                try:
                    await salida.put((i, await self.obtener(url, **opciones)))
                except Exception as e:       # un error de programación no debe quedar escondido
                    await salida.put((i, e))

        tareas = [asyncio.create_task(trabajador()) for _ in range(min(self.total, len(pendientes)))]
        try:
            for _ in range(len(pendientes)):
                i, r = await salida.get()
                if isinstance(r, Exception):
                    raise r
                yield i, r
        finally:
            for t in tareas:
                t.cancel()
            await asyncio.gather(*tareas, return_exceptions=True)

    # ---------------------------------------------------------- registro
    def _registrar(self, r: Resultado) -> None:
        if r.estado in (OK, SIN_CAMBIOS, NO_ENCONTRADO, PAUSADO):
            log.debug("%s %s (%s, %s intento(s), %.1f s)", r.estado, r.url, r.codigo, r.intentos, r.segundos)
        elif r.estado == ROBOTS:
            log.info("robots %s: %s", r.url, r.detalle)
        else:
            log.warning("%s %s: %s (%s intento(s), %.1f s)", r.estado, r.url, r.detalle, r.intentos, r.segundos)


# ------------------------------------------------------------------ ejemplo
async def _ejemplo() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    urls = ["https://example.com/", "https://example.org/"]
    async with DescargadorWeb(agente="MiProyecto/1.0 (+mailto:tu-correo@ejemplo.com)") as d:
        async for r in d.iterar(urls):
            print(f"{r.estado:<16} {r.codigo or '-':>4} {r.segundos:>6.1f} s  {r.url}  {r.detalle}")


if __name__ == "__main__":
    asyncio.run(_ejemplo())
