"""Serves the page, its files and the current map."""

import ipaddress
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from typing import Any, Protocol
from urllib.parse import urlsplit

from netmap.model import build
from netmap.problem import Problem
from netmap.settings import Settings

FRESH_SECONDS = 30
FILES = {
    "/": ("page.html", "text/html; charset=utf-8"),
    "/page.css": ("page.css", "text/css; charset=utf-8"),
    "/page.js": ("page.js", "text/javascript; charset=utf-8"),
    "/layout.js": ("layout.js", "text/javascript; charset=utf-8"),
    "/vt323.woff2": ("vt323.woff2", "font/woff2"),
}


class Source(Protocol):
    """Anything that can give UniFi's answers."""

    def read(self) -> dict[str, Any]:
        """Every source's answer. Raises Problem."""
        ...


class Reader:
    """Keeps the last map, and reads a new one when it is asked for and the old one is not fresh."""

    def __init__(self, source: Source, settings: Settings) -> None:
        self.source = source
        self.settings = settings
        self.lock = threading.Lock()
        self.tried: float | None = None
        self.current: dict[str, Any] = {
            "title": settings.title,
            "read": None,
            "problem": None,
            "map": None,
        }

    def map(self) -> dict[str, Any]:
        """The current map, when it was read, and what went wrong since."""
        with self.lock:
            # A failure counts too, so a gateway that is off is not asked by every page.
            if self.tried is None or time.monotonic() - self.tried > FRESH_SECONDS:
                self.current = {**self.current, **self.reading()}
                self.tried = time.monotonic()
            return self.current

    def reading(self) -> dict[str, Any]:
        """What a new attempt changes."""
        try:
            answers = self.source.read()
        except Problem as problem:
            return {"problem": str(problem)}
        now = time.time()
        found = build(answers, self.settings.icons, now)
        return {"map": found, "read": int(now), "problem": None}


def allowed_host(header: str | None, names: list[str]) -> bool:
    """Whether the page was opened by an address or a name we know.

    Without this, a page elsewhere could read the map through a name that points here.
    """
    try:
        host = urlsplit(f"//{header or ''}").hostname or ""
        if host == "localhost" or host in [name.lower() for name in names]:
            return True
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


class Handler(BaseHTTPRequestHandler):
    """Answers one browser."""

    server: "Server"
    timeout = 30

    def do_GET(self) -> None:
        """Sends a file or the map."""
        path = self.path.partition("?")[0]
        if not allowed_host(self.headers.get("Host"), self.server.names):
            self.answer(
                403, "text/plain; charset=utf-8", b"This name is not in the settings.\n"
            )
        elif path == "/map.json":
            body = json.dumps(self.server.reader.map()).encode("utf-8")
            self.answer(200, "application/json", body)
        elif path in FILES:
            name, kind = FILES[path]
            body = resources.files("netmap").joinpath("page", name).read_bytes()
            self.answer(200, kind, body)
        else:
            self.answer(404, "text/plain; charset=utf-8", b"Not found.\n")

    def answer(self, status: int, kind: str, body: bytes) -> None:
        """Sends one answer. A browser that has gone away is not an error."""
        try:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'"
            )
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)
        except (ConnectionError, TimeoutError):
            self.close_connection = True

    def log_message(self, format: str, *args: object) -> None:
        """Says nothing: a page asks every minute."""


class Server(ThreadingHTTPServer):
    """The web server, with what its handlers need."""

    daemon_threads = True

    def __init__(self, settings: Settings, source: Source) -> None:
        self.reader = Reader(source, settings)
        self.names = settings.names
        super().__init__((settings.listen, settings.port), Handler)

    def handle_error(self, request: Any, client_address: Any) -> None:
        """A browser that goes away early is not an error. Anything else is still reported."""
        if not isinstance(sys.exception(), (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)
