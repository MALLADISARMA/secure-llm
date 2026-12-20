
import os
from pathlib import Path
import threading
import uuid

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.history import HistoryService
from app.security.analyzer import analyze_prompt
from app.security.vulnerability.services import VulnerabilityService
from evaluation.config import DEFAULT_DATASET_VERSION, REGISTERED_DATASETS
from evaluation.reports import write_reports
from evaluation.runner import evaluate_dataset


app = FastAPI(
    title="SecureLLM API Gateway",
    description="API Gateway with LLM security checks",
    version="0.1.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


history_service = HistoryService(
    redis_url=os.getenv("REDIS_URL", "redis://localhost:6379/0")
)

vulnerability_service = VulnerabilityService()
evaluation_reports_dir = Path(__file__).resolve().parents[2] / "reports" / "evaluation"
evaluation_jobs: dict[str, dict] = {}
evaluation_jobs_lock = threading.Lock()
active_evaluation_id: str | None = None


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=10_000)


class VulnerabilityScanRequest(BaseModel):
    path: str = Field(..., min_length=1)


class EvaluationRequest(BaseModel):
    version: str = Field(default=DEFAULT_DATASET_VERSION, min_length=1, max_length=32)


def run_evaluation_job(report_id: str, version: str) -> None:
    global active_evaluation_id
    with evaluation_jobs_lock:
        evaluation_jobs[report_id]["status"] = "running"
    try:
        result = evaluate_dataset(version, include_prompts=False)
        paths = write_reports(result, evaluation_reports_dir)
        pdf_path = Path(paths["pdf"]).resolve()
        reports_root = evaluation_reports_dir.resolve()
        if pdf_path.parent != reports_root or not pdf_path.is_file():
            raise RuntimeError("Generated PDF is outside the evaluation reports directory")
        with evaluation_jobs_lock:
            evaluation_jobs[report_id].update(
                status="completed",
                pdf_path=pdf_path,
                summary=result["production"]["overall"],
                dataset_counts=result["dataset_counts"],
            )
    except Exception as error:
        with evaluation_jobs_lock:
            evaluation_jobs[report_id].update(status="failed", error=str(error))
    finally:
        with evaluation_jobs_lock:
            if active_evaluation_id == report_id:
                active_evaluation_id = None


def get_session_id(x_session_id: str | None) -> str:
    if not x_session_id:
        raise HTTPException(
            status_code=400,
            detail="X-Session-ID header is required",
        )

    try:
        return HistoryService.validate_session_id(x_session_id)
    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail="Invalid session ID",
        ) from error


@app.get("/")
def home():
    return {
        "service": "SecureLLM API Gateway",
        "status": "running",
        "version": "0.1.0"
    }


@app.post(
    "/chat",
    responses={
        400: {"description": "Missing or invalid X-Session-ID header"},
        422: {"description": "Invalid request body or blank message"},
    },
)
def chat(
    request: ChatRequest,
    x_session_id: str | None = Header(default=None),
):
    if not request.message.strip():
        raise HTTPException(status_code=422, detail="message must not be blank")

    session_id = get_session_id(x_session_id)
    analysis = analyze_prompt(request.message)

    if analysis["blocked"]:
        response = {
            "status": "blocked",
            "reason": "Potentially unsafe content detected",
            "message": "Request blocked by SecureLLM Security Gateway",
            "analysis": analysis,
        }

        history_service.save(
            session_id=session_id,
            prompt=request.message,
            status="blocked",
            analysis=analysis,
        )

        return response

    response = {
        "status": "allowed",
        "message": request.message,
        "analysis": analysis,
    }

    history_service.save(
        session_id=session_id,
        prompt=request.message,
        status="allowed",
        analysis=analysis,
    )

    return response


@app.get(
    "/history",
    responses={400: {"description": "Missing or invalid X-Session-ID header"}},
)
def get_history(x_session_id: str | None = Header(default=None)):
    session_id = get_session_id(x_session_id)
    records = history_service.get(session_id)

    if records is None:
        return {
            "status": "unavailable",
            "records": [],
            "count": 0,
            "message": "History storage is currently unavailable",
        }

    return {
        "status": "success",
        "records": records,
        "count": len(records),
    }


@app.delete(
    "/history",
    responses={400: {"description": "Missing or invalid X-Session-ID header"}},
)
def clear_history(x_session_id: str | None = Header(default=None)):
    session_id = get_session_id(x_session_id)
    deleted = history_service.delete(session_id)

    if deleted is None:
        return {
            "status": "unavailable",
            "message": "History storage is currently unavailable",
        }

    return {
        "status": "success",
        "message": "History cleared successfully",
    }


@app.post("/evaluation", status_code=202)
def start_evaluation(request: EvaluationRequest, background_tasks: BackgroundTasks):
    global active_evaluation_id
    if request.version not in REGISTERED_DATASETS:
        raise HTTPException(status_code=422, detail="Unknown evaluation dataset version")
    with evaluation_jobs_lock:
        if active_evaluation_id is not None:
            raise HTTPException(status_code=409, detail="An evaluation is already running")
        report_id = str(uuid.uuid4())
        active_evaluation_id = report_id
        evaluation_jobs[report_id] = {"status": "queued"}
    background_tasks.add_task(run_evaluation_job, report_id, request.version)
    return {"report_id": report_id, "status": "queued"}


@app.get("/evaluation/{report_id}")
def get_evaluation_status(report_id: str):
    try:
        normalized_id = str(uuid.UUID(report_id))
    except (ValueError, AttributeError) as error:
        raise HTTPException(status_code=404, detail="Evaluation report not found") from error
    with evaluation_jobs_lock:
        job = evaluation_jobs.get(normalized_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Evaluation report not found")
        response = {key: value for key, value in job.items() if key != "pdf_path"}
    response["report_id"] = normalized_id
    return response


@app.get("/evaluation/{report_id}/pdf")
def download_evaluation_pdf(report_id: str):
    try:
        normalized_id = str(uuid.UUID(report_id))
    except (ValueError, AttributeError) as error:
        raise HTTPException(status_code=404, detail="Evaluation report not found") from error
    with evaluation_jobs_lock:
        job = evaluation_jobs.get(normalized_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Evaluation report not found")
        if job["status"] != "completed":
            raise HTTPException(status_code=409, detail="Evaluation PDF is not ready")
        pdf_path = job.get("pdf_path")
    reports_root = evaluation_reports_dir.resolve()
    if pdf_path is None or pdf_path.resolve().parent != reports_root or not pdf_path.is_file():
        raise HTTPException(status_code=404, detail="Evaluation PDF not found")
    return FileResponse(
        path=pdf_path,
        media_type="application/pdf",
        filename=f"securellm-evaluation-{normalized_id}.pdf",
    )


@app.post(
    "/security/scan",
    responses={
        422: {"description": "Invalid filesystem scan request"},
        500: {"description": "Trivy scanning failed"},
    },
)
def scan_vulnerabilities(request: VulnerabilityScanRequest):
    try:
        return vulnerability_service.scan(request.path)

    except RuntimeError as error:
        raise HTTPException(
            status_code=500,
            detail=str(error),
        ) from error
