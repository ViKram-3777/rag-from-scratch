import logging

from fastapi import FastAPI

from app.api import auth, documents, evaluation, generation, indexing, knowledge_bases, query, retrieval

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = FastAPI(title="RAG from Scratch", version="0.1.0")
app.include_router(auth.router)
app.include_router(knowledge_bases.router)
app.include_router(documents.router)
app.include_router(indexing.router)
app.include_router(retrieval.router)
app.include_router(query.router)
app.include_router(generation.router)
app.include_router(evaluation.router)


@app.get("/health")
def health():
    return {"status": "ok"}