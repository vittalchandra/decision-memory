"""Quantitative evaluation harness for Decision Memory.

Computes ACTUAL metrics on the seeded dataset and writes docs/evaluation_report.md:
  - Decision extraction Precision / Recall / F1
  - Relationship identification Precision / Recall / F1
  - Retrieval Recall@1, Recall@3, Recall@5
  - Mean Reciprocal Rank (MRR)
  - Citation Accuracy
  - Answer Faithfulness (keyword grounding + unsupported refusal accuracy)
  - Average & P95 Query Latency (ms)
"""

from __future__ import annotations

import json
from pathlib import Path
import statistics
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import select

from app.database import init_db, session_scope
from app.models.db_models import Decision, DecisionRelationship, Document, DriftAlert
from app.retrieval.embeddings import get_embedding_service
from app.retrieval.hybrid_search import HybridRetriever
from app.retrieval.rag_pipeline import RAGPipeline
from app.retrieval.vector_store import get_vector_store


def _safe_div(num: float, den: float) -> float:
    return num / den if den > 0 else 0.0


def run() -> dict:
    init_db()
    gt_dir = ROOT / "data" / "ground_truth"
    gt_decisions = json.loads((gt_dir / "decisions_ground_truth.json").read_text(encoding="utf-8"))
    qa_items = json.loads((gt_dir / "qa_benchmark.json").read_text(encoding="utf-8"))

    emb = get_embedding_service()
    vs = get_vector_store()
    retriever = HybridRetriever(vector_store=vs)
    pipeline = RAGPipeline(retriever=retriever)

    with session_scope() as db:
        # 1. Decision Extraction Precision / Recall
        db_decisions = db.execute(select(Decision)).scalars().all()
        extracted_codes = {d.decision_code for d in db_decisions}
        gt_codes = {item["decision_id"] for item in gt_decisions}
        tp_dec = len(extracted_codes & gt_codes)
        dec_prec = _safe_div(tp_dec, len(extracted_codes))
        dec_rec = _safe_div(tp_dec, len(gt_codes))
        dec_f1 = _safe_div(2 * dec_prec * dec_rec, dec_prec + dec_rec)

        # 2. Relationship Identification Precision / Recall
        gt_edges: set[tuple[str, str, str]] = set()
        for item in gt_decisions:
            src = item["decision_id"]
            for field, rtype in (
                ("supersedes", "SUPERSEDED"),
                ("reconsiders", "RECONSIDERED"),
                ("depends_on", "DEPENDS_ON"),
                ("influenced_by", "INFLUENCED"),
                ("contradicts", "CONTRADICTS"),
            ):
                for tgt in item.get(field, []):
                    gt_edges.add((src, tgt, rtype))

        id_to_code = {d.id: d.decision_code for d in db_decisions}
        db_rels = db.execute(select(DecisionRelationship)).scalars().all()
        pred_edges = {
            (id_to_code[r.source_decision_id], id_to_code[r.target_decision_id], r.relationship_type)
            for r in db_rels
            if r.source_decision_id in id_to_code and r.target_decision_id in id_to_code
        }
        tp_rel = len(pred_edges & gt_edges)
        rel_prec = _safe_div(tp_rel, len(pred_edges))
        rel_rec = _safe_div(tp_rel, len(gt_edges))
        rel_f1 = _safe_div(2 * rel_prec * rel_rec, rel_prec + rel_rec)

        # 3. Retrieval & RAG Evaluation
        supported_qa = [q for q in qa_items if q["is_supported"]]
        unsupported_qa = [q for q in qa_items if not q["is_supported"]]

        r1_hits = r3_hits = r5_hits = 0
        rr_scores: list[float] = []
        cite_hits = 0
        keyword_scores: list[float] = []
        latencies_ms: list[float] = []
        per_question_rows: list[dict] = []

        for q in supported_qa:
            t0 = time.perf_counter()
            ret = retriever.retrieve(db, q["question"], top_k=6)
            resp = pipeline.answer(db, q["question"], top_k=6)
            elapsed = (time.perf_counter() - t0) * 1000.0
            latencies_ms.append(resp.latency_ms)

            # Build ranked list of decision codes from hybrid retrieval
            ranked_codes = [d.decision_code for d in ret.decisions]
            exp_codes = set(q["expected_decisions"])

            # Recall@K on expected decision codes
            if exp_codes & set(ranked_codes[:1]):
                r1_hits += 1
            if exp_codes & set(ranked_codes[:3]):
                r3_hits += 1
            if exp_codes & set(ranked_codes[:5]):
                r5_hits += 1

            rr = 0.0
            for idx, code in enumerate(ranked_codes, start=1):
                if code in exp_codes:
                    rr = 1.0 / idx
                    break
            rr_scores.append(rr)

            cited_files = {c.filename for c in resp.citations}
            expected_docs = set(q["expected_docs"])
            cite_ok = bool(cited_files & expected_docs)
            if cite_ok:
                cite_hits += 1

            ans_lower = resp.answer.lower()
            kw_list = q["expected_keywords"]
            kw_cov = _safe_div(sum(1 for kw in kw_list if kw.lower() in ans_lower), len(kw_list))
            keyword_scores.append(kw_cov)

            per_question_rows.append(
                {
                    "id": q["id"],
                    "category": q["category"],
                    "rr": round(rr, 3),
                    "cite_ok": cite_ok,
                    "kw_cov": round(kw_cov, 3),
                    "sufficient": resp.sufficient_evidence,
                    "latency_ms": resp.latency_ms,
                }
            )

        # Unsupported questions: honest refusal accuracy
        correct_refusals = 0
        for q in unsupported_qa:
            resp = pipeline.answer(db, q["question"], top_k=6)
            latencies_ms.append(resp.latency_ms)
            ok = (not resp.sufficient_evidence) and (
                "do not contain sufficient evidence" in resp.answer.lower()
            )
            if ok:
                correct_refusals += 1
            per_question_rows.append(
                {
                    "id": q["id"],
                    "category": q["category"],
                    "rr": None,
                    "cite_ok": ok,
                    "kw_cov": 1.0 if ok else 0.0,
                    "sufficient": resp.sufficient_evidence,
                    "latency_ms": resp.latency_ms,
                }
            )

        # Drift count summary
        drift_count = len(db.execute(select(DriftAlert)).scalars().all())
        doc_count = len(db.execute(select(Document)).scalars().all())

    n_sup = len(supported_qa)
    n_unsup = len(unsupported_qa)
    avg_lat = statistics.mean(latencies_ms) if latencies_ms else 0.0
    p95_lat = sorted(latencies_ms)[int(0.95 * (len(latencies_ms) - 1))] if latencies_ms else 0.0

    summary = {
        "embedding_backend": emb.backend_name,
        "qdrant_mode": vs.mode,
        "llm_provider": pipeline.llm_client.active_provider_label,
        "corpus": {
            "documents": doc_count,
            "ground_truth_decisions": len(gt_codes),
            "extracted_decisions": len(extracted_codes),
            "ground_truth_relationships": len(gt_edges),
            "extracted_relationships": len(pred_edges),
            "drift_alerts_detected": drift_count,
        },
        "decision_extraction": {
            "precision": round(dec_prec, 4),
            "recall": round(dec_rec, 4),
            "f1": round(dec_f1, 4),
            "tp": tp_dec,
        },
        "relationship_identification": {
            "precision": round(rel_prec, 4),
            "recall": round(rel_rec, 4),
            "f1": round(rel_f1, 4),
            "tp": tp_rel,
        },
        "retrieval": {
            "recall_at_1": round(_safe_div(r1_hits, n_sup), 4),
            "recall_at_3": round(_safe_div(r3_hits, n_sup), 4),
            "recall_at_5": round(_safe_div(r5_hits, n_sup), 4),
            "mrr": round(statistics.mean(rr_scores) if rr_scores else 0.0, 4),
        },
        "rag_quality": {
            "citation_accuracy": round(_safe_div(cite_hits, n_sup), 4),
            "answer_faithfulness_keyword_grounding": round(
                statistics.mean(keyword_scores) if keyword_scores else 0.0, 4
            ),
            "unsupported_refusal_accuracy": round(_safe_div(correct_refusals, n_unsup), 4),
        },
        "latency_ms": {
            "average": round(avg_lat, 2),
            "p95": round(p95_lat, 2),
        },
        "per_question": per_question_rows,
    }

    report_json = ROOT / "data" / "ground_truth" / "evaluation_results.json"
    report_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    md = [
        "# Decision Memory — Evaluation Report",
        "",
        "*All metrics below were measured directly by `scripts/run_evaluation.py` against the synthetic corpus.*",
        "",
        "## Experiment Configuration",
        f"- **Embedding Backend:** `{summary['embedding_backend']}`",
        f"- **Vector Store Mode:** `Qdrant ({summary['qdrant_mode']})`",
        f"- **LLM / Answer Mode:** `{summary['llm_provider']}`",
        f"- **Documents in Corpus:** `{doc_count}`",
        f"- **Ground-Truth Decisions:** `{len(gt_codes)}` (extracted: `{len(extracted_codes)}`)",
        f"- **Ground-Truth Relationships:** `{len(gt_edges)}` (extracted: `{len(pred_edges)}`)",
        f"- **Drift Alerts Detected:** `{drift_count}`",
        "",
        "## Summary Metrics",
        "",
        "| Metric | Value | Notes |",
        "| --- | ---: | --- |",
        f"| Decision Extraction Precision | {dec_prec:.3f} | Exact `DEC_XXX` match ({tp_dec}/{len(extracted_codes)}) |",
        f"| Decision Extraction Recall | {dec_rec:.3f} | Exact `DEC_XXX` match ({tp_dec}/{len(gt_codes)}) |",
        f"| Decision Extraction F1 | {dec_f1:.3f} | Harmonic mean |",
        f"| Relationship Precision | {rel_prec:.3f} | Exact `(src, tgt, type)` ({tp_rel}/{len(pred_edges)}) |",
        f"| Relationship Recall | {rel_rec:.3f} | Exact `(src, tgt, type)` ({tp_rel}/{len(gt_edges)}) |",
        f"| Relationship F1 | {rel_f1:.3f} | Harmonic mean |",
        f"| Retrieval Recall@1 | {summary['retrieval']['recall_at_1']:.3f} | {n_sup} supported questions |",
        f"| Retrieval Recall@3 | {summary['retrieval']['recall_at_3']:.3f} | {n_sup} supported questions |",
        f"| Retrieval Recall@5 | {summary['retrieval']['recall_at_5']:.3f} | {n_sup} supported questions |",
        f"| Mean Reciprocal Rank (MRR) | {summary['retrieval']['mrr']:.3f} | Hybrid dense + BM25 + SQL + graph |",
        f"| Citation Accuracy | {summary['rag_quality']['citation_accuracy']:.3f} | Cited expected source doc |",
        f"| Answer Faithfulness (Keyword Grounding) | {summary['rag_quality']['answer_faithfulness_keyword_grounding']:.3f} | Expected evidence terms present |",
        f"| Unsupported Question Refusal Accuracy | {summary['rag_quality']['unsupported_refusal_accuracy']:.3f} | {correct_refusals}/{n_unsup} honestly refused |",
        f"| Average Query Latency | {avg_lat:.1f} ms | End-to-end RAG call |",
        f"| P95 Query Latency | {p95_lat:.1f} ms | Across {len(qa_items)} questions |",
        "",
        "## Per-Question Breakdown",
        "",
        "| ID | Category | RR | Citation OK | Grounding | Sufficient | Latency (ms) |",
        "| --- | --- | ---: | :---: | ---: | :---: | ---: |",
    ]
    for r in per_question_rows:
        rr_s = f"{r['rr']:.3f}" if r["rr"] is not None else "—"
        md.append(
            f"| {r['id']} | {r['category']} | {rr_s} | {'YES' if r['cite_ok'] else 'NO'} "
            f"| {r['kw_cov']:.2f} | {'YES' if r['sufficient'] else 'NO'} | {r['latency_ms']:.1f} |"
        )

    md.append("")
    md.append("## Reproducing This Report")
    md.append("```bash")
    md.append("python scripts/generate_sample_data.py")
    md.append("python scripts/seed_database.py")
    md.append("python scripts/run_evaluation.py")
    md.append("```")

    out_md = ROOT / "docs" / "evaluation_report.md"
    out_md.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "per_question"}, indent=2))
    print(f"\nWrote evaluation report to {out_md}")
    return summary


if __name__ == "__main__":
    run()
