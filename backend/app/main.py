import logging

from fastapi import FastAPI

from app.api import auth, knowledge_bases

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = FastAPI(title="RAG from Scratch", version="0.1.0")
app.include_router(auth.router)
app.include_router(knowledge_bases.router)


@app.get("/health")
def health():
    return {"status": "ok"}