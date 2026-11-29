"""Lectura web pública acotada, sin credenciales, sin ejecutar contenido remoto."""
import http.client
import ipaddress
import re
import socket
import ssl
from time import monotonic
from html.parser import HTMLParser
from urllib.parse import urldefrag, urlencode, urljoin, urlsplit
from xml.etree import ElementTree

from read_tools import read_tool

MAX_BYTES = 512 * 1024
MAX_TEXT = 12000
FETCH = read_tool("web_fetch", "Abre una URL HTTPS pública y devuelve su texto y enlaces. Para navegar un índice, usa link_query "
                  "con palabras del enlace que buscas. Requiere autorización para la petición externa.",
                  {"url": {"type": "string", "maxLength": 2048},
                   "link_query": {"type": "string", "maxLength": 200}}, ["url"])
SEARCH = read_tool("web_search", "Busca información pública mediante el RSS de Bing. Devuelve enlaces y títulos, no verifica su contenido. Requiere autorización.",
                   {"query": {"type": "string", "maxLength": 400}}, ["query"])


def public_target(url):
    parts = urlsplit(url)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or parts.password is not None or parts.port not in (None, 443)
            or "\\" in url or any(ord(c) <= 32 for c in url)):
        raise ValueError("Solo se admiten URL HTTPS públicas sin credenciales ni puertos especiales.")
    host = parts.hostname.encode("idna").decode("ascii")
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    ips = list(dict.fromkeys(item[4][0] for item in addresses))
    if not ips or any(not ipaddress.ip_address(ip).is_global or ipaddress.ip_address(ip).is_multicast for ip in ips):
        raise ValueError("La dirección no corresponde a un destino público.")
    return parts, host, ips[0]


def fetch(url, *, rss=False):
    original_host = urlsplit(url).hostname
    deadline = monotonic() + 15
    for _ in range(3):
        if urlsplit(url).hostname != original_host:
            raise ValueError("La página redirige a otro dominio. Abre esa dirección por separado.")
        parts, host, ip = public_target(url)
        conn = http.client.HTTPSConnection(host, timeout=6, context=ssl.create_default_context())
        # Fijar la IP validada: no volver a resolver el nombre al conectar.
        # HTTPSConnection conserva host para SNI y validación del certificado TLS.
        conn._create_connection = lambda address, timeout, source_address: socket.create_connection(
            (ip, 443), timeout, source_address)
        try:
            path = parts.path or "/"
            if parts.query:
                path += "?" + parts.query
            conn.request("GET", path, headers={"User-Agent": "StoneBot/1.0",
                                               "Accept": ("application/rss+xml,application/xml,text/xml" if rss else "text/html,text/plain,application/xhtml+xml"),
                                               "Accept-Encoding": "identity", "Connection": "close"})
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if not location:
                    raise ValueError("La redirección no indica un destino.")
                url = urljoin(url, location)
                continue
            if response.status != 200:
                raise ValueError(f"La página devolvió HTTP {response.status}.")
            if response.getheader("Content-Encoding", "identity").lower() != "identity":
                raise ValueError("La página devolvió una codificación no compatible.")
            kind = response.getheader("Content-Type", "").lower()
            accepted = ("application/rss+xml", "application/xml", "text/xml") if rss else (
                "text/html", "text/plain", "application/xhtml+xml")
            if not any(kind.startswith(t) for t in accepted):
                raise ValueError("La respuesta no tiene un formato compatible.")
            chunks = []
            remaining = MAX_BYTES + 1
            while remaining:
                if monotonic() >= deadline:
                    raise TimeoutError("La respuesta web superó el tiempo permitido.")
                chunk = response.read1(min(65536, remaining))
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
            raw = b"".join(chunks)
            truncated = len(raw) > MAX_BYTES
            charset = response.headers.get_content_charset() or "utf-8"
            try:
                text = raw[:MAX_BYTES].decode(charset, errors="replace")
            except LookupError:
                text = raw[:MAX_BYTES].decode("utf-8", errors="replace")
            return url, text, kind, truncated
        except http.client.HTTPException as exc:
            raise ValueError("Respuesta HTTP no compatible.") from exc
        finally:
            conn.close()
    raise ValueError("Demasiadas redirecciones.")


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden = 0
        self.main_depth = 0
        self.text = []
        self.main = []
        self.article = []
        self.article_depth = 0
        self.links = []
        self.main_links = []
        self.anchor = None

    def add(self, text):
        if not self.hidden:
            self.text.append(text)
            if self.main_depth:
                self.main.append(text)
            if self.article_depth:
                self.article.append(text)
            if self.anchor is not None:
                self.anchor[1].append(text)

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "template", "nav", "footer"):
            self.hidden += 1
        if tag == "main":
            self.main_depth += 1
        if tag == "a" and not self.hidden and (href := dict(attrs).get("href")):
            self.anchor = (href, [], bool(self.main_depth))
        if tag == "div" and (self.article_depth or (self.main_depth and not self.hidden
                and {"markdown-body", "content"}.intersection((dict(attrs).get("class") or "").split()))):
            self.article_depth += 1
        if tag in ("p", "br", "li", "h1", "h2", "h3", "h4", "div", "section", "article", "main"):
            self.add("\n")

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor is not None:
            href, fragments, main = self.anchor
            self.anchor = None
            title = " ".join("".join(fragments).split())
            if title:
                (self.main_links if main else self.links).append((href, title))
        if tag in ("script", "style", "noscript", "template", "nav", "footer"):
            self.hidden = max(0, self.hidden - 1)
        if tag == "main":
            self.main_depth = max(0, self.main_depth - 1)
        if tag in ("p", "li", "h1", "h2", "h3", "h4", "div", "section", "article"):
            self.add("\n")
        if tag == "div" and self.article_depth:
            self.article_depth -= 1

    def handle_data(self, data):
        self.add(data)


def page_links(anchors, source, query):
    terms = {word for word in re.findall(r"[^\W\d_]+", query.casefold()) if len(word) >= 4}
    links = {}
    for href, title in anchors:
        if href.startswith("#") or "\\" in href or any(ord(char) <= 32 for char in href):
            continue
        try:
            url = urldefrag(urljoin(source, href)).url
            parts = urlsplit(url)
            if (parts.scheme != "https" or not parts.hostname or parts.username is not None
                    or parts.password is not None or parts.port not in (None, 443)
                    or url == urldefrag(source).url or len(url) > 2048):
                continue
        except ValueError:
            continue
        score = sum(term in f"{title} {parts.path}".casefold() for term in terms)
        if url not in links or score > links[url][0]:
            links[url] = (score, title[:150])
    ordered = sorted(links, key=lambda url: links[url][0], reverse=True)
    return [{"texto": links[url][1], "url": url} for url in ordered[:16]]


def read_page(url, *, link_query=""):
    final, body, kind, truncated = fetch(url)
    links = []
    if not kind.startswith("text/plain"):
        parser = Page()
        parser.feed(body)
        main = "".join(parser.main)
        article = "".join(parser.article)
        visible = next((part for part in (article, main) if part.strip()), "".join(parser.text))
        body = "\n".join(" ".join(line.split()) for line in visible.splitlines() if line.strip())
        links = page_links(parser.main_links or parser.links, final, link_query)
    return {"estado": "ok", "url": final, "enlaces": links, "contenido": body[:MAX_TEXT],
            "truncado": truncated or len(body) > MAX_TEXT}


def search(query):
    if not query.strip():
        raise ValueError("Indica una consulta.")
    url = "https://www.bing.com/search?" + urlencode({"q": query, "format": "rss"})
    _, body, _, truncated = fetch(url, rss=True)
    if truncated or "<!DOCTYPE" in body.upper() or "<!ENTITY" in body.upper():
        raise ValueError("El buscador devolvió un documento incompleto o no compatible.")
    try:
        feed = ElementTree.fromstring(body)
    except ElementTree.ParseError as exc:
        raise ValueError("El buscador no devolvió un RSS legible.") from exc
    results = []
    seen = set()
    for item in feed.findall("./channel/item"):
        target = (item.findtext("link") or "").strip()
        title = (item.findtext("title") or "").strip()
        try:
            parts = urlsplit(target)
        except ValueError:
            continue
        if (parts.scheme != "https" or not parts.hostname or parts.username is not None
                or parts.password is not None or not title or target in seen):
            continue
        seen.add(target)
        results.append({"titulo": title[:300], "url": target[:2048]})
        if len(results) >= 8:
            break
    if not results:
        raise ValueError("El buscador no devolvió resultados legibles; no puedo confirmar que no existan.")
    return {"estado": "ok", "consulta": query, "resultados": results, "truncado": False}
