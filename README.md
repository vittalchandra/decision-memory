# Decision Memory

> **An Evidence-Based Organizational Decision Reconstruction and Intelligence System**

Decision Memory is a full-stack AI/ML software system designed to reconstruct *why* organizational decisions were made, preserve *which* alternatives were considered and rejected, track *how* decisions evolved over time, flag *assumption drift* for human review, and answer evidence-grounded questions with verifiable source citations.

Unlike a generic PDF chatbot, Decision Memory models decisions as structured, provenance-tracked records linked by typed, evidence-backed relationships.

![Decision Memory Live Dashboard](docs/screenshots/dashboard.png)

---

## Key Capabilities

| Module | What It Does |
| --- | --- |
| **1. Document Ingestion** | Uploads and parses **PDF** (PyMuPDF), **DOCX** (python-docx), **TXT**, and **Markdown** while preserving dates, pages, headings, and metadata. Deduplicates files via SHA-256 content hashes. |
| **2. Intelligent Decision Extraction** | Extracts structured JSON decision records validated with Pydantic v2 (title, statement, date, project, rationale, alternatives, rejected alternatives + reasons, participants, constraints, assumptions, status, supporting quotes). Never fabricates missing reasons — marks them **`unavailable`** and separates **explicit** vs. **inferred** fields. Supports manual user corrections. |
| **3. Normalized Decision Database** | PostgreSQL-first SQLAlchemy 2.0 ORM schema with **Alembic** migrations (`projects`, `documents`, `document_chunks`, `decisions`, `alternatives`, `evidence`, `decision_relationships`, `drift_alerts`, `user_feedback`). Includes automatic SQLite fallback for local development without Docker. |
| **4. Hybrid Semantic Search & RAG** | Combines **Qdrant** dense vector search (`sentence-transformers/all-MiniLM-L6-v2`), **BM25** lexical search, **SQL** structured decision queries, **project/date filtering**, and **1-hop relationship graph expansion** using Reciprocal Rank Fusion (RRF). Refuses unsupported questions honestly. |
| **5. Decision Archaeology & Timeline** | Reconstructs the chronological lineage of any decision across supporting documents and linked edges (`INFLUENCED`, `SUPERSEDED`, `CONTRADICTS`, `DEPENDS_ON`, `RECONSIDERED`), explicitly distinguishing **reconsideration discussions** from **formal reversals**. |
| **6. Decision Drift Detection** | Scans newer operational reports and reviews against earlier decision assumptions and constraints (including numeric threshold exceedance checks). Flags alerts for **human review only** — never auto-reverses decisions. |
| **7. Counterfactual Decision Explorer** | Displays selected choices, rejected alternatives, constraints, and impacted downstream decisions. Keeps **Historical Facts** visually and structurally separated from **Hypothetical Analysis**. |
| **8. Streamlit Dashboard & FastAPI** | 12-page interactive Streamlit UI connected to a typed FastAPI REST backend with Plotly analytics and NetworkX relationship graph visualization. |
| **9. Document Summarization** | Generates **short**, **detailed**, and **section-wise** summaries with page references, key terms, and linked decision codes (LLM-backed when configured, extractive offline fallback). |
| **10. Semantic Search** | Cross-document search supporting **hybrid** (Qdrant + BM25 RRF), **semantic**, and **lexical** modes with project, doc type, format, document ID, and date filters. |
| **11. Multi-Doc Comparison & Conflicts** | Side-by-side comparison across 2–10 documents with consolidated summaries, pairwise similarity matrix, shared/unique topics, and evidence-backed conflict detection (`numeric_threshold`, `stance_contradiction`, `decision_relationship`, `temporal_shift`). |
| **12. Conversational Follow-Up Q&A** | Multi-turn context-aware query reformulation for pronoun/elliptical follow-ups, optional document scoping, inline citations, and honest insufficient-evidence refusal. |

---

## Architecture

See [docs/architecture.md](docs/architecture.md) for the full Mermaid diagram, database schema details, and epistemic guarantees.

```text
decision-memory/
├── app/
│   ├── main.py                  # FastAPI entrypoint, CORS, /health
│   ├── config.py                # Pydantic Settings (.env driven, zero hardcoded keys)
│   ├── database.py              # SQLAlchemy 2.0 (PostgreSQL + SQLite dev fallback)
│   ├── logging_config.py
│   ├── models/
│   │   ├── db_models.py         # Normalized ORM schema (9 tables + constraints)
│   │   └── schemas.py           # Strict Pydantic v2 validation & DTOs
│   ├── ingestion/               # PyMuPDF, python-docx, TXT/MD, chunker, dedup
│   ├── extraction/              # Configurable LLM client, prompts, validators, extractor
│   ├── retrieval/               # Sentence Transformers, Qdrant, BM25+RRF hybrid search, RAG
│   ├── decisions/               # Service, relationships, archaeology, drift, counterfactual
│   ├── doc_intelligence/        # Summarization, semantic search, comparison, conflicts, multi-turn QA
│   └── api/                     # REST routers (documents, decisions, intelligence, doc_intelligence, chat)
├── alembic/                     # Database migrations (0001_initial_schema)
├── frontend/
│   ├── dashboard.py             # Overview KPIs, recent decisions, open drift alerts
│   ├── api_client.py            # Typed HTTP client for FastAPI
│   ├── components/ui_helpers.py # Badges, styles, citation cards
│   └── pages/                   # 11 pages: Documents, Explorer, Chat, Timeline, Drift, Counterfactual, Analytics, Summaries, Search, Comparison, Conflicts
├── data/
│   ├── sample_documents/        # 54 decision docs (PDF/DOCX/TXT/MD) + 4 load/drift reports
│   └── ground_truth/            # Labeled ground-truth decisions + 24-question QA benchmark
├── scripts/
│   ├── generate_sample_data.py
│   ├── seed_database.py
│   └── run_evaluation.py
├── tests/                       # 21 pytest automated tests across all modules
├── docs/
│   ├── architecture.md
│   └── evaluation_report.md     # Generated from actual benchmark runs
├── Dockerfile
├── docker-compose.yml           # PostgreSQL 16 + Qdrant + FastAPI + Streamlit
├── .env.example
├── requirements.txt
└── LICENSE                      # MIT
```

---

## Quick Start (Local Development — No Docker Required)

### 1. Create virtual environment & install dependencies
```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure environment variables
```bash
cp .env.example .env
```
By default, `.env.example` runs fully locally with:
- SQLite (`data/runtime/decision_memory.db`)
- Embedded on-disk Qdrant (`data/runtime/qdrant_storage`)
- `all-MiniLM-L6-v2` Sentence Transformers (auto-uses CUDA if available)
- `rule_based` offline extractor & extractive RAG fallback (no API key needed)

To enable an external LLM provider, set `LLM_PROVIDER` and its corresponding API key **only in your local `.env` file** (never commit `.env`):
```env
LLM_PROVIDER=gemini        # openai | gemini | anthropic | ollama | openai_compatible
LLM_MODEL=gemini-2.0-flash
GEMINI_API_KEY=your_local_key_here
```

### 3. Run migrations, seed the 54-decision corpus, and evaluate
```bash
alembic upgrade head
python scripts/generate_sample_data.py
python scripts/seed_database.py
python scripts/run_evaluation.py
```

### 4. Start the FastAPI backend & Streamlit dashboard
Terminal 1 (Backend API — docs at `http://localhost:8000/docs`):
```bash
uvicorn app.main:app --reload --port 8000
```
Terminal 2 (Frontend UI — opens at `http://localhost:8501`):
```bash
streamlit run frontend/dashboard.py
```

---

## Quick Start (Docker Compose — PostgreSQL 16 + Qdrant Server)

```bash
cp .env.example .env
docker compose up --build
```
Services started:
- **PostgreSQL 16**: `localhost:5432`
- **Qdrant**: `localhost:6333`
- **FastAPI Backend**: `http://localhost:8000/docs`
- **Streamlit Dashboard**: `http://localhost:8501`

---

## Automated Tests

```bash
pytest
```
Latest verified run: **26 passed** covering configuration, Alembic/ORM constraints, PDF/DOCX/TXT/MD ingestion & deduplication, extraction validation & anti-hallucination quote checking, Qdrant filtering, hybrid RRF retrieval, RAG citations & honest refusal, Decision Archaeology, Drift Detection (without auto-reversal), Counterfactual separation, relationship verification, document summarization, cross-document semantic search, multi-document comparison & conflict detection, multi-turn follow-up Q&A, and the full FastAPI lifecycle.

---

## Evaluation Results (Actual Measured Metrics)

Measured by running `python scripts/run_evaluation.py` against the 58-document synthetic corpus (54 decisions across 5 projects + 4 growth/load reports) using `sentence-transformers/all-MiniLM-L6-v2` on CUDA and local Qdrant (`rule_based` offline answer synthesis). Full per-question results are in [docs/evaluation_report.md](docs/evaluation_report.md).

| Metric | Measured Value | Notes |
| --- | ---: | --- |
| Decision Extraction Precision / Recall / F1 | **1.000 / 1.000 / 1.000** | 54/54 exact `DEC_XXX` matches |
| Relationship Identification Precision / Recall / F1 | **1.000 / 1.000 / 1.000** | 32/32 exact `(src, tgt, type)` edges |
| Retrieval Recall@1 / Recall@3 / Recall@5 | **0.950 / 1.000 / 1.000** | 20 supported benchmark queries |
| Mean Reciprocal Rank (MRR) | **0.975** | Hybrid dense + BM25 + SQL + graph |
| Citation Accuracy | **1.000** | 20/20 cited expected source document |
| Answer Faithfulness (Keyword Grounding) | **1.000** | Expected evidence terms present |
| Unsupported Question Refusal Accuracy | **1.000** | 4/4 honestly refused |
| Average / P95 Query Latency | **35.8 ms / 43.7 ms** | End-to-end hybrid RAG (RTX 4050 CUDA) |
| Drift Alerts Flagged | **17** | Human-in-the-loop review queue |

> **Honest Note on Benchmark Scope:** The synthetic benchmark consists largely of structured decision documents (ADRs/DCRs/minutes) evaluated in offline `rule_based` mode. Performance on noisy, free-form real-world corporate email threads and scanned PDFs will be lower and should be evaluated with an LLM provider (`LLM_PROVIDER=openai|gemini|anthropic|ollama`) configured.

---

## Key API Endpoints

- `GET /health` — Service status, DB backend, Qdrant mode, LLM provider
- `POST /api/documents/upload` — Multipart upload (dedup + extract + index + drift scan)
- `GET /api/documents` · `POST /api/documents/{id}/reprocess` · `DELETE /api/documents/{id}`
- `GET /api/decisions` · `GET /api/decisions/{id_or_code}` · `PATCH /api/decisions/{id}`
- `GET /api/decisions/{id_or_code}/archaeology` — Full lineage & chronological timeline
- `GET /api/decisions/{id_or_code}/counterfactual` · `POST /api/counterfactual/explore`
- `GET /api/relationships` · `POST /api/relationships` · `POST /api/relationships/{id}/verify` · `POST /api/relationships/discover-unverified`
- `GET /api/graph` — Decision graph nodes & edges
- `GET /api/drift` · `POST /api/drift/scan` · `POST /api/drift/{id}/review`
- `POST /api/chat` — Hybrid RAG Q&A with evidence citations & latency
- `GET /api/intelligence/summarize/{document_id}?mode=all|short|detailed|sections` — Document summarization
- `POST /api/intelligence/search` — Semantic / lexical / hybrid search across documents
- `POST /api/intelligence/compare` — Multi-document comparison, similarity matrix & consolidated summary
- `POST /api/intelligence/conflicts` — Cross-document conflict detection with verbatim dual-source quotes
- `POST /api/intelligence/qa` — Multi-turn conversational document Q&A with follow-up resolution & scoping
- `GET /api/analytics` — Real-time database aggregations
- `POST /api/feedback` — Audit feedback & human corrections

---

## Roadmap & Known Limitations

- **Scanned PDFs (OCR):** Current PyMuPDF ingestion extracts embedded text; adding Tesseract/EasyOCR fallback for scanned image-only PDFs is planned.
- **Unstructured Real-World Evaluation:** Expanding the benchmark with noisy Slack/email threads and measuring LLM-as-judge faithfulness alongside human annotation.
- **Cross-Document Entity Resolution:** Normalizing aliases (e.g., `"PG"` vs `"PostgreSQL 16"`) via a canonical entity table.
- **Authentication & RBAC:** Multi-user workspaces and role-based access control for enterprise deployment.
- **Live Streaming Connectors:** Optional sync plugins for Confluence, Notion, Jira, and GitHub ADRs.

---

## License

MIT License — see [LICENSE](LICENSE).
