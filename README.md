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
