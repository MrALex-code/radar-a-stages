"""Private, read-only StageVigie preview UI. Run: python -m src.stagevigie"""
from __future__ import annotations

import argparse
import hmac
import ipaddress
import json
import secrets
import socket
import time
import webbrowser
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests
import urllib3

from .main import Offer, USER_AGENT, fetch_source, matches_keywords, source_name, validate_search_config

WEB = Path(__file__).with_name("stagevigie_web")
ASSETS = {"/": ("index.html", "text/html; charset=utf-8"),
          "/app.css": ("app.css", "text/css; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/logo.svg": ("logo.svg", "image/svg+xml")}
MAX_REQUEST_BYTES = 32 * 1024
MAX_SOURCES = 8
MAX_RESULT_OFFERS = 250
MAX_SOURCE_BYTES = 2 * 1024 * 1024
SOURCE_DEADLINE = 10
SCAN_DEADLINE = 35
FIELD_LIMITS = {"name": 120, "url": 2048, "type": 4,
                "link_selector": 240, "empty_selector": 240}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
       "connect-src 'self'; object-src 'none'; base-uri 'none'; "
       "frame-ancestors 'none'; form-action 'self'")


def public_target(url: str):
    """Resolve once and use a verified public address as the connection target."""
    parts = urlsplit(url)
    if (parts.scheme not in {"https", "http"} or not parts.hostname
            or parts.username is not None or parts.password is not None
            or parts.port not in (None, 443 if parts.scheme == "https" else 80)
            or len(url) > FIELD_LIMITS["url"]
            or any(ord(char) <= 32 or ord(char) == 127 for char in url)):
        raise ValueError("Adresse publique HTTP(S) invalide.")
    host = parts.hostname.encode("idna").decode("ascii").rstrip(".")
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Les adresses locales sont interdites.")
    port = 443 if parts.scheme == "https" else 80
    answers = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = []
    for answer in answers:
        ip = ipaddress.ip_address(answer[4][0])
        if (not ip.is_global or ip.is_multicast or ip.is_reserved
                or getattr(ip, "ipv4_mapped", None) or getattr(ip, "sixtofour", None)
                or getattr(ip, "teredo", None)):
            raise ValueError("La source ne résout pas uniquement vers des adresses publiques.")
        addresses.append(str(ip))
    if not addresses:
        raise ValueError("Source introuvable.")
    return parts, host, port, next((address for address in addresses if ":" not in address), addresses[0])


def public_read(url: str) -> tuple[bytes, str, str | None]:
    """Public unauthenticated GET only; pinned DNS, no proxy, bounded final body."""
    deadline = time.monotonic() + SOURCE_DEADLINE
    for _ in range(4):  # Initial fetch + at most 3 redirects.
        parts, host, port, address = public_target(url)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Délai de la source dépassé.")
        pool = (urllib3.HTTPSConnectionPool(address, port, server_hostname=host,
                                           assert_hostname=host, cert_reqs="CERT_REQUIRED",
                                           ca_certs=requests.certs.where())
                if parts.scheme == "https" else urllib3.HTTPConnectionPool(address, port))
        response = None
        try:
            path = urlunsplit(("", "", parts.path or "/", parts.query, ""))
            response = pool.request(
                "GET", path, headers={"Host": f"[{host}]" if ":" in host else host,
                                      "User-Agent": USER_AGENT, "Accept-Encoding": "identity"},
                redirect=False, retries=False, preload_content=False,
                timeout=urllib3.Timeout(total=remaining, connect=min(4, remaining), read=min(3, remaining)),
            )
            if response.status in (301, 302, 303, 307, 308):
                location = response.headers.get("Location")
                if not location:
                    raise ValueError("Redirection invalide.")
                url = urljoin(url, location)
                continue
            if response.status != 200:
                raise ValueError("Source indisponible.")
            if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                raise ValueError("Réponse compressée non prise en charge.")
            content = bytearray()
            while True:
                if time.monotonic() > deadline:
                    raise TimeoutError("Délai de la source dépassé.")
                # read1 returns available bytes rather than waiting to fill a full
                # chunk; check the deadline even on a slow-drip HTTP response.
                read1 = getattr(response, "read1", None)
                chunk = (read1(65536, decode_content=False) if read1 else
                         response.read(1, decode_content=False))
                if not chunk:
                    break
                content.extend(chunk)
                if len(content) > MAX_SOURCE_BYTES:
                    raise ValueError("Source trop volumineuse.")
            mime = Message()
            mime["Content-Type"] = response.headers.get("Content-Type", "")
            return bytes(content), url, mime.get_param("charset")
        finally:
            if response is not None:
                response.close()
            pool.close()
    raise ValueError("Trop de redirections.")


def validate_ui_config(config):
    if (not isinstance(config, dict)
            or set(config) - {"sources", "include_keywords", "exclude_keywords"}):
        raise ValueError("Configuration invalide : seuls sources et mots-clés sont acceptés.")
    sources = config.get("sources")
    if not isinstance(sources, list) or not 1 <= len(sources) <= MAX_SOURCES:
        raise ValueError(f"Ajoute entre 1 et {MAX_SOURCES} sources publiques.")
    for source in sources:
        if not isinstance(source, dict) or set(source) - FIELD_LIMITS.keys():
            raise ValueError("Champs de source invalides.")
        if any(not isinstance(value, str) or len(value) > FIELD_LIMITS[field]
               for field, value in source.items()):
            raise ValueError("Le nom, l’adresse ou le sélecteur de source est invalide ou trop long.")
    for field in ("include_keywords", "exclude_keywords"):
        items = config.get(field, [])
        if (not isinstance(items, list) or len(items) > 40
                or any(not isinstance(item, str) or len(item) > 200 for item in items)):
            raise ValueError("40 mots-clés maximum par champ, 200 caractères chacun.")
    validate_search_config(config)


def preview(offer: Offer) -> dict:
    # Rendered by the UI as text. Bound data from potentially large sources.
    return {"id": offer.key, "title": offer.title[:300], "url": offer.url[:2048],
            "description": offer.description[:600], "source": offer.source[:120]}


def scan(config: dict) -> dict:
    """Preview current matches, never read/write seen history or call Discord."""
    validate_ui_config(config)
    deadline = time.monotonic() + SCAN_DEADLINE
    sources = []
    unique: dict[str, dict] = {}
    truncated = False
    for source in config["sources"]:
        name = source_name(source)
        if time.monotonic() >= deadline:
            sources.append({"name": name, "status": "error", "matched": 0, "total": 0,
                            "message": "Délai global atteint : relance avec moins de sources."})
            continue
        offers = fetch_source(source, reader=public_read)
        if offers is None:
            sources.append({"name": name, "status": "error", "matched": 0, "total": 0,
                            "message": "Source inaccessible ou illisible. Vérifie l’adresse et les sélecteurs."})
            continue
        matched = set()
        for offer in offers:
            if (len(offer.url) <= 2048 and
                    matches_keywords(offer, config["include_keywords"], config.get("exclude_keywords", []))):
                matched.add(offer.key)
                if offer.key not in unique:
                    if len(unique) >= MAX_RESULT_OFFERS:
                        truncated = True
                    else:
                        unique[offer.key] = preview(offer)
        sources.append({"name": name, "status": "ok", "matched": len(matched), "total": len(offers),
                        "message": "Source consultée : aucun envoi."})
    return {"sources": sources, "offers": list(unique.values()), "truncated": truncated}


class StageVigieHandler(BaseHTTPRequestHandler):
    # No access log: paths, headers and URLs can contain sensitive input.
    def log_message(self, *_):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(8)

    def send_data(self, status: int, data: bytes, content_type: str):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)
        self.close_connection = True

    def send_json(self, status: int, obj: dict):
        self.send_data(status, json.dumps(obj, ensure_ascii=True).encode("utf-8"), "application/json")

    def header_is(self, name, value):
        return self.headers.get_all(name, []) == [value]

    def host_allowed(self):
        return self.header_is("Host", self.server.host)

    def do_GET(self):
        if not self.host_allowed():
            return self.send_json(403, {"error": "Hôte non autorisé."})
        if self.path == "/api/session":
            return self.send_json(200, {"csrf": self.server.csrf})
        if self.path in ASSETS:
            path, content_type = ASSETS[self.path]
            try:
                return self.send_data(200, (WEB / path).read_bytes(), content_type)
            except OSError:
                return self.send_json(404, {"error": "Ressource introuvable."})
        return self.send_json(404, {"error": "Adresse inconnue."})

    def do_POST(self):
        if (not self.host_allowed() or not self.header_is("Origin", self.server.origin)
                or len(self.headers.get_all("X-CSRF-Token", [])) != 1
                or not hmac.compare_digest(self.headers.get("X-CSRF-Token", "").encode("utf-8"),
                                           self.server.csrf.encode("utf-8"))):
            return self.send_json(403, {"error": "Requête non autorisée. Recharge StageVigie."})
        if self.path != "/api/scan":
            return self.send_json(404, {"error": "Adresse inconnue."})
        if not self.header_is("Content-Type", "application/json") or self.headers.get("Transfer-Encoding"):
            return self.send_json(415, {"error": "JSON requis."})
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or not lengths[0].isdigit():
            return self.send_json(400, {"error": "Taille invalide."})
        if len(lengths[0]) > 8 or int(lengths[0]) > MAX_REQUEST_BYTES:
            return self.send_json(413, {"error": "Configuration trop volumineuse."})
        if not self.server.scan_lock.acquire(blocking=False):
            return self.send_json(409, {"error": "Une recherche est déjà en cours."})
        try:
            try:
                data = self.rfile.read(int(lengths[0]))
                config = json.loads(data)
                result = scan(config)
            except (ValueError, UnicodeError, RecursionError, TimeoutError) as exc:
                # Validation errors authored here/CLI do not expose source inputs.
                message = str(exc) if type(exc) is ValueError else "Configuration JSON invalide."
                return self.send_json(400, {"error": message})
            return self.send_json(200, result)
        finally:
            self.server.scan_lock.release()


def make_server(port: int = 8765):
    import threading
    server = ThreadingHTTPServer(("127.0.0.1", port), StageVigieHandler)
    server.host = f"127.0.0.1:{server.server_address[1]}"
    server.origin = f"http://{server.host}"
    server.csrf = secrets.token_urlsafe(32)
    server.scan_lock = threading.Lock()
    return server


def main():
    parser = argparse.ArgumentParser(description="StageVigie : interface locale de veille à stages.")
    parser.add_argument("--port", type=int, default=8765, help="Port local (8765 par défaut).")
    parser.add_argument("--no-browser", action="store_true", help="Ne pas ouvrir le navigateur automatiquement.")
    args = parser.parse_args()
    try:
        server = make_server(args.port)
    except (OSError, OverflowError):
        parser.error("Port indisponible. Essaie --port 8766.")
    print(f"StageVigie est disponible sur {server.origin} — Ctrl+C pour arrêter.", flush=True)
    if not args.no_browser:
        webbrowser.open(server.origin)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
