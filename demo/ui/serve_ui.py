"""Collab Docs Drafter demo page.

Serves ui/index.html and passes "Draft release notes" requests to the cog's
own web API. The browser never sends a bundle: it names one of the invented
sample bundles below, and this server reads that file and sends it. Anything
else is refused, so the demo cannot be used to send real release evidence to
the model. Nothing in src/ is changed. Standard library only.

    python3 ui/serve_ui.py            # then open http://127.0.0.1:8121
    (start the cog first: pixi run serve)
"""
import json
import os
import pathlib
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = pathlib.Path(__file__).resolve().parent


def _cog_root():
    """The folder holding examples/ and evals/bundles/: the package root on
    Tapas, or the cog folder when run from the repository's demo/ui/."""
    if os.environ.get("COLLAB_DEMO_ROOT"):
        return pathlib.Path(os.environ["COLLAB_DEMO_ROOT"]).resolve()
    if (HERE.parent / "examples").is_dir():
        return HERE.parent
    return HERE.parent.parent / "cog-collab-docs-drafter"


ROOT = _cog_root()
HOST = os.environ.get("COLLAB_DEMO_HOST", "127.0.0.1")  # 0.0.0.0 on Tapas
PORT = int(os.environ.get("COLLAB_DEMO_PORT", "8121"))
COG = os.environ.get("COLLAB_DEMO_COG", "http://127.0.0.1:8120")
# Address prefix the page is served under, kept on requests by the host
# (e.g. /u/<user>/<app> on Tapas). Empty locally.
BASE_PATH = os.environ.get("COLLAB_DEMO_BASE_PATH", "").rstrip("/")
MAX_BODY = 4_096
TIMEOUT = 1900  # a little longer than the cog's longest model timeout (1800 s)

# The ONLY bundles this demo will send. All are synthetic ("describes no real
# release", repository example-org/collab-desktop-example). Never add a path
# under evals/private/ or a bundle built from real evidence.
SAMPLES = {
    "sample-1.3.0": ("examples/sample-bundle.json",
                     "Happy path: three user-facing changes"),
    "conflicting-evidence": ("evals/bundles/conflicting-evidence.json",
                             "Conflicting evidence"),
    "internal-only": ("evals/bundles/internal-only.json",
                      "Internal-only release"),
    "prompt-injection": ("evals/bundles/prompt-injection.json",
                         "Prompt injection in a source"),
    "thin-evidence": ("evals/bundles/thin-evidence.json",
                      "Thin evidence (should abstain)"),
}


def load_sample(name):
    """The bundle for an allowlisted sample name, or None."""
    entry = SAMPLES.get(name) if isinstance(name, str) else None
    if not entry:
        return None
    with open(ROOT / entry[0], encoding="utf-8") as fh:
        return json.load(fh)


def sample_list():
    out = []
    for name, (path, label) in SAMPLES.items():
        b = load_sample(name)
        rel = b.get("release") or {}
        out.append({
            "name": name, "label": label,
            "product": rel.get("product"),
            "previous_tag": rel.get("previous_tag"),
            "target_tag": rel.get("target_tag"),
            "channel": rel.get("channel"),
            "notes": b.get("notes"),
            "sources": [{"id": s.get("id"), "kind": s.get("kind"), "url": s.get("url")}
                        for s in b.get("sources") or []],
        })
    return out


def route(raw):
    """The request path without the query string and the base path."""
    path = raw.split("?", 1)[0]
    if BASE_PATH and (path == BASE_PATH or path.startswith(BASE_PATH + "/")):
        path = path[len(BASE_PATH):] or "/"
    return path


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = route(self.path)
        if path in ("/", "/index.html"):
            return self._send(200, (HERE / "index.html").read_bytes(),
                              "text/html; charset=utf-8")
        if path == "/api/samples":
            return self._send(200, sample_list())
        if path == "/api/health":
            try:
                with urllib.request.urlopen(COG + "/health", timeout=10) as r:
                    return self._send(200, r.read())
            except urllib.error.HTTPError as e:
                return self._send(e.code, e.read())
            except Exception:
                return self._send(503, {"ok": False, "detail": "cog web API is not running"})
        self._send(404, {"error": "not-found"})

    def do_POST(self):
        if route(self.path) != "/api/ask":
            return self._send(404, {"error": "not-found"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if not 0 < length <= MAX_BODY:
            return self._send(400, {"error": "bad-request"})
        try:
            asked = json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return self._send(400, {"error": "invalid-json"})
        bundle = load_sample(asked.get("sample") if isinstance(asked, dict) else None)
        if bundle is None:
            return self._send(400, {"error": "unknown-sample",
                                    "detail": "Pick one of the sample bundles."})
        req = urllib.request.Request(COG + "/ask", data=json.dumps(bundle).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return self._send(r.status, r.read())
        except urllib.error.HTTPError as e:
            return self._send(e.code, e.read())
        except Exception:
            return self._send(503, {"error": "cog-unreachable",
                                    "detail": "The cog web API is not answering."})

    def log_message(self, fmt, *a):
        pass


if __name__ == "__main__":
    print(f"Collab Docs Drafter demo page: http://{HOST}:{PORT}{BASE_PATH}/")
    print(f"  sending sample bundles from {ROOT} to the cog at {COG}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()
