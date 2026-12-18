# Final Project Report: AI Response Validation System
**Developed as part of Infosys Springboard Internship 7.0 & Extended Post-Internship Enterprise Evolution**

---

## 1. Problem Statement
As Large Language Models (LLMs) are increasingly integrated into enterprise applications, ensuring the quality, accuracy, and reliability of their outputs has become a critical challenge. LLMs are prone to generating "hallucinations" (plausible but factually incorrect statements), omitting key information, or providing irrelevant responses. There is a pressing need for an automated, scalable validation framework capable of evaluating AI-generated responses against verified reference knowledge across multiple dimensions without relying solely on human review.

---

## 2. Objectives
The primary objective of this project was to design and implement an end-to-end "AI Response Validation System". Key objectives included:
- **Automated Evaluation:** Build a multi-agent system to automatically grade AI responses.
- **Source-Grounded Validation (RAG):** Integrate Retrieval-Augmented Generation (RAG) to ensure evaluations are grounded in verifiable facts.
- **Multi-Dimensional Scoring:** Evaluate responses based on four distinct dimensions: Accuracy, Relevance, Completeness, and Hallucination Detection.
- **Batch Processing:** Support bulk evaluation via CSV uploads without triggering API rate limits.
- **Analytics & Reporting:** Provide visual dashboards and structured PDF reports for quality monitoring over time.
- **Post-Internship Enterprise Evolution:** Elevate the system into an enterprise MLOps platform with multi-model provider support, an exact-match result cache, dynamic knowledge base management, automated regression benchmarking with signed webhooks, and invite-only sign-in for a self-hosted deployment.

---

## 3. System Architecture & Design
The system employs a modern, decoupled architecture:

### 3.1 Frontend (React + Vite)
- **Framework:** React 19, Vite 8, Lucide React (icons), Recharts (analytics), jsPDF (reports).
- **UI/UX:** A responsive, dark/light theme toggleable interface emphasizing modern glassmorphic design and clear data visualization.
- **Modules:** Invite-only Login Page, Single Evaluation Intake, Batch Processing with Quick Filters, History Tracker, Analytics Dashboard, Knowledge Base Explorer, and Benchmarks & CI Dashboard.

### 3.2 Backend (FastAPI + Python)
- **Framework:** FastAPI for high-performance async API endpoints.
- **Database:** SQLite with SQLAlchemy ORM for evaluation history, batch metadata, golden benchmarks, users and sessions.
- **Orchestration:** a `ThreadPoolExecutor` runs the four judges in parallel; each judge is a plain prompt sent through a small provider layer (no agent framework).
- **Security:** invite-only sign-in (scrypt passwords, hashed session tokens, optional Google OpenID Connect) on every API route, plus an optional constant-time `X-API-KEY` for scripts and CI.

### 3.3 Reference Knowledge Base (RAG Pipeline)
- **Ingestion:** Extracts text from uploaded documents (PDF, TXT, DOCX, MD).
- **Indexing:** a sentence-aware chunker packs whole sentences into chunks (up to 512 words, about 50 words of overlap), embedded with `all-MiniLM-L6-v2` (originally via `sentence-transformers`, now the ONNX build bundled with ChromaDB, so no PyTorch is needed).
- **Vector Store:** ChromaDB stores vector embeddings for retrieval.
- **Retrieval:** Semantic search retrieves the top-K most relevant document chunks to act as ground-truth context for the evaluation agents, bounded by collection size to prevent out-of-bounds indexing errors.

### 3.4 Multi-Agent Evaluation Orchestrator (MoE Pattern)
The evaluation engine utilizes a **Mixture of Experts (MoE) pattern**, deploying specialized AI judge agents:
1. **Accuracy Agent:** Compares the AI response strictly against the reference context (1–5 score).
2. **Relevance Agent:** Ensures the response directly answers the user's prompt without going off-topic (1–5 score).
3. **Completeness Agent:** Identifies addressed aspects and missing aspects when compared to context (1–5 score).
4. **Hallucination Detection Agent:** Breaks down responses into individual claims and cross-references each against verified context, flagging unsupported or contradictory statements (1–5 score, where 5 = zero hallucination).
5. **Verdict step:** Python code applies the weighted scoring model and veto rules to decide the verdict (PASS, NEEDS IMPROVEMENT or FAIL); a final LLM call only writes the summary paragraph.

---

## 4. Evaluation Methodology & Scoring Model
The system uses a weighted scoring model out of 100 points:
- **Accuracy:** 40%
- **Relevance:** 20%
- **Completeness:** 20%
- **Hallucination Detection:** 20%

$$\text{Final Score} = \left(\frac{\text{Accuracy}}{5} \times 40\right) + \left(\frac{\text{Relevance}}{5} \times 20\right) + \left(\frac{\text{Completeness}}{5} \times 20\right) + \left(\frac{\text{Hallucination}}{5} \times 20\right)$$

**Verdict Thresholds:**
- **PASS:** Final Score $\ge 80$ (with no severe hallucination or accuracy failure).
- **NEEDS IMPROVEMENT:** Final Score between $50$ and $79.9$.
- **FAIL:** Final Score $< 50$, OR Hallucination Score $\le 2$, OR Accuracy Score $\le 1$.

*Note: the weights can be changed at runtime from the Analytics tab (`/api/config/weights`); new evaluations use the saved weights. The rules live in `backend/core/scoring.py`, shared by the single and batch pipelines.*

---

## 5. Implementation & Testing
### 5.1 Predefined Demonstration Test Scenarios
The system was exercised with 7 ready-made test cases behind the frontend "Load Test Case" button (for example a correct answer about the capital of France, a common knuckle-cracking myth, an outdated "CEO of Apple" answer and an incomplete French Revolution answer). They cover:
- **Scenario A (Perfect Response):** accurate, complete answers score in the Pass range.
- **Scenario B (Dangerous Hallucination):** Responses containing plausible fabricated facts trigger the Hallucination Agent, immediately dropping the verdict to FAIL.
- **Scenario C (Subtle Contradiction):** Minor factual inversions are flagged and penalized.
- **Scenario D (Incomplete Response):** Answers omitting critical caveats are identified by the Completeness Judge.
- **Scenario E (Irrelevant / Off-Topic):** Responses failing to address the core prompt are penalized by the Relevance Judge.
- **Batch Evaluation:** CSVs of mixed-quality answers processed with one combined prompt per row and a 5-second pause between rows to respect the provider rate limit.

### 5.2 Performance & Scalability
- Evaluations run as background tasks, so the API answers immediately and the UI polls for the result.
- SQLite successfully handles thousands of evaluation records using `.yield_per(100)` streaming generators to eliminate memory bloat during CSV/JSON exports.

---

## 6. Pre-Submission Enhancements & Milestones 1–4 Recap
Prior to initial internship submission, the foundational milestones were delivered:
1. **Configurable Scoring Weights Engine:** Real-time sandbox to adjust penalty weights with global persistence.
2. **GitHub-Style Activity Calendar:** a year view of evaluations per day.
3. **Agent Confidence Badging:** a simple browser-side check identifying hedging language ("might", "perhaps") to tag evaluations with High, Medium, or Low confidence.
4. **Sentence Heatmap & Bidirectional Grounding:** Visualizing supported vs hallucinated claims with cross-textarea sentence illumination.
5. **Multi-Stage Docker Containerization:** Single-port (8005) deployment bundling Vite React and FastAPI for seamless cloud hosting on Render.com.

---

## 7. Post-Internship Engineering Evolution (Phases 1–6)

After the formal internship submission, a second round of work turned the prototype into a system that runs in production:

```mermaid
flowchart LR
    P1["Phase 1\nTest Suite & CI"] --> P2["Phase 2\nSHA-256 Cache"]
    P2 --> P3["Phase 3\nMulti-Provider LLM"]
    P3 --> P4["Phase 4\nKnowledge Base UI"]
    P4 --> P5["Phase 5\nRegression & Webhooks"]
    P5 --> P6["Phase 6\nSign-in & Self-Hosting"]
```

### 7.1 Phase 1: Automated Test Suite & CI
- **GitHub Actions ([`.github/workflows/ci.yml`](../.github/workflows/ci.yml)):** Ruff and pytest with coverage, ESLint and a production frontend build, and a Docker smoke build on every push and pull request.
- **Test fixtures ([`tests/conftest.py`](../tests/conftest.py)):** in-memory SQLite with each test rolled back afterwards, and a mocked LLM so tests are offline and repeatable.
- **94 automated tests** across the judges and verdict rules, API routes, cache, chunking, retrieval, providers, benchmarks, webhooks and sign-in.
- **Ruff:** pycodestyle, pyflakes, import sorting, pyupgrade, bugbear and simplify rules, with zero findings.

### 7.2 Phase 2: Exact-Match Cache
- **Input hashing ([`backend/core/cache.py`](../backend/core/cache.py)):** SHA-256 over the normalised question, answer, reference and source.
- **Instant replay:** a repeated input copies the earlier result into a new row without calling the LLM, saving API quota.
- **Analytics:** the cache hit rate is shown on the Analytics dashboard.

### 7.3 Phase 3: Model-Agnostic LLM Layer
- **Provider abstraction ([`backend/core/providers/`](../backend/core/providers/)):**
  - **Groq Cloud** (default): `openai/gpt-oss-120b`, temperature 0.1, JSON mode.
  - **Ollama:** local models for private or offline use.
  - **OpenAI:** OpenAI and compatible endpoints (vLLM, Together AI, LocalAI); needs the optional `openai` package.
- **Retries and fallback:** three attempts with exponential backoff, then one try on `LLM_FALLBACK_PROVIDER` if configured.
- **Provider status:** `GET /api/provider/status` reports the active provider and model.

### 7.4 Phase 4: Knowledge Base Management
- **Sentence-aware chunker ([`backend/kb/chunking.py`](../backend/kb/chunking.py)):** ingestion of PDF, DOCX, TXT and Markdown files with overlapping chunks.
- **Management routes:** status, document list, upload, semantic search and delete (`/api/kb/*`).
- **UI tab ([`frontend/src/KnowledgeBase.jsx`](../frontend/src/KnowledgeBase.jsx)):** drag-and-drop upload and a search playground showing each retrieved chunk's distance and similarity score.

### 7.5 Phase 5: Regression Benchmarking & Webhooks
- **Signed webhooks ([`backend/core/webhook.py`](../backend/core/webhook.py)):** `POST /api/evaluate/batch` accepts `callback_url` and `webhook_secret`; on completion a summary is POSTed with `X-ARVS-Signature: sha256=<hex>`. Only the secret's SHA-256 is stored.
- **Golden benchmarks:** `POST /api/benchmarks` saves a batch's averages as a baseline; `POST /api/benchmarks/{id}/compare` compares a newer batch.
- **Verdict:** `REGRESSION_DETECTED` if the pass rate drops ≥ 5 points, the average score drops ≥ 5, or the average hallucination score drops ≥ 0.5; `IMPROVED` if the pass rate rises ≥ 2 points and the average score rises ≥ 1; otherwise `STABLE`.
- **API key:** optional constant-time `X-API-KEY` for scripts and CI.
- **Benchmarks tab ([`frontend/src/Benchmarks.jsx`](../frontend/src/Benchmarks.jsx)):** baseline catalog, comparison runner and colour-coded deltas.

### 7.6 Phase 6: Invite-Only Sign-in & Self-Hosted Production
- **Login page and sessions ([`backend/api/auth_routes.py`](../backend/api/auth_routes.py), [`backend/api/security.py`](../backend/api/security.py)):** email/password sign-in with scrypt hashing, a 15-minute lockout after five wrong passwords, HttpOnly session cookies stored only as hashes, and optional Google OpenID Connect with PKCE. There is no public sign-up; accounts are managed with `python -m backend.manage_users`.
- **Hardened deployment:** the Docker container runs as non-root with a read-only filesystem, no capabilities and resource limits, bound to `127.0.0.1` behind nginx (rate limits, LAN-only API docs), reached through WireGuard edge servers, with daily online backups of the data volume.

---

## 8. Results from the Running System

At the time of writing, the production database held 145 completed evaluations (26 single, 119 from 17 batches, 1 answered from the cache) recorded between September and December 2026. Their verdicts were 26 Pass, 35 Needs Improvement and 84 Fail. Many test inputs were deliberately flawed answers, so the high Fail share reflects the test data rather than the judges being harsh.

---

## 9. Verification & Quality Summary

| Quality Dimension | Check | Result |
| :--- | :--- | :---: |
| **Unit & integration tests** | Offline pytest suite (LLM mocked) | **94 / 94 passed** |
| **Python code quality** | Ruff (E, F, W, I, UP, B, SIM) | **0 findings** |
| **Frontend code quality** | ESLint flat config, production build | **0 errors** (8 hook-rule warnings) |
| **Regression gating** | Benchmark comparison thresholds | **Covered by tests** |
| **Webhook security** | HMAC-SHA256 signature | **Covered by tests** |
| **Sign-in** | Invite-only login, lockout, sessions, Google flow | **Covered by tests** |
| **Container** | Multi-stage Docker image, health check on port 8005 | **Built in CI** |

Known limitations (for example the three different "pass" thresholds and LLM failures being saved as Fail verdicts) are listed in [architecture.md](architecture.md#known-limitations).

---

## 10. Conclusion
The **AI Response Validation System** met all academic and functional milestones set by the **Infosys Springboard Internship 7.0**. Post-internship work added testing, caching, provider independence, knowledge-base management, regression benchmarking and a secured self-hosted deployment, so the system can serve as an automated quality check for LLM answers.

---
*Report Documented by Mohammed Hassan — AI Response Validation System Project.*
