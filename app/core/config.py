from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_database_url(url: str) -> str:
    """Normalize a PostgreSQL URL for the installed synchronous psycopg2 driver.

    - ``postgres://`` and ``postgresql://`` become ``postgresql+psycopg2://``.
    - asyncpg-style ``postgresql+asyncpg://`` is converted to psycopg2 and
      ``ssl=require`` becomes ``sslmode=require``.
    - Neon URLs without an SSL parameter get ``sslmode=require``.
    """
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]

    parts = urlsplit(url)
    original_scheme = parts.scheme
    if original_scheme in {
        "postgresql",
        "postgresql+psycopg",
        "postgresql+asyncpg",
        "postgresql+psycopg_async",
    }:
        scheme = "postgresql+psycopg2"
    else:
        scheme = original_scheme

    query = parse_qsl(parts.query, keep_blank_values=True)
    if "asyncpg" in original_scheme:
        query = [("sslmode" if key == "ssl" else key, value) for key, value in query]

    if parts.hostname and parts.hostname.endswith(".neon.tech"):
        if not any(key in {"sslmode", "ssl"} for key, _ in query):
            query.append(("sslmode", "require"))

    return urlunsplit((scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


class Settings(BaseSettings):
    environment: str = "development"
    app_name: str = "Student Registration System"
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = ""

    database_url: str
    test_database_url: str | None = None

    secret_key: str
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    refresh_token_expire_days: int = 30
    password_setup_token_expire_hours: int = 24

    super_admin_email: str | None = None
    super_admin_password: str | None = None
    super_admin_phone: str | None = None
    super_admin_full_name: str = "System Administrator"
    seed_admin_email: str | None = None
    seed_admin_password: str | None = None
    seed_admin2_email: str | None = None
    seed_admin2_password: str | None = None
    seed_student_email: str | None = None
    seed_student_password: str | None = None

    max_document_size_bytes: int = 2 * 1024 * 1024

    rate_limit_login_attempts: int = 5
    rate_limit_login_window_seconds: int = 300
    rate_limit_registration_attempts: int = 5
    rate_limit_registration_window_seconds: int = 3600
    rate_limit_password_setup_attempts: int = 5
    rate_limit_password_setup_window_seconds: int = 900

    admission_letter_institution_name: str = "Student Registration System"
    admission_letter_institution_address: str = ""

    @field_validator("database_url", "test_database_url", mode="after")
    @classmethod
    def validate_database_url(cls, value: str | None) -> str | None:
        if not value:
            return value
        return normalize_database_url(value)

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
