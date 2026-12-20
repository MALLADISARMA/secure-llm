from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.models import ChatRequest, ChatResponse
from app.serviecs.ollama_service import generate_response
import os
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

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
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
        with tracer.start_as_current_span("ollama.generate") as span:
            span.set_attribute("llm.provider", "ollama")
            span.set_attribute(
                "llm.model", os.getenv("OLLAMA_MODEL", "qwen2.5:1.5b")
            )
            response = generate_response(request.message)

        tracer_provider.force_flush()

        return ChatResponse(response=response)

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"LLM generation failed: {str(e)}"
        )