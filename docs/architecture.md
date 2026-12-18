# System Architecture: AI Response Validation System

> **Document Type:** System Architecture & Technical Design
> **Project:** Infosys Springboard Internship 7.0, extended after the internship
> **Status:** Running in production (self-hosted Docker behind nginx, invite-only sign-in)
> **Last updated:** December 2026

---

## 1. High-Level Architecture

The browser talks to one FastAPI process, which serves both the API and the built React app. Single evaluations run four LLM judges in parallel in a background task; Python code turns their scores into a final score and verdict. A SHA-256 cache answers repeated inputs without calling the LLM, and ChromaDB supplies context when no reference answer or source document is given.

```mermaid
flowchart TD
    subgraph UI["1. Frontend (React 19 + Vite 8)"]
        UI_Login["Invite-only Login Page"]
        UI_Single["Single Evaluation"]
        UI_Batch["Batch Evaluation (CSV)"]
        UI_Heatmap["Sentence-Level Heatmap"]
        UI_KB["Knowledge Base Manager"]
        UI_Bench["Benchmarks & Regression"]
        UI_Analytics["Analytics & Activity Calendar"]
    end

    subgraph API["2. API Layer (FastAPI)"]
        AuthGuard["Sign-in Guard (session cookie, or X-API-KEY for scripts)"]
        StaticMount["Static File Server (port 8005)"]
        Routers["REST Routes"]
    end

    subgraph Caching["3. Exact-Match Cache"]
        Hasher["SHA-256 of normalised inputs"]
        CacheLookup{"Completed row with same hash?"}
        CacheClone["Copy earlier result (no LLM call)"]
    end

    subgraph Engine["4. Evaluation Engine"]
        Orchestrator["Orchestrator (ThreadPoolExecutor, 4 workers)"]
        Judge_Acc["Accuracy Judge (40%)"]
        Judge_Rel["Relevance Judge (20%)"]
        Judge_Comp["Completeness Judge (20%)"]
        Judge_Hal["Hallucination Judge (20%)"]
        VerdictEngine["Score + veto rules (Python) and LLM summary"]
    end

    subgraph LLM_Layer["5. LLM Provider Layer"]
        ProviderFactory["Provider Factory (retries + fallback)"]
        GroqProvider["Groq Cloud (default openai/gpt-oss-120b)"]
        OllamaProvider["Local Ollama"]
        OpenAIProvider["OpenAI-compatible APIs"]
    end

    subgraph RAG_Layer["6. Knowledge Base (ChromaDB)"]
        Chunker["Sentence-aware chunker (words, with overlap)"]
        Embedder["all-MiniLM-L6-v2 (ONNX, 384-dim)"]
        VectorDB[("ChromaDB collection knowledge_base")]
        Retriever["Top-3 retriever"]
    end

    subgraph Persistence["7. SQLite"]
        EvalTable[("evaluations")]
        BenchTable[("golden_benchmarks")]
        UserTables[("users, user_sessions")]
    end

    subgraph CI_CD["8. Regression & Webhooks"]
        WebhookSigner["HMAC-SHA256 batch webhook"]
        DeltaEngine["Benchmark comparison"]
    end

    UI --> AuthGuard --> Routers
    AuthGuard --> UserTables
    Routers --> Hasher --> CacheLookup
    CacheLookup -- "hit" --> CacheClone --> EvalTable
    CacheLookup -- "miss" --> Orchestrator

    Orchestrator --> Retriever --> VectorDB
    Orchestrator --> Judge_Acc & Judge_Rel & Judge_Comp & Judge_Hal
    Judge_Acc & Judge_Rel & Judge_Comp & Judge_Hal --> ProviderFactory
    ProviderFactory --> GroqProvider & OllamaProvider & OpenAIProvider
    Judge_Acc & Judge_Rel & Judge_Comp & Judge_Hal --> VerdictEngine
    VerdictEngine --> EvalTable

    Routers --> Chunker --> Embedder --> VectorDB
    Routers --> DeltaEngine --> BenchTable & EvalTable
    Routers --> WebhookSigner
```

---

## 2. Code Map

| Path | What it does |
| :--- | :--- |
| `backend/api/main.py` | Every HTTP route except sign-in, grouped into commented sections |
| `backend/api/auth_routes.py` | Sign-in routes: password, Google OpenID Connect, session status, sign-out |
| `backend/api/security.py` | scrypt password hashing, sessions, and the app-wide sign-in guard |
| `backend/api/auth.py` | Optional `X-API-KEY` check for batch and benchmark routes |
| `backend/api/models.py`, `database.py` | SQLAlchemy tables and the SQLite engine |
| `backend/api/*schemas.py` | Pydantic request/response bodies |
| `backend/manage_users.py` | CLI to invite, disable and remove users |
| `backend/core/orchestrator.py` | Single evaluation pipeline (context, 4 judges in parallel, verdict, save) |
| `backend/core/batch_orchestrator.py` | One combined "master prompt" per batch row |
| `backend/core/scoring.py` | Final-score formula, thresholds and veto rules (shared by both pipelines) |
| `backend/core/agents/` | The four judges, the verdict step and the shared LLM-call helper |
| `backend/core/providers/` | Groq, Ollama and OpenAI providers behind one interface |
| `backend/core/cache.py` | Input normalisation, hashing and cache lookup |
| `backend/core/webhook.py` | Batch summary payload and HMAC-signed delivery |
| `backend/core/config.py`, `config_weights.py` | Settings from the environment; editable judge weights |
| `backend/kb/` | Chunking, embeddings/ChromaDB access, retrieval and demo-data ingestion |
| `frontend/src/` | React app: `AuthGate` → `LoginPage` or `App` (tabs) |
| `scripts/` | Old-database migrations, demo knowledge-base setup, live judge check, backups |
| `tests/` | 94 pytest tests (in-memory SQLite, LLM mocked) |

---

## 3. Core Subsystems

### 3.1 Frontend (React 19 + Vite 8)
- **Stack:** React 19, Vite 8, plain CSS, Lucide icons, Recharts, jsPDF.
- **AuthGate:** asks `/api/auth/session` who is signed in and shows `LoginPage` or the app; any 401 response returns the user to the login page.
- **New Evaluation tab:** form with drag-and-drop file text extraction, 7 demo test cases, live results (polled every 3 s) and the sentence heatmap.
- **Batch Process tab:** CSV upload with optional webhook URL and secret, progress polled every 5 s, risk filters (`⚠️ Hallucinations Only`, `❌ Failed Only`, `✅ Passed Only`) and an expandable row inspector.
- **Knowledge Base tab:** document upload, document list with delete, and a semantic search playground.
- **Benchmarks tab:** save a batch as a golden benchmark and compare a newer batch with it.
- **Analytics tab:** totals, radar chart, score over time, a year activity calendar, cache statistics and the judge weights editor.

### 3.2 API Layer (FastAPI)
- **One port:** in Docker, FastAPI mounts the built React app at `/`, so the UI and API share port **8005** and the same origin.
- **Sign-in guard ([`backend/api/security.py`](../backend/api/security.py)):** registered as an app-wide dependency. Every `/api/*` route needs a valid session cookie (or a valid `X-API-KEY`), except `/api/health` and `/api/auth/*`. Requests that change data must also come from the same origin.
- **API key ([`backend/api/auth.py`](../backend/api/auth.py)):** when `ARVS_API_KEY` is set, batch and benchmark routes also require a matching `X-API-KEY` header (compared with `hmac.compare_digest`).

### 3.3 Exact-Match Cache ([`backend/core/cache.py`](../backend/core/cache.py))
- **Normalisation:** trim, collapse internal whitespace, lower-case.
- **Hash:** SHA-256 over the four normalised fields joined by the `\x1f` separator, so field boundaries can't be confused:
  $$\text{hash} = \text{SHA256}(\text{norm}(Q) \,\|\, \text{norm}(A) \,\|\, \text{norm}(R) \,\|\, \text{norm}(C))$$
- **Replay:** a hit copies the earlier completed result into a new row with `is_cached = true`; no LLM call is made.
- **Analytics:** the cache hit rate is reported by `/api/evaluations/analytics`.

### 3.4 Evaluation Engine
- **Context priority ([`backend/core/orchestrator.py`](../backend/core/orchestrator.py)):** reference answer, else source document, else the top 3 knowledge-base chunks.
- **Parallel judges:** Relevance, Accuracy, Completeness and Hallucination run at the same time in a `ThreadPoolExecutor(max_workers=4)`. Each returns a 1–5 score and reasoning as JSON.
- **Hallucination judge:** lists flagged claims; its score is 5 when there is *no* hallucination.
- **Verdict ([`backend/core/agents/verdict.py`](../backend/core/agents/verdict.py), [`backend/core/scoring.py`](../backend/core/scoring.py)):**
  - Final score = Σ (score / 5) × weight, with default weights accuracy 40, relevance 20, completeness 20, hallucination 20.
  - **Fail** if hallucination ≤ 2 or accuracy ≤ 1 (veto), or final score < 50; **Pass** if ≥ 80; otherwise **Needs Improvement**.
  - A fifth LLM call writes the summary paragraph; the numbers are computed in Python.
- **Batch pipeline ([`backend/core/batch_orchestrator.py`](../backend/core/batch_orchestrator.py)):** one combined prompt per row returns all four scores, then the same scoring rules apply. Rows run one at a time with a 5-second pause after each uncached row, for the provider's rate limit.

### 3.5 LLM Provider Layer ([`backend/core/providers/`](../backend/core/providers/))
- **Base provider:** one `complete_json(system, user)` interface, with JSON extraction that tolerates Markdown code fences.
- **Groq (default):** `openai/gpt-oss-120b` (set with `GROQ_MODEL`), temperature 0.1, JSON mode.
- **Ollama:** local models over Ollama's HTTP API.
- **OpenAI:** OpenAI or compatible endpoints (vLLM, Together AI, LocalAI). Requires `pip install openai`, which is not in the default requirements.
- **Retries and fallback ([`backend/core/agents/utils.py`](../backend/core/agents/utils.py)):** 3 attempts with 1 s and 2 s waits, then one try on `LLM_FALLBACK_PROVIDER` if set. If everything fails, the judge returns a default score with the error as its reasoning (see Known Limitations).

### 3.6 Knowledge Base (ChromaDB)
- **Chunking ([`backend/kb/chunking.py`](../backend/kb/chunking.py)):** whole sentences are packed into chunks of up to 512 *words*; trailing whole sentences totalling up to 50 words are repeated at the start of the next chunk.
- **Embeddings ([`backend/kb/vector_store.py`](../backend/kb/vector_store.py)):** `all-MiniLM-L6-v2` through ChromaDB's bundled ONNX runtime (no PyTorch), 384 dimensions, unit length. The model is baked into the Docker image.
- **Distance:** the collection uses Chroma's default squared L2 distance. For unit vectors this ranks results the same as cosine similarity (L2² = 2 − 2·cos).
- **Retrieval ([`backend/kb/retrieve.py`](../backend/kb/retrieve.py)):** top 3 chunks, with `n_results = min(top_k, collection size)`.
- **Demo data:** [`scripts/setup_kb.py`](../scripts/setup_kb.py) loads 100 SQuAD and 100 TruthfulQA entries (needs `pip install datasets`).

### 3.7 Regression Benchmarks & Webhooks
- **Webhook ([`backend/core/webhook.py`](../backend/core/webhook.py)):** when a batch with a `callback_url` finishes, a summary is POSTed once, signed as `X-ARVS-Signature: sha256=<HMAC of the body>` when a secret was given. Only the secret's SHA-256 is stored.
- **Golden benchmarks:** a benchmark stores a batch's averages and pass rate (rows with final score ≥ 70).
- **Comparison:** per-metric deltas with a trend label, and an overall verdict:
  - `REGRESSION_DETECTED`: pass rate down ≥ 5 points, or average score down ≥ 5, or average hallucination score down ≥ 0.5
  - `IMPROVED`: pass rate up ≥ 2 points and average score up ≥ 1
  - `STABLE`: anything else

### 3.8 Sign-in
- **Invite-only:** users exist only if added with `python -m backend.manage_users add …`; there is no sign-up route.
- **Passwords:** scrypt (standard library), at least 12 characters. Five wrong passwords lock the account for 15 minutes, and nginx rate-limits the login route.
- **Sessions:** a random token in an HttpOnly, Secure, SameSite=Lax cookie, valid for 7 days (`ARVS_SESSION_DAYS`); the database stores only its SHA-256.
- **Google (optional):** OpenID Connect with PKCE. A Google account gets in only if its verified email is already invited.

---

## 4. Database Schema

```text
┌──────────────────────────────────────────┐   ┌─────────────────────────────────────────┐
│               evaluations                │   │            golden_benchmarks            │
├──────────────────────────────────────────┤   ├─────────────────────────────────────────┤
│ id (INTEGER, PK)                         │   │ id (INTEGER, PK)                        │
│ question, ai_response (TEXT)             │   │ name (VARCHAR, index; unique via API)   │
│ reference_answer, source_document (TEXT) │   │ description (TEXT, nullable)            │
│ status (VARCHAR, index)                  │   │ batch_id (VARCHAR, index)               │
│ result_json (TEXT: the full verdict)     │   │ total_records (INTEGER)                 │
│ input_hash (VARCHAR(64), index)          │   │ avg_final_score, pass_rate (FLOAT)      │
│ is_cached (BOOLEAN)                      │   │ avg_accuracy, avg_relevance (FLOAT)     │
│ batch_id (VARCHAR, index, nullable)      │   │ avg_completeness, avg_hallucination     │
│ batch_webhook_url (VARCHAR, nullable)    │   │ created_at (DATETIME, index)            │
│ batch_webhook_secret_hash (VARCHAR(64))  │   └─────────────────────────────────────────┘
│ final_score (FLOAT, 0–100)               │
│ score_relevance/accuracy/completeness/   │   ┌─────────────────────────────────────────┐
│   hallucination (FLOAT, 1–5)             │   │ users                                   │
│ created_at (DATETIME, index), updated_at │   │ id, email (unique), name, password_hash,│
└──────────────────────────────────────────┘   │ google_sub, is_active, failed_logins,   │
                                               │ locked_until, last_login_at, created_at │
┌──────────────────────────────────────────┐   └─────────────────────────────────────────┘
│ user_sessions                            │
│ id, token_hash (unique), user_id (FK),   │
│ created_at, expires_at (index),          │
│ user_agent                               │
└──────────────────────────────────────────┘
```

The verdict text lives inside `result_json`; the score columns are copied out so analytics can average them in SQL. Tables are created at startup; `scripts/migrate_*.py` only upgrade databases from older versions.

---

## 5. REST API Reference

With sign-in on, every route needs a signed-in session unless marked *public*. *key* = also needs `X-API-KEY` when `ARVS_API_KEY` is set.

| Category | Method | Path | Description | Extra |
| :--- | :--- | :--- | :--- | :---: |
| **Sign-in** | `GET` | `/api/auth/session` | Current user, and whether Google sign-in is available | public |
| | `POST` | `/api/auth/login` | Email + password sign-in | public |
| | `POST` | `/api/auth/logout` | Sign out | public |
| | `GET` | `/api/auth/google/start`, `/api/auth/google/callback` | Google sign-in | public |
| **Evaluations** | `POST` | `/api/evaluate` | Queue a single evaluation (cache-aware) | |
| | `GET` | `/api/results/{id}` | One evaluation and its result | |
| | `POST` | `/api/evaluate/batch` | Upload a CSV for background evaluation | key |
| | `GET` | `/api/batch/{batch_id}` | Batch progress and rows | |
| **History & analytics** | `GET` | `/api/evaluations/history` | Paginated history with KPI totals (alias `/api/history`) | |
| | `GET` | `/api/evaluations/analytics` | Averages, radar, time series, activity, cache stats (alias `/api/analytics`) | |
| | `GET` | `/api/evaluations/export` | Stream all rows as CSV or JSON | |
| | `POST` | `/api/extract-text` | Text from an uploaded PDF, DOCX, TXT or MD file | |
| | `GET` | `/api/config/weights` | Current judge weights | |
| | `POST` | `/api/config/weights` | Replace the judge weights (LAN-only via nginx) | |
| **Knowledge base** | `GET` | `/api/kb/status` | Availability and counts (503 if ChromaDB is missing) | |
| | `GET` | `/api/kb/documents` | Stored documents | |
| | `POST` | `/api/kb/upload` | Chunk, embed and store a file | |
| | `POST` | `/api/kb/search` | Semantic search (distance + 0–100 similarity) | |
| | `DELETE` | `/api/kb/documents/{id}` | Delete a document's chunks (alias `/api/kb/{id}`) | |
| **Benchmarks** | `POST` | `/api/benchmarks` | Save a batch as a golden benchmark | key |
| | `GET` | `/api/benchmarks` | List benchmarks | key |
| | `GET` | `/api/benchmarks/{id}` | One benchmark | key |
| | `POST` | `/api/benchmarks/{id}/compare` | Compare a batch with a benchmark | key |
| | `DELETE` | `/api/benchmarks/{id}` | Delete a benchmark | key |
| **Status** | `GET` | `/api/provider/status` | Active provider and model (no call to the provider) | |
| | `GET` | `/api/health` | Health, version, provider (Docker health check) | public |

---

## 6. Deployment

### 6.1 Docker Image

```text
┌──────────────────────────────────────────────────────────────┐
│                  Multi-Stage Docker Build                    │
├──────────────────────────────────────────────────────────────┤
│ Stage 1: Frontend (node:22-alpine)                           │
│   └── npm ci && npm run build  ->  frontend/dist             │
├──────────────────────────────────────────────────────────────┤
│ Stage 2: Python builder (python:3.12-slim, compilers here)   │
│   ├── pip install requirements.txt + requirements-kb.txt     │
│   └── Bake the ONNX all-MiniLM-L6-v2 model into /opt/models  │
├──────────────────────────────────────────────────────────────┤
│ Stage 3: Runtime (python:3.12-slim, no compilers)            │
│   ├── Copy the venv, the model, backend/, scripts/, dist/    │
│   ├── Non-root user (uid 1000), healthcheck on /api/health   │
│   └── CMD: uvicorn backend.api.main:app --port ${PORT:-8005} │
└──────────────────────────────────────────────────────────────┘
```
- **One port (8005):** FastAPI serves the API and the built React app, so the reverse proxy has a single upstream.
- **Offline and read-only at runtime:** the embedding model is baked in, the root filesystem is read-only, and all writable state lives in the `ai-validation-data` volume (`/app/data`).
- **`PORT` variable:** honoured for container platforms such as Render.

### 6.2 Production (Docker behind host nginx)

```text
Client ──HTTPS──▶ Public DNS ──▶ WireGuard edge servers (outside)
                    │
                    ▼ HTTPS over the WireGuard tunnel (shared self-signed cert)
              Host nginx :443 (per-IP rate limits on LLM routes and sign-in, LAN-only docs
                    │      and weights editing, X-Forwarded-For overwritten, 50M uploads,
                    │      300s timeouts)
                    ▼ HTTP 127.0.0.1:8005
              Docker container ai-validation (non-root, read-only root fs, init,
                    │                         2 CPU / 2 GB memory / 256 pids)
                    └──▶ Volume ai-validation-data: evaluations.db, chroma_db/, weights.json
```

- **Site config:** [`deploy/nginx/ai-validation.alphalabs.nurexia.co.conf`](../deploy/nginx/ai-validation.alphalabs.nurexia.co.conf). The real client IP is taken from `X-Forwarded-For` only when the request comes from one of the WireGuard edge peers (shared `snippets/alphalabs-edges.conf` on the host); the config header notes the Cloudflare Tunnel alternative.
- **Sign-in:** handled by the app itself (section 3.8); nginx adds no password prompt of its own.
- **Trusted proxy:** uvicorn trusts `X-Forwarded-*` headers only from the compose network gateway (`FORWARDED_ALLOW_IPS=172.30.5.1`).
- **Backups:** [`scripts/backup_data.sh`](../scripts/backup_data.sh) runs daily from a systemd user timer: online SQLite backup of the volume, integrity check, 7-day retention.

---

## Known Limitations

These are documented rather than fixed; each is a deliberate scope decision or a candidate for future work.

**Scoring**
- **Three different "pass" thresholds.** A verdict is Pass at a final score ≥ 80, but the benchmark pass rate and the webhook's `pass_count` both count rows with a final score ≥ 70.
- **LLM judges are not perfectly repeatable.** Temperature 0.1 keeps scores stable but not identical between runs; the verdict maths itself is deterministic.
- **Weights are not validated.** `POST /api/config/weights` stores whatever it is given; weights that don't sum to 100 change the score scale while the 50/80 thresholds stay fixed. Saved weights apply to new evaluations only.

**Failures**
- **Provider failures look like real verdicts.** If every retry (and the fallback) fails, the judges return default scores (0, or 5 for hallucination) with the error as reasoning, and the row is saved as `completed` with a Fail verdict instead of `failed`.
- **Background work is in-process.** Evaluations use FastAPI `BackgroundTasks`, which are not persisted; a restart mid-evaluation leaves the row `pending` forever. Batch rows run one at a time with a fixed 5-second pause instead of a real rate limiter.
- **Webhooks are sent once.** There is no retry, and the URL is not checked against private addresses beyond requiring `http://` or `https://`.

**Retrieval**
- **256-token truncation.** The embedding model reads only the first 256 tokens of a text, while chunks can be up to 512 words, so long chunks are matched on their beginning only.
- **Demo knowledge base is narrow.** The 100 SQuAD entries come from only 21 distinct paragraphs (all about the University of Notre Dame), and each paragraph is stored once per question.
- **Search score is not cosine similarity.** `/api/kb/search` shows `max(0, 1 − L2²) × 100`, which for unit vectors equals `max(0, 2·cos − 1) × 100`.
- **Uploads block the event loop.** Parsing and embedding run inside an `async` route, so a large upload holds up other requests until it finishes.

**Other**
- **History and analytics group rows in Python.** Fine for thousands of rows, not for millions.
- **Optional packages.** `datasets` (demo KB setup) and `openai` (OpenAI provider) are not in any requirements file.
- **Frontend lint warnings.** ESLint reports 8 warnings from the React Compiler hook rules (data fetching in `useEffect`); they are kept as warnings, not errors.
