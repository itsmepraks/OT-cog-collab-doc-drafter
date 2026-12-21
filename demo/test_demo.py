"""Tests for the PowerShift demo: page server, launcher and package builder.

    pixi run --manifest-path cog-collab-docs-drafter/pixi.toml \
        python -m unittest discover -s demo -v
"""
import importlib.util
import json
import sys
import tempfile
import threading
import tomllib
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


serve_ui = _load("serve_ui", HERE / "ui" / "serve_ui.py")
tapas_start = _load("tapas_start", HERE / "deploy" / "tapas_start.py")
build_package = _load("build_package", HERE / "build_package.py")


class Samples(unittest.TestCase):
    def test_every_sample_is_synthetic_and_public(self):
        self.assertEqual(len(serve_ui.SAMPLES), 5)
        for name, (path, _) in serve_ui.SAMPLES.items():
            self.assertNotIn("private", path)
            self.assertTrue(path.startswith(("examples/", "evals/bundles/")), path)
            b = serve_ui.load_sample(name)
            self.assertTrue(b["notes"].startswith("Synthetic bundle"), name)
            self.assertEqual(b["release"]["repository"], "example-org/collab-desktop-example")

    def test_unknown_names_are_refused(self):
        for bad in (None, "", "../evals/private/collab-0.7.2.bundle", "evals/private",
                    {"release": {}}, ["sample-1.3.0"]):
            self.assertIsNone(serve_ui.load_sample(bad))

    def test_route_strips_base_path(self):
        old = serve_ui.BASE_PATH
        try:
            serve_ui.BASE_PATH = "/u/me/demo"
            self.assertEqual(serve_ui.route("/u/me/demo/api/ask?x=1"), "/api/ask")
            self.assertEqual(serve_ui.route("/u/me/demo"), "/")
            self.assertEqual(serve_ui.route("/api/ask"), "/api/ask")
        finally:
            serve_ui.BASE_PATH = old

    def test_page_uses_relative_paths(self):
        html = (HERE / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertIn('API_BASE + "api/ask"', html)
        self.assertNotIn('"/api/', html)
        for unsafe in (".innerHTML", ".outerHTML", "insertAdjacentHTML", "document.write"):
            self.assertNotIn(unsafe, html, msg=f"page uses {unsafe}")


class Server(unittest.TestCase):
    """The page server only ever forwards an allowlisted sample bundle."""

    @classmethod
    def setUpClass(cls):
        cls.received = []

        class FakeCog(serve_ui.BaseHTTPRequestHandler):
            def do_POST(inner):
                n = int(inner.headers["Content-Length"])
                cls.received.append(json.loads(inner.rfile.read(n)))
                body = json.dumps({"envelope": 1, "ok": True, "problems": []}).encode()
                inner.send_response(200)
                inner.send_header("Content-Length", str(len(body)))
                inner.end_headers()
                inner.wfile.write(body)

            def log_message(inner, *a):
                pass

        cls.cog = ThreadingHTTPServer(("127.0.0.1", 0), FakeCog)
        cls.ui = ThreadingHTTPServer(("127.0.0.1", 0), serve_ui.Handler)
        serve_ui.COG = f"http://127.0.0.1:{cls.cog.server_port}"
        for s in (cls.cog, cls.ui):
            threading.Thread(target=s.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.ui.server_port}/"

    @classmethod
    def tearDownClass(cls):
        for s in (cls.cog, cls.ui):
            s.shutdown()
            s.server_close()

    def post(self, body):
        req = urllib.request.Request(self.base + "api/ask", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status
        except urllib.error.HTTPError as e:
            e.close()
            return e.code

    def test_sample_is_sent_by_the_server(self):
        self.received.clear()
        self.assertEqual(self.post({"sample": "thin-evidence"}), 200)
        self.assertEqual(self.received[0]["release"]["target_tag"], "3.1.1")

    def test_a_pasted_bundle_is_refused(self):
        self.received.clear()
        bundle = serve_ui.load_sample("sample-1.3.0")
        self.assertEqual(self.post(bundle), 400)
        self.assertEqual(self.post({"sample": "../model.json"}), 400)
        self.assertEqual(self.received, [])

    def test_samples_listing(self):
        with urllib.request.urlopen(self.base + "api/samples", timeout=10) as r:
            names = [s["name"] for s in json.load(r)]
        self.assertEqual(names, list(serve_ui.SAMPLES))


class Launcher(unittest.TestCase):
    def test_all_model_settings_required(self):
        with self.assertRaises(SystemExit):
            tapas_start.model_env({"COG_MODEL_ENDPOINT": "https://x/v1", "COG_MODEL_NAME": "m"})

    def test_locality_label_is_never_passed_through(self):
        env = tapas_start.model_env({"COG_MODEL_ENDPOINT": "https://x/v1", "COG_MODEL_NAME": "m",
                                     "COG_MODEL_API_KEY": "k", "COG_MODEL_LOCALITY": "local"})
        self.assertNotIn("COG_MODEL_LOCALITY", env)

    def test_page_server_gets_no_key(self):
        env = tapas_start.ui_env(8000, "/u/me/demo/", {"COG_MODEL_API_KEY": "k", "PATH": "/bin"})
        self.assertNotIn("COG_MODEL_API_KEY", env)
        self.assertEqual(env["COLLAB_DEMO_HOST"], "0.0.0.0")
        self.assertEqual(env["COLLAB_DEMO_BASE_PATH"], "/u/me/demo")


class Package(unittest.TestCase):
    def test_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = build_package.build(Path(tmp) / "pkg", lock=False)
            files = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
            for needed in ("deploy/tapas_start.py", "ui/index.html", "ui/serve_ui.py",
                           "src/cog_api.py", "src/task_logic.py", "context/system.md",
                           "examples/sample-bundle.json", "evals/bundles/thin-evidence.json"):
                self.assertIn(needed, files)
            for f in files:
                self.assertNotIn("private", f)
                self.assertFalse(f.endswith("model.json"), f)
                self.assertNotIn("0.7.2", f)
            for path, _ in serve_ui.SAMPLES.values():
                self.assertIn(path, files)
            # the packaged manifest allows cloud; the repository's still says local
            pkg = tomllib.loads((out / "pixi.toml").read_text(encoding="utf-8"))
            repo = tomllib.loads((REPO / "cog-collab-docs-drafter" / "pixi.toml").read_text(encoding="utf-8"))
            self.assertEqual(pkg["tool"]["cog"]["requires"][0]["locality"], "cloud")
            self.assertEqual(repo["tool"]["cog"]["requires"][0]["locality"], "local")
            # and nothing else in the manifest differs
            del pkg["tool"]["cog"]["requires"][0]["locality"]
            del repo["tool"]["cog"]["requires"][0]["locality"]
            self.assertEqual(pkg, repo)

    def test_audit_catches_private_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = build_package.build(Path(tmp) / "pkg", lock=False)
            (out / "evals" / "private").mkdir()
            (out / "evals" / "private" / "x.json").write_text("{}")
            with self.assertRaises(SystemExit):
                build_package.audit(out)

    def test_refuses_to_delete_a_non_package_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "keep.txt").write_text("x")
            with self.assertRaises(SystemExit):
                build_package.build(tmp, lock=False)
            self.assertTrue((Path(tmp) / "keep.txt").exists())


if __name__ == "__main__":
    unittest.main()
