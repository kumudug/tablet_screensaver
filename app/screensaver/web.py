"""A tiny read-only web server: the slideshow page, the next photo, and a status report.

    GET /                 the slideshow page (point the tablet's screensaver here)
    GET /api/next         deals the next photo: {"url": ..., "taken": "YYYY-MM-DD" | null, "folder": ... | null}
    GET /api/status       counts and the last copy pass, as JSON
    GET /photos/<id>.jpg  a small copy
    GET /healthz          "ok"
"""

from __future__ import annotations

import json
import logging
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources

from .config import Config
from .labels import folder_label
from .library import Library

log = logging.getLogger(__name__)

PHOTO_PATH = re.compile(r"^/photos/(\d+)\.jpg$")


def make_server(config: Config, library: Library) -> ThreadingHTTPServer:
    page = (
        resources.files("screensaver")
        .joinpath("static/index.html")
        .read_text(encoding="utf-8")
        .replace("__PHOTO_SECONDS__", str(config.photo_seconds))
        .replace("__SHOW_DATE__", "true" if config.show_date else "false")
        .replace("__SHOW_FOLDER__", "true" if config.show_folder else "false")
        .encode("utf-8")
    )
    skip = frozenset(config.folder_skip)

    class Handler(BaseHTTPRequestHandler):
        server_version = "tablet-screensaver"
        sys_version = ""

        def do_GET(self) -> None:  # noqa: N802 - http.server naming
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                self._send(HTTPStatus.OK, page, "text/html; charset=utf-8", cache="no-store")
            elif path == "/api/next":
                photo = library.next_photo()
                body = {"url": None, "taken": None, "folder": None}
                if photo:
                    body = {
                        "url": f"/photos/{photo.id}.jpg?v={photo.version}",
                        "taken": photo.taken,
                        "folder": folder_label(photo.path, skip),
                    }
                self._json(body)
            elif path == "/api/status":
                self._json(library.status())
            elif path == "/healthz":
                self._send(HTTPStatus.OK, b"ok\n", "text/plain")
            elif match := PHOTO_PATH.match(path):
                self._photo(int(match.group(1)))
            else:
                self._send(HTTPStatus.NOT_FOUND, b"not found\n", "text/plain")

        def do_HEAD(self) -> None:  # noqa: N802
            self.do_GET()

        def _photo(self, photo_id: int) -> None:
            file = library.file_for(photo_id)
            try:
                data = file.read_bytes()
            except FileNotFoundError:
                self._send(HTTPStatus.NOT_FOUND, b"not found\n", "text/plain")
                return
            # The ?v= in the URL changes whenever the photo is re-copied, so this is safe.
            self._send(HTTPStatus.OK, data, "image/jpeg", cache="public, max-age=604800, immutable")

        def _json(self, body: dict) -> None:
            self._send(HTTPStatus.OK, json.dumps(body).encode(), "application/json", cache="no-store")

        def _send(self, status: HTTPStatus, body: bytes, content_type: str, cache: str | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            if cache:
                self.send_header("Cache-Control", cache)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def log_message(self, fmt: str, *args) -> None:  # quiet: one line per photo is noise
            log.debug("%s %s", self.address_string(), fmt % args)

    server = ThreadingHTTPServer(("0.0.0.0", config.port), Handler)
    server.daemon_threads = True
    return server
