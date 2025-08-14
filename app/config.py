from pydantic_settings import BaseSettings
from pydantic import Field


class Settings(BaseSettings):
    # Meta
    META_APP_ID: str | None = None
    META_APP_SECRET: str | None = None
    META_VERIFY_TOKEN: str = "changeme-verify-token"
    META_PAGE_ID: str | None = None
    META_IG_BUSINESS_ID: str | None = None
    META_PAGE_ACCESS_TOKEN: str | None = None
    META_GRAPH_VERSION: str = "v23.0"

    # LLM
    LLM_PROVIDER: str = "openai"   # openai|none
    OPENAI_API_KEY: str | None = None
    LLM_MODEL: str = "gpt-4o-mini"

    # Business
    DEFAULT_LOCALE: str = "ru"     # ru|ro
    MANAGER_NAME: str = "Менеджер"
    CONF_THRESHOLD: float = 0.6

    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8113

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
