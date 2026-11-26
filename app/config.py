from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://majhet:majhet@localhost:5433/majhet"
    upload_dir: str = "uploads"
    max_resume_bytes: int = 5 * 1024 * 1024

    # Job discovery sources (public career-board APIs; edit in .env).
    greenhouse_boards: str = ("groww,razorpaysoftwareprivatelimited,druva,hackerrank,inmobi,"
                              "rubrik,databricks,zscaler,sigmoid,observeai")
    lever_companies: str = "zeta,paytm,meesho,cred"
    remotive_enabled: bool = True
    # Minimum minutes between fetches of the same source (Remotive asks for <= 4/day).
    discovery_cache_minutes: int = 60
    remotive_cache_minutes: int = 360

    # Claude. Leave the key unset to run with the offline rule-based planner.
    anthropic_api_key: str | None = None
    claude_model: str = "claude-opus-5-5"


@lru_cache
def get_settings() -> Settings:
    return Settings()
