"""Single-evaluation pipeline, run as a background task after POST /api/evaluate.

Steps:
  1. Choose the grounding context for the judges.
  2. Run the four judges in parallel threads (each is one LLM call).
  3. Combine them with the verdict step (scoring in Python + one LLM call for the summary).
  4. Save the result and mark the row "completed" (or "failed" if something raised).
"""
import concurrent.futures
import json

from backend.api import models
from backend.core import agents
from backend.core.config import logger


def process_evaluation_task(evaluation_id: int) -> None:
    """Evaluates one pending EvaluationRecord and stores the result on it.

    Runs after the HTTP response has been sent, so it opens its own database session
    (the request's session is already closed).
    """
    from backend.api.database import SessionLocal  # imported here so tests can patch it

    db = SessionLocal()
    try:
        record = db.query(models.EvaluationRecord).filter(models.EvaluationRecord.id == evaluation_id).first()
        if not record:
            logger.error(f"EvaluationRecord {evaluation_id} not found.")
            return

        logger.info(f"Orchestrator started for evaluation {evaluation_id}")

        # 1. Context. A user-supplied source document is used as is. With neither a source
        #    nor a reference answer, the knowledge base is searched for the question.
        context = ""
        if record.source_document:
            context += f"\nUser Provided Source: {record.source_document}"
        elif not record.reference_answer:
            try:
                from backend.kb.retrieve import retrieve_context
                rag_context = retrieve_context(record.question)
                context += f"\nRetrieved Knowledge Base Context:\n{rag_context}"
            except Exception as e:
                logger.warning(f"Knowledge base retrieval skipped: {e}")

        # Accuracy and hallucination are checked against the reference answer when one is
        # given (it takes priority over a source document), otherwise against `context`.
        full_context = record.reference_answer or context

        # 2. The four judges run in parallel. Each call mostly waits on the network, and
        #    Python releases the GIL while waiting, so threads overlap well here.
        logger.info(f"Evaluation {evaluation_id}: Dispatching to Relevance, Accuracy, Completeness, and Hallucination agents...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            future_rel = executor.submit(agents.evaluate_relevance, record.question, record.ai_response)
            future_acc = executor.submit(agents.evaluate_accuracy, record.question, record.ai_response, full_context)
            future_com = executor.submit(
                agents.evaluate_completeness, record.question, record.ai_response, record.reference_answer, context
            )
            future_hal = executor.submit(agents.detect_hallucination, record.ai_response, full_context)

            rel_res = future_rel.result()
            acc_res = future_acc.result()
            com_res = future_com.result()
            hal_res = future_hal.result()

        # 3. Verdict: weighted score and Pass/Fail rules in Python, summary text from the LLM.
        logger.info(f"Evaluation {evaluation_id}: Generating final Verdict...")
        final_verdict = agents.generate_verdict(
            record.question, record.ai_response, rel_res, acc_res, com_res, hal_res
        )

        # 4. Save. The whole result is kept as JSON; the scores also get their own columns
        #    so the analytics endpoints can aggregate them in SQL.
        if not record.input_hash:  # rows created before caching existed
            from backend.core.cache import compute_input_hash
            record.input_hash = compute_input_hash(
                record.question, record.ai_response, record.reference_answer, record.source_document
            )
        record.is_cached = False
        record.status = "completed"
        record.result_json = json.dumps(final_verdict)
        record.final_score = final_verdict.get("final_score")

        breakdown = final_verdict.get("breakdown", {})
        record.score_relevance = breakdown.get("relevance", {}).get("score")
        record.score_accuracy = breakdown.get("accuracy", {}).get("score")
        record.score_completeness = breakdown.get("completeness", {}).get("score")
        record.score_hallucination = breakdown.get("hallucination", {}).get("score")

        db.commit()
        logger.info(f"Evaluation {evaluation_id} completed successfully. Score: {final_verdict.get('final_score')}")

    except Exception as e:
        logger.error(f"Error processing evaluation {evaluation_id}: {e}")
        record = db.query(models.EvaluationRecord).filter(models.EvaluationRecord.id == evaluation_id).first()
        if record:
            record.status = "failed"
            record.result_json = json.dumps({"error": str(e)})
            db.commit()
    finally:
        db.close()
