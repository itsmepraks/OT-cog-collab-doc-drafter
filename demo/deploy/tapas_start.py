"""Start the Collab Docs Drafter demo on PowerShift Tapas: the cog's web API
and the demo page.

This file runs from the package that demo/build_package.py assembles
(dist/collab-docs-demo/), not from the repository. Start command on Tapas:

    pixi run python deploy/tapas_start.py --port={{.Port}} --base-url={{.BaseURL}}

(--port / --base-url fall back to $PORT / $BASE_URL.) This launcher:

  1. checks the model settings, which come only from the app's environment
     variables (no key is ever written to a file);
  2. starts the cog web API on 127.0.0.1:8120 (internal only) and waits until
     it answers;
  3. starts the page on 0.0.0.0:$PORT under the base path; the page can only
     send the invented sample bundles packed with it;
  4. stops both if either one exits.

Settings (app environment variables on Tapas; all three required):
  COG_MODEL_ENDPOINT   OpenAI-compatible base URL (https)
  COG_MODEL_NAME       model to ask
  COG_MODEL_API_KEY    set this only by pointing it at a Tapas *secret*

COG_MODEL_LOCALITY is never set here: a cloud endpoint is recorded as
"cloud", which this package's manifest allows (see deploy/README.md).

Standard library only.
"""
import argparse
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COG_URL = "http://127.0.0.1:8120"  # the manifest's declared web-api endpoint
HEALTH_WAIT_S = 60
REQUIRED = ("COG_MODEL_ENDPOINT", "COG_MODEL_NAME", "COG_MODEL_API_KEY")
SECRET_VARS = ("COG_MODEL_API_KEY",)


def model_env(environ=None):
    """Environment for the cog. Exits with a clear message if a setting is missing."""
    env = dict(os.environ if environ is None else environ)
    missing = [k for k in REQUIRED if not env.get(k, "").strip()]
    if missing:
        sys.exit("tapas_start: missing app variable(s): " + ", ".join(missing)
                 + " (see deploy/README.md; set the key from a Tapas secret)")
    env.pop("COG_MODEL_LOCALITY", None)
    return env


def ui_env(port, base_url, environ=None):
    """Environment for the page server: no model key, it never needs one."""
    env = {k: v for k, v in (os.environ if environ is None else environ).items()
           if k not in SECRET_VARS}
    env.update(COLLAB_DEMO_HOST="0.0.0.0", COLLAB_DEMO_PORT=str(port),
               COLLAB_DEMO_COG=COG_URL, COLLAB_DEMO_ROOT=str(ROOT),
               COLLAB_DEMO_BASE_PATH=(base_url or "").rstrip("/"))
    return env


def wait_listening(proc):
    """True once the cog answers HTTP at all. Its /health also probes the
    model, which may be slow or briefly down; the page shows that status
    itself, so it must not stop the page from starting."""
    deadline = time.time() + HEALTH_WAIT_S
    while time.time() < deadline:
        if proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(COG_URL + "/health", timeout=5):
                return True
        except urllib.error.HTTPError:
            return True          # answered (e.g. 503: model not reachable yet)
        except Exception:
            pass
        time.sleep(1)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default=os.environ.get("PORT"))
    ap.add_argument("--base-url", default=os.environ.get("BASE_URL", ""))
    args = ap.parse_args()
    if not args.port:
        sys.exit("tapas_start: no port (pass --port={{.Port}}); this launcher is for Tapas")

    cog_env = model_env()
    print(f"tapas_start: model {cog_env['COG_MODEL_NAME']} at "
          f"{cog_env['COG_MODEL_ENDPOINT']}", flush=True)

    procs = []

    def stop(*_):
        for p in procs:
            if p.poll() is None:
                p.terminate()
        for p in procs:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()

    signal.signal(signal.SIGTERM, lambda *a: (stop(), sys.exit(0)))

    cog = subprocess.Popen([sys.executable, str(ROOT / "src" / "cog_api.py")],
                           cwd=ROOT, env=cog_env)
    procs.append(cog)
    if not wait_listening(cog):
        print("tapas_start: the cog web API did not start", flush=True)
        stop()
        sys.exit(1)

    ui = subprocess.Popen([sys.executable, str(ROOT / "ui" / "serve_ui.py")],
                          cwd=ROOT, env=ui_env(args.port, args.base_url))
    procs.append(ui)

    try:
        while all(p.poll() is None for p in procs):
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    code = next((p.returncode for p in procs if p.returncode), 1)
    print("tapas_start: a process exited; stopping both", flush=True)
    stop()
    sys.exit(code)


if __name__ == "__main__":
    main()
