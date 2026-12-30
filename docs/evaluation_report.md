# Decision Memory — Evaluation Report

*All metrics below were measured directly by `scripts/run_evaluation.py` against the synthetic corpus.*

## Experiment Configuration
- **Embedding Backend:** `sentence-transformers:all-MiniLM-L6-v2 (cuda)`
- **Vector Store Mode:** `Qdrant (local)`
- **LLM / Answer Mode:** `rule_based`
- **Documents in Corpus:** `58`
- **Ground-Truth Decisions:** `54` (extracted: `54`)
- **Ground-Truth Relationships:** `32` (extracted: `32`)
- **Drift Alerts Detected:** `17`

## Summary Metrics

| Metric | Value | Notes |
| --- | ---: | --- |
| Decision Extraction Precision | 1.000 | Exact `DEC_XXX` match (54/54) |
| Decision Extraction Recall | 1.000 | Exact `DEC_XXX` match (54/54) |
| Decision Extraction F1 | 1.000 | Harmonic mean |
| Relationship Precision | 1.000 | Exact `(src, tgt, type)` (32/32) |
| Relationship Recall | 1.000 | Exact `(src, tgt, type)` (32/32) |
| Relationship F1 | 1.000 | Harmonic mean |
| Retrieval Recall@1 | 0.950 | 20 supported questions |
| Retrieval Recall@3 | 1.000 | 20 supported questions |
| Retrieval Recall@5 | 1.000 | 20 supported questions |
| Mean Reciprocal Rank (MRR) | 0.975 | Hybrid dense + BM25 + SQL + graph |
| Citation Accuracy | 1.000 | Cited expected source doc |
| Answer Faithfulness (Keyword Grounding) | 1.000 | Expected evidence terms present |
| Unsupported Question Refusal Accuracy | 1.000 | 4/4 honestly refused |
| Average Query Latency | 35.8 ms | End-to-end RAG call |
| P95 Query Latency | 43.7 ms | Across 24 questions |

## Per-Question Breakdown

| ID | Category | RR | Citation OK | Grounding | Sufficient | Latency (ms) |
| --- | --- | ---: | :---: | ---: | :---: | ---: |
| Q01 | rationale_retrieval | 1.000 | YES | 1.00 | YES | 34.5 |
| Q02 | rejected_alternative | 1.000 | YES | 1.00 | YES | 38.6 |
| Q03 | reconsideration_vs_reversal | 1.000 | YES | 1.00 | YES | 40.6 |
| Q04 | decision_history | 1.000 | YES | 1.00 | YES | 53.0 |
| Q05 | alternative_identification | 1.000 | YES | 1.00 | YES | 32.6 |
| Q06 | decision_retrieval | 1.000 | YES | 1.00 | YES | 30.9 |
| Q07 | rejected_alternative | 1.000 | YES | 1.00 | YES | 30.9 |
| Q08 | reconsideration_vs_reversal | 1.000 | YES | 1.00 | YES | 33.2 |
| Q09 | rationale_retrieval | 1.000 | YES | 1.00 | YES | 43.7 |
| Q10 | rejected_alternative | 1.000 | YES | 1.00 | YES | 30.3 |
| Q11 | decision_retrieval | 1.000 | YES | 1.00 | YES | 36.9 |
| Q12 | rejected_alternative | 1.000 | YES | 1.00 | YES | 38.4 |
| Q13 | reconsideration_vs_reversal | 1.000 | YES | 1.00 | YES | 37.0 |
| Q14 | decision_retrieval | 1.000 | YES | 1.00 | YES | 46.0 |
| Q15 | rejected_alternative | 1.000 | YES | 1.00 | YES | 41.0 |
| Q16 | conflicting_evidence | 1.000 | YES | 1.00 | YES | 31.5 |
| Q17 | decision_relationships | 0.500 | YES | 1.00 | YES | 29.5 |
| Q18 | conflicting_evidence | 1.000 | YES | 1.00 | YES | 28.6 |
| Q19 | missing_rationale | 1.000 | YES | 1.00 | YES | 41.6 |
| Q20 | decision_retrieval | 1.000 | YES | 1.00 | YES | 36.2 |
| Q21 | unsupported_question | — | YES | 1.00 | NO | 30.5 |
| Q22 | unsupported_question | — | YES | 1.00 | NO | 30.2 |
| Q23 | unsupported_question | — | YES | 1.00 | NO | 32.4 |
| Q24 | unsupported_question | — | YES | 1.00 | NO | 31.4 |

## Reproducing This Report
```bash
python scripts/generate_sample_data.py
python scripts/seed_database.py
python scripts/run_evaluation.py
```
