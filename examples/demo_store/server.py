"""Dependency-free HTTP server for the demo store (stdlib ThreadingHTTPServer)."""

from __future__ import annotations

import json
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

if __package__ in {None, ""}:  # allow `python run.py` from the example folder
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from demo_store import store_service as service
else:
    from . import store_service as service

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
MAX_BODY_BYTES = 32_768

_MIME = {".js": "application/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".png": "image/png", ".svg": "image/svg+xml"}


class StoreHandler(BaseHTTPRequestHandler):
    db_path: str = ""
    server_version = "NeuroForgeDemoStore"
    sys_version = ""

    # ------------------------------------------------------------------ helpers
    def _headers(self, content_type: str, length: int, *, extra: dict[str, str] | None = None) -> None:
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'")
        self.send_header("Cache-Control", "no-store")
        for key, value in (extra or {}).items():
            self.send_header(key, value)

    def _send(self, status: int, body: bytes, content_type: str, *, extra: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self._headers(content_type, len(body), extra=extra)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _error(self, status: int, code: str, message: str) -> None:
        self._json(status, {"error": message, "code": code})

    def _read_json(self) -> dict[str, Any]:
        length_header = self.headers.get("Content-Length", "0")
        try:
            length = int(length_header)
        except ValueError as exc:
            raise service.ValidationError("اندازه درخواست نامعتبر است") from exc
        if length < 0 or length > MAX_BODY_BYTES:
            raise service.ValidationError("حجم درخواست بیش از حد مجاز است")
        raw = self.rfile.read(length) if length else b""
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise service.ValidationError("بدنه درخواست باید JSON معتبر باشد") from exc
        if not isinstance(payload, dict):
            raise service.ValidationError("بدنه درخواست باید یک شیء JSON باشد")
        return payload

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
        return  # keep stdout clean for tests; request logs are unnecessary for the demo

    # ------------------------------------------------------------------ routes
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path == "/":
                self._serve_file(BASE_DIR / "templates" / "index.html", "text/html; charset=utf-8")
            elif path.startswith("/static/"):
                name = path[len("/static/") :]
                if not re.fullmatch(r"[a-zA-Z0-9_.-]+", name):
                    self._error(404, "not_found", "فایل پیدا نشد")
                    return
                self._serve_file(STATIC_DIR / name)
            elif path == "/api/products":
                self._json(200, {"products": service.list_products(self.db_path)})
            elif path == "/healthz":
                self._json(200, {"status": "ok"})
            elif (match := re.fullmatch(r"/api/orders/(\d+)", path)) is not None:
                phone = parse_qs(parsed.query).get("phone", [""])[0]
                order = service.get_order(self.db_path, int(match.group(1)), phone=phone)
                self._json(200, {"order": order})
            else:
                self._error(404, "not_found", "مسیر مورد نظر پیدا نشد")
        except service.StoreError as exc:
            self._error(exc.status, exc.code, str(exc))
        except Exception:  # never leak stack traces to clients
            self._error(500, "internal_error", "خطای غیرمنتظره‌ای رخ داد")

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path == "/api/orders":
                payload = self._read_json()
                idempotency_key = payload.get("idempotency_key") or self.headers.get("Idempotency-Key")
                order, created = service.create_order(
                    self.db_path,
                    customer_name=payload.get("customer_name"),
                    phone=payload.get("phone"),
                    product_id=payload.get("product_id"),
                    quantity=payload.get("quantity"),
                    idempotency_key=idempotency_key,
                )
                self._json(201 if created else 200, {"order": order, "created": created})
            elif (match := re.fullmatch(r"/api/orders/(\d+)/cancel", path)) is not None:
                payload = self._read_json()
                order, changed = service.cancel_order(self.db_path, int(match.group(1)), phone=payload.get("phone"))
                self._json(200, {"order": order, "changed": changed})
            else:
                self._error(404, "not_found", "مسیر مورد نظر پیدا نشد")
        except service.StoreError as exc:
            self._error(exc.status, exc.code, str(exc))
        except Exception:
            self._error(500, "internal_error", "خطای غیرمنتظره‌ای رخ داد")

    def _serve_file(self, path: Path, content_type: str | None = None) -> None:
        try:
            resolved = path.resolve()
            resolved.relative_to(BASE_DIR.resolve())
            if not resolved.is_file():
                raise FileNotFoundError
            body = resolved.read_bytes()
        except (OSError, ValueError):
            self._error(404, "not_found", "فایل پیدا نشد")
            return
        mime = content_type or _MIME.get(resolved.suffix.lower(), "application/octet-stream")
        self._send(200, body, mime)


def make_server(db_path: str | Path, *, host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    service.init_db(db_path)

    class BoundHandler(StoreHandler):
        pass

    BoundHandler.db_path = str(db_path)
    server = ThreadingHTTPServer((host, port), BoundHandler)
    server.daemon_threads = True
    return server


def serve_in_thread(db_path: str | Path, *, host: str = "127.0.0.1", port: int = 0) -> tuple[ThreadingHTTPServer, threading.Thread, str]:
    server = make_server(db_path, host=host, port=port)
    actual_port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, name="demo-store-server", daemon=True)
    thread.start()
    return server, thread, f"http://{host}:{actual_port}"
