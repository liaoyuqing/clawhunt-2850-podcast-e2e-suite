"""Environment-driven settings. Secrets are read from the process environment only."""
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    pg_schema: str | None
    redis_url: str | None
    storage_backend: str
    storage_dir: str
    s3_endpoint_url: str | None
    s3_bucket: str
    s3_access_key: str | None
    s3_secret_key: str | None
    s3_region: str
    feed_base_url: str
    token_ttl_hours: int
    license_token_secret: str


def load_settings() -> Settings:
    return Settings(
        database_url=os.environ.get("DATABASE_URL", "sqlite+pysqlite:///./_local/podcast.db"),
        pg_schema=os.environ.get("PG_SCHEMA") or None,
        redis_url=os.environ.get("REDIS_URL") or None,
        storage_backend=os.environ.get("STORAGE_BACKEND", "local"),
        storage_dir=os.environ.get("STORAGE_DIR", "./_local/storage"),
        s3_endpoint_url=os.environ.get("S3_ENDPOINT_URL") or None,
        s3_bucket=os.environ.get("S3_BUCKET", "podcast-media"),
        s3_access_key=os.environ.get("S3_ACCESS_KEY") or None,
        s3_secret_key=os.environ.get("S3_SECRET_KEY") or None,
        s3_region=os.environ.get("S3_REGION", "us-east-1"),
        feed_base_url=os.environ.get("FEED_BASE_URL", "https://podcast.example.com"),
        token_ttl_hours=int(os.environ.get("LICENSE_TOKEN_TTL_HOURS", "72")),
        license_token_secret=os.environ.get("LICENSE_TOKEN_SECRET", "local-dev-secret-not-for-production"),
    )


settings = load_settings()
