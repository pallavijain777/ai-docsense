from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore", env_ignore_empty=True)

    # database
    database_url: str = "postgresql+asyncpg://docsense_app:docsense_app_dev@localhost:5544/docsense"
    database_owner_url: str = "postgresql+psycopg://docsense_owner:docsense_owner_dev@localhost:5544/docsense"

    # session
    session_secret: str = "change-me"
    session_cookie: str = "docsense_session"
    session_max_age_s: int = 60 * 60 * 24
    cookie_secure: bool = False  # set true when hosted over HTTPS

    # providers
    default_provider: str = "anthropic"  # anthropic | azure_openai | fake
    anthropic_api_key: str = ""
    anthropic_model_fast: str = "claude-haiku-5-5"
    anthropic_model_strong: str = "claude-sonnet-5-5"
    azure_openai_endpoint: str = ""
    azure_openai_api_key: str = ""
    azure_openai_api_version: str = "2024-10-21"
    azure_openai_deployment_fast: str = ""
    azure_openai_deployment_strong: str = ""

    # Azure OpenAI prices per 1M tokens for YOUR deployments (Azure prices depend on the model you deployed).
    # Left empty = Azure calls are blocked, so spending caps can never be bypassed by an unpriced model.
    azure_price_fast_in_per_m: float | None = None
    azure_price_fast_out_per_m: float | None = None
    azure_price_strong_in_per_m: float | None = None
    azure_price_strong_out_per_m: float | None = None

    # spending caps (USD)
    cap_global_daily_usd: float = 2.0  # all public (website) calls per day
    cap_global_monthly_usd: float = 20.0  # everything, public + admin, per calendar month
    cap_session_daily_usd: float = 0.25  # one visitor session per day
    cap_admin_daily_usd: float = 10.0  # eval runs and maintenance from the CLI per day

    # limits
    max_question_chars: int = 600
    max_upload_mb: int = 10
    max_upload_pages: int = 60
    max_uploads_per_session: int = 3  # guests
    max_uploads_per_account: int = 25  # free accounts, per workspace

    # retrieval
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    child_chunk_tokens: int = 250
    parent_chunk_tokens: int = 1500
    search_candidates: int = 30  # per search method, before fusion
    rerank_candidates: int = 20  # fused candidates sent to the cross-encoder (CPU cost grows with this)
    rerank_top_k: int = 5

    data_dir: Path = REPO_ROOT / "data"


@lru_cache
def get_settings() -> Settings:
    return Settings()
