"""Dense-retrieval comparison on the synthetic support KB (evaluation/kb + ragas_eval_set.jsonl).

Same 57 questions as run_ragas_eval.py, but retrieval is local embeddings
(fastembed, BAAI/bge-small-en-v1.5, CPU, no API key) with cosine similarity -
the same ranking pgvector's <=> computes, run in numpy instead of Postgres.
No LLM calls; deterministic metrics only (hit@1, hit@3, MRR next to BM25).

Usage: python evaluation/run_synthetic_dense.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

HERE = Path(__file__).parent
EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
TOP_K = 3


def tok(s: str) -> list[str]:
    return re.findall(r"[a-z0-9$%.]+", s.lower())


def main():
    chunks = []
    for path in sorted((HERE / "kb").glob("*.md")):
        title, *paras = [p.strip() for p in path.read_text(encoding="utf-8").split("\n\n") if p.strip()]
        for para in paras:
            chunks.append({"text": f"{title.lstrip('# ')}: {para}", "raw": para, "source": path.name})
    questions = [json.loads(l) for l in (HERE / "ragas_eval_set.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]

    from fastembed import TextEmbedding
    model = TextEmbedding(model_name=EMBEDDING_MODEL)
    doc = np.array(list(model.embed([c["text"] for c in chunks])))
    doc = doc / np.linalg.norm(doc, axis=1, keepdims=True)
    bm25 = BM25Okapi([tok(c["text"]) for c in chunks])

    ranks = {"bm25": [], "dense": []}
    for q in questions:
        gold = q["reference_context"]
        b = bm25.get_scores(tok(q["question"]))
        qe = np.array(list(model.embed([QUERY_PREFIX + q["question"]])))[0]
        d = doc @ (qe / np.linalg.norm(qe))
        for name, scores in (("bm25", b), ("dense", d)):
            order = np.argsort(-np.asarray(scores))[:TOP_K]
            ranks[name].append(next((i + 1 for i, ci in enumerate(order) if gold in chunks[ci]["text"]), None))

    def stats(rs):
        n = len(rs)
        return {
            "hit_at_1": round(sum(1 for r in rs if r == 1) / n, 4),
            "hit_at_3": round(sum(1 for r in rs if r) / n, 4),
            "mrr": round(sum(1 / r for r in rs if r) / n, 4),
        }

    summary = {
        "eval_set_size": len(questions), "kb_chunks": len(chunks), "top_k": TOP_K,
        "embedding_model": EMBEDDING_MODEL,
        "bm25": stats(ranks["bm25"]), "dense": stats(ranks["dense"]),
    }
    out = HERE / "results" / "synthetic_dense_retrieval.json"
    out.write_text(json.dumps({"summary": summary, "ranks": ranks}, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
