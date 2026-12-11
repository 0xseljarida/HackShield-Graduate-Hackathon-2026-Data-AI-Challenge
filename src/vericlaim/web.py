"""Serve the local claim inbox, evidence viewer and sample cases."""

import json
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib.resources import files
from pathlib import Path
from urllib.parse import urlsplit

from .evidence.intake import load_claim_ids
from .evidence.models import EvidenceError
from .declaration import import_declaration
from . import submissions
from .pipeline import analyze_claim, analyze_dataset

DATA_ROOT = Path("data")
CLAIMS = DATA_ROOT / "synthetic-dataset" / "claims.json"
FRONTEND = files("vericlaim").joinpath("frontend", "dist")
ASSET_TYPES = {"js": "text/javascript", "css": "text/css", "svg": "image/svg+xml"}


class ClaimReviewHandler(BaseHTTPRequestHandler):
    def parse_request(self) -> bool:
        if not super().parse_request():
            return False
        host = self.headers.get("Host", "").partition(":")[0].lower()
        if host not in ("localhost", "127.0.0.1"):
            self.send_error(HTTPStatus.FORBIDDEN)
            return False
        return True

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path in ("/", "/new"):
            index = FRONTEND.joinpath("index.html")
            if not index.is_file():
                self._respond(
                    HTTPStatus.SERVICE_UNAVAILABLE, "text/plain",
                    b"Build VeriClaim first: npm --prefix src/vericlaim/frontend ci && "
                    b"npm --prefix src/vericlaim/frontend run build",
                )
                return
            self._respond(HTTPStatus.OK, "text/html", index.read_bytes())
            return

        if path == "/favicon.svg":
            icon = FRONTEND.joinpath("favicon.svg")
            if icon.is_file():
                self._respond(HTTPStatus.OK, ASSET_TYPES["svg"], icon.read_bytes())
                return

        asset = re.fullmatch(r"/assets/([A-Za-z0-9_-]+\.(js|css|svg))", path)
        if asset:
            resource = FRONTEND.joinpath("assets", asset[1])
            if resource.is_file():
                self._respond(HTTPStatus.OK, ASSET_TYPES[asset[2]], resource.read_bytes())
                return

        download = re.fullmatch(r"/api/files/([^/]+)/([a-z0-9.-]+)", path)
        if download and submissions.ID.fullmatch(download[1]):
            folder = submissions.ROOT / download[1]
            manifest = folder / "files.json"
            if manifest.is_file() and download[2] in json.loads(manifest.read_text(encoding="utf-8")):
                body = (folder / download[2]).read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", f'attachment; filename="{download[2]}"')
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

        if path != "/api/claims":
            self._json(HTTPStatus.NOT_FOUND, {"error": "Page introuvable."})
            return

        try:
            records = json.loads(CLAIMS.read_text(encoding="utf-8"))
            self._json(HTTPStatus.OK, {"claims": submissions.submitted_claims(submissions.ROOT) + records})
        except (OSError, ValueError):
            self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Les dossiers de démonstration sont indisponibles."})

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        if path in ("/api/claims", "/api/declaration"):
            self._submit(preview=path == "/api/declaration")
            return
        prefix = "/api/analyze/"
        if not path.startswith(prefix):
            self._json(HTTPStatus.NOT_FOUND, {"error": "Page introuvable."})
            return

        claim_id = path.removeprefix(prefix)
        try:
            if submissions.ID.fullmatch(claim_id) and (submissions.ROOT / claim_id).is_dir():
                folder = submissions.ROOT / claim_id
                history = tuple(p for p in sorted(submissions.ROOT.glob("VC-*/claims.json")) if p.parent.name < claim_id)
                evidence, decision = analyze_dataset(claim_id, folder, folder / submissions.CONTRACT.name,
                                                     submissions.ROOT, history)
                summary = {key: decision.get(key) for key in ("route", "coverage_decision")}
                temporary = folder / "summary.tmp"
                temporary.write_text(json.dumps(summary), encoding="utf-8")
                temporary.replace(folder / "summary.json")
            elif claim_id not in load_claim_ids(CLAIMS, DATA_ROOT):
                self._json(HTTPStatus.NOT_FOUND, {"error": "Dossier inconnu."})
                return
            else:
                evidence, decision = analyze_claim(claim_id, DATA_ROOT)
        except (EvidenceError, OSError, ValueError):
            self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "L’analyse du dossier a échoué."})
            return
        self._json(HTTPStatus.OK, {"evidence": evidence, "decision": decision})

    def _submit(self, preview: bool) -> None:
        origin = self.headers.get("Origin")
        if self.headers.get("X-VeriClaim-Form") != "1" or (origin and urlsplit(origin).netloc != self.headers.get("Host")):
            self._json(HTTPStatus.FORBIDDEN, {"error": "Revenez au formulaire local."})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= submissions.MAX_BODY:
                self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "Taille de dossier invalide."})
                return
            fields, files = submissions.parse_form(self.headers.get("Content-Type", ""), self.rfile.read(length))
            if preview:
                if len(files) != 1 or files[0][0] != "declaration":
                    raise ValueError("Choisissez un formulaire rempli.")
                _, suffix, data = files[0]
                self._json(HTTPStatus.OK, import_declaration(suffix, data))
                return
            record = submissions.submit(fields, files, submissions.ROOT)
        except (ValueError, EvidenceError) as error:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
            return
        except OSError:
            self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "Impossible de sauvegarder le dossier."})
            return
        self._json(HTTPStatus.CREATED, {"claim": record})

    def _json(self, status: HTTPStatus, payload: dict) -> None:
        self._respond(status, "application/json", json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    def _respond(self, status: HTTPStatus, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' blob:; object-src 'none'; frame-ancestors 'none'")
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
