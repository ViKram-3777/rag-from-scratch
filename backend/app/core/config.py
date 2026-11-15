from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    redis_url: str = "redis://localhost:6379/0"
    secret_key: str
    access_token_expire_minutes: int = 60
    jwt_algorithm: str = "HS256"
    upload_dir: str = "/data/uploads"
    max_upload_mb: int = 25
    job_backend: str = "redis"            # "redis" | "inline" (tests)
    default_embedding_model: str = "bge-small-en-v1.5"
    embedding_batch_size: int = 32
    embedding_retry_attempts: int = 3
    embedding_retry_base_delay: float = 1.0
    hnsw_m: int = 16
    hnsw_ef_construction: int = 64
    exact_scan_threshold: int = 20000
    bm25_k1: float = 1.5
    bm25_b: float = 0.75
    llm_provider: str = "ollama"      # ollama | openai | anthropic | mock
    llm_model: str = "llama3.2:3b"
    llm_base_url: str = ""            # blank = the provider's default URL
    llm_api_key: str = ""             # set in .env, never in code
    llm_timeout_s: float = 60.0
    llm_context_window: int = 8192          # tokens the model can take (prompt + answer)
    llm_input_price_per_mtok: float = 0.0   # USD per million tokens; 0 for local models
    llm_output_price_per_mtok: float = 0.0

@lru_cache
def get_settings() -> Settings:
    return Settings()  # fails fast if SECRET_KEY / DATABASE_URL are missing