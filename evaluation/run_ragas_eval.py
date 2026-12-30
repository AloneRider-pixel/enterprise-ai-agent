"""Ragas evaluation over the synthetic support KB (evaluation/kb) and question set.

Pipeline under test, in order:
  paragraph chunks (title prepended) -> BM25 top-k -> generator LLM answers from retrieved chunks -> Ragas scores.
  BM25 is the sparse retrieval baseline. The service's own hybrid pgvector path needs a paid OpenAI key and is not
  what this run measures.

Metrics
  Non-LLM (no key): hit@k, MRR, Ragas NonLLMContextRecall, NonLLMContextPrecisionWithReference.
  LLM-judged (needs GROQ_API_KEY): Ragas Faithfulness, LLMContextRecall, FactualCorrectness-free subset.
Generator and judge are different models. Results go to evaluation/results/ragas_results.json.

Usage: GROQ_API_KEY=... python evaluation/run_ragas_eval.py [--limit N] [--no-llm]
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

from rank_bm25 import BM25Okapi  # noqa: E402
from ragas import SingleTurnSample  # noqa: E402
from ragas.metrics import NonLLMContextPrecisionWithReference, NonLLMContextRecall  # noqa: E402


GENERATOR_MODEL = "openai/gpt-oss-20b"
JUDGE_MODEL = "openai/gpt-oss-120b"
TOP_K = 3


def tok(s: str) -> list[str]:
    return re.findall(r"[a-z0-9$%.]+", s.lower())


def build_index():
    """One chunk per paragraph, with the document title prepended (KB is one fact per paragraph)."""
    chunks = []
    for path in sorted((HERE / "kb").glob("*.md")):
        title, *paras = [p.strip() for p in path.read_text(encoding="utf-8").split("\n\n") if p.strip()]
        for para in paras:
            chunks.append({"text": f"{title.lstrip('# ')}: {para}", "raw": para, "source": path.name})
    return chunks, BM25Okapi([tok(c["text"]) for c in chunks])


def retrieve(q, chunks, bm25, k=TOP_K):
    scores = bm25.get_scores(tok(q))
    order = sorted(range(len(chunks)), key=lambda i: -scores[i])[:k]
    return [chunks[i] for i in order]


def llm_client():
    from openai import OpenAI
    return OpenAI(api_key=os.environ["GROQ_API_KEY"], base_url="https://api.groq.com/openai/v1")


def generate(client, q, ctxs):
    ctx = "\n\n".join(f"[{i+1}] {c['text']}" for i, c in enumerate(ctxs))
    msg = ("Answer the support question using ONLY the context. If the context does not contain the answer, "
           "say you do not know. Be brief.\n\nContext:\n" + ctx + "\n\nQuestion: " + q)
    for attempt in range(6):
        try:
            r = client.chat.completions.create(model=GENERATOR_MODEL, messages=[{"role": "user", "content": msg}],
                                               temperature=0, max_tokens=600)
            return (r.choices[0].message.content or "").strip()
        except Exception:  # rate limits on the free tier
            time.sleep(5 * (attempt + 1))
    return ""


async def non_llm(rows):
    rec, prec = NonLLMContextRecall(), NonLLMContextPrecisionWithReference()
    out = []
    for r in rows:
        s = SingleTurnSample(retrieved_contexts=[c["text"] for c in r["contexts"]],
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
                             retrieved_contexts=[c["text"] for c in r["contexts"]], reference=r["reference_context"])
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
    ap.add_argument("--summarize", action="store_true", help="merge results/batch_*.json into ragas_results.json")
    ap.add_argument("--no-llm", action="store_true")
    a = ap.parse_args()
    items = [json.loads(l) for l in (HERE / "ragas_eval_set.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    if a.summarize:
        return summarize()
    items = items[a.offset: a.offset + a.limit] if a.limit else items[a.offset:]
    chunks, bm25 = build_index()
    rows = []
    for it in items:
        ctxs = retrieve(it["question"], chunks, bm25)
        texts = [c["text"] for c in ctxs]
        rank = next((i + 1 for i, t in enumerate(texts) if it["reference_context"] in t), None)
        rows.append({**it, "contexts": ctxs, "rank": rank})
    nl = asyncio.run(non_llm(rows))
    for r, (rc, pr) in zip(rows, nl):
        r["non_llm_context_recall"], r["non_llm_context_precision"] = rc, pr
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    if not a.no_llm and os.environ.get("GROQ_API_KEY"):
        from concurrent.futures import ThreadPoolExecutor
        client = llm_client()
        with ThreadPoolExecutor(6) as ex:
            answers = list(ex.map(lambda r: generate(client, r["question"], r["contexts"]), rows))
        for r, ans in zip(rows, answers):
            r["answer"] = ans
        for r, j in zip(rows, asyncio.run(llm_judged(rows))):
            r.update(j)
    (out / f"batch_{a.offset:03d}.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    print("batch", a.offset, "done:", len(rows), "samples")


def summarize():
    out = HERE / "results"
    rows = []
    for f in sorted(out.glob("batch_*.json")):
        rows += json.loads(f.read_text(encoding="utf-8"))
    chunks, _ = build_index()
    judged = any("faithfulness" in r for r in rows)
    summary = {
        "eval_set_size": len(rows), "kb_documents": len(list((HERE / "kb").glob("*.md"))), "kb_chunks": len(chunks), "top_k": TOP_K,
        "hit_at_1": round(sum(1 for r in rows if r["rank"] == 1) / len(rows), 4),
        "hit_at_3": round(sum(1 for r in rows if r["rank"]) / len(rows), 4),
        "mrr": round(sum(1 / r["rank"] for r in rows if r["rank"]) / len(rows), 4),
        "ragas_non_llm_context_recall": mean([r["non_llm_context_recall"] for r in rows]),
        "ragas_non_llm_context_precision": mean([r["non_llm_context_precision"] for r in rows]),
    }
    if judged:
        summary.update({
            "generator_model": GENERATOR_MODEL, "judge_model": JUDGE_MODEL,
            "ragas_faithfulness": mean([r.get("faithfulness") for r in rows]),
            "ragas_llm_context_recall": mean([r.get("llm_context_recall") for r in rows]),
            "judge_scored_samples": sum(1 for r in rows if r.get("faithfulness") is not None),
        })
    (out / "ragas_results.json").write_text(json.dumps({"summary": summary, "samples": rows}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
