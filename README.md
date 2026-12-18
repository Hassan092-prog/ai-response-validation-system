# AI Response Validation System with Hallucination Detection Assistance

<div align="center">

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Render.com-46E3B7?style=for-the-badge&logo=render&logoColor=white)](https://ai-response-validation-system-ez6e.onrender.com/)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-19-61DAFB?style=for-the-badge&logo=react&logoColor=black)](https://react.dev/)
[![Pytest](https://img.shields.io/badge/Pytest-94%20Passed-brightgreen?style=for-the-badge&logo=pytest&logoColor=white)](https://docs.pytest.org/)
[![Ruff](https://img.shields.io/badge/Ruff-0%20Errors-success?style=for-the-badge&logo=ruff&logoColor=white)](https://docs.astral.sh/ruff/)
[![Docker](https://img.shields.io/badge/Docker-Multi--Stage-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://www.docker.com/)
[![License](https://img.shields.io/badge/License-MIT-blue?style=for-the-badge)](LICENSE)

**An enterprise-grade, model-agnostic LLM evaluation and hallucination detection platform.**  
*Originally developed as the Capstone Project for **Infosys Springboard Internship 7.0**, and subsequently engineered into a full-scale automated CI/CD regression benchmarking and MLOps validation suite.*
<br>
<a href="https://www.youtube.com/watch?v=h2YFQoDnc7U"><img src="docs/demo.gif" alt="Validation AI demo: four AI judges catch a hallucinated claim and flag it at sentence level" width="800"></a>

<b>▶ Full demo video: <a href="https://www.youtube.com/watch?v=h2YFQoDnc7U">youtu.be/h2YFQoDnc7U</a></b>
</div>

---

## 🌟 Overview

The **AI Response Validation System** scores an AI-generated answer the way a careful reviewer would. Four LLM "judges" each check one thing (relevance, factual accuracy, completeness and hallucination), each giving a 1–5 score with reasoning. Python code then combines those scores into a 0–100 score and a verdict of **Pass**, **Needs Improvement** or **Fail**. Answers are checked against a reference answer, a source document or a built-in knowledge base, in that order of preference.

```mermaid
flowchart TD
    subgraph Client["Frontend (React 19 + Vite 8)"]
        UI_Login["Invite-only Login Page"]
        UI_Input["Single Evaluation Form"]
        UI_Batch["Batch Processing (CSV)"]
        UI_KB["Knowledge Base Manager"]
        UI_Bench["Benchmarks & Regression"]
        UI_Heatmap["Sentence-Level Heatmap"]
    end

    subgraph Gateway["API Layer (FastAPI)"]
        Auth["Session Sign-in Guard (+ optional X-API-KEY)"]
        Router["REST Routes"]
        Cache["SHA-256 Exact-Match Cache"]
    end

    subgraph Engine["Evaluation Engine"]
        Orchestrator["Orchestrator (4 judges in parallel)"]
        Judge_Rel["Relevance Judge (20%)"]
        Judge_Acc["Accuracy Judge (40%)"]
        Judge_Comp["Completeness Judge (20%)"]
        Judge_Hal["Hallucination Judge (20%)"]
        Verdict["Weighted Score + Veto Rules (Python)"]
    end

    subgraph Providers["LLM Provider Layer"]
        Factory["Provider Factory + Fallback"]
        Groq["Groq Cloud (default: openai/gpt-oss-120b)"]
        Ollama["Local Ollama"]
        OpenAI["OpenAI-compatible APIs"]
    end

    subgraph Storage["Persistence & Vectors"]
        DB[(SQLite / SQLAlchemy)]
        Chroma[(ChromaDB + MiniLM ONNX embeddings)]
    end

    subgraph CI["Regression & Webhooks"]
        HMAC["HMAC-SHA256 Signed Batch Webhook"]
        Delta["Golden Benchmark Comparison"]
    end

    Client --> Auth --> Router
    Router --> Cache
    Cache -- miss --> Orchestrator
    Cache -- hit --> Router
    Orchestrator --> Chroma
    Orchestrator --> Judge_Rel & Judge_Acc & Judge_Comp & Judge_Hal
    Judge_Rel & Judge_Acc & Judge_Comp & Judge_Hal --> Factory
    Factory --> Groq & Ollama & OpenAI
    Judge_Rel & Judge_Acc & Judge_Comp & Judge_Hal --> Verdict
    Verdict --> DB
    Router --> Chroma
    DB --> Delta
    DB --> HMAC
```

### How a verdict is decided

| Step | Rule (see [`backend/core/scoring.py`](backend/core/scoring.py)) |
| :--- | :--- |
| Final score | `(relevance/5)·20 + (accuracy/5)·40 + (completeness/5)·20 + (hallucination/5)·20` with the default weights (editable in the Analytics tab). A hallucination score of 5 means *no* hallucination. |
| **Fail** | Hallucination score ≤ 2, or accuracy score ≤ 1 (veto rules, whatever the total), or final score < 50 |
| **Pass** | Final score ≥ 80 |
| **Needs Improvement** | Anything in between |

A fifth LLM call writes the one-paragraph summary shown with the verdict. The numbers themselves are computed in Python, so the same judge scores always give the same verdict.

---

## 🚀 The Two Phases of the Project

```
┌────────────────────────────────────────────────────────┐
│     EPOCH 1: INFOSYS SPRINGBOARD INTERNSHIP 7.0        │
│   Milestones 1–4: Core Foundation & Evaluation Engine  │
└──────────────────────────┬─────────────────────────────┘
                           │
                           ▼
┌────────────────────────────────────────────────────────┐
│          EPOCH 2: POST-INTERNSHIP EVOLUTION            │
│   Phases 1–6: Testing, Caching, Multi-LLM, Knowledge   │
│   Base, Regression Webhooks, Sign-in & Self-Hosting    │
└────────────────────────────────────────────────────────┘
```

---

## 🏆 Part I: Core Internship Deliverables (Milestones 1–4)

* **Milestone 1 — Research & RAG Scaffolding:** Architecture design, evaluation intake form, benchmark dataset ingestion (`TruthfulQA` & `SQuAD`), chunking, `all-MiniLM-L6-v2` embeddings (first with `sentence-transformers`, now the ONNX build bundled with ChromaDB) and ChromaDB vector indexing.
* **Milestone 2 — Multi-Agent Evaluation Judges:** Three independent judges (Relevance, Accuracy, Hallucination) running concurrently in a thread pool.
* **Milestone 3 — Weighted Verdicts & Batch Pipeline:** Added the Completeness judge and the weighted scoring model (Accuracy 40%, Relevance 20%, Completeness 20%, Hallucination 20%). Batch rows use one combined "master prompt" per row instead of five calls, with a 5-second pause between rows to stay within the LLM provider's free-tier rate limit.
* **Milestone 4 — Dashboards, PDF Reports & Packaging:** Recharts analytics dashboards, PDF validation reports generated in the browser with `jsPDF`, 7 ready-made demo test cases, and a multi-stage Docker image serving the UI and API on one port.

---

## ⚡ Part II: Post-Internship Engineering (Phases 1–6)

### ⚙️ Phase 1: Automated Tests & CI
- **GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)):** Ruff and pytest (with coverage) for the backend, ESLint and a production build for the frontend, and a Docker smoke build, on every push and PR.
- **Test suite ([`tests/`](tests/)):** **94 pytest tests** covering the API routes, judges and verdict rules, cache, chunking, retrieval, providers, benchmarks, webhooks and sign-in. They run against an in-memory SQLite database with the LLM mocked, so no API credits are used.
- **Ruff:** pycodestyle, pyflakes, import sorting, pyupgrade, bugbear and simplify rules, with zero findings (config in [`pyproject.toml`](pyproject.toml)).

### ⚡ Phase 2: Exact-Match Cache
- **SHA-256 input hashing ([`backend/core/cache.py`](backend/core/cache.py)):** The question, answer, reference and source are normalised (trimmed, whitespace collapsed, lower-cased) and hashed together.
- **Instant replays:** A repeat of an already-evaluated input copies the earlier result into a new row without any LLM call, saving quota.
- **Cache analytics:** The cache hit rate appears on the Analytics dashboard.

### 🔌 Phase 3: Model-Agnostic LLM Layer
- **Provider factory ([`backend/core/providers/`](backend/core/providers/)):**
  - **Groq Cloud** (default, `openai/gpt-oss-120b`, temperature 0.1, JSON mode)
  - **Ollama** for local or offline models
  - **OpenAI** or any OpenAI-compatible endpoint (vLLM, Together AI, LocalAI). This needs `pip install openai`, which is not in the default requirements.
- **Fallback:** If the main provider still fails after its retries, the call is retried once on `LLM_FALLBACK_PROVIDER`.
- **`GET /api/provider/status`:** Shows which provider and model are active.

### 🗂️ Phase 4: Knowledge Base Management
- **Ingestion ([`backend/kb/`](backend/kb/)):** PDF, DOCX, TXT and Markdown files are split by a sentence-aware chunker with overlap, embedded, and stored in ChromaDB.
- **Routes:** status, document list, upload, semantic search and delete (see the API table below).
- **Frontend tab ([`frontend/src/KnowledgeBase.jsx`](frontend/src/KnowledgeBase.jsx)):** Drag-and-drop upload, document list and a search playground that shows which chunks a query retrieves.

### 🔗 Phase 5: Regression Benchmarking & Webhooks
- **Signed webhooks ([`backend/core/webhook.py`](backend/core/webhook.py)):** `POST /api/evaluate/batch` accepts `callback_url` and `webhook_secret`; when the batch finishes, a summary is POSTed with an `X-ARVS-Signature: sha256=<hex>` header.
- **Golden benchmarks:** Save a batch's averages as a named baseline, then compare a newer batch against it. The verdict is `REGRESSION_DETECTED` if the pass rate drops ≥ 5 points, the average score drops ≥ 5, or the average hallucination score drops ≥ 0.5; `IMPROVED` if the pass rate rises ≥ 2 points and the average score rises ≥ 1; otherwise `STABLE`.
- **API key ([`backend/api/auth.py`](backend/api/auth.py)):** Batch and benchmark routes also accept an `X-API-KEY` header (checked in constant time) for scripts and CI when `ARVS_API_KEY` is set.

### 🔐 Phase 6: Invite-Only Sign-in & Self-Hosted Deployment
- **Login page ([`frontend/src/LoginPage.jsx`](frontend/src/LoginPage.jsx)):** Email and password, plus optional "Continue with Google" (OpenID Connect with PKCE). There is no public sign-up; people are added with the `manage_users` command.
- **Sessions ([`backend/api/security.py`](backend/api/security.py)):** Passwords are hashed with scrypt; the session cookie is HttpOnly, Secure and SameSite=Lax, and only its SHA-256 hash is stored. Accounts lock for a while after repeated wrong passwords, and nginx rate-limits the login route.
- **Hardened container:** non-root, read-only root filesystem, all capabilities dropped, resource limits, bound to `127.0.0.1` behind nginx, with daily online backups.

---

## 🎨 Frontend Highlights

* **Sentence-level hallucination heatmap:** each sentence of the answer is marked supported, unsupported or contradiction; clicking one highlights the matching text in the source.
* **Live health widget:** the header shows API status and round-trip time, refreshed every 20 seconds.
* **Batch risk filters:** one-click filters for `⚠️ Hallucinations Only`, `❌ Failed Only` and `✅ Passed Only`, with an expandable row inspector.
* **Weights editor:** sliders for the four judge weights; new evaluations use the saved weights (existing results keep their scores).
* **Activity calendar:** a GitHub-style year view of evaluations per day.
* **Exports:** single results as PDF, JSON or CSV, and the full history as CSV or JSON.

---

## 💻 Tech Stack

| Domain | Technologies |
| :--- | :--- |
| **Frontend** | React 19, Vite 8, Lucide React, Recharts, jsPDF, jspdf-autotable, diff, plain CSS |
| **Backend** | Python 3.12, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2, HTTPX |
| **Database** | SQLite |
| **Vector store & embeddings** | ChromaDB 1.5 with `all-MiniLM-L6-v2` (ONNX, 384 dimensions, no PyTorch) |
| **LLM providers** | Groq Cloud, Ollama, OpenAI-compatible APIs |
| **Testing & quality** | pytest (94 tests), pytest-cov, unittest.mock, Ruff, ESLint |
| **DevOps** | Docker (multi-stage), Docker Compose, GitHub Actions, nginx |

---

## 🚀 Quickstart & Setup Guide

### 1. Prerequisites & Environment Setup
Clone the repository and copy the environment template:
```bash
git clone https://github.com/Hassan092-prog/ai-response-validation-system.git
cd ai-response-validation-system
cp .env.example .env
```
Edit `.env` to configure your LLM provider (see [`.env.example`](.env.example) for every option):
```env
# Choose provider: 'groq' | 'ollama' | 'openai'
LLM_PROVIDER=groq
GROQ_API_KEY=your_groq_api_key_here

# Optional: provider to try if the main one keeps failing
LLM_FALLBACK_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:11434

# Optional: X-API-KEY for batch/benchmark routes (blank = not required)
ARVS_API_KEY=

# Sign-in: true in production; false only for local development
ARVS_AUTH_REQUIRED=true
```

---

### 2. Run with Docker (Single Port)
The multi-stage build compiles the React frontend, and FastAPI serves it together with the API on port **8005**:
```bash
docker compose up --build -d
docker exec -it ai-validation python -m backend.manage_users add you@example.com --name "Your Name" --password
```
* **Web application:** `http://localhost:8005` (sign in with the account you just added)
* **API documentation (Swagger):** `http://localhost:8005/docs`

The demo knowledge base (100 SQuAD + 100 TruthfulQA entries) is built separately with `scripts/setup_kb.py`, which needs `pip install datasets`.

---

### 3. Production Deployment (Docker + host nginx)
Production runs only the Docker container; nothing runs natively on the host.

* **Container:** `docker compose up -d --build` publishes the app on `127.0.0.1:8005` only. It runs as a non-root user with a read-only root filesystem, all capabilities dropped, `init`, and CPU / memory / pids limits (see [`docker-compose.yml`](docker-compose.yml)).
* **Data:** the named volume `ai-validation-data` holds `evaluations.db`, `chroma_db/` and `weights.json`.
* **Embeddings:** `all-MiniLM-L6-v2` (ONNX, via ChromaDB) is baked into the image, so the container never downloads a model at runtime.
* **Backups:** [`scripts/backup_data.sh`](scripts/backup_data.sh) takes an online SQLite backup of the volume into a dated `.tar.gz` with an integrity check and 7-day retention. Run it daily from a systemd user timer.
* **Sign-in (invite-only):** the app has its own login page (email + password, and optionally "Continue with Google"). There is no public sign-up: only people you add can sign in. Every `/api/*` route except `/api/health` and `/api/auth/*` needs a signed-in session (an HttpOnly, Secure, SameSite=Lax cookie; only its hash is stored). Scripts and CI can still use the `X-API-KEY` header when `ARVS_API_KEY` is set. Manage people inside the container (passwords are typed at a hidden prompt):
   ```bash
   docker exec -it ai-validation python -m backend.manage_users add you@example.com --name "Your Name" --password
   docker exec -it ai-validation python -m backend.manage_users list
   # also: set-password, remove-password, disable, enable, signout, remove
   ```
   Google sign-in is optional: create an OAuth client (type "Web application") in Google Cloud Console with the redirect URI `https://<your host>/api/auth/google/callback`, then set `ARVS_GOOGLE_CLIENT_ID` and `ARVS_GOOGLE_CLIENT_SECRET` in `.env` (`ARVS_PUBLIC_URL` is set in `docker-compose.yml`). A Google account gets in only if its verified email is on the invite list.
* **Reverse proxy:** [`deploy/nginx/ai-validation.alphalabs.nurexia.co.conf`](deploy/nginx/ai-validation.alphalabs.nurexia.co.conf) adds per-IP rate limits on the LLM-spending routes and on password sign-in, LAN-only API docs, and overwrites `X-Forwarded-For`. Traffic arrives from outside WireGuard edge servers; nginx serves HTTPS on 443 with a shared self-signed certificate, and two shared host snippets (`snippets/alphalabs-tls.conf`, `snippets/alphalabs-edges.conf`) hold the TLS settings and the trusted edge peers for the real client IP. Install or update the site with:
   ```bash
   sudo cp deploy/nginx/ai-validation.alphalabs.nurexia.co.conf /etc/nginx/sites-available/
   sudo ln -sf /etc/nginx/sites-available/ai-validation.alphalabs.nurexia.co.conf /etc/nginx/sites-enabled/
   sudo nginx -t && sudo systemctl reload nginx
   ```
* **Health check:** `curl -s http://127.0.0.1:8005/api/health`

---

### 4. Run Manually (Local Development)

#### Terminal 1 — Backend (FastAPI):
```bash
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements-local.txt   # app + knowledge base + test/lint tools

# Only for databases created by an old version (new databases get the current schema automatically):
# python scripts/migrate_db.py && python scripts/migrate_cache.py && python scripts/migrate_benchmarks.py

# Start the API (sign-in off for local development; the Vite dev server runs on another port)
ARVS_AUTH_REQUIRED=false uvicorn backend.api.main:app --host 0.0.0.0 --port 8005 --reload
```

#### Terminal 2 — Frontend (React / Vite):
```bash
cd frontend
npm install
npm run dev
```
* **Frontend dev server:** `http://localhost:5173` (it calls the API on port 8005)

---

## 🧪 Testing & Verification

### 1. Automated Test Suite (94 tests)
```bash
pytest tests/ -v
```
All 94 tests run in memory with mocked LLM calls and an isolated SQLite database, in about 10 seconds, without using API credits.

### 2. Linting
```bash
# Backend (Ruff, rules in pyproject.toml)
ruff check backend/ scripts/ tests/

# Frontend (ESLint)
cd frontend && npm run lint
```

### 3. Live Judge Check (uses real API quota)
```bash
python scripts/validate_agents.py
```
Runs three hand-written cases through the real judges and checks their scores land in the expected ranges.

---

## 📡 REST API Reference

When sign-in is on (the default), every route below except `/api/health` and `/api/auth/*` needs a signed-in session. Routes marked **key** also need the `X-API-KEY` header when `ARVS_API_KEY` is set.

| Method | Endpoint | Description | Extra |
| :--- | :--- | :--- | :---: |
| `GET` | `/api/auth/session` | Who is signed in, and whether Google sign-in is available | public |
| `POST` | `/api/auth/login` | Sign in with email and password | public |
| `POST` | `/api/auth/logout` | Sign out (deletes the session) | public |
| `GET` | `/api/auth/google/start` · `/callback` | Google sign-in (OpenID Connect + PKCE) | public |
| `POST` | `/api/evaluate` | Queue a single evaluation (answered from the cache if seen before) | |
| `GET` | `/api/results/{id}` | One evaluation and its result (poll until completed) | |
| `POST` | `/api/evaluate/batch` | Upload a CSV for batch evaluation (optional signed webhook) | key |
| `GET` | `/api/batch/{batch_id}` | Batch progress and per-row results | |
| `GET` | `/api/evaluations/history` | Paginated history with KPI totals (alias: `/api/history`) | |
| `GET` | `/api/evaluations/analytics` | Averages, radar data, time series, activity and cache stats (alias: `/api/analytics`) | |
| `GET` | `/api/evaluations/export` | Download all evaluations as CSV or JSON (streamed) | |
| `POST` | `/api/extract-text` | Extract text from an uploaded PDF, DOCX, TXT or MD file | |
| `GET` | `/api/config/weights` | Current judge weights | |
| `POST` | `/api/config/weights` | Replace the judge weights (nginx limits this to the LAN) | |
| `GET` | `/api/kb/status` | Knowledge base availability and counts | |
| `GET` | `/api/kb/documents` | Stored documents with chunk counts | |
| `POST` | `/api/kb/upload` | Chunk, embed and store a PDF/DOCX/TXT/MD file | |
| `POST` | `/api/kb/search` | Semantic search (squared L2 distance plus a 0–100 similarity score) | |
| `DELETE` | `/api/kb/documents/{id}` | Delete a document's chunks (alias: `/api/kb/{id}`) | |
| `POST` | `/api/benchmarks` | Save a batch's averages as a golden benchmark | key |
| `GET` | `/api/benchmarks` | List golden benchmarks | key |
| `GET` | `/api/benchmarks/{id}` | One golden benchmark | key |
| `POST` | `/api/benchmarks/{id}/compare` | Compare a batch with a benchmark and get a regression verdict | key |
| `DELETE` | `/api/benchmarks/{id}` | Delete a golden benchmark | key |
| `GET` | `/api/provider/status` | Active LLM provider and model | |
| `GET` | `/api/health` | Health, version and active provider (used by Docker's health check) | public |

---

## ⚠️ Known Limitations

The main ones (full list in [docs/architecture.md](docs/architecture.md#known-limitations)):

* The judges are LLMs, so scores can vary slightly between runs of the same input. The verdict rules themselves are fixed.
* "Pass" means different things in three places: verdict Pass is ≥ 80, the benchmark pass rate counts ≥ 70, and the webhook's pass count also uses ≥ 70.
* If the LLM provider can't be reached after all retries, the row is still saved as `completed`, with a default score and a Fail verdict, so it looks like a genuine Fail (its reasoning says "Evaluation failed after N attempts").
* Evaluations run as in-process background tasks, so if the server restarts mid-evaluation that row stays `pending`.
* The embedding model reads only the first 256 tokens of a chunk, so long chunks are matched on their beginning.

---

## 📚 Documentation

All detailed records are in the [`docs/`](docs/) directory:

* 📄 **[Final Project Report](docs/project_report.md):** problem statement, architecture, scoring model, post-internship evolution and results.
* 🏗️ **[System Architecture](docs/architecture.md):** components, data flow, scoring, security, deployment and known limitations.
* 📋 **[Agile Documentation](docs/agile_documentation.md):** sprint records for internship Sprints 1–4 and post-internship Sprints 5–8.
* 🔮 **[Future Scope & Roadmap](docs/Future%20scope%20and%20additions.md):** what has been delivered and what could come next.
* 🔬 **[Research Notes](docs/research.md):** background on hallucination detection, retrieval and LLM-as-a-judge.

---

## 📄 License

This project is licensed under the **MIT License**; see the [LICENSE](LICENSE) file for details.
