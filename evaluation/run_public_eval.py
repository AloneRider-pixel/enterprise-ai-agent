"""Evaluation on a real public dataset: a frozen SQuAD v1.1 dev sample (evaluation/public_eval_set.json).

Retrievers under test:
  - bm25:   rank-bm25 over whole SQuAD paragraphs (same approach as run_ragas_eval.py).
  - dense:  local embeddings (fastembed, BAAI/bge-small-en-v1.5, runs on CPU, no API key)
            with cosine similarity - the same ranking pgvector's <=> operator computes,
            but run here in numpy instead of inside Postgres/pgvector.

Pipeline for the scored answer path: dense top-k retrieval -> generator LLM (Groq free
tier) answers from retrieved paragraphs -> Ragas LLM judge (different model).

Metrics
  Per retriever: hit@1, hit@3, MRR (does the gold paragraph appear in the top-k).
  Non-LLM (dense path): Ragas NonLLMContextRecall / NonLLMContextPrecisionWithReference,
  and answer_contains_reference (deterministic substring check of the gold answer).
  LLM-judged (needs GROQ_API_KEY): Ragas Faithfulness, LLMContextRecall.

Usage: GROQ_API_KEY=... python evaluation/run_public_eval.py [--offset N] [--limit N] [--no-llm] [--summarize]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import statistics
import time
from pathlib import Path

HERE = Path(__file__).parent

import numpy as np  # noqa: E402
from rank_bm25 import BM25Okapi  # noqa: E402
from ragas import SingleTurnSample  # noqa: E402
from ragas.metrics import NonLLMContextPrecisionWithReference, NonLLMContextRecall  # noqa: E402

GENERATOR_MODEL = "openai/gpt-oss-20b"
JUDGE_MODEL = "openai/gpt-oss-120b"
EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"  # local, free, CPU (ONNX via fastembed)
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
TOP_K = 3


def tok(s: str) -> list[str]:
    return re.findall(r"[a-z0-9$%.]+", s.lower())


def load_set():
    data = json.loads((HERE / "public_eval_set.json").read_text(encoding="utf-8"))
    return data["contexts"], data["questions"]


def windows(text: str, size: int = 1000, overlap: int = 100) -> list[str]:
    """Fixed-size char windows (some SQuAD paragraphs are far longer than the
    embedding model's token limit; whole-paragraph embedding OOMs on CPU)."""
    if len(text) <= size:
        return [text]
    return [text[i:i + size] for i in range(0, len(text) - overlap, size - overlap)]


class Retrievers:
    def __init__(self, contexts):
        self.contexts = contexts
        self._bm25 = BM25Okapi([tok(c["text"]) for c in contexts])
        from fastembed import TextEmbedding
        self.model = TextEmbedding(model_name=EMBEDDING_MODEL)
        # One embedding per ~1000-char window; a paragraph's dense score is the
        # max over its windows (standard passage-chunk retrieval).
        self.win_emb, self.win_owner = [], []
        for ci, c in enumerate(contexts):
            for w in windows(c["text"]):
                self.win_owner.append(ci)
                self.win_emb.append(w)
        # Cache the corpus matrix: keyed by model + exact window text, so a
        # corpus edit rebuilds it. Saves ~30s per run on this box.
        import hashlib
        key = hashlib.sha256((EMBEDDING_MODEL + "\0" + "\0".join(self.win_emb)).encode()).hexdigest()[:16]
        cache = HERE / "results" / f".emb_cache_{key}.npy"
        if cache.exists():
            emb = np.load(cache)
        else:
            # Small batches: this runs on low-RAM machines; fastembed's default
            # batching over thousands of windows gets OOM-killed at ~2GB RAM.
            parts = []
            for i in range(0, len(self.win_emb), 16):
                parts.extend(self.model.embed(self.win_emb[i:i + 16]))
            emb = np.array(parts)
            cache.parent.mkdir(exist_ok=True)
            np.save(cache, emb)
        self.win_emb = emb / np.linalg.norm(emb, axis=1, keepdims=True)
        self.win_owner = np.array(self.win_owner)

    def _top(self, scores, k=TOP_K):
        order = np.argsort(-np.asarray(scores))[:k]
        return [self.contexts[i] for i in order]

    def bm25(self, q, k=TOP_K):
        return self._top(self._bm25.get_scores(tok(q)), k)

    def dense(self, q, k=TOP_K):
        qe = np.array(list(self.model.embed([QUERY_PREFIX + q])))[0]
        qe = qe / np.linalg.norm(qe)
        win_scores = self.win_emb @ qe
        para_scores = np.zeros(len(self.contexts))
        np.maximum.at(para_scores, self.win_owner, win_scores)
        return self._top(para_scores, k)


def llm_client():
    from openai import OpenAI
    return OpenAI(api_key=os.environ["GROQ_API_KEY"], base_url="https://api.groq.com/openai/v1")


def generate(client, q, ctxs):
    ctx = "\n\n".join(f"[{i+1}] {c['text']}" for i, c in enumerate(ctxs))
    msg = ("Answer the question using ONLY the context. If the context does not contain the answer, "
           "say you do not know. Be brief.\n\nContext:\n" + ctx + "\n\nQuestion: " + q)
    for attempt in range(6):
        try:
            r = client.chat.completions.create(model=GENERATOR_MODEL, messages=[{"role": "user", "content": msg}],
                                               temperature=0, max_tokens=600)
            return (r.choices[0].message.content or "").strip()
        except Exception:
            time.sleep(5 * (attempt + 1))
    return ""


async def non_llm(rows):
    rec, prec = NonLLMContextRecall(), NonLLMContextPrecisionWithReference()
    out = []
    for r in rows:
        s = SingleTurnSample(retrieved_contexts=[c["text"] for c in r["dense_contexts"]],
                             reference_contexts=[r["reference_context"]])
        out.append((await rec.single_turn_ascore(s), await prec.single_turn_ascore(s)))
    return out


async def llm_judged(rows):
    from langchain_openai import ChatOpenAI
    from ragas.llms import LangchainLLMWrapper
    from ragas.metrics import Faithfulness, LLMContextRecall
    judge = LangchainLLMWrapper(ChatOpenAI(model=JUDGE_MODEL, api_key=os.environ["GROQ_API_KEY"],
                                           base_url="https://api.groq.com/openai/v1", temperature=0, max_retries=8))
    faith, crec = Faithfulness(llm=judge), LLMContextRecall(llm=judge)
    sem = asyncio.Semaphore(2)

    async def one(r):
      async with sem:
        s = SingleTurnSample(user_input=r["question"], response=r["answer"],
                             retrieved_contexts=[c["text"] for c in r["dense_contexts"]],
                             reference=r["reference_answer"])
        row = {}
        for name, m in (("faithfulness", faith), ("llm_context_recall", crec)):
            try:
                row[name] = await m.single_turn_ascore(s)
            except Exception as e:
                row[name] = None
                row[name + "_error"] = type(e).__name__
        return row

    return await asyncio.gather(*(one(r) for r in rows))


def mean(xs):
    xs = [x for x in xs if isinstance(x, (int, float))]
    return round(statistics.mean(xs), 4) if xs else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--summarize", action="store_true")
    ap.add_argument("--no-llm", action="store_true")
    a = ap.parse_args()
    if a.summarize:
        return summarize()
    contexts, questions = load_set()
    items = questions[a.offset: a.offset + a.limit] if a.limit else questions[a.offset:]
    ret = Retrievers(contexts)
    by_id = {c["id"]: c for c in contexts}
    rows = []
    for it in items:
        row = dict(it)
        row["reference_context"] = by_id[it["context_id"]]["text"]
        for name, fn in (("bm25", ret.bm25), ("dense", ret.dense)):
            ctxs = fn(it["question"])
            rank = next((i + 1 for i, c in enumerate(ctxs) if c["id"] == it["context_id"]), None)
            row[f"{name}_contexts"], row[f"{name}_rank"] = ctxs, rank
        rows.append(row)
    nl = asyncio.run(non_llm(rows))
    for r, (rc, pr) in zip(rows, nl):
        r["non_llm_context_recall"], r["non_llm_context_precision"] = rc, pr
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    if not a.no_llm and os.environ.get("GROQ_API_KEY"):
        from concurrent.futures import ThreadPoolExecutor
        client = llm_client()
        with ThreadPoolExecutor(6) as ex:
            answers = list(ex.map(lambda r: generate(client, r["question"], r["dense_contexts"]), rows))
        for r, ans in zip(rows, answers):
            r["answer"] = ans
            ref = r["reference_answer"].lower()
            r["answer_contains_reference"] = float(ref in ans.lower()) if ref else None
        for r, j in zip(rows, asyncio.run(llm_judged(rows))):
            r.update(j)
    (out / f"public_batch_{a.offset:03d}.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    print("batch", a.offset, "done:", len(rows), "samples")


def summarize():
    out = HERE / "results"
    rows = []
    for f in sorted(out.glob("public_batch_*.json")):
        rows += json.loads(f.read_text(encoding="utf-8"))
    # Overlay LLM-judged fields from partial judge runs (public_judge_*.json),
    # keyed by question, so a full no-LLM pass and judged subsets merge.
    judged = {}
    for f in sorted(out.glob("public_judge_*.json")):
        for r in json.loads(f.read_text(encoding="utf-8")):
            judged[r["question"]] = r
    for r in rows:
        jr = judged.get(r["question"])
        if jr:
            for k, v in jr.items():
                if k in ("answer", "answer_contains_reference", "faithfulness",
                         "llm_context_recall") or k.endswith("_error"):
                    r[k] = v
    contexts, _ = load_set()
    summary = {
        "dataset": "SQuAD v1.1 dev frozen sample (evaluation/public_eval_set.json)",
        "eval_set_size": len(rows), "corpus_contexts": len(contexts), "top_k": TOP_K,
        "embedding_model": EMBEDDING_MODEL,
        "hit_at_1_bm25": round(sum(1 for r in rows if r["bm25_rank"] == 1) / len(rows), 4),
        "hit_at_3_bm25": round(sum(1 for r in rows if r["bm25_rank"]) / len(rows), 4),
        "mrr_bm25": round(sum(1 / r["bm25_rank"] for r in rows if r["bm25_rank"]) / len(rows), 4),
        "hit_at_1_dense": round(sum(1 for r in rows if r["dense_rank"] == 1) / len(rows), 4),
        "hit_at_3_dense": round(sum(1 for r in rows if r["dense_rank"]) / len(rows), 4),
        "mrr_dense": round(sum(1 / r["dense_rank"] for r in rows if r["dense_rank"]) / len(rows), 4),
        "ragas_non_llm_context_recall": mean([r["non_llm_context_recall"] for r in rows]),
        "ragas_non_llm_context_precision": mean([r["non_llm_context_precision"] for r in rows]),
    }
    if any("faithfulness" in r for r in rows):
        summary.update({
            "generator_model": GENERATOR_MODEL, "judge_model": JUDGE_MODEL,
            "answer_contains_reference": mean([r.get("answer_contains_reference") for r in rows]),
            "ragas_faithfulness": mean([r.get("faithfulness") for r in rows]),
            "ragas_llm_context_recall": mean([r.get("llm_context_recall") for r in rows]),
            "judge_scored_samples": sum(1 for r in rows if r.get("faithfulness") is not None),
        })
    (out / "public_results.json").write_text(json.dumps({"summary": summary, "samples": rows}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
