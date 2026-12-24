# Getting started

## Prerequisites

- Windows with PowerShell and Docker Desktop running Linux containers.
- Ollama running on the Windows host.
- The configured local model, `qwen2.5:1.5b`.

Check the model with `ollama list`. If it is missing, install it explicitly:

```powershell
ollama pull qwen2.5:1.5b
```

## One-command startup

Open PowerShell in the repository root (`secure-llm/`) and run:

```powershell
.\run.ps1
```

The script builds and starts the Redis, gateway, LLM service, and frontend
containers in the background, then opens `http://localhost:5173/chat`. Run the
same command on later starts; Docker reuses existing images when there are no
changes to rebuild. Ollama remains on the host and Compose connects to it via
`host.docker.internal`. The LLM service is private to the Compose network.

To stop the app:

```powershell
docker compose down
```

## Local gateway and frontend development

To run the previous Windows-native development setup instead of Compose:

```powershell
.\run.ps1 -Local
```

This starts the gateway at `http://localhost:8002` and Vite at
`http://localhost:5173`. Start Redis and the LLM service separately if you
want session history and generated answers. The gateway's default LLM URL is
`http://localhost:8001`.

## Troubleshooting

- If Docker reports it cannot connect to the engine, start Docker Desktop and
  wait for it to finish starting, then rerun `.\run.ps1`.
- If generation fails, check that Ollama is running and `ollama list` contains
  `qwen2.5:1.5b`, then inspect service output with
  `docker compose logs gateway llm-service`.
- If the model is missing, SecureLLM does not download it automatically. Run
  the explicit `ollama pull qwen2.5:1.5b` command above.

For API details, see the [API reference](api-reference.md). The Phase 3 design
is in `specs/phase-3-secure-chat-response-security-sdd.md`.
