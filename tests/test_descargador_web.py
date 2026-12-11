"""Pruebas de descargador_web.py. No usan internet: un servidor falso (httpx.MockTransport)
responde lo que cada caso necesita. Correr con:  python -m pytest -q tests/"""
import asyncio
import os
import sys
import time
from email.utils import formatdate

import httpx
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ingestion import descargador_web as dw                                                  # noqa: E402
from ingestion.descargador_web import DescargadorWeb, ReglasRobots, segundos_retry_after  # noqa: E402

AGENTE = "PruebaBot/1.0 (+mailto:pruebas@ejemplo.com)"
HTML = b"<html><head><title>Lattafa Yara</title></head><body>Precio: $ 85.000</body></html>"


class Servidor:
    """rutas[(host, ruta)] o rutas[ruta] -> función(request) que devuelve una respuesta.
    robots[host] -> (código, texto) o función. Sin entrada, robots.txt da 404."""

    def __init__(self, rutas=None, robots=None):
        self.rutas = dict(rutas or {})
        self.robots = dict(robots or {})
        self.visitas = []                     # (t, host, ruta, encabezados)
        self._en_curso, self.max_por_host, self._total, self.max_total = {}, {}, 0, 0

    async def manejar(self, request):
        host, ruta = request.url.host, request.url.path
        self.visitas.append((time.monotonic(), host, ruta, request.headers))
        if ruta == "/robots.txt" and (host, ruta) not in self.rutas:
            r = self.robots.get(host, (404, ""))
            if callable(r):
                return r(request)
            return httpx.Response(r[0], text=r[1])
        f = self.rutas.get((host, ruta)) or self.rutas.get(ruta)
        if f is None:
            return httpx.Response(404)
        self._en_curso[host] = self._en_curso.get(host, 0) + 1
        self._total += 1
        self.max_por_host[host] = max(self.max_por_host.get(host, 0), self._en_curso[host])
        self.max_total = max(self.max_total, self._total)
        try:
            r = f(request)
            if asyncio.iscoroutine(r):
                r = await r
            return r
        finally:
            self._en_curso[host] -= 1
            self._total -= 1

    def transporte(self):
        return httpx.MockTransport(self.manejar)

    def cuenta(self, ruta, host=None):
        return sum(1 for v in self.visitas if v[2] == ruta and (host is None or v[1] == host))

    def tiempos(self, ruta, host=None):
        return [v[0] for v in self.visitas if v[2] == ruta and (host is None or v[1] == host)]


def nuevo(servidor, **kw):
    opciones = dict(transporte=servidor.transporte(), pausa_min=0.0, pausa_max=0.0, espera_base=0.01)
    opciones.update(kw)
    return DescargadorWeb(AGENTE, **opciones)


def correr(coro):
    return asyncio.run(coro)


def respuestas(*lista):
    """Devuelve una función que responde, en orden, cada elemento de la lista (el último se repite)."""
    pendientes = list(lista)

    def f(request):
        r = pendientes.pop(0) if len(pendientes) > 1 else pendientes[0]
        if isinstance(r, Exception):
            raise r
        return r(request) if callable(r) else r
    return f


# ---------------------------------------------------------------- básico
def test_ok_encabezados_y_un_solo_intento():
    s = Servidor({"/pagina": lambda r: httpx.Response(200, content=HTML, headers={"content-type": "text/html"})})

    async def caso():
        async with nuevo(s) as d:
            return await d.obtener("https://tienda.test/pagina")
    r = correr(caso())
    assert r.ok and r.codigo == 200 and r.intentos == 1
    assert "Lattafa Yara" in r.texto and r.url_final == "https://tienda.test/pagina"
    enc = [v[3] for v in s.visitas if v[2] == "/pagina"][0]
    assert enc["user-agent"] == AGENTE
    assert enc["accept-language"].startswith("es-CO")
    if "br" not in httpx._decoders.SUPPORTED_DECODERS:   # sin brotli no se pide br (antes llegaba ilegible)
        assert "br" not in enc.get("accept-encoding", "")


def test_idioma_por_peticion_y_texto_compatible():
    s = Servidor({"/p": lambda r: httpx.Response(200, content=HTML)})

    async def caso():
        async with nuevo(s) as d:
            texto = await d.obtener_texto("https://tienda.test/p")
            nada = await d.obtener_texto("https://tienda.test/no-existe")
            r = await d.obtener("https://tienda.test/p", idioma="en-US")
            return texto, nada, r
    texto, nada, r = correr(caso())
    assert "Lattafa" in texto and nada is None and r.ok
    assert [v[3] for v in s.visitas if v[2] == "/p"][-1]["accept-language"] == "en-US"


def test_agente_obligatorio():
    with pytest.raises(ValueError):
        DescargadorWeb("  ")


def test_urls_invalidas_no_rompen_nada():
    s = Servidor()

    async def caso():
        async with nuevo(s) as d:
            return await d.obtener_varios(["no-es-url", "ftp://tienda.test/x", "http://[::1", "http://exa mple.com/"])
    for r in correr(caso()):
        assert r.estado == dw.URL_INVALIDA, r


# ---------------------------------------------------------------- reintentos
def test_404_no_se_reintenta():
    s = Servidor()

    async def caso():
        async with nuevo(s) as d:
            t = time.monotonic()
            return await d.obtener("https://tienda.test/no-existe"), time.monotonic() - t
    r, seg = correr(caso())
    assert r.estado == dw.NO_ENCONTRADO and r.intentos == 1 and s.cuenta("/no-existe") == 1 and seg < 0.5


def test_500_se_reintenta_hasta_que_responde():
    s = Servidor({"/p": respuestas(httpx.Response(500), httpx.Response(502), httpx.Response(200, content=HTML))})

    async def caso():
        async with nuevo(s) as d:
            return await d.obtener("https://tienda.test/p")
    r = correr(caso())
    assert r.ok and r.intentos == 3 and s.cuenta("/p") == 3


def test_falla_de_red_se_reintenta():
    s = Servidor({"/p": respuestas(httpx.ConnectError("caido"), httpx.ReadError("cortado"),
                                   httpx.Response(200, content=HTML))})

    async def caso():
        async with nuevo(s) as d:
            return await d.obtener("https://tienda.test/p")
    r = correr(caso())
    assert r.ok and r.intentos == 3


def test_sitio_caido_se_pausa_tras_tres_urls():
    s = Servidor({"/a": respuestas(httpx.ConnectError("x")), "/b": respuestas(httpx.ConnectError("x")),
                  "/c": respuestas(httpx.ConnectError("x")), "/d": lambda r: httpx.Response(200)})

    async def caso():
        async with nuevo(s, reintentos=1) as d:
            return [await d.obtener(f"https://tienda.test/{p}") for p in "abcd"]
    a, b, c, dd = correr(caso())
    assert [x.estado for x in (a, b, c)] == [dw.ERROR_RED] * 3 and a.intentos == 2
    assert dd.estado == dw.PAUSADO and s.cuenta("/d") == 0


def test_tiempo_total_corta_un_servidor_que_gotea():
    async def gotear():
        for _ in range(20):
            await asyncio.sleep(0.2)
            yield b"x"
    s = Servidor({"/goteo": lambda r: httpx.Response(200, content=gotear())})

    async def caso():
        async with nuevo(s, tiempo_total=0.3, reintentos=0) as d:
            t = time.monotonic()
            return await d.obtener("https://tienda.test/goteo"), time.monotonic() - t
    r, seg = correr(caso())
    assert r.estado == dw.ERROR_RED and "0.3 s" in r.detalle and seg < 1.0


# ---------------------------------------------------------------- Retry-After
def test_retry_after_en_segundos_vale_para_todo_el_sitio():
    s = Servidor({"/a": respuestas(httpx.Response(429, headers={"Retry-After": "1"}), httpx.Response(200)),
                  "/b": lambda r: httpx.Response(200)})

    async def caso():
        async with nuevo(s) as d:
            tarea = asyncio.create_task(d.obtener("https://tienda.test/a"))
            while s.cuenta("/a") == 0:
                await asyncio.sleep(0.01)
            await asyncio.sleep(0.05)                 # el 429 ya llegó
            b = await d.obtener("https://tienda.test/b")
            return await tarea, b
    a, b = correr(caso())
    t429 = s.tiempos("/a")[0]
    assert a.ok and a.intentos == 2 and b.ok
    assert s.tiempos("/a")[1] - t429 >= 0.95
    assert s.tiempos("/b")[0] - t429 >= 0.95         # /b también esperó: la pausa es del sitio


def test_retry_after_como_fecha_http():
    def primera(request):
        return httpx.Response(429, headers={"Retry-After": formatdate(time.time() + 2, usegmt=True)})
    s = Servidor({"/a": respuestas(primera, httpx.Response(200))})

    async def caso():
        async with nuevo(s) as d:
            return await d.obtener("https://tienda.test/a")
    r = correr(caso())
    t = s.tiempos("/a")
    assert r.ok and r.intentos == 2 and t[1] - t[0] >= 1.9   # hasta la fecha, más 1 s de margen


def test_retry_after_muy_largo_pausa_el_sitio_y_no_insiste():
    s = Servidor({("tienda.test", "/a"): lambda r: httpx.Response(429, headers={"Retry-After": "3600"}),
                  ("tienda.test", "/b"): lambda r: httpx.Response(200),
                  ("otra.test", "/b"): lambda r: httpx.Response(200)})

    async def caso():
        async with nuevo(s, espera_maxima=60) as d:
            return [await d.obtener(u) for u in
                    ("https://tienda.test/a", "https://tienda.test/b", "https://otra.test/b")]
    a, b, otra = correr(caso())
    assert a.estado == dw.PAUSADO and "3600" in a.detalle and s.cuenta("/a") == 1
    assert b.estado == dw.PAUSADO and s.cuenta("/b", "tienda.test") == 0
    assert otra.ok


def test_segundos_retry_after():
    assert segundos_retry_after("120") == 120
    assert segundos_retry_after(" 7 ") == 7
    assert segundos_retry_after(None) is None and segundos_retry_after("mañana") is None
    assert segundos_retry_after(formatdate(time.time() - 60, usegmt=True)) == 1      # fecha pasada: 1 s de margen
    assert 9 <= segundos_retry_after(formatdate(time.time() + 10, usegmt=True)) <= 11


# ---------------------------------------------------------------- bloqueos
def test_desafio_de_cloudflare_detiene_el_sitio_sin_insistir():
    desafio = httpx.Response(403, headers={"cf-mitigated": "challenge"},
                             content=b"<html><title>Just a moment...</title></html>")
    s = Servidor({("tienda.test", "/a"): lambda r: desafio, ("tienda.test", "/b"): lambda r: httpx.Response(200),
                  ("otra.test", "/a"): lambda r: httpx.Response(200)})

    async def caso():
        async with nuevo(s) as d:
            return [await d.obtener(u) for u in
                    ("https://tienda.test/a", "https://tienda.test/b", "https://otra.test/a")]
    a, b, otra = correr(caso())
    assert a.estado == dw.BLOQUEADO and "Cloudflare" in a.detalle and a.intentos == 1
    assert s.cuenta("/a", "tienda.test") == 1
    assert b.estado == dw.PAUSADO and s.cuenta("/b", "tienda.test") == 0
    assert otra.ok


def test_captcha_y_desafio_de_aws_waf():
    s = Servidor({("uno.test", "/p"): lambda r: httpx.Response(405, headers={"x-amzn-waf-action": "captcha"}),
                  ("dos.test", "/p"): lambda r: httpx.Response(202, headers={"x-amzn-waf-action": "challenge"})})

    async def caso():
        async with nuevo(s) as d:
            return await d.obtener("https://uno.test/p"), await d.obtener("https://dos.test/p")
    uno, dos = correr(caso())
    assert uno.estado == dw.BLOQUEADO and "AWS WAF" in uno.detalle
    assert dos.estado == dw.BLOQUEADO            # un 202 de desafío no es una descarga


def test_pagina_de_verificacion_en_503_no_se_reintenta():
    s = Servidor({"/p": lambda r: httpx.Response(503, content=b"<title>Verify you are human</title>")})

    async def caso():
        async with nuevo(s) as d:
            return await d.obtener("https://tienda.test/p")
    r = correr(caso())
    assert r.estado == dw.BLOQUEADO and s.cuenta("/p") == 1


def test_pagina_normal_con_recaptcha_no_es_bloqueo():
    html = (b"<html><head><title>Contacto</title><script src='https://www.google.com/recaptcha/api.js'>"
            b"</script></head><body>Formulario protegido por reCAPTCHA. Access denied? No.</body></html>")
    s = Servidor({"/contacto": lambda r: httpx.Response(200, content=html)})

    async def caso():
        async with nuevo(s) as d:
            return await d.obtener("https://tienda.test/contacto")
    assert correr(caso()).ok


def test_tres_403_seguidos_pausan_y_un_exito_reinicia_la_cuenta():
    rutas = {f"/no{i}": (lambda r: httpx.Response(403)) for i in range(1, 6)}
    rutas["/si"] = lambda r: httpx.Response(200)
    s = Servidor(rutas)

    async def caso():
        async with nuevo(s) as d:
            return [await d.obtener(f"https://tienda.test{p}") for p in
                    ("/no1", "/no2", "/si", "/no3", "/no4", "/no5", "/si")]
    estados = [r.estado for r in correr(caso())]
    assert estados == [dw.BLOQUEADO, dw.BLOQUEADO, dw.OK, dw.BLOQUEADO, dw.BLOQUEADO, dw.BLOQUEADO, dw.PAUSADO]
    assert s.cuenta("/si") == 1 and all(s.cuenta(f"/no{i}") == 1 for i in range(1, 6))


# ---------------------------------------------------------------- redirecciones
def test_redirecciones():
    s = Servidor({
        ("tienda.test", "/viejo"): lambda r: httpx.Response(301, headers={"Location": "/nuevo"}),
        ("tienda.test", "/nuevo"): lambda r: httpx.Response(200, content=HTML),
        ("tienda.test", "/afuera"): lambda r: httpx.Response(302, headers={"Location": "https://cerrado.test/x"}),
        ("cerrado.test", "/x"): lambda r: httpx.Response(200),
        ("tienda.test", "/bucle"): lambda r: httpx.Response(302, headers={"Location": "/bucle"}),
        ("tienda.test", "/ftp"): lambda r: httpx.Response(302, headers={"Location": "ftp://tienda.test/f"}),
    }, robots={"cerrado.test": (200, "User-agent: *\nDisallow: /")})

    async def caso():
        async with nuevo(s) as d:
            return [await d.obtener(f"https://tienda.test{p}") for p in ("/viejo", "/afuera", "/bucle", "/ftp")]
    viejo, afuera, bucle, ftp = correr(caso())
    assert viejo.ok and viejo.url_final == "https://tienda.test/nuevo"
    assert afuera.estado == dw.ROBOTS and s.cuenta("/x", "cerrado.test") == 0
    assert bucle.estado == dw.ERROR_HTTP and "redirecciones" in bucle.detalle and s.cuenta("/bucle") == 6
    assert ftp.estado == dw.URL_INVALIDA


# ---------------------------------------------------------------- tamaño, condicionales, codificación
def test_tamano_maximo():
    async def sin_largo():
        for _ in range(10):
            yield b"x" * 500
    s = Servidor({"/grande": lambda r: httpx.Response(200, content=b"x" * 5000),
                  "/chorro": lambda r: httpx.Response(200, content=sin_largo())})

    async def caso():
        async with nuevo(s, tamano_maximo=1000) as d:
            return await d.obtener("https://tienda.test/grande"), await d.obtener("https://tienda.test/chorro")
    grande, chorro = correr(caso())
    assert grande.estado == chorro.estado == dw.DEMASIADO_GRANDE


def test_peticion_condicional_304():
    def pagina(request):
        if request.headers.get("if-none-match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(200, content=HTML, headers={"ETag": '"v1"', "Last-Modified": "Wed, 09 Dec 2026 10:00:00 GMT"})
    s = Servidor({"/catalogo": pagina})

    async def caso():
        async with nuevo(s) as d:
            r1 = await d.obtener("https://tienda.test/catalogo")
            r2 = await d.obtener("https://tienda.test/catalogo", etag=r1.etag, modificado=r1.modificado)
            return r1, r2
    r1, r2 = correr(caso())
    assert r1.ok and r1.etag == '"v1"' and r1.modificado.startswith("Wed")
    assert r2.estado == dw.SIN_CAMBIOS and r2.contenido == b"" and r2.etag == '"v1"'


def test_codificacion_de_paginas_y_json():
    latin = "Perfumería Señorial".encode("latin-1")
    s = Servidor({
        "/latin": lambda r: httpx.Response(200, content=latin, headers={"content-type": "text/html; charset=ISO-8859-1"}),
        "/meta": lambda r: httpx.Response(200, content=b"<html><head><meta charset='windows-1252'></head>" + latin,
                                          headers={"content-type": "text/html"}),
        "/api": lambda r: httpx.Response(200, json={"nombre": "Señorial", "precio": 85000}),
    })

    async def caso():
        async with nuevo(s) as d:
            return await d.obtener_varios([f"https://tienda.test/{p}" for p in ("latin", "meta", "api")])
    latin_r, meta_r, api_r = correr(caso())
    assert latin_r.texto == "Perfumería Señorial"
    assert "Perfumería Señorial" in meta_r.texto
    assert api_r.json() == {"nombre": "Señorial", "precio": 85000}


# ---------------------------------------------------------------- ritmo y límites
def test_ritmo_por_sitio_y_sitios_en_paralelo():
    s = Servidor({"/p1": lambda r: httpx.Response(200), "/p2": lambda r: httpx.Response(200)})

    async def caso():
        async with nuevo(s, pausa_min=0.2, pausa_max=0.2) as d:
            return await d.obtener_varios(["https://uno.test/p1", "https://uno.test/p2",
                                           "https://dos.test/p1", "https://dos.test/p2"])
    assert all(r.ok for r in correr(caso()))
    for host in ("uno.test", "dos.test"):
        t = sorted(v[0] for v in s.visitas if v[1] == host)       # robots.txt, p1, p2
        assert all(b - a >= 0.19 for a, b in zip(t, t[1:])), t
    primeros = [min(v[0] for v in s.visitas if v[1] == h) for h in ("uno.test", "dos.test")]
    assert abs(primeros[0] - primeros[1]) < 0.15                   # un sitio no frena al otro


def test_obtener_varios_respeta_orden_y_limites():
    async def lento(request):
        await asyncio.sleep(0.03)
        return httpx.Response(200, text=request.url.path)
    s = Servidor({f"/p{i}": lento for i in range(10)})
    urls = [f"https://h{i % 3}.test/p{i % 10}" for i in range(30)]

    async def caso():
        async with nuevo(s, por_sitio=2, total=4) as d:
            return await d.obtener_varios(urls)
    resultados = correr(caso())
    assert [r.url for r in resultados] == urls and all(r.ok for r in resultados)
    assert max(s.max_por_host.values()) <= 2 and s.max_total <= 4


def test_iterar_no_esconde_errores_de_programacion(monkeypatch):
    s = Servidor({"/p": lambda r: httpx.Response(200)})

    async def caso():
        async with nuevo(s) as d:
            original = d.obtener

            async def con_error(url, **kw):
                if url.endswith("/malo"):
                    raise RuntimeError("error de programación")
                return await original(url, **kw)
            monkeypatch.setattr(d, "obtener", con_error)
            return [r async for r in d.iterar(["https://tienda.test/p", "https://tienda.test/malo"])]
    with pytest.raises(RuntimeError):
        correr(caso())


# ---------------------------------------------------------------- robots.txt desde el servidor
def test_robots_se_lee_una_vez_y_se_respeta():
    s = Servidor({"/publico": lambda r: httpx.Response(200), "/privado": lambda r: httpx.Response(200)},
                 robots={"tienda.test": (200, "User-agent: *\nDisallow: /privado\n")})

    async def caso():
        async with nuevo(s) as d:
            return await d.obtener_varios(["https://tienda.test/publico", "https://tienda.test/privado",
                                           "https://tienda.test/publico?pagina=2"])
    pub, priv, pub2 = correr(caso())
    assert pub.ok and pub2.ok and priv.estado == dw.ROBOTS
    assert s.cuenta("/privado") == 0 and s.cuenta("/robots.txt") == 1


def test_robots_404_permite_y_500_bloquea_por_norma():
    s = Servidor({"/p": lambda r: httpx.Response(200)},
                 robots={"caido.test": (500, ""), "limitado.test": (429, "")})

    async def caso():
        async with nuevo(s) as d:
            return [await d.obtener(u) for u in
                    ("https://sinrobots.test/p", "https://caido.test/p", "https://limitado.test/p")]
    libre, caido, limitado = correr(caso())
    assert libre.ok
    assert caido.estado == limitado.estado == dw.ROBOTS and "no se pudo leer robots.txt" in caido.detalle
    assert s.cuenta("/robots.txt", "caido.test") == 2 and s.cuenta("/p", "caido.test") == 0


def test_robots_crawl_delay():
    s = Servidor({"/p1": lambda r: httpx.Response(200), "/p2": lambda r: httpx.Response(200)},
                 robots={"lento.test": (200, "User-agent: *\nCrawl-delay: 0.3\n"),
                         "eterno.test": (200, "User-agent: *\nCrawl-delay: 3600\n")})

    async def caso():
        async with nuevo(s, espera_maxima=60) as d:
            return [await d.obtener(u) for u in
                    ("https://lento.test/p1", "https://lento.test/p2", "https://eterno.test/p1")]
    p1, p2, eterno = correr(caso())
    t = s.tiempos("/p1", "lento.test") + s.tiempos("/p2", "lento.test")
    assert p1.ok and p2.ok and t[1] - t[0] >= 0.29
    assert eterno.estado == dw.PAUSADO and "Crawl-delay" in eterno.detalle


# ---------------------------------------------------------------- robots.txt: interpretación (RFC 9309)
def reglas(texto, token="pruebabot"):
    return ReglasRobots.desde_texto(texto, token)


def test_robots_gana_la_regla_mas_especifica_y_allow_en_empate():
    r = reglas("User-agent: *\nDisallow: /tienda\nAllow: /tienda/ofertas\nAllow: /p\nDisallow: /p\n")
    assert r.permite("/tienda/ofertas/yara") and not r.permite("/tienda/otros") and r.permite("/p")


def test_robots_comodines():
    r = reglas("User-agent: *\nDisallow: /*.json$\nDisallow: /*?sort=\n")
    assert not r.permite("/products.json") and r.permite("/products.json?page=2")
    assert not r.permite("/coleccion?sort=precio") and r.permite("/coleccion")


def test_robots_grupo_propio_reemplaza_al_general_y_se_combina():
    texto = ("User-agent: *\nDisallow: /todos\n\n"
             "user-AGENT: PruebaBot\nDisallow: /solo-bot\n\n"
             "User-agent: otro\nDisallow: /\n\n"
             "User-agent: pruebabot\nDisallow: /tambien\n")
    propio = reglas(texto)
    assert propio.permite("/todos") and not propio.permite("/solo-bot") and not propio.permite("/tambien")
    ajeno = reglas(texto, token="cualquiera")
    assert not ajeno.permite("/todos") and ajeno.permite("/solo-bot")


def test_robots_casos_borde():
    assert reglas("Disallow: /\nUser-agent: *\nAllow: /\n").permite("/x")          # regla sin grupo: no cuenta
    assert reglas("User-agent: *\nDisallow:\n").permite("/lo-que-sea")             # Disallow vacío
    assert reglas("User-agent: *\nDisallow: /\n").permite("/robots.txt")           # siempre permitido
    assert not reglas("﻿User-agent: *\nDisallow: /x\n").permite("/x")         # BOM al inicio
    con_sitemap = reglas("User-agent: *\nSitemap: https://t.test/s.xml\nUser-agent: PruebaBot\nDisallow: /x\n")
    assert not con_sitemap.permite("/x")                                           # Sitemap no corta el grupo
    assert reglas("User-agent: *\nCrawl-delay: 2\n").retraso == 2


def test_robots_codificacion_porcentual():
    r = reglas("User-agent: *\nDisallow: /caf%C3%A9\nDisallow: /a%2fb\n")
    assert not r.permite("/café") and not r.permite("/caf%c3%a9")
    assert not r.permite("/a%2Fb") and r.permite("/a/b")        # %2F es reservado: no es lo mismo que /


def test_robots_malicioso_no_traba_el_programa():
    r = reglas("User-agent: *\nDisallow: /" + "*a" * 40 + "b\n")
    t = time.monotonic()
    assert r.permite("/" + "a" * 5000)
    assert time.monotonic() - t < 1.0
