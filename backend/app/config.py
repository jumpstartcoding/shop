"""Application settings, read from environment variables (see .env.example)."""

from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: str = Field(default="development", description="development | test | production")
    database_url: str = "postgresql+psycopg://postgres@127.0.0.1:5433/shop"

    # Public URL of the site (CloudFront domain). Used to build customer links.
    public_base_url: str = "http://localhost:5173"

    # CloudFront adds this header on every /api request; the app rejects requests without it.
    # Leave empty in local development to disable the check.
    origin_secret: SecretStr = SecretStr("")

    session_idle_days: int = 7
    session_absolute_days: int = 30
    login_max_failures: int = 10
    login_lock_minutes: int = 15

    log_level: str = "INFO"

    # For showing the store to people before it opens: practice payments (unless Stripe test
    # keys are set), practice shipping labels, and emails that are kept but never sent.
    # Ignored once live Stripe keys are in place.
    demo_mode: bool = False

    # Files (product photos, logo).
    # "local" writes under files_dir (development/tests); "s3" uses files_bucket.
    storage_backend: str = "local"
    files_dir: str = ".files"
    files_bucket: str = ""
    aws_region: str = "us-east-1"

    # Email. "file" writes .eml files to <files_dir>/outbox for local development;
    # "ses" sends through Amazon SES; "disabled" records the attempt and sends nothing.
    email_backend: str = "file"
    # A bare address gets the shop name from Settings as its display name.
    email_from: str = "no-reply@example.com"

    # Background jobs. Empty runs them inline, in the same process (development and tests).
    job_queue_url: str = ""

    # Where the built website's index.html lives, for server-rendered product pages.
    # On AWS: the site bucket. Locally: a folder holding `npm run build` output.
    site_bucket: str = ""
    site_dir: str = "../frontend/dist"

    # Checkout. Stripe's shortest payment page is 30 minutes; stock is held a little longer.
    checkout_minutes: int = 31
    checkout_hold_grace_minutes: int = 10
    checkouts_per_hour: int = 20
    public_submissions_per_hour: int = 5

    # Shippo. Leave the token empty to enter tracking numbers by hand.
    shippo_api_token: SecretStr = SecretStr("")
    # Random string added to the webhook URL registered with Shippo.
    shippo_webhook_token: SecretStr = SecretStr("")

    # Stripe. Leave the secret key empty to run without online payments (development
    # then uses a pretend payment page).
    stripe_secret_key: SecretStr = SecretStr("")
    stripe_webhook_secret: SecretStr = SecretStr("")
    currency: str = "usd"

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        # Neon and most hosts hand out postgresql:// (or postgres://) URLs; use psycopg 3.
        for prefix in ("postgresql://", "postgres://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix) :]
        return v

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def cookie_secure(self) -> bool:
        # Browsers drop Secure cookies on plain-http localhost in some cases; production is HTTPS-only.
        return self.environment != "development"

    @property
    def stripe_configured(self) -> bool:
        return bool(
            self.stripe_secret_key.get_secret_value()
            and self.stripe_webhook_secret.get_secret_value()
        )

    @property
    def stripe_mode(self) -> str | None:
        key = self.stripe_secret_key.get_secret_value()
        if not key:
            return None
        return "live" if key.startswith(("sk_live_", "rk_live_")) else "test"

    @property
    def demo(self) -> bool:
        return self.demo_mode and self.stripe_mode != "live"

    @property
    def practice_services(self) -> bool:
        """Pretend providers may stand in for Stripe and Shippo."""
        return self.demo or not self.is_production

    @property
    def on_lambda(self) -> bool:
        import os

        return bool(os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))


@lru_cache
def get_settings() -> Settings:
    return Settings()
