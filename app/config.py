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

    # Email sending for approved applications.
    #   dry_run  (default) never sends; writes each email to OUTBOX_DIR as a .eml file
    #   redirect sends every email to EMAIL_REDIRECT_TO (your own inbox) for testing
    #   live     sends to the employer. Only set this when you are ready.
    email_mode: str = "dry_run"
    email_redirect_to: str | None = None
    outbox_dir: str = "outbox"
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None  # use an app password, never your main password
    smtp_from: str | None = None

    # Login sessions. Leave SECRET_KEY unset to auto-create one in SECRET_KEY_FILE.
    secret_key: str | None = None
    secret_key_file: str = ".secret_key"
    cookie_secure: bool = False  # set true if you serve the app over HTTPS

    # Gemini (free tier). Leave the key unset to run with the offline rule-based logic.
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.8-flash"


@lru_cache
def get_settings() -> Settings:
    return Settings()
