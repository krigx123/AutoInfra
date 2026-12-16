"""
Phase 6 / RAG retrieval evaluation on the labelled set in evaluation/rag_questions.json.

Relevance is at (document_code, page) level. For each question and k in {1, 3, 5}:
  precision@k = relevant chunks in the top k / k
  recall@k    = relevant chunks in the top k / all chunks on the expected page(s)
  hit@k       = 1 if any relevant chunk is in the top k
  MRR         = 1 / rank of the first relevant chunk (top 10), 0 if none
Latency = wall time of RAGEngine.query_knowledge_base (index already loaded), ms.
The similarity cut-off is disabled here (min_similarity=-1) so ranking quality is measured on its
own; the production cut-off is reported separately as `answerable_with_cutoff`.

IMPORTANT: the embedding engine is whatever outputs/faiss_index/index_manifest.json says. In the
overnight run huggingface.co was unreachable, so the offline hashed-projection fallback was used,
not all-MiniLM-L6-v2. Re-run after `python -m rag.ingest_docs` with the model available to compare.

Outputs: outputs/evaluation_phase6/rag/*.csv|json|png (or --sub <folder>)
Run:     python -m evaluation.eval_rag
"""

from __future__ import annotations

import json
import statistics
import time

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from evaluation.common import REPO_ROOT, out_dir, run_metadata, write_json  # noqa: E402

KS = (1, 3, 5)
MAX_K = 10


def main(sub: str = "rag") -> None:
    from services.rag_service import MIN_SIMILARITY_FALLBACK, MIN_SIMILARITY_MINILM, get_rag_engine

    od = out_dir(sub)
    qs = json.loads((REPO_ROOT / "evaluation" / "rag_questions.json").read_text(encoding="utf-8"))["questions"]
    meta = json.loads((REPO_ROOT / "outputs" / "faiss_index" / "chunk_metadata.json").read_text(encoding="utf-8"))
    pages = {}
    for c in meta.values():
        pages.setdefault((c["document_code"], int(c["page_number"])), set()).add(c["chunk_id"])

    engine = get_rag_engine()
    engine.query_knowledge_base("warm up", top_k=1, min_similarity=-1)
    cutoff = MIN_SIMILARITY_FALLBACK if "fallback" in (engine.embedding_engine or "") else MIN_SIMILARITY_MINILM

    rows = []
    for q in qs:
        expected = {(d, int(p)) for d, p in q["expected"]}
        relevant_ids = set().union(*(pages.get(e, set()) for e in expected))
        lat = []
        for _ in range(5):
            t0 = time.perf_counter()
            hits = engine.query_knowledge_base(q["question"], top_k=MAX_K, min_similarity=-1)
            lat.append((time.perf_counter() - t0) * 1000)
        rel = [(h.document_code, h.page_number) in expected for h in hits]
        first = next((i + 1 for i, r in enumerate(rel) if r), None)
        row = {"id": q["id"], "question": q["question"],
               "expected": "; ".join(f"{d} p.{p}" for d, p in sorted(expected)),
               "top1": f"{hits[0].document_code} p.{hits[0].page_number}" if hits else "",
               "top1_similarity": hits[0].similarity_score if hits else None,
               "first_relevant_rank": first, "rr": 1 / first if first else 0.0,
               "answerable_with_cutoff": any(r and h.similarity_score >= cutoff for r, h in zip(rel[:4], hits[:4])),
               "latency_ms_median": round(statistics.median(lat), 3)}
        for k in KS:
            n_rel = sum(rel[:k])
            row[f"p@{k}"] = n_rel / k
            row[f"r@{k}"] = n_rel / len(relevant_ids) if relevant_ids else 0.0
            row[f"hit@{k}"] = int(n_rel > 0)
        rows.append(row)

    df = pd.DataFrame(rows)
    df.round(4).to_csv(od / "rag_per_question.csv", index=False)
    summary = {f"{m}@{k}": round(df[f"{m}@{k}"].mean(), 4) for k in KS for m in ("p", "r", "hit")}
    summary.update({"MRR": round(df["rr"].mean(), 4), "n_questions": len(df),
                    "latency_ms_median": round(df["latency_ms_median"].median(), 3),
                    "latency_ms_p95": round(df["latency_ms_median"].quantile(0.95), 3),
                    "answerable_with_production_cutoff": round(df["answerable_with_cutoff"].mean(), 4),
                    "production_cutoff": cutoff, "embedding_engine": engine.embedding_engine,
                    "n_chunks": len(meta)})
    write_json(od / "rag_summary.json", {"summary": summary, "run": run_metadata()})

    fig, ax = plt.subplots(figsize=(6, 3.8))
    for m, c in (("p", "#6F9FD8"), ("r", "#D9A441"), ("hit", "#7FA89B")):
        ax.plot(KS, [summary[f"{m}@{k}"] for k in KS], marker="o", color=c, label=f"{m}@k")
    ax.axhline(summary["MRR"], ls="--", color="#9A8FBF", label=f"MRR {summary['MRR']:.2f}")
    ax.set_xticks(KS); ax.set_ylim(0, 1.05); ax.set_xlabel("k"); ax.grid(alpha=0.3); ax.legend()
    ax.set_title(f"Retrieval quality, {len(df)} labelled questions\n({engine.embedding_engine})", fontsize=10)
    fig.tight_layout(); fig.savefig(od / "rag_metrics.png", dpi=130); plt.close(fig)

    print(df[["id", "expected", "top1", "first_relevant_rank", "p@3", "r@3"]].to_string(index=False))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="RAG retrieval evaluation on evaluation/rag_questions.json")
    ap.add_argument("--sub", default="rag", help="sub-folder of outputs/evaluation_phase6/ for the results")
    main(ap.parse_args().sub)
