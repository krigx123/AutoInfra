"""Calibrate the manual-search similarity cut-off for the active embedding model.

For each labelled question in evaluation/rag_questions.json it records the best
similarity of a chunk on an expected (document, page), and for a set of
off-topic questions the best similarity of any chunk. A good cut-off sits
between the two: below most relevant scores and above most off-topic ones.

    python -m evaluation.calibrate_similarity

Set the result with AUTOINFRA_MIN_SIMILARITY in .env (MiniLM only).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]

OFF_TOPIC = [
    "What is the boiling point of mercury?",
    "Who won the 2010 football world cup?",
    "Recipe for chocolate chip cookies",
    "How do I renew a passport?",
    "Capital city of Australia",
    "Best laptop for gaming under 1000 dollars",
    "Explain photosynthesis in plants",
    "What is the plot of Hamlet?",
]


def calibrate(top_k: int = 8) -> dict:
    from services.rag_service import get_rag_engine

    engine = get_rag_engine()
    qs = json.loads((REPO / "evaluation" / "rag_questions.json").read_text(encoding="utf-8"))["questions"]
    relevant, rows = [], []
    for q in qs:
        hits = engine.query_knowledge_base(q["question"], top_k=top_k, min_similarity=-1.0)
        expected = {(d, int(p)) for d, p in q["expected"]}
        best = max((h.similarity_score for h in hits if (h.document_code, h.page_number) in expected), default=None)
        rows.append({"id": q["id"], "best_relevant": best})
        if best is not None:
            relevant.append(best)
    off = []
    for q in OFF_TOPIC:
        hits = engine.query_knowledge_base(q, top_k=1, min_similarity=-1.0)
        off.append(hits[0].similarity_score if hits else 0.0)
    rel = np.array(relevant) if relevant else np.array([0.0])
    off_arr = np.array(off)
    # Midpoint between the 90th percentile of off-topic and the 10th percentile of relevant scores.
    low, high = float(np.percentile(off_arr, 90)), float(np.percentile(rel, 10))
    suggested = round((low + high) / 2, 2)
    return {
        "embedding_engine": engine.embedding_engine,
        "questions": rows,
        "relevant": {"n": len(relevant), "min": float(rel.min()), "p10": high, "median": float(np.median(rel))},
        "off_topic": {"n": len(off), "max": float(off_arr.max()), "p90": low, "median": float(np.median(off_arr))},
        "separable": high > low,
        "suggested_cutoff": suggested,
    }


def main() -> dict:
    r = calibrate()
    print(f"Embedding engine: {r['embedding_engine']}")
    for row in r["questions"]:
        s = "not retrieved in top 8" if row["best_relevant"] is None else f"{row['best_relevant']:.3f}"
        print(f"  {row['id']}: best expected-page score {s}")
    print(f"Relevant: n={r['relevant']['n']} min={r['relevant']['min']:.3f} p10={r['relevant']['p10']:.3f} median={r['relevant']['median']:.3f}")
    print(f"Off-topic: n={r['off_topic']['n']} max={r['off_topic']['max']:.3f} p90={r['off_topic']['p90']:.3f} median={r['off_topic']['median']:.3f}")
    if r["separable"]:
        print(f"Suggested cut-off: {r['suggested_cutoff']}  (put AUTOINFRA_MIN_SIMILARITY={r['suggested_cutoff']} in .env)")
    else:
        print("Relevant and off-topic scores overlap; no clean cut-off. Keep the default and report the overlap.")
    return r


if __name__ == "__main__":
    main()
