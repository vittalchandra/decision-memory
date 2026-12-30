# Decision Memory — System Architecture

## 1. Overview

**Decision Memory** is an evidence-based organizational decision reconstruction and intelligence system. Rather than behaving as a generic PDF chatbot, it extracts structured decision records, preserves source provenance, tracks causal/temporal decision relationships, reconstructs decision history (**Decision Archaeology**), flags assumption changes (**Decision Drift Detection**), and supports grounded exploration of rejected alternatives (**Counterfactual Decision Explorer**).

## 2. Layered Architecture

```mermaid
flowchart TB
    subgraph UI["Frontend (Streamlit)"]
        DASH["Dashboard"]
        DOCS["Document Management"]
        EXP["Decision Explorer"]
        CHAT["Ask Decision Memory"]
        ARCH["Decision Timeline & Archaeology"]
        DRIFT["Decision Drift"]
        CF["Counterfactual Explorer"]
        AN["Decision Analytics"]
    end

    subgraph API["Backend API (FastAPI)"]
        R_DOC["/api/documents"]
        R_DEC["/api/decisions"]
        R_ARCH["/api/archaeology"]
        R_DRIFT["/api/drift"]
        R_CF["/api/counterfactual"]
        R_CHAT["/api/chat"]
        R_AN["/api/analytics"]
    end

    subgraph CORE["Domain Services"]
        ING["Ingestion Pipeline<br/>PyMuPDF, python-docx, TXT, MD"]
        EXT["Decision Extractor<br/>Pydantic-validated LLM / Rule-based"]
        REL["Relationship Service<br/>Evidence-backed edges"]
        ARC["Archaeology Service<br/>Timeline & reversal vs. revisit"]
        DRF["Drift Detector<br/>Assumption vs. new evidence"]
        RAG["Hybrid RAG Pipeline<br/>Dense + BM25 + SQL + Graph"]
    end

    subgraph DATA["Persistence Layer"]
        PG["PostgreSQL (SQLite dev fallback)<br/>Normalized ORM + Alembic"]
        QD["Qdrant Vector DB<br/>(remote server or embedded local)"]
        FS["Document Store (data/uploads)"]
    end

    UI --> API
    API --> CORE
    ING --> FS
    ING --> PG
    ING --> QD
    EXT --> PG
    REL --> PG
    ARC --> PG
    DRF --> PG
    DRF --> QD
    RAG --> PG
    RAG --> QD
```

## 3. Database Schema (Normalized)

- **projects** — Organizational projects / initiatives (`id`, `name`, `slug`, `description`, timestamps).
- **documents** — Uploaded source files with SHA-256 deduplication (`content_hash`), metadata, doc date, project FK, ingestion status.
- **document_chunks** — Page/section-aware text chunks synced with Qdrant point IDs for exact citation lookup.
- **decisions** — Structured decision records (`decision_code`, `title`, `statement`, `decision_date`, `status`, `rationale_json`, `participants_json`, `constraints_json`, `assumptions_json`, `is_inferred_flags_json`, `extraction_method`, `confidence`, `manually_edited`, `source_page`, `source_section`).
- **alternatives** — Considered & rejected options per decision (`name`, `is_selected`, `is_rejected`, `rejection_reason`, `reason_available`, `is_inferred`).
- **evidence** — Verbatim quotes linking documents/pages/sections to decisions or relationships (`quote`, `page_number`, `section`, `evidence_type`, `is_explicit`).
- **decision_relationships** — Typed graph edges (`INFLUENCED`, `SUPERSEDED`, `CONTRADICTS`, `DEPENDS_ON`, `RECONSIDERED`) with `confidence`, `evidence_text`, `requires_verification`, `source_document_id`.
- **drift_alerts** — Flagged assumption shifts with `original_assumption`, `new_information`, `severity`, `status` (`open`/`reviewed`/`dismissed`/`confirmed`), supporting evidence FK, never auto-reversing decisions.
- **user_feedback** — Manual corrections, relationship verifications, and QA ratings.

## 4. Environment Flexibility (Zero Hardcoded Secrets)

| Component | Production / Docker | Local Dev (without Docker) |
| --- | --- | --- |
| Primary DB | PostgreSQL 16 (`postgresql+psycopg://...`) | SQLite (`sqlite:///./data/runtime/decision_memory.db`) |
| Vector DB | Qdrant Server (`QDRANT_MODE=remote`) | Embedded Qdrant on disk (`QDRANT_MODE=local`) |
| Embeddings | `all-MiniLM-L6-v2` (CUDA if available) | `all-MiniLM-L6-v2` (with deterministic fallback if offline) |
| LLM Provider | `openai` / `gemini` / `anthropic` / `ollama` / `openai_compatible` | `rule_based` offline extractive mode |

## 5. Key Epistemic Guarantees

1. **No fabricated rationale**: Missing reasons are explicitly stored and displayed as `"unavailable"`.
2. **Explicit vs. inferred separation**: Every rationale/rejection/constraint carries an explicit provenance tag.
3. **Discussion vs. reversal**: Archaeology distinguishes `RECONSIDERED` / revisit discussions from `SUPERSEDED` / reversed decisions.
4. **Evidence-backed relationships**: Semantically similar decisions are never assumed causally related without textual evidence or a `requires_verification=true` flag.
5. **Human-in-the-loop drift**: Drift alerts recommend human review and never auto-reverse decisions.
6. **Counterfactual labeling**: Hypothetical analysis is structurally and visually separated from historical facts.

## 6. Document Intelligence Extension (Zero Schema Changes)

Added `app/doc_intelligence/` and `app/api/doc_intelligence.py` directly on top of the existing normalized ORM schema (`documents`, `document_chunks`, `decisions`, `decision_relationships`) and existing retrieval stack (`VectorStore`, `EmbeddingService`, `HybridRetriever`, `LLMClient`):

- `summarizer.py` — Short, detailed, and section-wise summarization with page provenance and extractive offline fallback.
- `semantic_search.py` — Hybrid (Qdrant + BM25 RRF), semantic-only, and lexical-only search with project/type/format/date/document filters and small-corpus zero-IDF protection.
- `comparison.py` — Multi-document comparison, pairwise cosine similarity matrix, consolidated synthesis, and cross-document conflict detection (`numeric_threshold`, `stance_contradiction`, `decision_relationship`, `temporal_shift`) flagged for human review.
- `conversational_qa.py` — Multi-turn follow-up resolution, document scoping, decision-code prioritization, and inline citations reusing `HybridRetriever` and `RAGPipeline` helpers.

New Streamlit pages (preserving all 7 existing pages):
- `8_Document_Summaries.py`
- `9_Semantic_Search.py`
- `10_Document_Comparison.py`
- `11_Conflict_Detector.py`
- Enhanced `3_Ask_Decision_Memory.py` with conversation follow-up history toggle & document-scope selector.
