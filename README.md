# RAG from Scratch

Ask questions about your own documents and get answers **with citations**, or an honest
"insufficient evidence" when the documents don't contain the answer.

Every stage of the retrieval-augmented generation pipeline is built by hand, without LangChain or
LlamaIndex, so each step can be seen, swapped and measured. Everything runs locally: Postgres +
pgvector, a Redis job queue, and a local LLM through Ollama.

## Features

- **Document ingestion:** PDF, DOCX, TXT, MD, CSV, JSON and HTML, checked by content (not extension), de-duplicated by hash
- **Five chunking strategies:** fixed, recursive, sentence, semantic and parent-child, with a preview before you commit
- **Embeddings:** bge-small/base, MiniLM, or a hashing baseline; background jobs with batching, retry and resume
- **Retrieval:** dense (pgvector, exact or HNSW), BM25 keyword search, and hybrid search with Reciprocal Rank Fusion
- **Query translation:** rewrite, expand, multi-query, decompose, step-back, HyDE, auto-routing and self-query metadata filters
- **Reranking:** lexical baseline or cross-encoders (MiniLM, bge-reranker)
- **Context building:** parent expansion, neighbouring chunks, overlap stitching, de-duplication and an "is this enough?" follow-up loop
- **Three answer modes:** Standard, Self-RAG (checks its own answer) and CRAG (fixes bad retrieval)
- **Honest answers:** citations are checked, claims are verified against the passages, and the system abstains or withholds an answer when the evidence is missing
- **Pipeline Visualizer:** every question records a timed trace, drawn as a 19-stage diagram
- **Evaluation Center:** test datasets, hit rate, MRR, nDCG, recall and precision, LLM-judged faithfulness, and side-by-side strategy comparison
- **Multi-user:** JWT auth with argon2 hashing; every query is scoped to the owner of the knowledge base

## Architecture

```
 Browser (React, :5173)
        │  /api/*  (Vite proxy)
        ▼
 ┌──────────────────────────┐        ┌──────────────────────┐
 │ backend  (FastAPI :8000) │──jobs──▶  redis (job queue)    │
 │ auth · KBs · upload ·    │        └──────────┬───────────┘
 │ search · ask · eval API  │                   │
 └──────┬───────────────────┘        ┌──────────▼───────────┐
        │ SQL                        │ worker (RQ)          │
        ▼                            │ queues: embeddings,  │
 ┌──────────────────────────┐        │         evaluation   │
 │ Postgres 16 + pgvector   │◀───────┤                      │
 └──────────────────────────┘        └──────────────────────┘
        ▲
        │ HTTP → host.docker.internal:11434
 Ollama on the host (llama3.2:3b)
```

**What happens when you ask a question:**

```
question → self-query filters → query translation → dense + BM25 → RRF fusion → rerank
         → context building → sufficiency check → relevance grading → (CRAG corrections)
         → token-budget assembly → generation with [n] citations → citation + support checks
         → answer / abstain / withhold → saved to history with the full trace
```

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2 |
| Storage | PostgreSQL 16 + pgvector (HNSW), Redis + RQ |
| ML | sentence-transformers (embedders and cross-encoders) |
| LLM | Ollama (default), any OpenAI-compatible API, Anthropic, or a deterministic mock for tests |
| Frontend | React 19, TypeScript, Vite 7, Tailwind CSS 4, TanStack Query 5, React Router 7 |
| Tests | pytest (184 tests), Vitest + Testing Library (67 tests) |

## Project structure

```
backend/app/
  api/               HTTP routes
  ingestion/         validation, extractors, cleaning, metadata, pipeline
  chunking/          five chunking strategies
  embeddings/        model catalog and embedders
  indexing/          background embedding jobs
  retrieval/         dense, BM25, fusion, filters, context, sufficiency
  query_translation/ techniques, router, self-query, advanced search
  reranking/         lexical and cross-encoder rerankers
  llm/               Ollama / OpenAI / Anthropic providers, mock
  generation/        answer engine, prompts, citations, verification, budget
  evaluation/        metrics, LLM judges, run orchestration
backend/alembic/     database migrations 0001–0006
backend/tests/       pytest suite
frontend/src/        pages, components, hooks, typed API client
samples/             small test documents
```
