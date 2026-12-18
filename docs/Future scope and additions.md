# Future Scope & Feature Roadmap: AI Response Validation System

> **Document Status:** Comprehensive Roadmap & Feature Delivery Ledger  
> **Status:** Horizons 1 & 2 completed (plus invite-only sign-in and self-hosting); Horizon 3 defined. Last updated December 2026.

---

## 1. Feature Delivery Ledger: What Has Been Engineered

To ensure transparency across development epochs, this ledger tracks every feature proposed, planned, and implemented across the system's lifecycle:

```mermaid
flowchart TD
    H1["Horizon 1: Pre-Submission UI & Analytics\n(Heatmap, Telemetry, Risk Filters, Drag-Drop)"] --> H2["Horizon 2: Enterprise Engineering Roadmap\n(CI/CD, Cache, Multi-LLM, KB UI, Benchmarks & Webhooks, Sign-in)"]
    H2 --> H3["Horizon 3: Next Strategic Frontiers\n(Model Arena, Synthetic Data, Calibration, Distributed Celery)"]

    style H1 fill:#1e3a5f,stroke:#3b82f6,color:#fff
    style H2 fill:#14532d,stroke:#22c55e,color:#fff
    style H3 fill:#312e81,stroke:#818cf8,color:#fff
```

| Feature / Capability | Initial Target | Current Status | Delivery Details |
| :--- | :---: | :---: | :--- |
| **Sentence-Level Hallucination Heatmap** | Horizon 1 | **Delivered** | Sentences marked supported, unsupported or contradiction, with click-to-highlight in the source, in [`SentenceHeatmap.jsx`](../frontend/src/SentenceHeatmap.jsx). |
| **Real-Time Telemetry & Latency Monitor** | Horizon 1 | **Delivered** | Header pill showing backend health and round-trip time to `/api/health`, plus a stopwatch while an evaluation runs. |
| **Smart Batch Risk Filtering & Accordion** | Horizon 1 | **Delivered** | 1-click filter pills (`⚠️ Hallucinations Only`, `❌ Failed Only`, etc.) and in-row claim accordion in [`BatchUpload.jsx`](../frontend/src/BatchUpload.jsx). |
| **Direct PDF/TXT Drag-and-Drop Ingestion** | Horizon 1 | **Delivered** | Direct file drop zone parsing text files into the Source Document textarea with word-count chips. |
| **Automated Test Suite & GitHub Actions CI** | Horizon 2 | **Delivered** | 94 automated pytest tests, in-memory SQLite fixtures, Ruff (E, F, W, I, UP, B, SIM), and [`.github/workflows/ci.yml`](../.github/workflows/ci.yml). |
| **SHA-256 Deduplication Caching Engine** | Horizon 2 | **Delivered** | Deterministic SHA-256 input hashing in [`cache.py`](../backend/core/cache.py), instant replays without an LLM call, and cache hit-rate analytics. |
| **Model-Agnostic Multi-Provider LLM Layer** | Horizon 2 | **Delivered** | Provider Factory supporting Groq Cloud, local/offline Ollama, OpenAI-compatible APIs, with retries and a configurable fallback provider. |
| **Dynamic Knowledge Base Management UI** | Horizon 2 | **Delivered** | ChromaDB document catalog, sentence chunker, and semantic search playground in [`KnowledgeBase.jsx`](../frontend/src/KnowledgeBase.jsx). |
| **Regression Benchmarking & Signed Webhooks** | Horizon 2 | **Delivered** | Golden benchmarks catalog, comparison delta engine, automated regression verdicts, and HMAC-SHA256 signed webhooks. |
| **Invite-Only Sign-in & Self-Hosted Production** | Added | **Delivered** | Login page with email/password and optional Google sign-in, `manage_users` CLI, hardened Docker container behind nginx and WireGuard edges, daily backups. |

---

## 2. Horizon 3: Next Strategic Frontiers

With the core evaluation engine, provider flexibility, caching, benchmarking and sign-in complete, the following initiatives represent the next strategic evolutions for the platform:

---

### Feature 1: Model Arena & Head-to-Head Comparative Evaluation
* **Objective:** Allow evaluators to benchmark two distinct LLMs side-by-side on the same prompt and ground truth in real time.
* **Architecture & Workflow:**
  1. Evaluator inputs prompt and optional context, then selects Model A (e.g. `Groq llama-3.3-70b`) and Model B (e.g. `Ollama llama3.2:3b` or `OpenAI gpt-4o-mini`).
  2. Both models generate answers in parallel.
  3. The 4 Judge Agents evaluate both outputs concurrently.
  4. A **Dual Comparison Arena** renders:
     - Side-by-side sentence hallucination heatmaps.
     - Dual radar chart overlay comparing accuracy, relevance, and completeness profiles.
     - Automated Win / Loss / Tie verdict with a consolidated comparative summary.
* **Impact:** Provides empirical decision support for enterprises choosing between open-source self-hosted models and cloud API models.

---

### Feature 2: Synthetic Adversarial Dataset Generator
* **Objective:** Eliminate the manual effort required to construct high-quality evaluation and regression datasets.
* **Architecture & Workflow:**
  1. The user selects an ingested document from the Knowledge Base or provides a domain topic.
  2. An adversarial generator agent uses few-shot prompting to synthesize 10 diverse validation pairs:
     - **Control Cases:** High-accuracy, fully grounded responses.
     - **Subtle Hallucinations:** Fabricates a single plausible statistic, date, or entity.
     - **Inversions & Contradictions:** Inverts a rule or condition stated in the context.
     - **Incomplete Responses:** Omits critical caveats or partial answers.
  3. Evaluators can export the generated dataset directly as CSV or click *"Send to Batch Evaluation"* to stress-test their active evaluation pipeline.
* **Impact:** Enables rapid stress-testing of judge agents and automated pipeline calibration.

---

### Feature 3: LLM-as-a-Judge Calibration & Confusion Matrix
* **Objective:** Quantify the accuracy and agreement of the judge agents against human domain expert feedback.
* **Architecture & Workflow:**
  1. Evaluators can provide "Thumbs Up" or "Thumbs Down" feedback on agent verdicts in the UI.
  2. The system maintains a human feedback dataset alongside LLM verdicts.
  3. An Analytics module calculates:
     - **Precision, Recall, and F1-Score** of the Hallucination Detection Agent against human labels.
     - **Confusion Matrix:** True Positives (correctly flagged hallucinations), False Positives (over-penalized valid responses), False Negatives (missed hallucinations).
  4. Generates recommended prompt adjustments or weight tuning suggestions to improve judge reliability.
* **Impact:** Essential for enterprise compliance and auditing when deploying LLM-as-a-Judge workflows in regulated industries (healthcare, legal, finance).

---

### Feature 4: Distributed Celery & Redis Task Queue for Large Enterprise Batches
* **Objective:** Scale batch evaluation throughput from hundreds of rows to tens of thousands of rows across worker clusters.
* **Architecture & Workflow:**
  1. Replace in-process `BackgroundTasks` with a Celery task queue backed by Redis or RabbitMQ.
  2. Implement distributed rate-limiting buckets per LLM provider to maximize API throughput without hitting TPM/RPM ceilings.
  3. Support paused, resumed, and prioritized batch jobs with real-time SSE (Server-Sent Events) progress streaming to the frontend.
* **Impact:** Positions the platform as a high-throughput enterprise evaluation service capable of processing continuous production inference logs.

---

## 3. Prioritization Matrix

| Initiative | Effort | Technical Risk | Enterprise Impact | Recommended Next Step |
| :--- | :---: | :---: | :---: | :---: |
| **Model Arena (Side-by-Side Comparison)** | 2–3 Days | Low | High | ⭐ **Top Priority** |
| **Synthetic Adversarial Dataset Generator** | 3–4 Days | Medium | High | Second Priority |
| **LLM-as-a-Judge Calibration & Confusion Matrix** | 3 Days | Low | Medium | Third Priority |
| **Distributed Celery / Redis Worker Queue** | 4–5 Days | Medium | High (for scale) | Future Scale |
| **Reliability fixes (below)** | 1–2 Days | Low | High (trust in results) | Do before new features |

---

## 4. Reliability Fixes Worth Doing First

These come from the [Known Limitations](architecture.md#known-limitations) list. They are small, but they affect how far the numbers can be trusted:

1. **Save provider failures as `failed`.** Today a row whose LLM calls all failed is saved as `completed` with a Fail verdict, so outages show up as bad answers.
2. **Use one pass threshold.** The verdict uses 80, while benchmark pass rates and the webhook's pass count use 70; pick one, or name them differently.
3. **Validate the judge weights.** Reject weights that are negative or don't sum to 100, so the 50/80 thresholds keep their meaning.
4. **Match chunk size to the embedding model.** The model reads only 256 tokens, but chunks can be 512 words; smaller chunks would make retrieval see whole chunks.
5. **Recover unfinished work after a restart.** Re-queue rows left `pending` or `processing` at startup (a lighter step than the Celery queue in Feature 4).
