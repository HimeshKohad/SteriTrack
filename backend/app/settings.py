from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import model_validator


class Settings(BaseSettings):
    database_url: str
    session_cookie_secure: bool = False
    session_ttl_hours: int = 10
    frontend_origin: str = "http://localhost:5173"
    environment: str = "development"
    serve_frontend: bool = False

    @model_validator(mode="after")
    def validate_hosted_configuration(self):
        if self.environment not in {"development", "production"}:
            raise ValueError("ENVIRONMENT must be development or production")
        if self.environment == "production":
            if not self.session_cookie_secure:
                raise ValueError("Production requires SESSION_COOKIE_SECURE=true")
            if not self.frontend_origin.startswith("https://"):
                raise ValueError("Production requires an HTTPS FRONTEND_ORIGIN")
            if not self.database_url.startswith("postgresql+psycopg://"):
                raise ValueError("Production requires a postgresql+psycopg DATABASE_URL")
        return self

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()

