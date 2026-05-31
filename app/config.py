"""Application settings.

Resolves DB credentials from the environment in the same shape the ECS task
definition provides:

- ENVIRONMENT (or NODE_ENV) - free-form label (development / production / local).
- DB_HOST                   - "host:port" string (RDS endpoint).
- DB_CREDENTIALS            - JSON string with keys "username", "password",
                              "dbname", "port" (sourced from Secrets Manager
                              by the ECS task definition's secrets block).

For local development without DB_CREDENTIALS, the app falls back to plain
DB_USER / DB_PASSWORD / DB_NAME / DB_PORT environment variables so docker-compose
and bare-metal development stay simple.
"""
from __future__ import annotations

import json
import os
from functools import cached_property, lru_cache
from typing import Any

from pydantic import BaseModel, Field, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class DBCredentials(BaseModel):
    username: str
    password: str
    dbname: str
    port: int = 5432


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    environment: str = Field(default="local")
    log_level: str = Field(default="INFO")

    db_host: str = Field(default="localhost:5432", alias="DB_HOST")
    db_credentials_raw: str | None = Field(default=None, alias="DB_CREDENTIALS")

    # Local-only fallback fields, used only when DB_CREDENTIALS is missing.
    db_user: str | None = Field(default=None, alias="DB_USER")
    db_password: str | None = Field(default=None, alias="DB_PASSWORD")
    db_name: str | None = Field(default=None, alias="DB_NAME")
    db_port: int | None = Field(default=None, alias="DB_PORT")

    @model_validator(mode="before")
    @classmethod
    def _prefer_node_env(cls, data: Any) -> Any:
        # ECS task definition currently sets NODE_ENV. If both are set NODE_ENV wins;
        # if only NODE_ENV is set, propagate it so the rest of the app can read
        # settings.environment uniformly.
        node_env = os.getenv("NODE_ENV")
        if node_env and isinstance(data, dict):
            data["environment"] = node_env
        return data

    @cached_property
    def db_credentials(self) -> DBCredentials:
        return _parse_db_credentials(self)

    @cached_property
    def db_dsn_async(self) -> str:
        creds = self.db_credentials
        host, port = _split_host_port(self.db_host, fallback_port=creds.port)
        return (
            f"postgresql+asyncpg://{creds.username}:{creds.password}"
            f"@{host}:{port}/{creds.dbname}"
        )

    @cached_property
    def db_dsn_sync(self) -> str:
        creds = self.db_credentials
        host, port = _split_host_port(self.db_host, fallback_port=creds.port)
        return (
            f"postgresql+psycopg2://{creds.username}:{creds.password}"
            f"@{host}:{port}/{creds.dbname}"
        )


def _parse_db_credentials(settings: Settings) -> DBCredentials:
    raw = settings.db_credentials_raw
    if raw:
        try:
            payload: dict[str, Any] = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                "DB_CREDENTIALS is set but is not valid JSON. "
                "Expected the Secrets Manager JSON shape: "
                '{"username","password","dbname","port"}'
            ) from exc
        try:
            return DBCredentials(**payload)
        except ValidationError as exc:
            raise RuntimeError(
                "DB_CREDENTIALS JSON is missing required fields "
                "(username / password / dbname / port)."
            ) from exc

    missing = [
        name
        for name, val in {
            "DB_USER": settings.db_user,
            "DB_PASSWORD": settings.db_password,
            "DB_NAME": settings.db_name,
        }.items()
        if not val
    ]
    if missing:
        raise RuntimeError(
            "DB credentials are not configured. Provide either DB_CREDENTIALS "
            f"(JSON) or the fallback variables. Missing: {', '.join(missing)}"
        )

    return DBCredentials(
        username=settings.db_user or "",
        password=settings.db_password or "",
        dbname=settings.db_name or "",
        port=settings.db_port or 5432,
    )


def _split_host_port(host_port: str, fallback_port: int) -> tuple[str, int]:
    if ":" in host_port:
        host, _, port_s = host_port.rpartition(":")
        try:
            return host, int(port_s)
        except ValueError:
            return host_port, fallback_port
    return host_port, fallback_port


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
