"""Lectura de páginas públicas sin poder alcanzar la red privada del usuario (protección contra SSRF)."""

import asyncio
import ipaddress
import os
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx2

MAX_BYTES = 4_000_000
UA = "BOOTHS/0.1 (asistente personal autohospedado)"
TEXTUAL = ("text/", "application/xhtml", "application/json", "application/xml", "application/pdf", "application/atom")


class FetchError(Exception):
    pass


class Unreadable(FetchError):
    """La página es pública, pero no se deja leer desde aquí: rechaza a los programas o necesita JavaScript."""


@dataclass
class Page:
    url: str
    mime: str
    data: bytes
    charset: str


def _proxied() -> bool:
    return bool(os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy"))


async def public_address(host: str) -> str:
    """Resuelve el nombre y exige que TODAS sus direcciones sean públicas."""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError as e:
        raise FetchError(f"No se encuentra {host}.") from e
    ips = [str(i[4][0]) for i in infos]
    if not ips or any(not ipaddress.ip_address(ip.split("%")[0]).is_global for ip in ips):
        raise FetchError("Esa dirección pertenece a una red privada; no se puede leer.")
    return ips[0]


def check_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
        raise FetchError("Solo se admiten direcciones http(s) normales.")
    try:
        port = parts.port
    except ValueError as e:
        raise FetchError("Puerto no válido.") from e
    if port not in (None, 80, 443):
        raise FetchError("Solo se admiten los puertos web habituales.")
    return parts.hostname


async def fetch(url: str) -> Page:
    async with httpx2.AsyncClient(timeout=httpx2.Timeout(20.0, connect=8.0), headers={"User-Agent": UA}) as client:
        for _ in range(6):
            host = check_url(url)
            headers, extensions, target = {}, {}, httpx2.URL(url)
            if _proxied():
                # Detrás de un proxy el nombre lo resuelve él; al menos se rechazan IP y nombres internos.
                try:
                    if not ipaddress.ip_address(host).is_global:
                        raise FetchError("Esa dirección pertenece a una red privada; no se puede leer.")
                except ValueError:
                    if "." not in host or host.endswith((".local", ".internal", ".localhost", ".lan", ".home")):
                        raise FetchError("Esa dirección pertenece a una red privada; no se puede leer.") from None
            else:
                # Se conecta a la IP ya comprobada: cambiar el DNS entre medias no sirve de nada.
                ip = await public_address(host)
                headers = {"Host": target.netloc.decode()}
                extensions = {"sni_hostname": host}
                target = target.copy_with(host=ip)
            try:
                async with client.stream("GET", target, headers=headers, extensions=extensions) as r:
                    if r.is_redirect:
                        url = urljoin(url, r.headers.get("location", ""))
                        continue
                    if r.status_code == 429:
                        raise Unreadable(f"{host} limita las peticiones desde esta red. Prueba dentro de un rato.")
                    if r.status_code >= 400:
                        raise Unreadable(f"{host} respondió {r.status_code}.")
                    mime = r.headers.get("content-type", "text/html").split(";")[0].strip().lower()
                    if not mime.startswith(TEXTUAL):
                        raise FetchError(f"No es una página legible ({mime}).")
                    data = b""
                    async for part in r.aiter_bytes():
                        data += part
                        if len(data) > MAX_BYTES:
                            raise FetchError("La página es demasiado grande.")
                    return Page(url, mime, data, r.charset_encoding or "utf-8")
            except httpx2.HTTPError as e:
                raise FetchError(f"No se pudo leer {host}: {type(e).__name__}.") from e
        raise FetchError("Demasiadas redirecciones.")
