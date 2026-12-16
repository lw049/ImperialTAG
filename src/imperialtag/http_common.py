"""HTTP plumbing shared by the two ImperialTAG web servers.

Only helpers whose behaviour is identical in ``web`` and ``research_web`` live
here.  The Host/Origin guards, the ``_error`` payload shapes, the
``_read_json`` error handling and the ``_static`` content types differ between
the servers, so they stay in their own modules.
"""

from __future__ import annotations

import ipaddress
import json

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _host_name(host_header: str | None) -> str:
    """Host header without its port, IPv6 brackets stripped, lower-cased."""
    host = (host_header or "").strip().lower()
    if host.startswith("["):
        return host[1:host.find("]")] if "]" in host else host
    return host.rsplit(":", 1)[0] if ":" in host else host


def api_version_path(path: str, version: int = 1) -> str:
    """Map /api/v<version>/<rest> onto the unversioned /api/<rest> route."""
    prefix = f"/api/v{version}"
    if path == prefix or path.startswith(prefix + "/"):
        return "/api" + path[len(prefix):]
    return path


def is_local_host(host_header: str | None) -> bool:
    """True for an empty Host, a loopback name or any IP literal (blocks DNS rebinding).

    Accepting IP literals lets a server bound to any interface (e.g. 0.0.0.0)
    be reached from another machine while attacker-controlled domain names
    such as ``evil.example`` or ``127.0.0.1.nip.io`` stay rejected.
    """
    name = _host_name(host_header)
    if not name or name in LOOPBACK_HOSTS:
        return True
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return False
    return True


def discard_body(handler, limit: int = 2_000_000) -> None:
    """Consume an unread request body so keep-alive cannot parse it as the next request.

    Falls back to closing the connection when the body cannot be read safely.
    """
    if handler.headers.get("Transfer-Encoding"):
        handler.close_connection = True
        return
    try:
        length = int(handler.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        handler.close_connection = True
        return
    if length <= 0:
        return
    if length > limit:
        handler.close_connection = True
        return
    handler.rfile.read(length)


def is_loopback_address(address: str | None) -> bool:
    """True for a loopback IP address (127.0.0.0/8, ::1)."""
    try:
        return ipaddress.ip_address(str(address or "").strip("[]")).is_loopback
    except ValueError:
        return False


def writes_allowed(client_address: str | None, allow_remote: bool = False) -> bool:
    """Mutating requests are loopback-only unless remote writes are opted in."""
    return bool(allow_remote) or is_loopback_address(client_address)


class JsonHandlerMixin:
    """Response helpers shared by the main and research HTTP handlers."""

    def log_message(self, fmt: str, *args) -> None:  # quieter default logging
        if getattr(self.server, "verbose", False):
            super().log_message(fmt, *args)

    def _send(self, code: int, body: bytes, content_type: str,
              extra_headers: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store" if content_type.startswith("application/json")
                         else "no-cache")
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, payload: dict) -> None:
        self._send(code, json.dumps(payload).encode("utf-8"),
                   "application/json; charset=utf-8")
