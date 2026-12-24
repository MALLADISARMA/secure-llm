# Architecture

## Components

| Component | Implementation | Purpose |
| --- | --- | --- |
| Browser UI | React 19, React Router, Vite | Dashboard, Analyzer, and History pages |
| API gateway | FastAPI, Pydantic | Prompt analysis, session history API, local scan API |
| Classifier | Hugging Face Transformers and PyTorch | Zero-shot classification with BART MNLI |
| History store | Redis (optional) | Bounded, expiring session histories |
| LLM API | Separate FastAPI service | Accepts generation requests and calls Ollama |
| Model runtime | Ollama (optional) | Runs `qwen2.5:1.5b` by default |
| Repository scan | GitHub Actions and Trivy | Scheduled/manual dependency and filesystem vulnerability scan |

## Secure chat flow

1. The frontend creates or reuses a random session ID in browser
   `localStorage`.
2. It submits the prompt and ID to gateway `/secure-chat`.
3. The gateway analyzes input and blocks unsafe input before calling the LLM.
4. Allowed prompts go to the existing LLM service, which calls local Ollama.
5. The gateway analyzes model output and returns only safe output.
6. The gateway records status and both analyses in session history when Redis
   is available. Redis remains optional.

The browser communicates only with the gateway for generation. The session
header scopes history and is not authentication; keep these local services on a
trusted machine/network.

## History flow

The frontend adds `X-Session-ID` to history and chat requests. The gateway
accepts only IDs matching letters, digits, underscores, and hyphens, with a
maximum length of 128 characters. Redis keys use the prefix
`securellm:history:`. The service keeps the newest 50 records and refreshes a
seven-day expiry on writes.

## Scan flows

`POST /security/scan` calls the gateway's local `TrivyScanner`, which invokes
`trivy fs --scanners vuln` for the supplied path. The scheduled GitHub Actions
workflow instead scans the repository checkout in its runner and uploads
SARIF. The browser does not call either scan flow.

## Runtime addresses

- Frontend: `http://localhost:5173`
- Gateway: `http://localhost:8002`; interactive OpenAPI docs at `/docs`
- LLM service: internal to the Compose network; `http://localhost:8001` only
  when started separately for local development
- Ollama: `http://localhost:11434` by default
- Redis: `localhost:6379` by default

The root
[README](https://github.com/MALLADISARMA/secure-llm/blob/main/README.md)
includes the current Windows launcher and container commands.
