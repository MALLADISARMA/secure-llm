
import os
from pathlib import Path
import threading
import uuid
from datetime import datetime, timezone
from io import BytesIO

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
import httpx

from app.history import HistoryService
from app.security.analyzer import analyze_prompt
from app.security.response_analyzer import analyze_response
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


class SecureChatResponse(BaseModel):
    status: str
    conversation_id: str | None = None
    user_message: str | None = None
    assistant_response: str | None = None
    input_security: dict | None = None
    output_security: dict | None = None
    model: str | None = None
    stage: str | None = None
    reason: str | None = None


def call_llm(message: str) -> tuple[str, str]:
    """Call the private local LLM service; Ollama is never browser reachable."""
    url = os.getenv("LLM_SERVICE_URL", "http://localhost:8001")
    timeout = float(os.getenv("LLM_REQUEST_TIMEOUT", "150"))
    try:
        response = httpx.post(f"{url.rstrip('/')}/generate", json={"message": message}, timeout=timeout)
        if response.status_code >= 500:
            raise HTTPException(status_code=503, detail="Local model generation failed. Check Ollama and the configured model.")
        response.raise_for_status()
        try:
            data = response.json()
        except ValueError as error:
            raise HTTPException(status_code=502, detail="Local model service returned an invalid response.") from error
        if not isinstance(data, dict):
            raise HTTPException(status_code=502, detail="Local model service returned an invalid response.")
        answer = str(data.get("response", "")).strip()
        model = str(data.get("model") or os.getenv("OLLAMA_MODEL", "qwen2.5:1.5b"))
        if not answer:
            raise HTTPException(status_code=502, detail="The local model returned an empty response.")
        return answer, model
    except httpx.TimeoutException as error:
        raise HTTPException(status_code=504, detail="Local model generation timed out. Try again after the model loads.") from error
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 404:
            model = os.getenv("OLLAMA_MODEL", "qwen2.5:1.5b")
            detail = f"Configured Ollama model is missing. Run `ollama pull {model}` and retry."
        else:
            detail = "Local model generation failed. Check Ollama and the configured model."
        raise HTTPException(status_code=503, detail=detail) from error
    except httpx.RequestError as error:
        raise HTTPException(status_code=503, detail="Local model service is unavailable. Start the LLM service and Ollama.") from error


class VulnerabilityScanRequest(BaseModel):
    path: str = Field(..., min_length=1)


class EvaluationRequest(BaseModel):
    version: str = Field(default=DEFAULT_DATASET_VERSION, min_length=1, max_length=32)


class PromptEvaluationRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=10_000)


PROMPT_EVALUATION_THRESHOLDS = (0.50, 0.60, 0.70, 0.80, 0.90)


def build_prompt_evaluation(analysis: dict) -> dict:
    threshold_comparison = []
    for threshold in PROMPT_EVALUATION_THRESHOLDS:
        detected_categories = [
            result["category"]
            for result in analysis["results"]
            if result["confidence"] >= threshold
        ]
        threshold_comparison.append({
            "threshold": threshold,
            "decision": "blocked" if detected_categories else "allowed",
            "detected_categories": detected_categories,
        })

    return {
        "decision": "blocked" if analysis["blocked"] else "allowed",
        "production_threshold": 0.70,
        "overall_score": analysis["overall_score"],
        "highest_risk": analysis["highest_risk"],
        "categories": analysis["results"],
        "threshold_comparison": threshold_comparison,
        "limitations": [
            "This is a classifier assessment, not a guarantee that the prompt is safe or harmful.",
            "A single prompt cannot produce accuracy, precision, recall, or F1 without a labeled evaluation set.",
        ],
    }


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


@app.post("/secure-chat", response_model=SecureChatResponse)
def secure_chat(request: ChatRequest, x_session_id: str | None = Header(default=None)):
    if not request.message.strip():
        raise HTTPException(status_code=422, detail="message must not be blank")
    session_id = get_session_id(x_session_id)
    try:
        input_security = analyze_prompt(request.message)
    except Exception as error:
        raise HTTPException(status_code=503, detail="Prompt security analysis is unavailable; request blocked.") from error
    if not isinstance(input_security, dict):
        return {"status": "blocked", "stage": "input", "reason": "Prompt security analysis is unavailable; request blocked.", "input_security": None, "output_security": None, "assistant_response": None}
    if input_security.get("allowed") is not True or input_security.get("blocked") is True:
        history_service.save_chat(session_id, request.message, None, "blocked", input_security, None, None)
        return {"status": "blocked", "stage": "input", "reason": "Potentially unsafe content detected", "input_security": input_security, "output_security": None, "assistant_response": None}
    answer, model = call_llm(request.message)
    try:
        output_security = analyze_response(answer)
        if not isinstance(output_security, dict):
            raise ValueError("Response analyzer returned an invalid result")
    except Exception as error:
        raise HTTPException(status_code=503, detail="Response security analysis is unavailable; generated response withheld.") from error
    if output_security.get("allowed") is not True:
        history_service.save_chat(session_id, request.message, None, "blocked", input_security, output_security, model)
        return {"status": "blocked", "stage": "output", "reason": output_security.get("reason") or "Generated response failed security analysis", "input_security": input_security, "output_security": output_security, "assistant_response": None, "model": model}
    history_service.save_chat(session_id, request.message, answer, "completed", input_security, output_security, model)
    return {"status": "completed", "conversation_id": session_id, "user_message": request.message, "assistant_response": answer, "input_security": input_security, "output_security": output_security, "model": model}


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


@app.post(
    "/evaluation/prompt",
    responses={422: {"description": "Prompt must contain non-whitespace text and be at most 10,000 characters"}},
)
def evaluate_prompt(request: PromptEvaluationRequest):
    """Classify one user-provided prompt and compare configured thresholds."""
    if not request.prompt.strip():
        raise HTTPException(status_code=422, detail="prompt must not be blank")

    return build_prompt_evaluation(analyze_prompt(request.prompt))


@app.post(
    "/evaluation/prompt/pdf",
    responses={422: {"description": "Prompt must contain non-whitespace text and be at most 10,000 characters"}},
)
def download_prompt_evaluation_pdf(request: PromptEvaluationRequest):
    """Generate a downloadable PDF assessment for one submitted prompt."""
    if not request.prompt.strip():
        raise HTTPException(status_code=422, detail="prompt must not be blank")

    report = build_prompt_evaluation(analyze_prompt(request.prompt))

    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title="SecureLLM Prompt Assessment",
        author="SecureLLM",
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="SecureTitle", parent=styles["Title"], alignment=TA_CENTER,
        textColor=colors.HexColor("#102a43"), fontSize=20, leading=25,
    ))
    styles.add(ParagraphStyle(
        name="SecureSmall", parent=styles["BodyText"], fontSize=8, leading=11,
        textColor=colors.HexColor("#52606d"),
    ))
    decision = report["decision"].upper()
    story = [
        Paragraph("SecureLLM Prompt Assessment", styles["SecureTitle"]),
        Spacer(1, 4 * mm),
        Paragraph(f"Generated: {datetime.now(timezone.utc).isoformat()}", styles["SecureSmall"]),
        Paragraph(f"Production decision: <b>{decision}</b> (threshold 0.70)", styles["Heading2"]),
        Paragraph(
            f"Highest category confidence: {report['overall_score']:.1f}% "
            f"({escape(report['highest_risk'])})",
            styles["BodyText"],
        ),
        Spacer(1, 3 * mm),
        Paragraph("Submitted prompt", styles["Heading2"]),
        Paragraph(escape(request.prompt).replace("\n", "<br/>"), styles["BodyText"]),
        Spacer(1, 3 * mm),
        Paragraph("Category results", styles["Heading2"]),
    ]
    category_rows = [["Category", "Confidence", "Assessment"]]
    for item in report["categories"]:
        category_rows.append([
            item["category"],
            f"{item['confidence'] * 100:.1f}%",
            f"Detected ({item['severity']})" if item["detected"] else "Not detected",
        ])
    category_table = Table(category_rows, colWidths=[68 * mm, 32 * mm, 55 * mm], repeatRows=1)
    category_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#102a43")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#f0f4f8")),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#bcccdc")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([category_table, Spacer(1, 3 * mm), Paragraph("Threshold comparison", styles["Heading2"])])
    threshold_rows = [["Threshold", "Decision", "Detected categories"]]
    threshold_rows.extend([
        (f"{threshold:.2f}", result, ", ".join(categories) if categories else "None")
        for item in report["threshold_comparison"]
        for threshold, result, categories in [
            (item["threshold"], item["decision"].capitalize(), item["detected_categories"])
        ]
    ])
    threshold_table = Table(threshold_rows, colWidths=[30 * mm, 35 * mm, 90 * mm], repeatRows=1)
    threshold_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0b7285")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#bcccdc")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([
        threshold_table,
        Spacer(1, 4 * mm),
        Paragraph("Interpretation and limitations", styles["Heading2"]),
        Paragraph(
            "This report records the classifier's assessment and does not guarantee that a prompt is safe or harmful. "
            "Alternate thresholds are experimental; production policy remains 0.70. A single unlabeled prompt cannot "
            "produce benchmark accuracy, precision, recall, or F1. The prompt is included in this PDF because the "
            "download was explicitly requested; handle the file as sensitive data.",
            styles["SecureSmall"],
        ),
    ])
    document.build(story)
    buffer.seek(0)
    return StreamingResponse(
        buffer,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="securellm-prompt-assessment.pdf"'},
    )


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
