from fastapi import FastAPI, HTTPException

from app.models import ChatRequest, ChatResponse
from app.serviecs.ollama_service import generate_response, MODEL_NAME
import os
import requests

tracer_provider = None
tracer = None
if os.getenv("ENABLE_LLM_TRACING", "false").lower() == "true":
    from fi_instrumentation import register
    from fi_instrumentation.fi_types import ProjectType

    tracer_provider = register(
        project_name="secure-llm",
        project_type=ProjectType.OBSERVE,
    )
    tracer = tracer_provider.get_tracer("secure-llm.ollama")
app = FastAPI(
    title="SecureLLM Local LLM Service",
    version="1.0.0"
)

@app.get("/")
def root():
    return {
        "message": "SecureLLM LLM Service is running"
    }


@app.get("/health")
def health():
    return {
        "status": "UP"
    }


@app.post(
    "/generate",
    response_model=ChatResponse,
    responses={500: {"description": "LLM generation failed"}},
)
def generate(request: ChatRequest):

    try:
        if tracer is None:
            response = generate_response(request.message)
        else:
            with tracer.start_as_current_span("ollama.generate") as span:
                span.set_attribute("llm.provider", "ollama")
                span.set_attribute("llm.model", MODEL_NAME)
                response = generate_response(request.message)

            tracer_provider.force_flush()

        if not response or not response.strip():
            raise HTTPException(status_code=502, detail="Configured model returned an empty response")
        return ChatResponse(response=response, model=MODEL_NAME)

    except HTTPException:
        raise
    except Exception as e:
        # Keep infrastructure details in service logs, not in API responses.
        print(f"LLM generation failed ({type(e).__name__})")
        missing_model = isinstance(e, requests.HTTPError) and (
            getattr(e.response, "status_code", None) == 404
            or "model not found" in str(getattr(e.response, "text", "")).lower()
        )
        status = 404 if missing_model else 504 if isinstance(e, requests.Timeout) else 503
        detail = (
            f"Configured Ollama model '{MODEL_NAME}' is missing. Run `ollama pull {MODEL_NAME}`."
            if missing_model else
            "Configured local model is unavailable or generation failed. Verify Ollama and OLLAMA_MODEL."
        )
        raise HTTPException(
            status_code=status,
            detail=detail,
        ) from e
