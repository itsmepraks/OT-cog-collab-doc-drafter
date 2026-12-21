#!/usr/bin/env python3
"""Assemble the folder to upload to PowerShift Tapas for the demo.

    python demo/build_package.py            # -> dist/collab-docs-demo/

The package is built from an explicit ALLOWLIST: the cog's runtime files, the
five invented sample bundles, and the demo page and launcher. Nothing else is
copied: no evals/private/, no model.json, no runs/, no real-release fixture,
no evidence collector. The build fails if anything forbidden appears anyway.

The one deliberate difference from the repository (needs Tife's approval):
the packaged pixi.toml allows a cloud model (`locality = "cloud"`) for the
model-endpoint requirement. The repository's pixi.toml stays
`locality = "local"`, so local runs, tests and smith check are unchanged, and
the shared cog_binding.py still enforces whichever value the manifest holds.
The demo page can only send the synthetic bundles, so no real evidence can
reach that cloud model.

Standard library only (plus `pixi lock`, skipped with --no-lock).
"""
import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
COG = REPO / "cog-collab-docs-drafter"
DEMO = REPO / "demo"
DEFAULT_OUT = REPO / "dist" / "collab-docs-demo"

# (source, destination inside the package)
FILES = [
    (COG / "COG.md", "COG.md"),
    (COG / "LICENSE.smith", "LICENSE.smith"),
    (COG / "LICENSING.md", "LICENSING.md"),
    (COG / "NOTICE.smith", "NOTICE.smith"),
    (COG / "pixi.toml", "pixi.toml"),
    (COG / "examples" / "sample-bundle.json", "examples/sample-bundle.json"),
    (DEMO / "ui" / "index.html", "ui/index.html"),
    (DEMO / "ui" / "serve_ui.py", "ui/serve_ui.py"),
    (DEMO / "deploy" / "tapas_start.py", "deploy/tapas_start.py"),
    (DEMO / "deploy" / "README.md", "deploy/README.md"),
]
SYNTHETIC = ["conflicting-evidence", "internal-only", "prompt-injection", "thin-evidence"]
FILES += [(COG / "evals" / "bundles" / f"{n}.json", f"evals/bundles/{n}.json") for n in SYNTHETIC]
# Public fixtures named in the manifest, so the packaged manifest points at files that exist.
FILES += [(COG / "evals" / f"{n}.fixture.yaml", f"evals/{n}.fixture.yaml")
          for n in ["smoke"] + SYNTHETIC]
DIRS = [("context", "*.*"), ("frames", "*.md"), ("src", "*.py")]

LOCAL_LINE = re.compile(r'^locality = "local"\r?$', re.M)
CLOUD_LINES = ('# DEMO PACKAGE ONLY (demo/build_package.py): this copy may bind a cloud\n'
               '# model because its page can send only the invented sample bundles.\n'
               '# The repository manifest stays "local".\n'
               'locality = "cloud"\n')

FORBIDDEN = re.compile(r"(^|/)(private|runs|\.pixi|__pycache__|cog-qwen)(/|$)|(^|/)model\.json$"
                       r"|(^|/)\.env|collab-0\.7\.2|collect_evidence", re.I)
SECRET = re.compile(r"sk-[A-Za-z0-9_-]{20,}|AIza[0-9A-Za-z_-]{30,}|gh[pousr]_[A-Za-z0-9]{30,}"
                    r"|Bearer\s+[A-Za-z0-9._-]{20,}|BEGIN [A-Z ]*PRIVATE KEY")


def patch_manifest(text):
    """The packaged manifest: the one locality line flipped to cloud."""
    new, n = LOCAL_LINE.subn(CLOUD_LINES.rstrip("\n"), text.replace("\r\n", "\n"))
    if n != 1:
        raise SystemExit('build: expected exactly one line `locality = "local"` in pixi.toml')
    return new


def audit(out):
    """Fail on anything that must never be uploaded."""
    problems = []
    for p in sorted(out.rglob("*")):
        rel = p.relative_to(out).as_posix()
        if FORBIDDEN.search(rel):
            problems.append(f"forbidden path: {rel}")
        if p.is_file() and p.suffix in (".json", ".md", ".py", ".toml", ".yaml", ".html", ".lock"):
            if SECRET.search(p.read_text(encoding="utf-8", errors="replace")):
                problems.append(f"looks like a credential: {rel}")
    import json
    for p in sorted((out / "examples").glob("*.json")) + sorted((out / "evals" / "bundles").glob("*.json")):
        b = json.loads(p.read_text(encoding="utf-8"))
        if not str(b.get("notes", "")).startswith("Synthetic bundle") or \
                (b.get("release") or {}).get("repository") != "example-org/collab-desktop-example":
            problems.append(f"not a synthetic sample bundle: {p.relative_to(out).as_posix()}")
    if problems:
        raise SystemExit("build: refusing to finish:\n  " + "\n  ".join(problems))


def build(out, lock=True):
    out = Path(out).resolve()
    if out.exists():
        if not (out / "deploy" / "tapas_start.py").exists():
            raise SystemExit(f"build: {out} exists and is not a demo package; not deleting it")
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for src, dest in FILES:
        (out / dest).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, out / dest)
    for d, pattern in DIRS:
        (out / d).mkdir()
        for f in sorted((COG / d).glob(pattern)):
            if f.is_file():
                shutil.copy2(f, out / d / f.name)
    manifest = out / "pixi.toml"
    manifest.write_text(patch_manifest(manifest.read_text(encoding="utf-8")), encoding="utf-8")
    if lock:
        subprocess.run(["pixi", "lock", "--manifest-path", str(manifest)], check=True)
    audit(out)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--no-lock", action="store_true", help="skip `pixi lock` (tests)")
    args = ap.parse_args()
    out = build(args.out, lock=not args.no_lock)
    print(f"Package ready: {out}")
    print("Start command on Tapas:")
    print("  pixi run python deploy/tapas_start.py --port={{.Port}} --base-url={{.BaseURL}}")


if __name__ == "__main__":
    main()
