"""Serve the local demo UI and run analyses on the bundled synthetic claims."""

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib.resources import files
from pathlib import Path
from urllib.parse import urlsplit

from .evidence.intake import load_claim_ids
from .evidence.models import EvidenceError
from .pipeline import analyze_claim

DATA_ROOT = Path("data")
CLAIMS = DATA_ROOT / "synthetic-dataset" / "claims.json"
ASSETS = {
    "/": ("index.html", "text/html"),
    "/style.css": ("style.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
}


class ClaimReviewHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path in ASSETS:
            name, content_type = ASSETS[path]
            asset = files("vericlaim").joinpath("frontend", name).read_bytes()
            self._respond(HTTPStatus.OK, content_type, asset)
            return

        if path != "/api/claims":
            self._json(HTTPStatus.NOT_FOUND, {"error": "Page introuvable."})
            return

        try:
            records = json.loads(CLAIMS.read_text(encoding="utf-8"))
            self._json(HTTPStatus.OK, {"claims": records})
        except (OSError, ValueError):
            self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Les dossiers de démonstration sont indisponibles."})

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        prefix = "/api/analyze/"
        if not path.startswith(prefix):
            self._json(HTTPStatus.NOT_FOUND, {"error": "Page introuvable."})
            return

        claim_id = path.removeprefix(prefix)
        try:
            if claim_id not in load_claim_ids(CLAIMS, DATA_ROOT):
                self._json(HTTPStatus.NOT_FOUND, {"error": "Dossier inconnu."})
                return
            evidence, decision = analyze_claim(claim_id, DATA_ROOT)
        except (EvidenceError, OSError, ValueError):
            self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "L’analyse du dossier a échoué."})
            return
        self._json(HTTPStatus.OK, {"evidence": evidence, "decision": decision})

    def _json(self, status: HTTPStatus, payload: dict) -> None:
        self._respond(status, "application/json", json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    def _respond(self, status: HTTPStatus, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)


def serve(port: int) -> int:
    if not CLAIMS.is_file():
        print("Lancez vericlaim web depuis la racine du dépôt.")
        return 2
    try:
        server = HTTPServer(("127.0.0.1", port), ClaimReviewHandler)
    except (OSError, OverflowError) as error:
        print(f"Impossible de démarrer VeriClaim sur le port {port}. {error}")
        return 2
    with server:
        print(f"VeriClaim est disponible sur http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0
