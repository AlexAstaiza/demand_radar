"""
descargador_web.py: descarga páginas y APIs rápido, con buenos modales y sin caerse.

Versión completa integrada con:
- Concurrencia por host, robots.txt (RFC 9309), Retry-After, backoff exponencial y peticiones condicionales.
- Renderizado DOM y ejecución de JS mediante Playwright asíncrono (`RenderizadorPlaywright`).
- Diagnóstico estructurado de bloqueos y respuestas (`DiagnosticoPeticion`, `diagnosticar`).
- Firma criptográfica extensible de peticiones (`FirmadorPeticion`, Web Bot Auth / RFC 9421).
- Rotación de proxies e IPs por intento/host con seguimiento de salud (`ProveedorProxy`, `PoolProxies`).
- Perfiles de huella de navegador y sigilo configurable (`PerfilNavegador`, `ProveedorPerfil`, `PoolPerfiles`).
- Detección y resolución desacoplada de CAPTCHAs en HTTP y DOM (`SolucionadorCaptcha`, `DesafioCaptcha`).
- Política declarativa de bloqueos, escalada adaptativa y gestión de estado (`PoliticaBloqueo`, `DecisionBloqueo`).
- Gate previo de políticas y `robots.txt` con trazabilidad (`evaluar_gate_politicas`, `RegistroPolitica`).

Necesita Python 3.10 o más y httpx (pip install httpx).
Para el modo navegador: pip install playwright && playwright install chromium.
Opcional para sigilo adicional: pip install playwright-stealth.
"""
from __future__ import annotations

import asyncio
import codecs
import email.utils
import hashlib
import json
import logging
import random
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import cached_property
from typing import Any, AsyncIterator, Callable, Iterable, Literal, NamedTuple, Protocol
from urllib.parse import urljoin, urlsplit

import httpx

try:
    from playwright.async_api import Browser, BrowserContext, Page, Playwright, Route, async_playwright
    from playwright.async_api import TimeoutError as PlaywrightTimeoutError
except ImportError:
    async_playwright = None  # type: ignore[assignment]
    Browser = object  # type: ignore[assignment]
    BrowserContext = object  # type: ignore[assignment]
    Page = object  # type: ignore[assignment]
    Playwright = object  # type: ignore[assignment]
    Route = object  # type: ignore[assignment]
    PlaywrightTimeoutError = TimeoutError  # type: ignore[assignment]

try:
    from playwright_stealth import Stealth as _PlaywrightStealth
except ImportError:
    _PlaywrightStealth = None

__all__ = [
    "DescargadorWeb",
    "Resultado",
    "ReglasRobots",
    "OpcionesRenderizado",
    "RenderizadorPlaywright",
    "DiagnosticoPeticion",
    "FirmadorPeticion",
    "ProxyEndpoint",
    "ProveedorProxy",
    "PoolProxies",
    "PerfilNavegador",
    "ProveedorPerfil",
    "PoolPerfiles",
    "DesafioCaptcha",
    "SolucionCaptcha",
    "SolucionadorCaptcha",
    "ContextoIntento",
    "ContextoBloqueo",
    "DecisionBloqueo",
    "PoliticaBloqueo",
    "RegistroPolitica",
    "politica_por_defecto",
    "politica_escalada_adaptativa",
    "evaluar_gate_politicas",
    "detectar_desafio_dom",
    "inyectar_solucion_dom",
    "segundos_retry_after",
]

log = logging.getLogger("descargador_web")

OK, SIN_CAMBIOS, NO_ENCONTRADO = "ok", "sin_cambios", "no_encontrado"
BLOQUEADO, ROBOTS, PAUSADO = "bloqueado", "robots", "pausado"
ERROR_HTTP, ERROR_RED = "error_http", "error_red"
DEMASIADO_GRANDE, URL_INVALIDA = "demasiado_grande", "url_invalida"

REINTENTABLES = frozenset({408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524})
REDIRECCIONES = frozenset({301, 302, 303, 307, 308})
TITULOS_DE_VERIFICACION = ("just a moment", "attention required", "captcha", "verify you are human")
ROBOTS_MAX_BYTES = 512 * 1024
ROBOTS_VIGENCIA_S = 24 * 3600
ROBOTS_VIGENCIA_FALLA_S = 10 * 60
CUERPO_ERROR_MAX = 64 * 1024

CABECERAS_DIAGNOSTICO = (
    "server",
    "content-type",
    "retry-after",
    "www-authenticate",
    "cf-ray",
    "cf-mitigated",
    "x-amzn-waf-action",
    "x-request-id",
    "signature",
    "signature-input",
    "location",
)

_FIN, _REINTENTAR = "fin", "reintentar"


# ------------------------------------------------------------------ resultado y diagnóstico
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
    renderizado: bool = False
    proxy_usado: str | None = None
    perfil_usado: str | None = None
    cabeceras_respuesta: dict[str, str] = field(default_factory=dict, repr=False)
    historial_saltos: list[str] = field(default_factory=list, repr=False)

    @property
    def ok(self) -> bool:
        return self.estado == OK

    @cached_property
    def texto(self) -> str:
        return self.contenido.decode(self.codificacion, errors="replace")

    def json(self):
        return json.loads(self.contenido)


@dataclass(frozen=True)
class DiagnosticoPeticion:
    """Traza estructurada de una petición puntual para depurar bloqueos o rechazos."""
    url_solicitada: str
    url_final: str | None
    estado: str
    codigo: int | None
    renderizado: bool
    intentos: int
    segundos: float
    detalle: str
    proxy_usado: str | None = None
    perfil_usado: str | None = None
    cabeceras: dict[str, str] = field(default_factory=dict)
    historial_saltos: list[str] = field(default_factory=list)
    titulo_html: str = ""
    extracto_texto: str = ""


DetectorJS = Callable[[Resultado], bool]


# ------------------------------------------------------------------ firma de peticiones (Web Bot Auth)
class FirmadorPeticion(Protocol):
    """Protocolo desacoplado para firmar peticiones HTTP (p. ej. RFC 9421 / Web Bot Auth)."""

    async def firmar_cabeceras(
        self,
        *,
        metodo: str,
        url: str,
        cabeceras: dict[str, str],
        cuerpo: bytes = b"",
    ) -> dict[str, str]:
        """Devuelve el diccionario de cabeceras actualizado con las cabeceras de firma."""
        ...


# ------------------------------------------------------------------ rotación de proxies e IPs
@dataclass(frozen=True)
class ProxyEndpoint:
    url: str
    peso: int = 1


@dataclass
class _EstadoProxyHost:
    exitos: int = 0
    fallos: int = 0
    enfriamiento_hasta: float = 0.0


class ProveedorProxy(Protocol):
    async def seleccionar(
        self,
        *,
        host: str,
        intento: int,
        excluir: set[str] | None = None,
    ) -> ProxyEndpoint | None:
        ...

    def reportar(self, *, host: str, proxy_url: str, ok: bool, enfriamiento_s: float = 0.0) -> None:
        ...


class PoolProxies:
    """Pool de proxies con selección round-robin, aleatoria o ponderada por salud por host."""

    def __init__(
        self,
        proxies: Iterable[ProxyEndpoint | str],
        *,
        estrategia: Literal["round_robin", "aleatorio", "salud"] = "salud",
    ) -> None:
        self._proxies: list[ProxyEndpoint] = [
            p if isinstance(p, ProxyEndpoint) else ProxyEndpoint(url=p) for p in proxies
        ]
        self.estrategia = estrategia
        self._rr_idx = 0
        self._salud: dict[tuple[str, str], _EstadoProxyHost] = {}

    async def seleccionar(
        self,
        *,
        host: str,
        intento: int,
        excluir: set[str] | None = None,
    ) -> ProxyEndpoint | None:
        if not self._proxies:
            return None
        ahora = time.monotonic()
        excluir = excluir or set()
        disponibles = [
            p for p in self._proxies
            if p.url not in excluir
            and self._salud.get((host, p.url), _EstadoProxyHost()).enfriamiento_hasta <= ahora
        ]
        if not disponibles:
            disponibles = [p for p in self._proxies if p.url not in excluir] or self._proxies

        if self.estrategia == "round_robin":
            elegido = disponibles[self._rr_idx % len(disponibles)]
            self._rr_idx += 1
            return elegido
        if self.estrategia == "aleatorio":
            return random.choice(disponibles)

        pesos: list[float] = []
        for p in disponibles:
            est = self._salud.get((host, p.url), _EstadoProxyHost())
            score = max(0.05, (p.peso + est.exitos * 0.1) / (1.0 + est.fallos * 2.0))
            pesos.append(score)
        return random.choices(disponibles, weights=pesos, k=1)[0]

    def reportar(self, *, host: str, proxy_url: str, ok: bool, enfriamiento_s: float = 0.0) -> None:
        est = self._salud.setdefault((host, proxy_url), _EstadoProxyHost())
        if ok:
            est.exitos += 1
            est.fallos = max(0, est.fallos - 1)
            est.enfriamiento_hasta = 0.0
        else:
            est.fallos += 1
            if enfriamiento_s > 0:
                est.enfriamiento_hasta = max(est.enfriamiento_hasta, time.monotonic() + enfriamiento_s)


# ------------------------------------------------------------------ perfiles de navegador y sigilo
@dataclass(frozen=True)
class PerfilNavegador:
    """Define una identidad coherente entre cabeceras HTTP y propiedades JS del navegador."""
    nombre: str
    user_agent: str
    sec_ch_ua: str
    sec_ch_ua_platform: str
    sec_ch_ua_mobile: str = "?0"
    plataforma_nav: str = "Win32"
    locale: str = "es-CO"
    idiomas: tuple[str, ...] = ("es-CO", "es", "en-US", "en")
    timezone_id: str = "America/Bogota"
    viewport: tuple[int, int] = (1366, 768)
    device_scale_factor: float = 1.0
    color_scheme: Literal["light", "dark", "no-preference"] = "light"
    hardware_concurrency: int = 8
    device_memory: int = 8
    webgl_vendor: str = "Google Inc. (Intel)"
    webgl_renderer: str = "ANGLE (Intel, Intel(R) UHD Graphics 620 Direct3D11 vs_5_0 ps_5_0)"
    semilla_canvas: int = 17
    usar_stealth_externo: bool = True

    def cabeceras_http(self) -> dict[str, str]:
        lang_sec = self.idiomas[1] if len(self.idiomas) > 1 else "es"
        return {
            "User-Agent": self.user_agent,
            "Sec-CH-UA": self.sec_ch_ua,
            "Sec-CH-UA-Platform": self.sec_ch_ua_platform,
            "Sec-CH-UA-Mobile": self.sec_ch_ua_mobile,
            "Accept-Language": f"{self.locale},{lang_sec};q=0.9",
        }

    def construir_init_script(self) -> str:
        idiomas_json = "[" + ",".join(f'"{i}"' for i in self.idiomas) + "]"
        return f"""
        (() => {{
            const definir = (obj, prop, val) => {{
                try {{
                    Object.defineProperty(obj, prop, {{ get: () => val, configurable: true }});
                }} catch (_) {{}}
            }};
            definir(Navigator.prototype, 'webdriver', undefined);
            definir(Navigator.prototype, 'platform', {self.plataforma_nav!r});
            definir(Navigator.prototype, 'languages', Object.freeze({idiomas_json}));
            definir(Navigator.prototype, 'hardwareConcurrency', {self.hardware_concurrency});
            definir(Navigator.prototype, 'deviceMemory', {self.device_memory});

            if (!window.chrome) {{
                window.chrome = {{ runtime: {{}} }};
            }}

            const origGetParam = WebGLRenderingContext.prototype.getParameter;
            WebGLRenderingContext.prototype.getParameter = function(param) {{
                if (param === 37445) return {self.webgl_vendor!r};
                if (param === 37446) return {self.webgl_renderer!r};
                return origGetParam.apply(this, arguments);
            }};

            const origToDataURL = HTMLCanvasElement.prototype.toDataURL;
            HTMLCanvasElement.prototype.toDataURL = function() {{
                const ctx = this.getContext && this.getContext('2d');
                if (ctx && this.width > 0 && this.height > 0) {{
                    const img = ctx.getImageData(0, 0, 1, 1);
                    img.data[0] = (img.data[0] ^ {self.semilla_canvas}) & 255;
                    ctx.putImageData(img, 0, 0);
                }}
                return origToDataURL.apply(this, arguments);
            }};
        }})();
        """


class ProveedorPerfil(Protocol):
    def seleccionar(self, *, host: str, intento: int, actual: PerfilNavegador | None = None) -> PerfilNavegador | None:
        ...


class PoolPerfiles:
    """Rotador de perfiles de navegador coherentes."""

    def __init__(self, perfiles: Iterable[PerfilNavegador]) -> None:
        self._perfiles = list(perfiles)

    def seleccionar(self, *, host: str, intento: int, actual: PerfilNavegador | None = None) -> PerfilNavegador | None:
        if not self._perfiles:
            return None
        candidatos = [p for p in self._perfiles if actual is None or p.nombre != actual.nombre] or self._perfiles
        return random.choice(candidatos)


# ------------------------------------------------------------------ detección y resolución de CAPTCHAs
@dataclass(frozen=True)
class DesafioCaptcha:
    tipo: str  # "turnstile" | "recaptcha_v2" | "recaptcha_v3" | "hcaptcha" | "waf_js"
    url_pagina: str
    sitekey: str = ""
    accion: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SolucionCaptcha:
    token: str
    cookies: list[dict[str, Any]] = field(default_factory=list)
    user_agent: str | None = None


class SolucionadorCaptcha(Protocol):
    async def resolver(self, desafio: DesafioCaptcha, *, page: Any = None) -> SolucionCaptcha | None:
        ...


async def detectar_desafio_dom(page: Any) -> DesafioCaptcha | None:
    """Inspecciona el DOM activo de Playwright para extraer parámetros de CAPTCHA."""
    datos = await page.evaluate(
        """() => {
            const ts = document.querySelector('.cf-turnstile[data-sitekey], [data-turnstile-sitekey]');
            if (ts) {
                return {
                    tipo: 'turnstile',
                    sitekey: ts.getAttribute('data-sitekey') || ts.getAttribute('data-turnstile-sitekey') || '',
                    accion: ts.getAttribute('data-action') || ''
                };
            }
            const rc = document.querySelector('.g-recaptcha[data-sitekey]');
            if (rc) {
                return {
                    tipo: 'recaptcha_v2',
                    sitekey: rc.getAttribute('data-sitekey') || '',
                    accion: rc.getAttribute('data-action') || ''
                };
            }
            const hc = document.querySelector('.h-captcha[data-sitekey]');
            if (hc) {
                return {
                    tipo: 'hcaptcha',
                    sitekey: hc.getAttribute('data-sitekey') || '',
                    accion: ''
                };
            }
            const title = (document.title || '').toLowerCase();
            if (title.includes('just a moment') || document.querySelector('#challenge-form, #cf-challenge-running')) {
                return { tipo: 'waf_js', sitekey: '', accion: '' };
            }
            return null;
        }"""
    )
    if not datos:
        return None
    return DesafioCaptcha(
        tipo=datos["tipo"],
        url_pagina=page.url,
        sitekey=datos.get("sitekey", ""),
        accion=datos.get("accion", ""),
    )


async def inyectar_solucion_dom(page: Any, desafio: DesafioCaptcha, solucion: SolucionCaptcha) -> None:
    """Inyecta el token resuelto en el DOM, envía formularios asociados y espera transición."""
    if solucion.cookies:
        await page.context.add_cookies(solucion.cookies)
    if solucion.token:
        await page.evaluate(
            """([tipo, token]) => {
                const selectores = [
                    'textarea[name="cf-turnstile-response"]',
                    'input[name="cf-turnstile-response"]',
                    'textarea[name="g-recaptcha-response"]',
                    'textarea[name="h-captcha-response"]'
                ];
                for (const sel of selectores) {
                    document.querySelectorAll(sel).forEach(el => { el.value = token; });
                }
                const form = document.querySelector('form');
                if (form && typeof form.submit === 'function') {
                    form.submit();
                }
            }""",
            [desafio.tipo, solucion.token],
        )
    try:
        await page.wait_for_load_state("networkidle", timeout=10_000)
    except Exception:
        pass


# ------------------------------------------------------------------ políticas de bloqueo y contexto
@dataclass
class ContextoIntento:
    usar_playwright: bool
    proxy_actual: ProxyEndpoint | None = None
    proxies_usados: set[str] = field(default_factory=set)
    perfil_actual: PerfilNavegador | None = None
    resolver_captcha: bool = False


@dataclass(frozen=True)
class ContextoBloqueo:
    url: str
    host: str
    estado: str
    codigo: int | None
    tipo_desafio: str
    detalle: str
    intento: int
    max_intentos: int
    usando_playwright: bool
    proxy_actual: str | None
    perfil_actual: str | None


@dataclass
class DecisionBloqueo:
    """Acción declarativa ante un bloqueo, reto o fallo HTTP."""
    accion: str  # "pausar_host" | "esperar_cooldown" | "reintentar" | "fin"
    segundos_espera: float = 0.0
    motivo: str = ""
    rotar_proxy: bool = False
    enfriar_proxy_s: float = 60.0
    rotar_perfil: bool = False
    escalar_playwright: bool = False
    activar_captcha: bool = False
    nuevas_cabeceras: dict[str, str] | None = None


PoliticaBloqueo = Callable[[ContextoBloqueo], DecisionBloqueo]


def politica_por_defecto(ctx: ContextoBloqueo) -> DecisionBloqueo:
    """Política conservadora por defecto."""
    if ctx.tipo_desafio:
        return DecisionBloqueo(accion="pausar_host", motivo=ctx.detalle)
    return DecisionBloqueo(accion="fin", motivo=ctx.detalle)


def politica_escalada_adaptativa(ctx: ContextoBloqueo) -> DecisionBloqueo:
    """Política declarativa de escalada:
    - HTTP 429 -> enfría proxy actual y rota a otro sin pausar el host.
    - Reto / CAPTCHA en HTTP -> rota proxy y perfil, escala a Playwright y activa SolucionadorCaptcha.
    - Reto / CAPTCHA en Playwright -> activa SolucionadorCaptcha y rota proxy si vuelve a fallar.
    - HTTP 401/403/451 -> rota proxy/perfil y escala a Playwright.
    """
    if ctx.codigo == 429:
        return DecisionBloqueo(
            accion="reintentar",
            segundos_espera=1.0,
            motivo="HTTP 429: rotando proxy",
            rotar_proxy=True,
            enfriar_proxy_s=120.0,
        )

    if ctx.tipo_desafio:
        if not ctx.usando_playwright:
            return DecisionBloqueo(
                accion="reintentar",
                motivo=f"Reto ({ctx.tipo_desafio}) en HTTP: escalando a Playwright + sigilo",
                rotar_proxy=True,
                rotar_perfil=True,
                escalar_playwright=True,
                activar_captcha=True,
            )
        return DecisionBloqueo(
            accion="reintentar",
            motivo=f"Reto ({ctx.tipo_desafio}) en Playwright: resolviendo CAPTCHA",
            activar_captcha=True,
            rotar_proxy=ctx.intento >= 2,
            enfriar_proxy_s=90.0,
        )

    if ctx.codigo in (401, 403, 451):
        return DecisionBloqueo(
            accion="reintentar",
            segundos_espera=0.5,
            motivo=f"HTTP {ctx.codigo}: rotando proxy/perfil y escalando modo",
            rotar_proxy=True,
            enfriar_proxy_s=90.0,
            rotar_perfil=True,
            escalar_playwright=not ctx.usando_playwright,
        )

    return DecisionBloqueo(accion="fin", motivo=ctx.detalle)


# ------------------------------------------------------------------ renderizado JS
@dataclass(frozen=True)
class OpcionesRenderizado:
    """Opciones para renderizar el DOM y ejecutar JavaScript cuando hace falta."""
    esperar_selector: str | None = None
    esperar_red: bool = False
    espera_extra_s: float = 0.0
    script_js: str | None = None
    tiempo_ms: int = 15_000
    timeout_captcha_s: float = 45.0


class RenderizadorPlaywright:
    """Encapsula Playwright con soporte de proxy por contexto, perfil de huella, firma y CAPTCHA."""

    def __init__(
        self,
        *,
        agente: str,
        idioma: str,
        proxy: str | None = None,
        usar_proxy_por_contexto: bool = False,
        headless: bool = True,
        tamano_maximo: int = 10 * 1024 * 1024,
        firmador: FirmadorPeticion | None = None,
        solucionador_captcha: SolucionadorCaptcha | None = None,
    ) -> None:
        self.agente = agente
        self.idioma = idioma
        self.proxy = proxy
        self.usar_proxy_por_contexto = usar_proxy_por_contexto
        self.headless = headless
        self.tamano_maximo = tamano_maximo
        self.firmador = firmador
        self.solucionador_captcha = solucionador_captcha
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._lock = asyncio.Lock()

    async def _asegurar_navegador(self) -> Browser:
        if async_playwright is None:
            raise RuntimeError(
                "Playwright no está instalado. Ejecuta: pip install playwright && playwright install chromium"
            )
        async with self._lock:
            if self._browser is None:
                self._pw = await async_playwright().start()
                args_proxy: dict[str, str] | None = None
                if self.usar_proxy_por_contexto:
                    # Chromium requiere un proxy inicial al arrancar para permitir proxies distintos por contexto
                    args_proxy = {"server": self.proxy or "http://per-context"}
                elif self.proxy:
                    args_proxy = {"server": self.proxy}
                self._browser = await self._pw.chromium.launch(
                    headless=self.headless,
                    proxy=args_proxy,
                )
            return self._browser

    async def renderizar(
        self,
        url: str,
        opts: OpcionesRenderizado,
        tiempo_restante_s: float,
        extra_headers: dict[str, str] | None = None,
        *,
        proxy_url: str | None = None,
        perfil: PerfilNavegador | None = None,
        resolver_captcha: bool = False,
    ) -> "_Respuesta":
        browser = await self._asegurar_navegador()
        cabeceras_perfil = perfil.cabeceras_http() if perfil is not None else {}
        cabeceras_totales = {**cabeceras_perfil, **(extra_headers or {})}

        idioma_actual = cabeceras_totales.get("Accept-Language", self.idioma)
        locale = perfil.locale if perfil is not None else (idioma_actual.split(",")[0].strip() or "es-CO")
        agente_actual = cabeceras_totales.get("User-Agent", self.agente)
        timeout_ms = max(500, min(opts.tiempo_ms, int(tiempo_restante_s * 1000)))

        headers_filtrados = {
            k: v
            for k, v in cabeceras_totales.items()
            if k.lower() not in ("user-agent", "accept-language", "if-none-match", "if-modified-since")
        }

        kwargs_ctx: dict[str, Any] = {
            "user_agent": agente_actual,
            "locale": locale,
            "extra_http_headers": headers_filtrados or None,
        }
        if perfil is not None:
            kwargs_ctx["timezone_id"] = perfil.timezone_id
            kwargs_ctx["viewport"] = {"width": perfil.viewport[0], "height": perfil.viewport[1]}
            kwargs_ctx["device_scale_factor"] = perfil.device_scale_factor
            kwargs_ctx["color_scheme"] = perfil.color_scheme

        proxy_efectivo = proxy_url or self.proxy
        if proxy_efectivo:
            kwargs_ctx["proxy"] = {"server": proxy_efectivo}

        context: BrowserContext = await browser.new_context(
            **{k: v for k, v in kwargs_ctx.items() if v is not None}
        )
        if perfil is not None:
            await context.add_init_script(perfil.construir_init_script())

        page: Page = await context.new_page()
        page.set_default_timeout(timeout_ms)

        if perfil is not None and perfil.usar_stealth_externo and _PlaywrightStealth is not None:
            await _PlaywrightStealth().apply_stealth_async(page)

        target_host = urlsplit(url).netloc
        if self.firmador is not None:
            firmador = self.firmador

            async def _interceptar_y_firmar(route: Route) -> None:
                req = route.request
                if urlsplit(req.url).netloc == target_host:
                    cabeceras_base = dict(req.headers)
                    cuerpo = req.post_data_buffer or b""
                    cabeceras_firmadas = await firmador.firmar_cabeceras(
                        metodo=req.method,
                        url=req.url,
                        cabeceras=cabeceras_base,
                        cuerpo=cuerpo,
                    )
                    await route.continue_(headers=cabeceras_firmadas)
                else:
                    await route.continue_()

            await page.route("**/*", _interceptar_y_firmar)

        try:
            resp = await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            if opts.esperar_red:
                try:
                    await page.wait_for_load_state("networkidle", timeout=timeout_ms)
                except PlaywrightTimeoutError:
                    pass
            if opts.esperar_selector:
                await page.wait_for_selector(opts.esperar_selector, timeout=timeout_ms)
            if opts.espera_extra_s > 0:
                await asyncio.sleep(min(opts.espera_extra_s, max(0.0, tiempo_restante_s)))

            if resolver_captcha and self.solucionador_captcha is not None:
                desafio_dom = await detectar_desafio_dom(page)
                if desafio_dom is not None:
                    solucion = await asyncio.wait_for(
                        self.solucionador_captcha.resolver(desafio_dom, page=page),
                        timeout=opts.timeout_captcha_s,
                    )
                    if solucion is not None:
                        await inyectar_solucion_dom(page, desafio_dom, solucion)

            if opts.script_js:
                await page.evaluate(opts.script_js)

            html = await page.content()
            contenido = html.encode("utf-8")
            if len(contenido) > self.tamano_maximo:
                raise _DemasiadoGrande()

            codigo = resp.status if resp is not None else 200
            encabezados_raw = await resp.all_headers() if resp is not None else {}
            encabezados = httpx.Headers(encabezados_raw)
            if "content-type" not in encabezados:
                encabezados["content-type"] = "text/html; charset=utf-8"
            return _Respuesta(codigo=codigo, encabezados=encabezados, contenido=contenido, url=page.url)
        finally:
            await page.close()
            await context.close()

    async def cerrar(self) -> None:
        async with self._lock:
            if self._browser is not None:
                await self._browser.close()
                self._browser = None
            if self._pw is not None:
                await self._pw.stop()
                self._pw = None


# ------------------------------------------------------------------ utilidades
def segundos_retry_after(valor: str | None) -> float | None:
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
    m = re.search(r"charset=[\"'']?([\w.:-]+)", tipo, re.I)
    nombre = m.group(1) if m else None
    if nombre is None and "html" in tipo.lower():
        m = re.search(rb"<meta[^>]+charset=[\"'']?([\w.:-]+)", contenido[:4096], re.I)
        nombre = m.group(1).decode("ascii", "ignore") if m else None
    try:
        nombre = codecs.lookup(nombre or "utf-8").name
    except LookupError:
        return "utf-8"
    return "cp1252" if nombre in ("iso8859-1", "ascii") else nombre


def _titulo(contenido: bytes) -> str:
    m = re.search(rb"<title[^>]*>(.*?)</title>", contenido[:16384], re.I | re.S)
    return m.group(1).decode("utf-8", "replace").strip().lower() if m else ""


def _extraer_cabeceras_diagnostico(encabezados: httpx.Headers) -> dict[str, str]:
    salida: dict[str, str] = {}
    for clave in CABECERAS_DIAGNOSTICO:
        val = encabezados.get(clave)
        if val is not None:
            salida[clave] = val
    return salida


class _Respuesta(NamedTuple):
    codigo: int
    encabezados: httpx.Headers
    contenido: bytes
    url: str


def _desafio(resp: _Respuesta) -> str:
    """Detecta el tipo de reto o verificación en una respuesta HTTP/HTML."""
    h = resp.encabezados
    if h.get("cf-mitigated", "").lower() == "challenge":
        return "Cloudflare"
    if h.get("x-amzn-waf-action", "").lower() in ("captcha", "challenge"):
        return "AWS WAF"
    if resp.codigo in (403, 429, 503):
        titulo = _titulo(resp.contenido)
        if any(t in titulo for t in TITULOS_DE_VERIFICACION):
            return "página de verificación"
        muestra = resp.contenido[:16384].lower()
        if b"cf-turnstile" in muestra or b"challenges.cloudflare.com" in muestra:
            return "Cloudflare Turnstile"
        if b"g-recaptcha" in muestra or b"google.com/recaptcha" in muestra:
            return "reCAPTCHA"
        if b"h-captcha" in muestra or b"hcaptcha.com" in muestra:
            return "hCaptcha"
    return ""


def _describir_error(e: BaseException) -> str:
    texto = str(e).strip()
    return f"falla de red ({type(e).__name__}{': ' + texto[:120] if texto else ''})"


# ------------------------------------------------------------------ robots.txt (RFC 9309)
_NO_RESERVADOS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


def _normalizar_ruta(ruta: str) -> str:
    def decodificar(m: re.Match) -> str:
        c = chr(int(m.group(1), 16))
        return c if c in _NO_RESERVADOS else "%" + m.group(1).upper()
    ruta = re.sub(r"%([0-9A-Fa-f]{2})", decodificar, ruta)
    return "".join(c if ord(c) < 128 else "".join(f"%{b:02X}" for b in c.encode("utf-8")) for c in ruta)


def _coincide(patron: str, ruta: str) -> bool:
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
        self.reglas = list(reglas)
        self.retraso = retraso
        self.denegar_todo = denegar_todo
        self.motivo = motivo

    @classmethod
    def desde_texto(cls, texto: str, token: str) -> "ReglasRobots":
        grupos: list[dict] = []
        actual: dict | None = None
        leyendo_agentes = False
        for linea in texto.lstrip("\ufeff").splitlines():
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
                    continue
                leyendo_agentes = False
                if clave == "crawl-delay":
                    try:
                        actual["retraso"] = float(valor)
                    except ValueError:
                        pass
                elif valor:
                    patron = valor if valor.startswith(("/", "*")) else "/" + valor
                    actual["reglas"].append((clave == "allow", _normalizar_ruta(patron)))
        token = token.lower()
        propios = [g for g in grupos if token and token in g["agentes"]]
        elegidos = propios or [g for g in grupos if "*" in g["agentes"]]
        retrasos = [g["retraso"] for g in elegidos if g["retraso"] is not None]
        return cls([r for g in elegidos for r in g["reglas"]], max(retrasos) if retrasos else None)

    def permite(self, ruta: str) -> bool:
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
    ultimo: float = float("-inf")
    pausa_hasta: float = 0.0
    retraso: float = 0.0
    pausado_por: str = ""
    fallos_seguidos: int = 0


# ------------------------------------------------------------------ descargador
class DescargadorWeb:
    """Descargador asíncrono con rotación de proxies, perfiles de huella, firma, CAPTCHA y políticas."""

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
        proveedor_proxy: ProveedorProxy | None = None,
        max_clientes_proxy: int = 24,
        transporte: httpx.AsyncBaseTransport | None = None,
        usar_navegador: bool = False,
        navegador_headless: bool = True,
        detector_js: DetectorJS | None = None,
        render_opts_defecto: OpcionesRenderizado | None = None,
        perfil_defecto: PerfilNavegador | None = None,
        proveedor_perfil: ProveedorPerfil | None = None,
        firmador: FirmadorPeticion | None = None,
        solucionador_captcha: SolucionadorCaptcha | None = None,
        politica_bloqueo: PoliticaBloqueo | None = None,
    ) -> None:
        if not agente or not agente.strip():
            raise ValueError("agente es obligatorio: identifica tu programa y pon un contacto")
        if pausa_min < 0 or pausa_max < pausa_min:
            raise ValueError("pausa_min debe ser >= 0 y pausa_max >= pausa_min")
        if not any(s in agente for s in ("@", "http", "mailto:")):
            log.warning("El agente no trae contacto. Agrega un correo o una web para que "
                        "el dueño del sitio pueda escribirte si algo le molesta.")
        self.agente = agente.strip()
        m = re.match(r"[A-Za-z_-]+", self.agente)
        self._token = m.group(0).lower() if m else ""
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
        self.proveedor_proxy = proveedor_proxy
        self.max_clientes_proxy = max(2, max_clientes_proxy)
        self._transporte = transporte
        self.usar_navegador = usar_navegador
        self.navegador_headless = navegador_headless
        self.detector_js = detector_js
        self.render_opts_defecto = render_opts_defecto or OpcionesRenderizado()
        self.perfil_defecto = perfil_defecto
        self.proveedor_perfil = proveedor_perfil
        self.firmador = firmador
        self.solucionador_captcha = solucionador_captcha
        self.politica_bloqueo = politica_bloqueo or politica_por_defecto

        self._clientes_http: dict[str | None, httpx.AsyncClient] = {}
        self._renderizador: RenderizadorPlaywright | None = None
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

    def _opciones_base_httpx(self) -> dict[str, Any]:
        return dict(
            headers={
                "User-Agent": self.agente,
                "Accept-Language": self.idioma,
                "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
            },
            timeout=httpx.Timeout(self.tiempo_lectura, connect=self.tiempo_conexion),
            limits=httpx.Limits(max_connections=self.total, max_keepalive_connections=self.total),
            follow_redirects=False,
            max_redirects=self.redirecciones,
        )

    def _obtener_cliente_http(self, proxy_url: str | None) -> httpx.AsyncClient:
        clave = proxy_url if self._transporte is None else None
        cliente = self._clientes_http.get(clave)
        if cliente is not None:
            return cliente

        if len(self._clientes_http) >= self.max_clientes_proxy:
            candidatos = [k for k in self._clientes_http if k != self.proxy]
            if candidatos:
                viejo = self._clientes_http.pop(candidatos[0])
                asyncio.create_task(viejo.aclose())

        opciones = self._opciones_base_httpx()
        if self._transporte is not None:
            opciones["transport"] = self._transporte
        elif clave:
            opciones["proxy"] = clave

        cliente = httpx.AsyncClient(**opciones)
        self._clientes_http[clave] = cliente
        return cliente

    def _abrir(self) -> None:
        if self._sem_total is not None:
            return
        self._sem_total = asyncio.Semaphore(self.total)
        self._sitios.clear()
        self._robots_cache.clear()
        self._robots_candados.clear()
        self._obtener_cliente_http(self.proxy)
        if self.usar_navegador and self._renderizador is None:
            self._renderizador = self._crear_renderizador()

    def _crear_renderizador(self) -> RenderizadorPlaywright:
        return RenderizadorPlaywright(
            agente=self.agente,
            idioma=self.idioma,
            proxy=self.proxy,
            usar_proxy_por_contexto=self.proveedor_proxy is not None,
            headless=self.navegador_headless,
            tamano_maximo=self.tamano_maximo,
            firmador=self.firmador,
            solucionador_captcha=self.solucionador_captcha,
        )

    def _obtener_renderizador(self) -> RenderizadorPlaywright:
        if self._renderizador is None:
            self._renderizador = self._crear_renderizador()
        return self._renderizador

    async def cerrar(self) -> None:
        clientes = list(self._clientes_http.values())
        self._clientes_http.clear()
        for cliente in clientes:
            await cliente.aclose()
        if self._renderizador is not None:
            await self._renderizador.cerrar()
            self._renderizador = None
        self._sem_total = None

    def reanudar_sitio(self, host: str) -> None:
        """Limpia la pausa y el contador de fallos de un host específico."""
        sitio = self._sitios.get(host)
        if sitio is not None:
            sitio.pausado_por = ""
            sitio.pausa_hasta = 0.0
            sitio.fallos_seguidos = 0

    # ---------------------------------------------------------- uso público
    async def diagnosticar(
        self,
        url: str,
        *,
        encabezados: dict[str, str] | None = None,
        renderizar: bool | None = None,
        render_opts: OpcionesRenderizado | None = None,
        max_extracto: int = 400,
    ) -> DiagnosticoPeticion:
        """Ejecuta una sonda sobre `url` y devuelve el diagnóstico estructurado."""
        res = await self.obtener(
            url,
            encabezados=encabezados,
            renderizar=renderizar,
            render_opts=render_opts,
        )
        extracto = ""
        if res.contenido:
            texto = res.contenido.decode(res.codificacion or "utf-8", errors="replace")
            extracto = " ".join(texto.split())[:max_extracto]
        return DiagnosticoPeticion(
            url_solicitada=url,
            url_final=res.url_final,
            estado=res.estado,
            codigo=res.codigo,
            renderizado=res.renderizado,
            intentos=res.intentos,
            segundos=res.segundos,
            detalle=res.detalle,
            proxy_usado=res.proxy_usado,
            perfil_usado=res.perfil_usado,
            cabeceras=dict(res.cabeceras_respuesta),
            historial_saltos=list(res.historial_saltos),
            titulo_html=_titulo(res.contenido) if res.contenido else "",
            extracto_texto=extracto,
        )

    async def obtener(
        self,
        url: str,
        *,
        idioma: str | None = None,
        etag: str | None = None,
        modificado: str | None = None,
        encabezados: dict | None = None,
        renderizar: bool | None = None,
        render_opts: OpcionesRenderizado | None = None,
        perfil: PerfilNavegador | None = None,
        resolver_captcha: bool = False,
    ) -> Resultado:
        """Descarga una URL. Nunca lanza excepciones por fallas de red o HTTP: mira `estado`."""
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

        host_inicial = self._extraer_host(url)
        perfil_inicial = perfil or self.perfil_defecto
        if perfil_inicial is None and self.proveedor_perfil is not None and host_inicial:
            perfil_inicial = self.proveedor_perfil.seleccionar(host=host_inicial, intento=1)

        ctx_intento = ContextoIntento(
            usar_playwright=self.usar_navegador if renderizar is None else renderizar,
            perfil_actual=perfil_inicial,
            resolver_captcha=resolver_captcha,
        )
        if self.proveedor_proxy is not None and host_inicial:
            ctx_intento.proxy_actual = await self.proveedor_proxy.seleccionar(host=host_inicial, intento=1)
        elif self.proxy:
            ctx_intento.proxy_actual = ProxyEndpoint(url=self.proxy)

        opts_render = render_opts or self.render_opts_defecto

        sitio = None
        for intento in range(1, self.reintentos + 2):
            res.intentos = intento
            accion, sitio, extra = await self._un_intento(
                url,
                extra,
                res,
                intento,
                ctx_intento=ctx_intento,
                render_opts=opts_render,
            )
            if accion == _FIN:
                break
        else:
            if sitio is not None:
                self._anotar_fallo(sitio)

        # Fallback automático: si HTTP devolvió OK pero detector_js indica que falta DOM dinámico
        if (
            renderizar is None
            and not ctx_intento.usar_playwright
            and res.ok
            and self.detector_js is not None
            and self.detector_js(res)
        ):
            extra_sin_condicionales = {
                k: v for k, v in extra.items() if k.lower() not in ("if-none-match", "if-modified-since")
            }
            res_fb = Resultado(url=url, estado=ERROR_RED)
            ctx_intento.usar_playwright = True
            for intento_fb in range(1, self.reintentos + 2):
                res_fb.intentos = intento_fb
                accion_fb, sitio_fb, extra_sin_condicionales = await self._un_intento(
                    url,
                    extra_sin_condicionales,
                    res_fb,
                    intento_fb,
                    ctx_intento=ctx_intento,
                    render_opts=opts_render,
                )
                if accion_fb == _FIN:
                    break
            else:
                if sitio_fb is not None:
                    self._anotar_fallo(sitio_fb)
            res = res_fb

        res.segundos = round(time.monotonic() - inicio, 2)
        self._registrar(res)
        return res

    async def obtener_texto(
        self,
        url: str,
        *,
        renderizar: bool | None = None,
        render_opts: OpcionesRenderizado | None = None,
    ) -> str | None:
        r = await self.obtener(url, renderizar=renderizar, render_opts=render_opts)
        return r.texto if r.ok else None

    async def iterar(self, urls: Iterable[str], **opciones) -> AsyncIterator[Resultado]:
        async for _, r in self._iterar(urls, opciones):
            yield r

    async def obtener_varios(self, urls: Iterable[str], **opciones) -> list[Resultado]:
        urls = list(urls)
        salida: list[Resultado | None] = [None] * len(urls)
        async for i, r in self._iterar(urls, opciones):
            salida[i] = r
        return salida  # type: ignore[return-value]

    @staticmethod
    def _extraer_host(url: str) -> str:
        try:
            partes = urlsplit(url)
            nombre = partes.hostname or ""
            if not nombre:
                return ""
            return nombre + (f":{partes.port}" if partes.port else "")
        except ValueError:
            return ""

    # ---------------------------------------------------------- un intento (con redirecciones)
    async def _un_intento(
        self,
        url: str,
        extra: dict,
        res: Resultado,
        intento: int,
        *,
        ctx_intento: ContextoIntento,
        render_opts: OpcionesRenderizado,
    ):
        actual, sitio = url, None
        res.historial_saltos = [actual]
        proxy_url = ctx_intento.proxy_actual.url if ctx_intento.proxy_actual else None
        if proxy_url:
            ctx_intento.proxies_usados.add(proxy_url)
        res.proxy_usado = proxy_url
        res.perfil_usado = ctx_intento.perfil_actual.nombre if ctx_intento.perfil_actual else None

        cabeceras_intento = dict(extra)
        if ctx_intento.perfil_actual is not None:
            cabeceras_intento = {**ctx_intento.perfil_actual.cabeceras_http(), **cabeceras_intento}

        limite_saltos = 1 if ctx_intento.usar_playwright else (self.redirecciones + 1)
        for _ in range(limite_saltos):
            try:
                partes = urlsplit(actual)
                nombre = partes.hostname or ""
                if not re.fullmatch(r"[\w.-]+|[0-9A-Fa-f:.]+", nombre):
                    raise ValueError(nombre)
                host = nombre + (f":{partes.port}" if partes.port else "")
            except ValueError:
                partes, host = None, ""
            if partes is None or partes.scheme not in ("http", "https") or not host:
                res.estado, res.detalle = URL_INVALIDA, f"no es una URL http(s) válida: {actual[:200]}"
                return _FIN, sitio, extra
            sitio = self._sitio(host)
            if sitio.pausado_por:
                res.estado, res.detalle = PAUSADO, sitio.pausado_por
                return _FIN, sitio, extra
            try:
                if self.respetar_robots:
                    reglas = await self._robots(f"{partes.scheme}://{host}", sitio, proxy_url=proxy_url)
                    ruta = (partes.path or "/") + (f"?{partes.query}" if partes.query else "")
                    if not reglas.permite(ruta):
                        res.estado = ROBOTS
                        res.detalle = reglas.motivo or f"robots.txt no permite leer {ruta[:200]}"
                        return _FIN, sitio, extra
                if ctx_intento.usar_playwright:
                    resp = await self._peticion_navegador(
                        sitio,
                        actual,
                        cabeceras_intento,
                        render_opts,
                        proxy_url=proxy_url,
                        perfil=ctx_intento.perfil_actual,
                        resolver_captcha=ctx_intento.resolver_captcha,
                    )
                    res.renderizado = True
                else:
                    resp = await self._peticion_educada(
                        sitio,
                        actual,
                        cabeceras_intento,
                        proxy_url=proxy_url,
                    )
                    res.renderizado = False
            except _SitioPausado as e:
                res.estado, res.detalle = PAUSADO, str(e)
                return _FIN, sitio, extra
            except _DemasiadoGrande:
                res.estado, res.detalle = DEMASIADO_GRANDE, f"pesa más de {self.tamano_maximo:,} bytes"
                return _FIN, sitio, extra
            except httpx.InvalidURL as e:
                res.estado, res.detalle = URL_INVALIDA, str(e)[:200]
                return _FIN, sitio, extra
            except (asyncio.TimeoutError, PlaywrightTimeoutError):
                res.estado, res.detalle = ERROR_RED, f"no terminó en {self.tiempo_total:g} s"
                if self.proveedor_proxy is not None and proxy_url:
                    self.proveedor_proxy.reportar(host=host, proxy_url=proxy_url, ok=False, enfriamiento_s=30.0)
                return self._reintentar_o_pausar(sitio, intento, None, res), sitio, extra
            except httpx.RequestError as e:
                res.estado, res.detalle = ERROR_RED, _describir_error(e)
                if self.proveedor_proxy is not None and proxy_url:
                    self.proveedor_proxy.reportar(host=host, proxy_url=proxy_url, ok=False, enfriamiento_s=30.0)
                return self._reintentar_o_pausar(sitio, intento, None, res), sitio, extra
            except RuntimeError:
                raise
            except Exception as e:
                res.estado, res.detalle = ERROR_RED, _describir_error(e)
                return self._reintentar_o_pausar(sitio, intento, None, res), sitio, extra

            res.codigo, res.url_final = resp.codigo, resp.url
            res.cabeceras_respuesta = _extraer_cabeceras_diagnostico(resp.encabezados)
            if not ctx_intento.usar_playwright:
                destino = resp.encabezados.get("location")
                if resp.codigo in REDIRECCIONES and destino:
                    actual = urljoin(actual, destino)
                    res.historial_saltos.append(actual)
                    continue
            else:
                if resp.url and resp.url != actual:
                    res.historial_saltos.append(resp.url)
                final_partes = urlsplit(resp.url)
                final_host = (final_partes.hostname or "") + (f":{final_partes.port}" if final_partes.port else "")
                if self.respetar_robots and final_host and final_host != host:
                    sitio_final = self._sitio(final_host)
                    reglas_final = await self._robots(
                        f"{final_partes.scheme}://{final_host}", sitio_final, proxy_url=proxy_url
                    )
                    ruta_final = (final_partes.path or "/") + (f"?{final_partes.query}" if final_partes.query else "")
                    if not reglas_final.permite(ruta_final):
                        res.estado = ROBOTS
                        res.detalle = reglas_final.motivo or f"robots.txt no permite leer {ruta_final[:200]}"
                        return _FIN, sitio_final, extra

            accion, extra_act = await self._clasificar(
                resp, sitio, res, intento, extra, ctx_intento
            )
            return accion, sitio, extra_act

        res.estado, res.detalle = ERROR_HTTP, f"más de {self.redirecciones} redirecciones seguidas"
        return _FIN, sitio, extra

    async def _aplicar_decision_politica(
        self,
        decision: DecisionBloqueo,
        sitio: _Sitio,
        res: Resultado,
        intento: int,
        extra: dict,
        ctx_intento: ContextoIntento,
    ) -> tuple[str, dict]:
        if decision.motivo:
            res.detalle = decision.motivo
        if decision.nuevas_cabeceras:
            extra = {**extra, **decision.nuevas_cabeceras}
        if decision.escalar_playwright:
            ctx_intento.usar_playwright = True
        if decision.activar_captcha:
            ctx_intento.resolver_captcha = True

        proxy_previo = ctx_intento.proxy_actual.url if ctx_intento.proxy_actual else None
        if decision.rotar_proxy and self.proveedor_proxy is not None:
            if proxy_previo:
                self.proveedor_proxy.reportar(
                    host=sitio.nombre,
                    proxy_url=proxy_previo,
                    ok=False,
                    enfriamiento_s=decision.enfriar_proxy_s,
                )
            nuevo_proxy = await self.proveedor_proxy.seleccionar(
                host=sitio.nombre,
                intento=intento + 1,
                excluir=ctx_intento.proxies_usados,
            )
            if nuevo_proxy is not None:
                ctx_intento.proxy_actual = nuevo_proxy

        if decision.rotar_perfil and self.proveedor_perfil is not None:
            nuevo_perfil = self.proveedor_perfil.seleccionar(
                host=sitio.nombre,
                intento=intento + 1,
                actual=ctx_intento.perfil_actual,
            )
            if nuevo_perfil is not None:
                ctx_intento.perfil_actual = nuevo_perfil

        if decision.accion == "pausar_host":
            self._pausar(sitio, decision.motivo or res.detalle)
            return _FIN, extra
        if decision.accion == "esperar_cooldown":
            espera = decision.segundos_espera or self._espera_creciente(intento)
            sitio.pausa_hasta = max(sitio.pausa_hasta, time.monotonic() + espera)
            return _REINTENTAR, extra
        if decision.accion == "reintentar":
            if decision.segundos_espera > 0:
                sitio.pausa_hasta = max(sitio.pausa_hasta, time.monotonic() + decision.segundos_espera)
            return _REINTENTAR, extra
        return _FIN, extra

    async def _clasificar(
        self,
        resp: _Respuesta,
        sitio: _Sitio,
        res: Resultado,
        intento: int,
        extra: dict,
        ctx_intento: ContextoIntento,
    ) -> tuple[str, dict]:
        h, c = resp.encabezados, resp.codigo
        res.tipo = h.get("content-type", "")
        proxy_url = ctx_intento.proxy_actual.url if ctx_intento.proxy_actual else None
        quien = _desafio(resp)

        if quien:
            res.estado = BLOQUEADO
            res.detalle = f"el sitio pidió verificación humana ({quien})"
            res.contenido = resp.contenido
            res.codificacion = _codificacion(res.tipo, resp.contenido)
            ctx_blq = ContextoBloqueo(
                url=resp.url,
                host=sitio.nombre,
                estado=res.estado,
                codigo=c,
                tipo_desafio=quien,
                detalle=res.detalle,
                intento=intento,
                max_intentos=self.reintentos + 1,
                usando_playwright=ctx_intento.usar_playwright,
                proxy_actual=proxy_url,
                perfil_actual=ctx_intento.perfil_actual.nombre if ctx_intento.perfil_actual else None,
            )
            decision = self.politica_bloqueo(ctx_blq)
            return await self._aplicar_decision_politica(decision, sitio, res, intento, extra, ctx_intento)

        if 200 <= c < 300 or c == 304:
            sitio.fallos_seguidos = 0
            if self.proveedor_proxy is not None and proxy_url:
                self.proveedor_proxy.reportar(host=sitio.nombre, proxy_url=proxy_url, ok=True)
            res.detalle = f"tras {res.intentos - 1} reintento(s)" if res.intentos > 1 else ""
            if c == 304:
                res.estado = SIN_CAMBIOS
            else:
                res.estado = OK
                res.contenido = resp.contenido
                res.codificacion = _codificacion(res.tipo, resp.contenido)
            res.etag = h.get("etag") or res.etag
            res.modificado = h.get("last-modified") or res.modificado
            return _FIN, extra

        if c in (404, 410):
            sitio.fallos_seguidos = 0
            res.estado, res.detalle = NO_ENCONTRADO, f"HTTP {c}"
            return _FIN, extra

        if c in (401, 403, 451):
            res.estado = BLOQUEADO
            res.contenido = resp.contenido
            res.codificacion = _codificacion(res.tipo, resp.contenido)
            res.detalle = {
                401: "HTTP 401: pide iniciar sesión o firma",
                403: "HTTP 403: el sitio niega el acceso",
                451: "HTTP 451: no disponible por razones legales",
            }[c]
            self._anotar_fallo(sitio)
            ctx_blq = ContextoBloqueo(
                url=resp.url,
                host=sitio.nombre,
                estado=res.estado,
                codigo=c,
                tipo_desafio="",
                detalle=res.detalle,
                intento=intento,
                max_intentos=self.reintentos + 1,
                usando_playwright=ctx_intento.usar_playwright,
                proxy_actual=proxy_url,
                perfil_actual=ctx_intento.perfil_actual.nombre if ctx_intento.perfil_actual else None,
            )
            decision = self.politica_bloqueo(ctx_blq)
            return await self._aplicar_decision_politica(decision, sitio, res, intento, extra, ctx_intento)

        res.estado, res.detalle = ERROR_HTTP, f"HTTP {c}"
        if c == 429 and self.politica_bloqueo is not politica_por_defecto:
            ctx_blq = ContextoBloqueo(
                url=resp.url,
                host=sitio.nombre,
                estado=res.estado,
                codigo=c,
                tipo_desafio="",
                detalle=res.detalle,
                intento=intento,
                max_intentos=self.reintentos + 1,
                usando_playwright=ctx_intento.usar_playwright,
                proxy_actual=proxy_url,
                perfil_actual=ctx_intento.perfil_actual.nombre if ctx_intento.perfil_actual else None,
            )
            decision = self.politica_bloqueo(ctx_blq)
            if decision.rotar_proxy:
                return await self._aplicar_decision_politica(decision, sitio, res, intento, extra, ctx_intento)

        if c in REINTENTABLES:
            pedida = segundos_retry_after(h.get("retry-after")) if c in (429, 503) else None
            return self._reintentar_o_pausar(sitio, intento, pedida, res), extra
        return _FIN, extra

    # ---------------------------------------------------------- esperas y pausas
    def _espera_creciente(self, intento: int) -> float:
        tope = min(self.espera_maxima, self.espera_base * 2 ** (intento - 1))
        return tope / 2 + random.uniform(0, tope / 2)

    def _reintentar_o_pausar(self, sitio: _Sitio, intento: int, pedida: float | None, res: Resultado) -> str:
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
    async def _peticion_educada(
        self,
        sitio: _Sitio,
        url: str,
        extra: dict,
        *,
        seguir: bool = False,
        limite: int | None = None,
        truncar: bool = False,
        proxy_url: str | None = None,
    ) -> _Respuesta:
        assert self._sem_total is not None
        falta = sitio.pausa_hasta - time.monotonic()
        if falta > 0:
            await asyncio.sleep(falta)
        async with sitio.sem:
            async with self._sem_total:
                await self._esperar_turno(sitio)
                return await asyncio.wait_for(
                    self._enviar(url, extra, seguir, limite or self.tamano_maximo, truncar, proxy_url=proxy_url),
                    timeout=self.tiempo_total,
                )

    async def _peticion_navegador(
        self,
        sitio: _Sitio,
        url: str,
        extra: dict,
        opts: OpcionesRenderizado,
        *,
        proxy_url: str | None = None,
        perfil: PerfilNavegador | None = None,
        resolver_captcha: bool = False,
    ) -> _Respuesta:
        assert self._sem_total is not None
        falta = sitio.pausa_hasta - time.monotonic()
        if falta > 0:
            await asyncio.sleep(falta)
        renderizador = self._obtener_renderizador()
        presupuesto = self.tiempo_total + (opts.timeout_captcha_s if resolver_captcha else 0.0)
        async with sitio.sem:
            async with self._sem_total:
                await self._esperar_turno(sitio)
                return await asyncio.wait_for(
                    renderizador.renderizar(
                        url,
                        opts,
                        presupuesto,
                        extra,
                        proxy_url=proxy_url,
                        perfil=perfil,
                        resolver_captcha=resolver_captcha,
                    ),
                    timeout=presupuesto,
                )

    async def _enviar(
        self,
        url: str,
        extra: dict,
        seguir: bool,
        limite: int,
        truncar: bool,
        *,
        proxy_url: str | None = None,
    ) -> _Respuesta:
        cliente = self._obtener_cliente_http(proxy_url)
        cabeceras_envio = dict(extra)
        if self.firmador is not None:
            cabeceras_base = {**dict(cliente.headers), **cabeceras_envio}
            cabeceras_envio = await self.firmador.firmar_cabeceras(
                metodo="GET",
                url=url,
                cabeceras=cabeceras_base,
                cuerpo=b"",
            )

        async with cliente.stream("GET", url, headers=cabeceras_envio, follow_redirects=seguir) as resp:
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
    async def _robots(self, origen: str, sitio: _Sitio, *, proxy_url: str | None = None) -> ReglasRobots:
        guardado = self._robots_cache.get(origen)
        if guardado and guardado[0] > time.monotonic():
            return guardado[1]
        candado = self._robots_candados.setdefault(origen, asyncio.Lock())
        async with candado:
            guardado = self._robots_cache.get(origen)
            if guardado and guardado[0] > time.monotonic():
                return guardado[1]
            reglas = await self._leer_robots(origen, sitio, proxy_url=proxy_url)
            vigencia = ROBOTS_VIGENCIA_FALLA_S if reglas.denegar_todo else ROBOTS_VIGENCIA_S
            self._robots_cache[origen] = (time.monotonic() + vigencia, reglas)
            if reglas.retraso:
                if reglas.retraso > self.espera_maxima:
                    self._pausar(sitio, f"robots.txt pide {reglas.retraso:g} s entre peticiones (Crawl-delay)")
                else:
                    sitio.retraso = max(sitio.retraso, reglas.retraso)
            return reglas

    async def _leer_robots(self, origen: str, sitio: _Sitio, *, proxy_url: str | None = None) -> ReglasRobots:
        motivo = ""
        for intento in (1, 2):
            try:
                resp = await self._peticion_educada(
                    sitio,
                    origen + "/robots.txt",
                    {},
                    seguir=True,
                    limite=ROBOTS_MAX_BYTES,
                    truncar=True,
                    proxy_url=proxy_url,
                )
            except httpx.TooManyRedirects:
                return ReglasRobots()
            except (httpx.RequestError, asyncio.TimeoutError) as e:
                motivo = _describir_error(e) if isinstance(e, httpx.RequestError) else "tiempo agotado"
            else:
                c = resp.codigo
                if 200 <= c < 300:
                    return ReglasRobots.desde_texto(resp.contenido.decode("utf-8", "replace"), self._token)
                if 400 <= c < 500 and c != 429:
                    return ReglasRobots()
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
                except Exception as e:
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


# ------------------------------------------------------------------ gate de políticas
@dataclass(frozen=True)
class RegistroPolitica:
    clave: str
    url_solicitada: str
    url_final: str | None
    estado: str
    codigo: int | None
    consultado_en: str
    sha256: str | None
    etag: str | None = None
    modificado: str | None = None
    detalle: str = ""


async def evaluar_gate_politicas(
    descargador: DescargadorWeb,
    base_url: str,
    rutas_politicas: dict[str, str] | None = None,
    *,
    renderizar: bool | None = None,
) -> dict[str, RegistroPolitica]:
    """Descarga y registra políticas y robots.txt antes de recolectar catálogo."""
    rutas = rutas_politicas or {
        "terms_of_service": "/policies/terms-of-service",
        "privacy_policy": "/policies/privacy-policy",
    }
    origen = base_url.rstrip("/")
    registros: dict[str, RegistroPolitica] = {}

    if descargador.respetar_robots:
        partes = urlsplit(origen)
        host = (partes.hostname or "") + (f":{partes.port}" if partes.port else "")
        reglas = await descargador._robots(origen, descargador._sitio(host))
        registros["robots_txt"] = RegistroPolitica(
            clave="robots_txt",
            url_solicitada=f"{origen}/robots.txt",
            url_final=f"{origen}/robots.txt",
            estado="denegado_o_error" if reglas.denegar_todo else "ok",
            codigo=None,
            consultado_en=datetime.now(timezone.utc).isoformat(),
            sha256=None,
            detalle=reglas.motivo or f"retraso={reglas.retraso}, reglas={len(reglas.reglas)}",
        )

    for clave, ruta in rutas.items():
        url = urljoin(f"{origen}/", ruta.lstrip("/"))
        res = await descargador.obtener(url, renderizar=renderizar)
        digest = hashlib.sha256(res.contenido).hexdigest() if res.contenido else None
        registros[clave] = RegistroPolitica(
            clave=clave,
            url_solicitada=url,
            url_final=res.url_final,
            estado=res.estado,
            codigo=res.codigo,
            consultado_en=datetime.now(timezone.utc).isoformat(),
            sha256=digest,
            etag=res.etag,
            modificado=res.modificado,
            detalle=res.detalle,
        )

    return registros
