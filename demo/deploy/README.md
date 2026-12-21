# Collab Docs Drafter demo on PowerShift Tapas

A team demo of the Cog using **only the invented sample bundles** in this
repository. No real release evidence is packed, and the page cannot send any.

## Build the folder to upload

From the repository root:

```
python demo/build_package.py
```

This writes `dist/collab-docs-demo/` (gitignored). Pack and upload that
folder, not the repository. The build copies an explicit allowlist of files:
the cog's `src/`, `context/` and `frames/`, `COG.md`, the license files, the
five synthetic bundles with their public fixtures, the page and this launcher.
It then runs `pixi lock` so Tapas installs pinned versions. It refuses to
finish if anything from `evals/private/`, `model.json`, `runs/`, the real 0.7.2
fixture, a non-synthetic bundle, or anything that looks like a credential ends
up in the folder.

## Start command

```
pixi run python deploy/tapas_start.py --port={{.Port}} --base-url={{.BaseURL}}
```

- The cog's web API runs inside the app on `127.0.0.1:8120` and is never exposed.
- The page listens on `0.0.0.0` at the app's port, under the app's base path,
  and uses relative paths (`api/ask`, `api/samples`, `api/health`).
- If either process exits, the launcher stops both.

## Model settings (app environment variables)

| Name | Value |
|---|---|
| `COG_MODEL_ENDPOINT` | the provider's OpenAI-compatible base URL (`https://…`) |
| `COG_MODEL_NAME` | the model to ask |
| `COG_MODEL_API_KEY` | point it at a Tapas **secret**; never paste a key in a file |

All three are required; the launcher exits with a message if one is missing.
The page server never receives the key.

## The one manifest difference (needs Tife's approval)

The repository's `pixi.toml` says the model must be `locality = "local"`,
because private Collab release evidence must not reach an external provider.
The shared `src/cog_binding.py` enforces that: a non-loopback endpoint is
recorded as `cloud`, and every request is refused before anything is sent.

The **packaged copy only** changes that one line to `locality = "cloud"`
(with a comment saying why). Nothing else in the Cog changes.

- The repository is unchanged: local runs, `pixi run test` and smith check
  still require a local model.
- The deployed copy will refuse a *local* model and accept a cloud one; the
  binding is honestly recorded as `cloud` in every result.
- That is safe for this demo because the page only accepts a sample name and
  sends one of the five synthetic bundles itself; nobody can paste evidence.
- Rejected alternatives: `locality = "any"` in the repository (loosens it for
  real 0.7.2 runs too); `COG_MODEL_LOCALITY=local` (a false label, the
  loophole COG.md warns about); editing `cog_binding.py` (shared machinery).

## Run the demo package locally

```
cd dist/collab-docs-demo
COG_MODEL_ENDPOINT=https://… COG_MODEL_NAME=… COG_MODEL_API_KEY=… \
  pixi run python deploy/tapas_start.py --port=8121 --base-url=/demo
# open http://127.0.0.1:8121/demo/
```

Tests: `pixi run --manifest-path cog-collab-docs-drafter/pixi.toml python -m unittest discover -s demo -v`
from the repository root.

## Sharing

Share the app with the team only, never "Anyone with the link": every draft
is paid for by the key's owner.
