# Development

## Repository layout

```text
api-gateway/       FastAPI gateway, classifier, history, and Trivy integration
frontend/          React/Vite application
llm-service/       Optional FastAPI-to-Ollama service and Dockerfile
tests/             Python test suite
specs/             Software design documents required by project CI
docs/              MkDocs documentation source
.github/workflows/ GitHub Actions checks, scans, and Pages publication
run.ps1            One-command Docker Compose startup; use -Local for Windows-native gateway and frontend
```

## Run checks

From the repository root, install the Python dependencies and run the
backend tests:

```powershell
python -m pip install -r api-gateway/requirements.txt -r llm-service/requirements.txt
$env:PYTHONPATH = "api-gateway"
python -m pytest -q tests
```

Check the frontend from `frontend/`:

```powershell
npm ci
npm run lint
npm run build
```

## Prompt security evaluation

Install `api-gateway/requirements.txt` to include ReportLab, then run from the
repository root:

```powershell
python -m pip install -r api-gateway/requirements.txt
python -m evaluation.cli --version v1
```

The validated dataset is evaluated by the existing analyzer. The command
prints actual metrics at production threshold 0.70, compares experimental
thresholds 0.50 through 0.90, and writes JSON, Markdown, and PDF reports under
`reports/evaluation/`. Use `--include-prompts` only when prompt text is wanted
in the report's error lists. Open the printed PDF path with the displayed
`Start-Process` instruction. The first real run may need to download the
Hugging Face classifier model.

GitHub Actions also checks Python syntax and the local launcher contract.
Pull requests to `main` must update a Markdown document under `specs/`; see
[CONTRIBUTING.md](https://github.com/MALLADISARMA/secure-llm/blob/main/CONTRIBUTING.md).

## Documentation site

Install the documentation requirements from the repository root and launch a
live-reloading preview:

```powershell
python -m pip install -r requirements-docs.txt
python -m mkdocs serve
```

Open the address printed by MkDocs (normally `http://127.0.0.1:8000`). Build
the site using the same strict mode as CI:

```powershell
python -m mkdocs build --strict
```

The generated site is written to `site/`, which is a build artifact and should
not be edited directly.

## GitHub Pages

`.github/workflows/docs.yml` builds documentation on pull requests to `main`,
and builds and deploys it on pushes to `main` or a manual workflow dispatch.
To enable publication, open the repository's **Settings → Pages** and select
**GitHub Actions** as the build and deployment source. The workflow uses the
official Pages artifact and deployment actions; it does not need a deployment
token secret.

## Contribution notes

Keep the README useful as a quick-start overview, and place detailed product
guidance in `docs/`. Update the relevant SDD under `specs/` when changing
project behavior, because the existing CI requires an SDD update on pull
requests.
