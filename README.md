# Enterprise AI Support Agent

A support agent over your own documents: hybrid retrieval with reranking, cited answers, LangGraph orchestration and JWT auth, with the evaluation published in the repo.

**Measured** on a 57-question eval set (synthetic KB, BM25 stand-in - scope and limits below): Hit@3 0.91, MRR 0.77, Ragas faithfulness 0.904. The backend suite is 82 test functions; CI is green at `e51b639`.

[![CI](https://github.com/AloneRider-pixel/enterprise-ai-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/AloneRider-pixel/enterprise-ai-agent/actions/workflows/ci.yml)
[![CodeQL](https://github.com/AloneRider-pixel/enterprise-ai-agent/actions/workflows/codeql.yml/badge.svg)](https://github.com/AloneRider-pixel/enterprise-ai-agent/actions/workflows/codeql.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Reference implementation of an enterprise AI support agent. It combines retrieval-augmented generation, LangGraph orchestration, authenticated APIs, document ingestion, memory, streaming, evaluation, and explicit safety boundaries.

## What the project demonstrates

- **Grounded RAG:** PDF/TXT/DOCX/Markdown ingestion, chunking, embeddings, hybrid retrieval, reranking, and citations.
- **Agent orchestration:** LangGraph state management with bounded tool execution for support workflows.
- **Security boundaries:** JWT authentication, role checks, rate limiting, prompt-injection defenses, bounded uploads, and owner-scoped resources.
- **Evaluation:** faithfulness, answer relevance, context recall, precision, latency, and cost instrumentation.
- **Delivery:** Dockerized PostgreSQL/pgvector, Redis, FastAPI, React/Vite, CodeQL, dependency review, and Scorecard.

## Architecture

```mermaid
graph TB
    UI[React + Vite] --> API[FastAPI]
    API --> AUTH[JWT / RBAC]
    API --> AGENT[LangGraph Agent]
    AGENT --> RAG[Hybrid RAG]
    AGENT --> TOOLS[Support Tools]
    RAG --> PG[(PostgreSQL + pgvector)]
    API --> REDIS[(Redis)]
    AGENT --> EVAL[Evaluation / telemetry]
```

The browser is a presentation layer. Authorization, provider credentials, persistence, and side-effect controls remain server-side.

## Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11, FastAPI, SQLAlchemy, asyncpg |
| AI | LangGraph, LangChain, OpenAI-compatible APIs |
| Retrieval | pgvector, BM25/full-text search, reranking |
| Data | PostgreSQL 16, Redis 7 |
| Frontend | React 18, Vite, Tailwind CSS |
| Auth | JWT / PyJWT |
| Delivery | Docker Compose, GitHub Actions |

## Repository map

```text
backend/
  app/agents/
  app/api/
  app/auth/
  app/middleware/
  app/rag/
  app/services/
  tests/
frontend/
evaluation/
scripts/
forgeai/
docs/
.github/workflows/
```

## Quick start

Prerequisites: Docker Compose.

```bash
git clone https://github.com/AloneRider-pixel/enterprise-ai-agent.git
cd enterprise-ai-agent
cp .env.example .env
docker compose up --build
```

Local services:

- Frontend: `http://localhost:3000`
- API: `http://localhost:8000`
- PostgreSQL: `localhost:5432`
- Redis: `localhost:6379`

Use only non-production credentials locally. Never commit secrets.

## Verification

Core backend checks:

```bash
cd backend
python -m ruff check app/ --select E,F --ignore E402,E501,F401,B008,S110
APP_ENV=test PYTHONPATH=. python -m pytest tests/ -v --tb=short --cov=app
```

The pytest suite needs a local PostgreSQL with the pgvector extension and the same dummy environment variables CI sets: `APP_ENV=test`, `OPENAI_API_KEY=test-key`, `SECRET_KEY`, `JWT_SECRET_KEY`, `DEFAULT_ADMIN_PASSWORD`, and `POSTGRES_HOST`/`POSTGRES_USER`/`POSTGRES_PASSWORD`/`POSTGRES_DB` pointing at that database.

Repository CI also validates the evaluation corpus, frontend build, and container images.

## Verified results

Counts below are read from the tree at commit `e51b639` (2026-12-25); each evaluation section carries the date of its own run.

**Test suite**
- 82 test functions across 15 test files, counted 2026-12-30. CI runs the full suite against PostgreSQL 16 + pgvector on Python 3.12 and is green at `e51b639`; the suite does not need a live Redis. It includes the API tests that require a real database (a fresh test database needs the CI init step `app.database init_database`; drop and recreate it before rerunning the full suite).
- Frontend: `npm run build` (Vite, Node 22) passes; the CI job "Frontend build" is green at `e51b639`.

**Evaluation corpus integrity**
- 5 checked-in cases across 4 categories. CI validates required fields, non-empty values and unique questions, and prints the corpus SHA-256 digest on every run. It does not enforce a fixed digest, so a structurally valid corpus edit requires a fresh review of any published results.
- Corpus fixtures are reproducible engineering tests, not production benchmarks (see [Evaluation integrity](#evaluation-integrity)).

## Ragas evaluation (57 questions)

An evaluation set and a [Ragas](https://docs.ragas.io) run live in `evaluation/`. Read the scope before the numbers.

**What was measured:** a small, key-free stand-in pipeline: paragraph chunks of a synthetic support knowledge base (13 documents, 57 chunks, all facts invented for a fictional company), BM25 top-3 retrieval, answers from `openai/gpt-oss-20b` (Groq free tier), judged by `openai/gpt-oss-120b`. It does **not** run the production hybrid pgvector retriever, which needs a paid OpenAI key.

| Metric | Score | Type |
|---|---|---|
| Hit@1 / Hit@3 / MRR (reference fact in retrieved chunks) | 0.67 / 0.91 / 0.77 | own, deterministic |
| Ragas NonLLMContextRecall | 0.912 | Ragas, no LLM |
| Ragas NonLLMContextPrecisionWithReference | 0.775 | Ragas, no LLM |
| Ragas LLMContextRecall | 0.912 | Ragas, LLM judge |
| Ragas Faithfulness | 0.904 | Ragas, LLM judge |

Eval-set size: **57 questions**, one per KB fact, written by the author as paraphrases (`evaluation/ragas_eval_set.jsonl`). Raw per-sample output: `evaluation/results/ragas_results.json`. Reproduce: `pip install -r evaluation/requirements-eval.txt`, then `GROQ_API_KEY=... python evaluation/run_ragas_eval.py --offset 0 --limit 6` in batches (free-tier token limits), then `--summarize`. Run on 2026-12-06.

**Limitations**
- 57 questions on a synthetic corpus written by the same author: a smoke test, not a benchmark, and not evidence of production quality.
- Retrieval missed the reference fact in the top 3 chunks for 5 of 57 questions, and faithfulness is 0 for answers where the model said "I don't know" and for at least one correct answer, so it understates quality and carries judge noise. One judge model, no repeat runs, no confidence intervals.
- BM25 on short, keyword-rich facts is an easy retrieval task. The production retriever and OpenAI embeddings were not evaluated.
- Answer relevancy and Ragas embedding metrics were not run (no free embedding endpoint wired in).
- While building this, the project's `TextChunker` was observed splitting mid-word at small chunk sizes (chunks starting with a cut-off letter), so the eval uses paragraph chunks instead. Not investigated further.

## Public-dataset and dense-retrieval evaluation (2026-12-06)

Two further evaluations live in `evaluation/`. Both use **free local embeddings** (fastembed, `BAAI/bge-small-en-v1.5`, runs on CPU, no API key) with cosine similarity - the same ranking pgvector's `<=>` operator computes, but run in numpy here, not inside the Postgres/pgvector service. The production hybrid retriever itself was still not run (it needs a paid OpenAI key).

**Real public dataset** (`evaluation/public_eval_set.json`, `run_public_eval.py`): a frozen sample of the [SQuAD v1.1](https://rajpurkar.github.io/SQuAD-explorer/) dev set (CC BY-SA 4.0) - 60 questions over a 288-paragraph corpus from 5 Wikipedia articles. Paragraphs are embedded in ~1000-char windows, max-pooled per paragraph.

| Retriever | Hit@1 | Hit@3 | MRR |
|---|---|---|---|
| BM25 | 0.733 | 0.883 | 0.808 |
| Dense (local embeddings) | 0.783 | 0.933 | 0.853 |

Answer path (dense retrieval -> `openai/gpt-oss-20b` answers -> `openai/gpt-oss-120b` Ragas judge): on the **18 of 60** questions the free-tier judge completed before its rate limit, faithfulness 0.944, LLM context recall 1.0, and the generated answer contained the gold answer text in 50% of cases. Raw output: `evaluation/results/public_results.json`.

**Dense vs BM25 on the synthetic KB** (`run_synthetic_dense.py`, same 57 questions as the Ragas run, deterministic, no LLM): dense retrieval reaches hit@1 **0.947**, hit@3 **1.000**, MRR **0.974**; BM25 measured by this script: hit@1 0.667, hit@3 0.930, MRR 0.781 (BM25 tie-breaking differs slightly from `run_ragas_eval.py`, hence the small difference from the table above). Raw output: `evaluation/results/synthetic_dense_retrieval.json`.

**Limitations**
- The SQuAD sample is 60 questions from 5 articles: real public data, but a small slice, and Wikipedia paragraphs are an easier domain than noisy enterprise docs.
- LLM-judged answer metrics cover only 18 of 60 SQuAD questions (Groq free-tier rate limits); treat them as indicative, not final.
- Dense retrieval used windowed embeddings with max pooling, not the repository's chunking or pgvector tables.
- Same single-judge and no-confidence-interval caveats as the Ragas section.

## Security model

Treat prompts, uploaded documents, retrieved text, model output, and tool arguments as untrusted inputs. Keep credentials server-side, enforce owner scoping, preserve authorization gates for side effects, and keep validation fail-closed.

See [SECURITY.md](SECURITY.md) and [docs/architecture.md](docs/architecture.md).

## Evaluation integrity

Checked-in evaluation fixtures provide reproducible engineering tests; they are not production benchmarks. Public quality or performance claims should include dataset, methodology, environment, sample count, and producing commit.

## Limitations

- Runs locally; there is no public deployment of this service.
- The evaluation corpus is intentionally small (5 checked-in cases across 4 categories), and the metric helpers are heuristic proxies, not model-graded judgments. The application's runtime evaluator uses the local metric helpers; Ragas is used only by the offline script in `evaluation/run_ragas_eval.py`. The JSON integrity fixture above has 5 cases, while the runtime evaluator uses 10 built-in samples from `backend/app/evaluation/dataset.py`. These are separate corpora.
- Prompt-injection safeguards are heuristic pattern checks; their presence is a code feature, not measured protection.
- Live answers require an OpenAI API key; the test suite runs without external calls.

## Embedded ForgeAI

The [forgeai/](forgeai/) directory contains a bounded pull-request risk-analysis implementation used within this repository. Its policy decisions remain deterministic, with automation subject to explicit authorization.

See [ForgeAI README](forgeai/README.md).

## Documentation

- [Architecture](docs/architecture.md)
- [Engineering notes](docs/ENGINEERING_NOTES.md)
- [Security](SECURITY.md)
- [Contributing](CONTRIBUTING.md)

## Development standard

Keep dependency constraints compatible, pin workflow actions to immutable commits, preserve deterministic tests, and never weaken validation to manufacture a passing build.

## License

MIT
