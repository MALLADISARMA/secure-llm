# Phase 3: Secure chat and response security SDD

## Architecture and workflow

The React chat calls only gateway `POST /secure-chat`. The gateway validates the
session and input, calls the existing prompt analyzer, and fails closed if that
analysis raises or returns blocked. Allowed text is sent to the private LLM
service, which calls the configured Ollama endpoint and model. The gateway
screens every generated response before returning it. Output scan errors and
unsafe output withhold assistant text. The browser never calls Ollama or the
LLM service for generation. The legacy `POST /chat` prompt-analysis contract
remains available.

## API contract

Request: `{"message":"Explain Kubernetes"}` with `X-Session-ID`.
Completed responses include `status`, `conversation_id`, `user_message`,
`assistant_response`, `input_security`, `output_security`, and `model`. A blocked
response has `status: blocked`, `stage: input|output`, a generic reason, both
available analyses, and a null assistant response. Invalid messages and session
IDs return 422 and 400. LLM unavailable/timeouts return controlled 503/504
errors; scanner failure returns 503 and never delivers generated content.

## LLM integration

The LLM service defaults to `OLLAMA_MODEL=qwen2.5:1.5b` and
`OLLAMA_URL=http://host.docker.internal:11434/api/generate`. It does not pull
models. `OLLAMA_TIMEOUT`, `OLLAMA_TEMPERATURE`, `OLLAMA_MAX_TOKENS` (default
768), and
`LLM_SYSTEM_PROMPT` configure generation. A GPU out-of-memory response retries
with `num_gpu: 0`. The 120 second Ollama timeout can be raised for cold starts.
External LLM tracing is disabled by default; it can be explicitly enabled with
`ENABLE_LLM_TRACING=true` when a collector is configured.
Model presence is verified by Ollama at generation time; a missing model yields
a controlled service error.

## Response security

`app.security.response_analyzer` detects obvious credential assignments,
common government/card-number patterns, explicit system-prompt dumps, and a
small set of directly harmful instructions. Category confidence and severity
are returned with a configurable `OUTPUT_SECURITY_THRESHOLD` (0.70). This
deterministic component avoids broad keyword matching for ordinary security
education. It cannot guarantee PII/secret detection, identify all harmful
content, infer confidentiality, or detect hallucinations; additions require
evaluation against false-positive and false-negative examples.

## Session, history, and privacy

The validated browser session ID scopes Redis keys, but is not authentication.
History retains at most 50 records and refreshes the existing seven-day TTL.
Redis outage does not prevent chat. History includes message, status, analyses,
timestamp, and model. Unsafe response text is never persisted; only the user
prompt, scan result, and blocked status are recorded. Prompts and safe responses
are still sensitive data and should not be used for secrets.

## Docker and local setup

`docker compose up --build` starts Redis, the gateway, LLM service, and static
frontend. The LLM service has no host-published port; the gateway reaches it on
the private Compose network. Ollama remains on the host and is reached via
`host.docker.internal`; the Compose configuration does not start Ollama or pull
a model. Ensure Ollama is running and `ollama list` includes
`qwen2.5:1.5b`. For Windows development without containers, use `run.ps1` for
gateway and Vite and start the LLM service separately as documented in the
getting-started guide. Redis is optional in local mode.

## Testing strategy

Gateway tests mock the model boundary and verify allow/block ordering, safe
delivery, blocked output, scanner failure, and LLM outage. Response analyzer
tests cover credential/PII patterns, prompt leakage/harmful text, and benign
programming explanation. Existing tests preserve `/chat` and history behavior.
Frontend lint/build cover the integrated chat UI. Real Ollama acceptance checks
must be run locally; CI does not download model weights.
