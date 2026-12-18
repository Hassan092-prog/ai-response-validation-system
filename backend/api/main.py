"""FastAPI application: every HTTP route of the AI Response Validation System.

Sections in this file:
  - App setup: tables, the app-wide sign-in guard, CORS, request logging
  - Health, provider and scoring-weight routes
  - Text extraction from uploaded files
  - Single evaluations (queued as background tasks, polled by the UI)
  - Batch CSV evaluations and their webhook
  - Results, history, analytics and export
  - Knowledge base management (ChromaDB)
  - Golden benchmarks and regression comparison
  - Static frontend (the built React app is served from "/")

Sign-in routes live in backend/api/auth_routes.py; the guard in backend/api/security.py
runs before every route here because it is registered as an app-wide dependency.
"""
import contextlib
import csv
import hashlib
import io
import json
import os
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func
from sqlalchemy.orm import Session

# Document parsers are optional: without them the matching upload type returns a clear 500.
try:
    import pypdf
except ImportError:
    pypdf = None

try:
    import docx
except ImportError:
    docx = None

from backend.api import benchmark_schemas, database, kb_schemas, models, schemas
from backend.api.auth import require_api_key
from backend.api.auth_routes import router as auth_router
from backend.api.security import require_user
from backend.core import config
from backend.core.batch_orchestrator import evaluate_batch_row
from backend.core.cache import clone_cached_record, compute_input_hash, lookup_cache
from backend.core.config import logger
from backend.core.config_weights import get_global_weights, set_global_weights
from backend.core.orchestrator import process_evaluation_task
from backend.core.webhook import deliver_batch_webhook

# Pause after each uncached batch row, to stay under the LLM provider's free-tier
# requests-per-minute limit (a simple stand-in for a real rate limiter).
BATCH_ROW_DELAY_SECONDS = 5

# A completed row counts as "passed" in benchmark pass rates at this score. Note that this
# differs from the verdict's Pass threshold (80, backend/core/scoring.py).
BENCHMARK_PASS_SCORE = 70.0

# ==============================================================================
# App setup
# ==============================================================================

logger.info("Starting AI Response Validation API...")

# Creates any missing tables (existing tables are left unchanged).
models.Base.metadata.create_all(bind=database.engine)
logger.info("Database tables verified/created.")

app = FastAPI(
    title="AI Response Validation API",
    description="Backend API for AI Response Validation System",
    # Every API route needs a signed-in user (see backend/api/security.py for the exceptions).
    dependencies=[Depends(require_user)],
)

# The UI is served from the same origin, so CORS only matters for the Vite dev server and
# scripts. Credentials (cookies) are not allowed cross-origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Logs path, method, status and duration for every request."""
    start_time = time.time()
    response = await call_next(request)
    process_time = (time.time() - start_time) * 1000
    logger.info(
        f"path={request.url.path} method={request.method} "
        f"status_code={response.status_code} process_time={process_time:.2f}ms"
    )
    return response


app.include_router(auth_router)

# ==============================================================================
# Health, provider and scoring weights
# ==============================================================================


@app.get("/api/health")
def health_check():
    """Liveness check used by Docker's HEALTHCHECK and the UI's status widget (no sign-in needed)."""
    logger.info("Health check endpoint called.")
    from backend.core.providers import get_active_provider
    provider = get_active_provider()
    return {
        "status": "healthy",
        "version": "1.0.0",
        "llm_provider": provider.provider_name,
        "llm_model": provider.model_name,
    }


@app.get("/api/provider/status")
def provider_status():
    """Names the active LLM provider and model. It does not contact the provider."""
    from backend.core.providers import get_active_provider
    provider = get_active_provider()
    return {
        "status": "healthy",
        "provider": provider.provider_name,
        "model": provider.model_name,
    }


@app.get("/api/config/weights")
def api_get_weights():
    """Current judge weights, e.g. {"accuracy": 40, "relevance": 20, ...}."""
    return get_global_weights()


@app.post("/api/config/weights")
def api_set_weights(weights: dict):
    """Replaces the judge weights. The body is stored as given (not validated); nginx
    limits this route to the local network."""
    set_global_weights(weights)
    return {"status": "success", "weights": weights}


# ==============================================================================
# Text extraction from uploaded files
# ==============================================================================


def extract_text_from_bytes(filename: str, content: bytes) -> str:
    """Returns the plain text of a PDF, DOCX, TXT or MD file (chosen by file extension)."""
    fn = filename.lower()
    extracted_text = ""
    if fn.endswith(".pdf"):
        if pypdf is None:
            raise HTTPException(status_code=500, detail="pypdf library is not installed on the server.")
        pdf_reader = pypdf.PdfReader(io.BytesIO(content))
        for page in pdf_reader.pages:
            text = page.extract_text()
            if text:
                extracted_text += text + "\n"
    elif fn.endswith(".docx"):
        if docx is None:
            raise HTTPException(status_code=500, detail="python-docx library is not installed on the server.")
        doc = docx.Document(io.BytesIO(content))
        for para in doc.paragraphs:
            extracted_text += para.text + "\n"
    elif fn.endswith(".txt") or fn.endswith(".md"):
        extracted_text = content.decode("utf-8", errors="replace")
    else:
        raise HTTPException(status_code=400, detail="Unsupported file format. Please upload PDF, DOCX, TXT, or MD.")
    return extracted_text.strip()


@app.post("/api/extract-text")
async def extract_text(file: UploadFile = File(...)):
    """Extracts text from an uploaded file so the UI can fill the source-document field."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file uploaded")
    content = await file.read()
    try:
        text = extract_text_from_bytes(file.filename, content)
        return {"extracted_text": text}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error extracting text from {file.filename}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to process file: {e!s}") from e


# ==============================================================================
# Single evaluations
# ==============================================================================


@app.post("/api/evaluate", response_model=schemas.EvaluationResponse)
def submit_evaluation(
    eval_input: schemas.EvaluationInput,
    background_tasks: BackgroundTasks,
    db: Session = Depends(database.get_db),
):
    """Queues one evaluation and returns its id at once; the UI then polls /api/results/{id}.

    Identical inputs (after normalisation) are answered from the cache: the earlier
    result is copied into a new row and returned with cached=True, without any LLM call.
    """
    logger.info(f"Received evaluation submission: question='{eval_input.question[:30]}...'")
    try:
        # 1. Cache lookup by SHA-256 of the normalised inputs.
        input_hash = compute_input_hash(
            eval_input.question,
            eval_input.ai_response,
            eval_input.reference_answer,
            eval_input.source_document,
        )
        cached = lookup_cache(db, input_hash)
        if cached:
            logger.info(f"Cache HIT for hash {input_hash[:12]}...! Returning instant evaluation.")
            cached_record = clone_cached_record(cached)
            db.add(cached_record)
            db.commit()
            db.refresh(cached_record)
            return {"id": cached_record.id, "message": "Evaluation returned instantly from cache.", "cached": True}

        # 2. Cache miss: save a pending row (commit + refresh to get its id).
        db_record = models.EvaluationRecord(
            question=eval_input.question,
            ai_response=eval_input.ai_response,
            reference_answer=eval_input.reference_answer,
            source_document=eval_input.source_document,
            input_hash=input_hash,
            is_cached=False,
            status="pending",
        )
        db.add(db_record)
        db.commit()
        db.refresh(db_record)

        # 3. Evaluate after the response is sent. BackgroundTasks run in this process and
        #    are not persisted: if the server restarts, the row stays "pending".
        background_tasks.add_task(process_evaluation_task, db_record.id)

        logger.info(f"Successfully saved and queued evaluation ID {db_record.id}")
        return {"id": db_record.id, "message": "Evaluation queued for processing.", "cached": False}
    except Exception as e:
        logger.error(f"Error saving evaluation: {e}")
        db.rollback()
        raise


# ==============================================================================
# Batch CSV evaluations
# ==============================================================================


def process_batch_background(
    batch_id: str,
    callback_url: str | None = None,
    webhook_secret: str | None = None,
) -> None:
    """Evaluates every row of a batch, one at a time, then sends the webhook if requested.

    Each row: mark "processing", reuse a cached result if one exists, otherwise make one
    combined LLM call (backend/core/batch_orchestrator.py) and pause BATCH_ROW_DELAY_SECONDS.
    A row that raises is marked "failed" and the loop continues.
    """
    from backend.api.database import SessionLocal  # imported here so tests can patch it

    db = SessionLocal()
    try:
        records = db.query(models.EvaluationRecord).filter(models.EvaluationRecord.batch_id == batch_id).all()
        for record in records:
            try:
                record.status = "processing"
                db.commit()

                if not record.input_hash:  # rows created before caching existed
                    record.input_hash = compute_input_hash(
                        record.question, record.ai_response, record.reference_answer, record.source_document
                    )

                # exclude_id: batch rows already carry their own hash, so skip self-matches.
                cached = lookup_cache(db, record.input_hash, exclude_id=record.id)
                if cached:
                    logger.info(f"Batch row {record.id}: Cache HIT! Skipping LLM inference.")
                    record.status = "completed"
                    record.is_cached = True
                    record.result_json = cached.result_json
                    record.final_score = cached.final_score
                    record.score_relevance = cached.score_relevance
                    record.score_accuracy = cached.score_accuracy
                    record.score_completeness = cached.score_completeness
                    record.score_hallucination = cached.score_hallucination
                    db.commit()
                    continue

                result = evaluate_batch_row(
                    record_id=record.id,
                    question=record.question,
                    ai_response=record.ai_response,
                    reference_answer=record.reference_answer,
                    source_document=record.source_document,
                )

                record.status = "completed"
                record.is_cached = False
                record.result_json = json.dumps(result)
                record.final_score = result.get("final_score")

                breakdown = result.get("breakdown", {})
                record.score_relevance = breakdown.get("relevance", {}).get("score")
                record.score_accuracy = breakdown.get("accuracy", {}).get("score")
                record.score_completeness = breakdown.get("completeness", {}).get("score")
                record.score_hallucination = breakdown.get("hallucination", {}).get("score")
                db.commit()

                time.sleep(BATCH_ROW_DELAY_SECONDS)  # stay under the provider's rate limit

            except Exception as e:
                logger.error(f"Error processing batch row {record.id}: {e}")
                record.status = "failed"
                record.result_json = json.dumps({"error": str(e)})
                db.commit()

        if callback_url:
            deliver_batch_webhook(batch_id, callback_url, webhook_secret)
    finally:
        db.close()


@app.post("/api/evaluate/batch")
async def submit_batch(
    file: UploadFile = File(...),
    callback_url: str | None = Form(None),
    webhook_secret: str | None = Form(None),
    background_tasks: BackgroundTasks = BackgroundTasks(),
    db: Session = Depends(database.get_db),
    _: bool = Depends(require_api_key),
):
    """Accepts a UTF-8 CSV and queues one pending row per line for background evaluation.

    Columns: question and ai_response (required; rows missing either are skipped),
    reference_answer and source_document (optional). Optional form fields: callback_url
    for the completion webhook, and webhook_secret to sign it (only its SHA-256 is
    stored; the plain secret is passed to the background task in memory).
    """
    if not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="Must upload a CSV file.")

    content = await file.read()
    reader = csv.DictReader(io.StringIO(content.decode("utf-8")))

    batch_id = str(uuid.uuid4())
    records_to_process = []

    cleaned_callback_url = None
    if callback_url and callback_url.strip():
        cleaned_callback_url = callback_url.strip()
        if not (cleaned_callback_url.startswith("http://") or cleaned_callback_url.startswith("https://")):
            raise HTTPException(status_code=400, detail="callback_url must begin with http:// or https://")

    cleaned_webhook_secret = webhook_secret.strip() if webhook_secret and webhook_secret.strip() else None
    secret_hash = None
    if cleaned_webhook_secret:
        secret_hash = hashlib.sha256(cleaned_webhook_secret.encode("utf-8")).hexdigest()

    for row in reader:
        question = row.get("question")
        ai_response = row.get("ai_response")
        if not question or not ai_response:
            continue

        db_record = models.EvaluationRecord(
            question=question,
            ai_response=ai_response,
            reference_answer=row.get("reference_answer"),
            source_document=row.get("source_document"),
            status="pending",
            input_hash=compute_input_hash(
                question, ai_response, row.get("reference_answer"), row.get("source_document")
            ),
            is_cached=False,
            batch_id=batch_id,
            batch_webhook_url=cleaned_callback_url,
            batch_webhook_secret_hash=secret_hash,
        )
        db.add(db_record)
        records_to_process.append(db_record)

    db.commit()

    background_tasks.add_task(process_batch_background, batch_id, cleaned_callback_url, cleaned_webhook_secret)

    return {
        "batch_id": batch_id,
        "message": (
            f"Successfully queued {len(records_to_process)} records for processing. Rows are evaluated "
            f"one at a time, with a {BATCH_ROW_DELAY_SECONDS}-second pause between them for the LLM rate limit."
        ),
    }


@app.get("/api/batch/{batch_id}")
def get_batch_status(batch_id: str, db: Session = Depends(database.get_db)):
    """Progress and per-row results of a batch; the UI polls this every 5 seconds.

    "completed" in the progress counts both completed and failed rows.
    """
    records = db.query(models.EvaluationRecord).filter(models.EvaluationRecord.batch_id == batch_id).all()
    if not records:
        raise HTTPException(status_code=404, detail="Batch not found")

    total = len(records)
    completed = sum(1 for r in records if r.status in ["completed", "failed"])

    results = []
    for r in records:
        result_data = None
        if r.result_json:
            with contextlib.suppress(Exception):  # an unparseable result is shown as None
                result_data = json.loads(r.result_json)

        results.append({
            "id": r.id,
            "status": r.status,
            "is_cached": bool(r.is_cached),
            "question": r.question,
            "ai_response": r.ai_response,
            "reference_answer": r.reference_answer,
            "final_score": r.final_score,
            "score_accuracy": r.score_accuracy,
            "score_relevance": r.score_relevance,
            "score_completeness": r.score_completeness,
            "score_hallucination": r.score_hallucination,
            "result": result_data,
        })

    return {
        "batch_id": batch_id,
        "progress": {
            "total": total,
            "completed": completed,
            "percent": round((completed / total) * 100) if total > 0 else 0,
        },
        "records": results,
    }


# ==============================================================================
# Results, history, analytics and export
# ==============================================================================


@app.get("/api/results/{eval_id}")
def get_evaluation_result(eval_id: int, db: Session = Depends(database.get_db)):
    """One evaluation with its parsed result. The UI polls this every 3 seconds until
    status is "completed" or "failed"."""
    record = db.query(models.EvaluationRecord).filter(models.EvaluationRecord.id == eval_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="Evaluation not found")

    result_data = None
    if record.result_json:
        try:
            result_data = json.loads(record.result_json)
        except (json.JSONDecodeError, TypeError):
            result_data = {"error": "Failed to parse result JSON"}

    return {
        "id": record.id,
        "status": record.status,
        "is_cached": bool(record.is_cached),
        "question": record.question,
        "ai_response": record.ai_response,
        "reference_answer": record.reference_answer,
        "source_document": record.source_document,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
        "result": result_data,
    }


def _average(records: list, attribute: str, count: int, digits: int | None = 1) -> float:
    """Sum of `attribute` over `records` divided by `count` (None counts as 0); 0 if count is 0."""
    if count <= 0:
        return 0
    return round(sum(getattr(r, attribute) or 0 for r in records) / count, digits)


@app.get("/api/evaluations/history")
def get_evaluation_history(page: int = 1, limit: int = 10, db: Session = Depends(database.get_db)):
    """Newest-first history, one entry per single evaluation and one per batch.

    A batch entry shows the batch's progress and its average scores. Grouping and paging
    happen in Python over all rows, which is fine for thousands of rows but not millions.
    """
    offset = (page - 1) * limit

    total_evals = db.query(models.EvaluationRecord).count()
    total_singles = db.query(models.EvaluationRecord).filter(models.EvaluationRecord.batch_id.is_(None)).count()
    total_batches = (
        db.query(models.EvaluationRecord.batch_id)
        .filter(models.EvaluationRecord.batch_id.isnot(None))
        .distinct()
        .count()
    )

    all_records = db.query(models.EvaluationRecord).order_by(models.EvaluationRecord.created_at.desc()).all()

    events = []
    seen_batches = set()
    for r in all_records:
        if r.batch_id:
            if r.batch_id in seen_batches:
                continue
            # First (newest) row of this batch: summarise the whole batch here.
            seen_batches.add(r.batch_id)
            batch_records = [br for br in all_records if br.batch_id == r.batch_id]
            completed_count = sum(1 for br in batch_records if br.status in ["completed", "failed"])
            total_count = len(batch_records)

            events.append({
                "id": r.batch_id,
                "is_batch": True,
                "question": "Batch CSV Upload",
                "ai_response": f"Processed {completed_count} out of {total_count} responses",
                "status": "completed" if completed_count == total_count else "processing",
                "score": _average(batch_records, "final_score", completed_count, digits=None),
                "accuracy": _average(batch_records, "score_accuracy", completed_count),
                "relevance": _average(batch_records, "score_relevance", completed_count),
                "hallucination": _average(batch_records, "score_hallucination", completed_count),
                "created_at": r.created_at,
            })
        else:
            events.append({
                "id": r.id,
                "is_batch": False,
                "is_cached": bool(r.is_cached),
                "question": r.question,
                "ai_response": r.ai_response,
                "status": r.status,
                "score": r.final_score,
                "accuracy": r.score_accuracy,
                "relevance": r.score_relevance,
                "hallucination": r.score_hallucination,
                "created_at": r.created_at,
            })

    total_pages = (len(events) + limit - 1) // limit  # ceiling division

    return {
        "history": events[offset : offset + limit],
        "total_pages": total_pages,
        "current_page": page,
        "total_records": len(events),
        "kpis": {
            "total_evaluations": total_evals,
            "total_singles": total_singles,
            "total_batches": total_batches,
        },
    }


@app.get("/api/history", include_in_schema=False)
def get_history_alias(page: int = 1, limit: int = 10, db: Session = Depends(database.get_db)):
    """Backwards-compatible alias for /api/evaluations/history."""
    return get_evaluation_history(page=page, limit=limit, db=db)


def _apply_analytics_filters(query, batch_id: str | None, min_score: int | None, max_score: int | None):
    """Restricts an EvaluationRecord query to completed rows matching the analytics filters."""
    query = query.filter(models.EvaluationRecord.status == "completed")
    if batch_id:
        query = query.filter(models.EvaluationRecord.batch_id == batch_id)
    if min_score is not None:
        query = query.filter(models.EvaluationRecord.final_score >= min_score)
    if max_score is not None:
        query = query.filter(models.EvaluationRecord.final_score <= max_score)
    return query


@app.get("/api/evaluations/analytics")
def get_analytics(
    batch_id: str | None = None,
    min_score: int | None = None,
    max_score: int | None = None,
    db: Session = Depends(database.get_db),
):
    """Dashboard data over completed evaluations, optionally filtered by batch or score range.

    - radar_data: average 1-5 score per dimension, scaled to 0-100 (x 20)
    - time_series: every score in time order
    - heatmap_data: evaluations per day
    - cache_stats: share of rows that were cache replays
    Cached replays count like any other row in these numbers.
    """
    base_query = _apply_analytics_filters(db.query(models.EvaluationRecord), batch_id, min_score, max_score)
    total_evals = base_query.count()

    if total_evals == 0:
        return {
            "total_evaluations": 0,
            "average_score": 0,
            "radar_data": [],
            "time_series": [],
            "heatmap_data": [],
            "cache_stats": {"total_cached": 0, "cache_hit_rate_percent": 0.0},
        }

    avg_stats = _apply_analytics_filters(
        db.query(
            func.avg(models.EvaluationRecord.final_score).label("avg_final"),
            func.avg(models.EvaluationRecord.score_relevance).label("avg_rel"),
            func.avg(models.EvaluationRecord.score_accuracy).label("avg_acc"),
            func.avg(models.EvaluationRecord.score_completeness).label("avg_comp"),
            func.avg(models.EvaluationRecord.score_hallucination).label("avg_hal"),
        ),
        batch_id, min_score, max_score,
    ).first()

    radar_data = [
        {"metric": "Relevance", "score": round((avg_stats.avg_rel or 0) * 20, 1)},
        {"metric": "Accuracy", "score": round((avg_stats.avg_acc or 0) * 20, 1)},
        {"metric": "Completeness", "score": round((avg_stats.avg_comp or 0) * 20, 1)},
        {"metric": "Hallucination", "score": round((avg_stats.avg_hal or 0) * 20, 1)},
    ]

    time_series_records = base_query.order_by(models.EvaluationRecord.created_at.asc()).all()
    time_series = [
        {"date": r.created_at.strftime("%b %d, %H:%M"), "score": r.final_score}
        for r in time_series_records
        if r.final_score is not None
    ]

    heatmap_counts = defaultdict(int)
    for r in time_series_records:
        heatmap_counts[r.created_at.strftime("%Y-%m-%d")] += 1
    heatmap_data = [{"date": k, "count": v} for k, v in heatmap_counts.items()]

    total_cached = base_query.filter(models.EvaluationRecord.is_cached.is_(True)).count()
    cache_hit_rate = round((total_cached / total_evals) * 100, 1) if total_evals > 0 else 0.0

    return {
        "total_evaluations": total_evals,
        "average_score": round(avg_stats.avg_final or 0, 1),
        "radar_data": radar_data,
        "time_series": time_series,
        "heatmap_data": heatmap_data,
        "cache_stats": {"total_cached": total_cached, "cache_hit_rate_percent": cache_hit_rate},
    }


@app.get("/api/analytics", include_in_schema=False)
def get_analytics_alias(
    batch_id: str | None = None,
    min_score: int | None = None,
    max_score: int | None = None,
    db: Session = Depends(database.get_db),
):
    """Backwards-compatible alias for /api/evaluations/analytics."""
    return get_analytics(batch_id=batch_id, min_score=min_score, max_score=max_score, db=db)


@app.get("/api/evaluations/export")
def export_evaluations(format: str = "csv", db: Session = Depends(database.get_db)):
    """Downloads every evaluation as CSV or JSON.

    The response is streamed and rows are read 100 at a time (yield_per), so memory use
    stays flat however large the history is.
    """
    def rows():
        return db.query(models.EvaluationRecord).order_by(models.EvaluationRecord.created_at.desc()).yield_per(100)

    if format.lower() == "json":
        def json_generator():
            # Writes a JSON array piece by piece: "[", items separated by ",", "]".
            yield "["
            first = True
            for r in rows():
                if not first:
                    yield ","
                first = False
                yield json.dumps({
                    "id": r.id,
                    "created_at": r.created_at.isoformat(),
                    "question": r.question,
                    "ai_response": r.ai_response,
                    "reference_answer": r.reference_answer,
                    "status": r.status,
                    "is_cached": bool(r.is_cached),
                    "result_json": json.loads(r.result_json) if r.result_json else None,
                })
            yield "]"

        return StreamingResponse(
            json_generator(),
            media_type="application/json",
            headers={"Content-Disposition": "attachment; filename=evaluations_history.json"},
        )

    if format.lower() == "csv":
        def csv_generator():
            # csv.writer needs a file; write each row into a small buffer, yield it, then clear it.
            stream = io.StringIO()
            writer = csv.writer(stream)
            writer.writerow(["ID", "Date", "Status", "Question", "AI Response", "Reference Answer", "Final Score"])
            yield stream.getvalue()
            stream.seek(0)
            stream.truncate(0)

            for r in rows():
                score = r.final_score if r.final_score is not None else "N/A"
                writer.writerow([r.id, r.created_at.isoformat(), r.status, r.question, r.ai_response, r.reference_answer, score])
                yield stream.getvalue()
                stream.seek(0)
                stream.truncate(0)

        return StreamingResponse(
            csv_generator(),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=evaluations_history.csv"},
        )

    raise HTTPException(status_code=400, detail="Invalid format. Use 'csv' or 'json'.")


# ==============================================================================
# Knowledge base management (ChromaDB)
#
# The vector_store functions are imported inside each route, not at the top of the
# file, so that tests can patch backend.kb.vector_store.* and have the routes see it.
# If ChromaDB or the embedding model is unavailable, these routes answer 503.
# ==============================================================================


def _document_key(meta: dict) -> str | None:
    """Groups chunks into documents: uploads by doc_id, demo data by dataset name."""
    return meta.get("doc_id") or meta.get("dataset") or meta.get("filename")


@app.get("/api/kb/status", response_model=kb_schemas.KBStatusResponse)
def get_kb_status():
    """Whether the knowledge base is usable, and how many chunks and documents it holds."""
    from backend.kb.vector_store import get_chroma_client, get_embedding_model, get_kb_collection

    client = get_chroma_client()
    model = get_embedding_model()
    if not client or not model:
        return JSONResponse(
            status_code=503,
            content={
                "available": False,
                "reason": "ChromaDB or the embedding model is not available on this deployment tier.",
            },
        )
    collection = get_kb_collection()
    if collection is None:
        return JSONResponse(
            status_code=503,
            content={"available": False, "reason": "Failed to access ChromaDB knowledge_base collection."},
        )

    total_chunks = collection.count()
    data = collection.get(include=["metadatas"])
    unique_docs = set()
    for m in data.get("metadatas") or []:
        if m:
            doc_key = _document_key(m)
            if doc_key:
                unique_docs.add(doc_key)
        elif total_chunks > 0:
            unique_docs.add("unnamed_document")

    return {
        "available": True,
        "collection_name": "knowledge_base",
        "total_chunks": total_chunks,
        "total_documents": len(unique_docs),
        "embedding_model": getattr(config, "EMBEDDING_MODEL", "all-MiniLM-L6-v2"),
    }


@app.get("/api/kb/documents", response_model=kb_schemas.KBDocumentsResponse)
def list_kb_documents():
    """Documents in the knowledge base (chunks grouped by document), newest upload first."""
    from backend.kb.vector_store import get_chroma_client, get_kb_collection

    client = get_chroma_client()
    if not client:
        raise HTTPException(status_code=503, detail="ChromaDB vector store is not available on this tier.")
    collection = get_kb_collection()
    if collection is None:
        raise HTTPException(status_code=503, detail="Knowledge base collection unavailable.")

    data = collection.get(include=["metadatas", "documents"])
    metas = data.get("metadatas") or []
    docs = data.get("documents") or []

    grouped = defaultdict(lambda: {"chunks": 0, "filename": "", "uploaded_at": None, "sample": ""})
    for i, meta in enumerate(metas):
        meta = meta or {}
        doc_key = _document_key(meta) or "unnamed_document"
        group = grouped[doc_key]
        group["chunks"] += 1
        group["filename"] = meta.get("filename") or meta.get("dataset") or doc_key
        if meta.get("uploaded_at"):
            group["uploaded_at"] = meta.get("uploaded_at")
        if not group["sample"] and i < len(docs) and docs[i]:  # first chunk as a 150-character preview
            sample_str = str(docs[i]).strip()
            group["sample"] = sample_str[:150] + ("..." if len(sample_str) > 150 else "")

    doc_items = [
        kb_schemas.KBDocumentItem(
            doc_id=k,
            filename=v["filename"],
            chunk_count=v["chunks"],
            uploaded_at=v["uploaded_at"],
            sample_preview=v["sample"],
        )
        for k, v in grouped.items()
    ]
    doc_items.sort(key=lambda x: (x.uploaded_at or "", x.chunk_count), reverse=True)

    return {"documents": doc_items, "total_documents": len(doc_items), "total_chunks": len(docs)}


@app.post("/api/kb/upload", response_model=kb_schemas.KBUploadResponse)
async def upload_kb_document(file: UploadFile = File(...)):
    """Adds a PDF, DOCX, TXT or MD file to the knowledge base: extract text, chunk, embed, store.

    Note: parsing and embedding run inside this async route, so a large upload holds up
    other requests until it finishes.
    """
    from backend.kb.chunking import chunk_text
    from backend.kb.vector_store import get_chroma_client, get_embedding_model, get_kb_collection

    client = get_chroma_client()
    model = get_embedding_model()
    if not client or not model:
        raise HTTPException(status_code=503, detail="ChromaDB or embedding model is not initialized on this tier.")

    collection = get_kb_collection()
    if collection is None:
        raise HTTPException(status_code=503, detail="Knowledge base collection unavailable.")

    if not file.filename:
        raise HTTPException(status_code=400, detail="No file uploaded.")

    content = await file.read()
    raw_text = extract_text_from_bytes(file.filename, content)
    if not raw_text.strip():
        raise HTTPException(status_code=400, detail="Uploaded file contained no extractable text.")

    chunks = chunk_text(raw_text)
    if not chunks:
        raise HTTPException(status_code=400, detail="No text chunks generated.")

    embeddings = model.encode(chunks).tolist()  # one 384-number vector per chunk

    doc_id = f"doc_{uuid.uuid4().hex[:12]}"
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    # Every chunk carries its document's id and name, so the document can be listed and
    # deleted as one unit later.
    collection.add(
        ids=[f"{doc_id}_c{i}" for i in range(len(chunks))],
        embeddings=embeddings,
        documents=chunks,
        metadatas=[
            {"doc_id": doc_id, "filename": file.filename, "chunk_index": i, "uploaded_at": now_iso}
            for i in range(len(chunks))
        ],
    )

    logger.info(f"Ingested KB document '{file.filename}' ({doc_id}) with {len(chunks)} chunks.")
    return {
        "success": True,
        "doc_id": doc_id,
        "filename": file.filename,
        "chunks_added": len(chunks),
        "message": f"Successfully ingested {file.filename} ({len(chunks)} chunks).",
    }


@app.delete("/api/kb/documents/{doc_id}")
def delete_kb_document(doc_id: str):
    """Deletes every chunk of a document. `doc_id` may also be a dataset name (e.g. "squad")."""
    from backend.kb.vector_store import get_chroma_client, get_kb_collection

    client = get_chroma_client()
    if not client:
        raise HTTPException(status_code=503, detail="ChromaDB vector store is not available on this tier.")
    collection = get_kb_collection()
    if collection is None:
        raise HTTPException(status_code=503, detail="Knowledge base collection unavailable.")

    try:
        # Scan all chunk metadata for this document (fine for a small knowledge base).
        data = collection.get(include=["metadatas"])
        ids_to_delete = [
            chunk_id
            for chunk_id, meta in zip(data.get("ids") or [], data.get("metadatas") or [], strict=False)
            if meta and doc_id in (meta.get("doc_id"), meta.get("dataset"), meta.get("filename"))
        ]

        if not ids_to_delete:
            raise HTTPException(status_code=404, detail=f"Document '{doc_id}' not found in knowledge base.")

        collection.delete(ids=ids_to_delete)
        logger.info(f"Deleted {len(ids_to_delete)} chunks for doc_id '{doc_id}'.")
        return {
            "success": True,
            "deleted_doc_id": doc_id,
            "chunks_deleted": len(ids_to_delete),
            "message": f"Successfully deleted document '{doc_id}' ({len(ids_to_delete)} chunks removed).",
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting document {doc_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.delete("/api/kb/{doc_id}", include_in_schema=False)
def delete_kb_document_alias(doc_id: str):
    """Backwards-compatible alias for /api/kb/documents/{doc_id}."""
    return delete_kb_document(doc_id=doc_id)


@app.post("/api/kb/search", response_model=kb_schemas.KBSearchResponse)
def search_kb(req: kb_schemas.KBSearchRequest):
    """Semantic search: the `top_k` chunks nearest to the query.

    `distance` is Chroma's squared L2 distance (smaller = closer). `similarity_score` is
    shown as max(0, 1 - distance) x 100; for unit-length vectors that equals
    max(0, 2 * cosine - 1) x 100, so it is not the plain cosine similarity.
    """
    from backend.kb.vector_store import get_chroma_client, get_embedding_model, get_kb_collection

    client = get_chroma_client()
    model = get_embedding_model()
    if not client or not model:
        raise HTTPException(status_code=503, detail="ChromaDB or embedding model is not initialized on this tier.")

    collection = get_kb_collection()
    if collection is None or collection.count() == 0 or not (req.query and req.query.strip()):
        return {"query": req.query, "results": [], "count": 0}

    query_emb = model.encode(req.query).tolist()
    k = min(req.top_k, collection.count())
    raw_results = collection.query(
        query_embeddings=[query_emb],
        n_results=k,
        include=["documents", "metadatas", "distances"],
    )

    items = []
    if raw_results and raw_results.get("documents"):
        # One list per query; we sent one query, hence [0].
        docs = raw_results["documents"][0]
        metas = raw_results["metadatas"][0] if raw_results.get("metadatas") else [{}] * len(docs)
        dists = raw_results["distances"][0] if raw_results.get("distances") else [0.0] * len(docs)
        ids = raw_results["ids"][0] if raw_results.get("ids") else [f"c_{i}" for i in range(len(docs))]

        for doc, meta, dist, chunk_id in zip(docs, metas, dists, ids, strict=False):
            dist_val = float(dist)
            items.append(
                kb_schemas.KBSearchResultItem(
                    chunk_id=chunk_id,
                    text=doc,
                    distance=round(dist_val, 4),
                    similarity_score=round(max(0.0, 1.0 - dist_val) * 100, 1),
                    metadata=meta or {},
                )
            )

    return {"query": req.query, "results": items, "count": len(items)}


# ==============================================================================
# Golden benchmarks and regression comparison
#
# A benchmark is a saved snapshot of one batch's averages. Comparing a newer batch
# against it reports per-metric changes and an overall verdict. These routes also need
# X-API-KEY when ARVS_API_KEY is set, so CI scripts can call them.
# ==============================================================================


def _batch_summary(records: list) -> dict:
    """Averages of a non-empty list of completed rows, as stored in a GoldenBenchmark.

    pass_rate is the % of rows with final_score >= BENCHMARK_PASS_SCORE.
    """
    n = len(records)
    pass_count = sum(1 for r in records if (r.final_score or 0) >= BENCHMARK_PASS_SCORE)
    return {
        "total_records": n,
        "avg_final_score": round(sum(r.final_score or 0 for r in records) / n, 1),
        "pass_rate": round((pass_count / n) * 100, 1),
        "avg_accuracy": round(sum(r.score_accuracy or 0 for r in records) / n, 2),
        "avg_relevance": round(sum(r.score_relevance or 0 for r in records) / n, 2),
        "avg_completeness": round(sum(r.score_completeness or 0 for r in records) / n, 2),
        "avg_hallucination": round(sum(r.score_hallucination or 0 for r in records) / n, 2),
    }


def _completed_rows(db: Session, batch_id: str) -> list:
    return db.query(models.EvaluationRecord).filter(
        models.EvaluationRecord.batch_id == batch_id,
        models.EvaluationRecord.status == "completed",
    ).all()


@app.post("/api/benchmarks", response_model=benchmark_schemas.GoldenBenchmarkResponse)
def create_golden_benchmark(
    req: benchmark_schemas.BenchmarkCreateRequest,
    db: Session = Depends(database.get_db),
    _: bool = Depends(require_api_key),
):
    """Saves a batch's current averages as a named baseline (names must be unique)."""
    clean_name = req.name.strip()
    clean_batch_id = req.batch_id.strip()

    if db.query(models.GoldenBenchmark).filter(models.GoldenBenchmark.name == clean_name).first():
        raise HTTPException(status_code=409, detail=f"A benchmark with name '{clean_name}' already exists.")

    records = _completed_rows(db, clean_batch_id)
    if not records:
        raise HTTPException(
            status_code=400,
            detail=f"Batch '{clean_batch_id}' contains no completed evaluations to create a benchmark.",
        )

    benchmark = models.GoldenBenchmark(
        name=clean_name,
        description=req.description.strip() if req.description else None,
        batch_id=clean_batch_id,
        **_batch_summary(records),
    )
    db.add(benchmark)
    db.commit()
    db.refresh(benchmark)
    logger.info(f"Created Golden Benchmark '{benchmark.name}' (ID {benchmark.id}) from batch {clean_batch_id}.")
    return benchmark


@app.get("/api/benchmarks", response_model=list[benchmark_schemas.GoldenBenchmarkResponse])
def list_golden_benchmarks(db: Session = Depends(database.get_db), _: bool = Depends(require_api_key)):
    """All saved benchmarks, newest first."""
    return db.query(models.GoldenBenchmark).order_by(models.GoldenBenchmark.created_at.desc()).all()


@app.get("/api/benchmarks/{benchmark_id}", response_model=benchmark_schemas.GoldenBenchmarkResponse)
def get_golden_benchmark(
    benchmark_id: int,
    db: Session = Depends(database.get_db),
    _: bool = Depends(require_api_key),
):
    """One saved benchmark."""
    bm = db.query(models.GoldenBenchmark).filter(models.GoldenBenchmark.id == benchmark_id).first()
    if not bm:
        raise HTTPException(status_code=404, detail="Benchmark not found.")
    return bm


def _delta(baseline: float, current: float, is_pct: bool = False) -> dict:
    """Change from baseline to current, with a trend label.

    A change counts as improved/degraded only beyond a small tolerance: 0.05 for scores,
    0.5 percentage points for the pass rate. Higher is better for every metric here
    (including hallucination, where 5 means none).
    """
    diff = round(current - baseline, 1 if is_pct else 2)
    sign = "+" if diff > 0 else ""
    diff_str = f"{sign}{diff:.1f}%" if is_pct else f"{sign}{diff:.2f}"
    threshold = 0.5 if is_pct else 0.05
    if diff > threshold:
        trend = "improved"
    elif diff < -threshold:
        trend = "degraded"
    else:
        trend = "stable"
    return {"baseline": baseline, "current": current, "delta": diff_str, "delta_numeric": diff, "trend": trend}


@app.post("/api/benchmarks/{benchmark_id}/compare", response_model=benchmark_schemas.BenchmarkCompareResponse)
def compare_batch_to_benchmark(
    benchmark_id: int,
    req: benchmark_schemas.BenchmarkCompareRequest,
    db: Session = Depends(database.get_db),
    _: bool = Depends(require_api_key),
):
    """Compares a batch with a saved benchmark.

    Verdict rules:
      REGRESSION_DETECTED  pass rate down >= 5 points, or average score down >= 5,
                           or average hallucination score down >= 0.5
      IMPROVED             pass rate up >= 2 points and average score up >= 1
      STABLE               anything else
    The two batches are compared by their averages only; nothing checks that they
    contain the same questions.
    """
    bm = db.query(models.GoldenBenchmark).filter(models.GoldenBenchmark.id == benchmark_id).first()
    if not bm:
        raise HTTPException(status_code=404, detail="Benchmark not found.")

    clean_comparison_batch_id = req.comparison_batch_id.strip()
    comparison_records = _completed_rows(db, clean_comparison_batch_id)
    if not comparison_records:
        raise HTTPException(
            status_code=400,
            detail=f"Comparison batch '{clean_comparison_batch_id}' has no completed records.",
        )

    current = _batch_summary(comparison_records)
    deltas = {
        "avg_final_score": _delta(bm.avg_final_score, current["avg_final_score"]),
        "pass_rate_percent": _delta(bm.pass_rate, current["pass_rate"], is_pct=True),
        "avg_accuracy": _delta(bm.avg_accuracy, current["avg_accuracy"]),
        "avg_relevance": _delta(bm.avg_relevance, current["avg_relevance"]),
        "avg_completeness": _delta(bm.avg_completeness, current["avg_completeness"]),
        "avg_hallucination": _delta(bm.avg_hallucination, current["avg_hallucination"]),
    }

    pass_rate_delta = deltas["pass_rate_percent"]["delta_numeric"]
    final_score_delta = deltas["avg_final_score"]["delta_numeric"]
    hallucination_delta = deltas["avg_hallucination"]["delta_numeric"]

    if pass_rate_delta <= -5.0 or final_score_delta <= -5.0 or hallucination_delta <= -0.5:
        overall_verdict = "REGRESSION_DETECTED"
        reasons = []
        if pass_rate_delta <= -5.0:
            reasons.append(f"Pass rate dropped by {abs(pass_rate_delta):.1f}% (regression tolerance: 5.0%)")
        if final_score_delta <= -5.0:
            reasons.append(f"Average final score dropped by {abs(final_score_delta):.1f} points")
        if hallucination_delta <= -0.5:
            reasons.append(f"Hallucination score degraded by {abs(hallucination_delta):.2f}")
        verdict_reason = "; ".join(reasons) + "."
    elif pass_rate_delta >= 2.0 and final_score_delta >= 1.0:
        overall_verdict = "IMPROVED"
        verdict_reason = (
            f"Model quality improved across key benchmarks "
            f"(+{pass_rate_delta:.1f}% pass rate, +{final_score_delta:.1f} score)."
        )
    else:
        overall_verdict = "STABLE"
        verdict_reason = "Metrics remain consistent with baseline within acceptable operational tolerance."

    return {
        "benchmark_id": bm.id,
        "benchmark_name": bm.name,
        "baseline_batch_id": bm.batch_id,
        "comparison_batch_id": req.comparison_batch_id,
        "comparison_total_records": current["total_records"],
        "deltas": deltas,
        "overall_verdict": overall_verdict,
        "verdict_reason": verdict_reason,
        "triggered_at": datetime.now(timezone.utc),
    }


@app.delete("/api/benchmarks/{benchmark_id}")
def delete_golden_benchmark(
    benchmark_id: int,
    db: Session = Depends(database.get_db),
    _: bool = Depends(require_api_key),
):
    """Deletes a saved benchmark (the batch's evaluations are kept)."""
    bm = db.query(models.GoldenBenchmark).filter(models.GoldenBenchmark.id == benchmark_id).first()
    if not bm:
        raise HTTPException(status_code=404, detail="Benchmark not found.")
    bm_name = bm.name
    db.delete(bm)
    db.commit()
    logger.info(f"Deleted Golden Benchmark {benchmark_id} ('{bm_name}').")
    return {"status": "deleted", "id": benchmark_id, "name": bm_name}


# ==============================================================================
# Static frontend
#
# Mounted last so that "/" serves the built React app without shadowing any /api route.
# html=True serves index.html for "/".
# ==============================================================================

frontend_dist = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "frontend", "dist")
if os.path.exists(frontend_dist):
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
else:
    logger.warning(f"Frontend dist directory not found at {frontend_dist}. Please build the React app to serve it from FastAPI.")
