"""Minimalist Framework-Free Strict-CSP Local Web Workbench for Resovo (`resovo serve`).

Pure Python stdlib `ThreadingHTTPServer` serving:
- `/audit` (and `/`): Zero-login evidence readiness audit (5 presets + draft text + live Resovo
  projects) with terminal line-by-line replay, 2.6s async deep-review race, `< 75/100`
  pre-decision warning, and audit-first co-author/stakeholder outreach composer.
- `/studies/new` (and `/app/studies/new`): Single-screen integer Hamilton study pacing sandbox
  (1-30 days, `flat` / `ramp` / `bell`, anti-fragmentation fold-back, deterministic-only SVG chart).

Enforces strict `Content-Security-Policy` (`script-src 'self'; style-src 'self'`) with zero
inline scripts, zero inline event handlers, and zero external CDN dependencies.
"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from . import __version__
from .readiness_audit import (
    DEEP_REVIEW_TIMEOUT_MS,
    compose_research_outreach,
    list_outreach_templates,
    list_readiness_presets,
    run_async_deep_review,
    run_readiness_audit,
)
from .store import ResearchStore
from .study_pacing import build_study_pacing_plan

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
STATIC_DIR = ASSETS_DIR / "static"
STRICT_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)
_STATIC_MIME = {
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json; charset=utf-8",
}


class ResovoConsoleApp:
    """Stateful local controller backing `resovo serve`."""

    def __init__(self, home: Optional[str | Path] = None) -> None:
        self.store = ResearchStore(Path(home)) if home else ResearchStore()
        self._audits: Dict[str, Dict[str, Any]] = {}
        self._latest_audit_id: Optional[str] = None

    def latest_audit(self) -> Optional[Dict[str, Any]]:
        if self._latest_audit_id and self._latest_audit_id in self._audits:
            return self._audits[self._latest_audit_id]
        return None

    def get_presets_payload(self) -> Dict[str, Any]:
        return {
            "version": __version__,
            "presets": list_readiness_presets(),
            "outreach_templates": list_outreach_templates(),
            "projects": self.store.list_projects(),
            "latest_audit": self.latest_audit(),
            "deep_review_timeout_ms": DEEP_REVIEW_TIMEOUT_MS,
        }

    def handle_api(self, path: str, body: Dict[str, Any]) -> Dict[str, Any]:
        if path == "/api/audit/run":
            report = run_readiness_audit(
                self.store,
                preset_id=body.get("preset_id"),
                project_id=body.get("project_id"),
                text=body.get("text"),
                study_name=body.get("study_name"),
                mode=str(body.get("mode") or "science"),
            )
            self._audits[report["audit_id"]] = report
            self._latest_audit_id = report["audit_id"]
            return report

        if path == "/api/audit/deep-review":
            audit_report = body.get("audit_report")
            if audit_report is None and body.get("audit_id"):
                audit_report = self._audits.get(str(body["audit_id"]))
            if audit_report is None:
                audit_report = self.latest_audit() or {}
            timeout_ms = int(body.get("timeout_ms") or DEEP_REVIEW_TIMEOUT_MS)
            return run_async_deep_review(audit_report, timeout_ms=timeout_ms)

        if path == "/api/audit/outreach":
            params = dict(body)
            audit_report = params.pop("audit_report", None)
            audit_id = params.pop("audit_id", None)
            if audit_report is None and audit_id:
                audit_report = self._audits.get(str(audit_id))
            if audit_report is None:
                audit_report = self.latest_audit()
            if audit_report is None:
                audit_report = run_readiness_audit(self.store, preset_id="market-synthetic-trap")
                self._audits[audit_report["audit_id"]] = audit_report
                self._latest_audit_id = audit_report["audit_id"]
            return compose_research_outreach(audit_report, **params)

        if path == "/api/studies/simulate":
            params = dict(body)
            if params.get("readiness_score") is None:
                latest = self.latest_audit()
                if latest is not None:
                    params["readiness_score"] = int(latest.get("score", 0))
            return build_study_pacing_plan(**params)

        raise KeyError("unknown API endpoint %s" % path)


def create_server(
    host: str = "127.0.0.1",
    port: int = 8797,
    home: Optional[str | Path] = None,
) -> tuple[ThreadingHTTPServer, ResovoConsoleApp]:
    app = ResovoConsoleApp(home=home)
    audit_bytes = (ASSETS_DIR / "audit.html").read_bytes()
    sandbox_bytes = (ASSETS_DIR / "study_sandbox.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:  # pragma: no cover
            return

        def _send(self, code: int, ctype: str, raw: bytes) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", STRICT_CSP)
            self.end_headers()
            self.wfile.write(raw)

        def _serve_static(self, rel_name: str) -> None:
            if not rel_name or "/" in rel_name or "\\" in rel_name or ".." in rel_name:
                self._send(404, "application/json; charset=utf-8", b'{"error":"not_found"}')
                return
            candidate = (STATIC_DIR / rel_name).resolve()
            try:
                candidate.relative_to(STATIC_DIR.resolve())
            except ValueError:
                self._send(404, "application/json; charset=utf-8", b'{"error":"not_found"}')
                return
            if not candidate.is_file():
                self._send(404, "application/json; charset=utf-8", b'{"error":"not_found"}')
                return
            ctype = _STATIC_MIME.get(candidate.suffix.lower(), "application/octet-stream")
            self._send(200, ctype, candidate.read_bytes())

        def do_GET(self) -> None:
            route = urlparse(self.path).path
            if route in ("/", "/index.html", "/audit"):
                self._send(200, "text/html; charset=utf-8", audit_bytes)
            elif route in ("/studies/new", "/app/studies/new"):
                self._send(200, "text/html; charset=utf-8", sandbox_bytes)
            elif route.startswith("/static/"):
                self._serve_static(route[len("/static/"):])
            elif route == "/api/audit/presets":
                self._send(200, "application/json; charset=utf-8", json.dumps(app.get_presets_payload(), ensure_ascii=False).encode("utf-8"))
            else:
                self._send(404, "application/json; charset=utf-8", b'{"error":"not_found"}')

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                body = json.loads(raw.decode("utf-8")) if raw.strip() else {}
                res = app.handle_api(urlparse(self.path).path, body)
                self._send(200, "application/json; charset=utf-8", json.dumps(res, ensure_ascii=False).encode("utf-8"))
            except PermissionError as exc:
                self._send(403, "application/json; charset=utf-8", json.dumps({"error": str(exc)}, ensure_ascii=False).encode("utf-8"))
            except Exception as exc:
                self._send(400, "application/json; charset=utf-8", json.dumps({"error": str(exc)}, ensure_ascii=False).encode("utf-8"))

    server = ThreadingHTTPServer((host, port), Handler)
    return server, app
