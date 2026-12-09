from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

from app.scrub import remember

ROOT = Path(__file__).resolve().parent.parent

ExternalMode = Literal["live", "replay", "record"]


class Settings(BaseSettings):
    # Empty values in .env mean "not set".
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore", env_ignore_empty=True)

    @model_validator(mode="before")
    @classmethod
    def _trim(cls, values: dict) -> dict:
        """A pasted key often ends in a line break; blank means not set."""
        trimmed = {k: v.strip() if isinstance(v, str) else v for k, v in values.items()}
        address = trimmed.get("database_url")
        if isinstance(address, str):
            # Hosts often offer the address as a whole command: psql 'postgresql://...'
            trimmed["database_url"] = address.removeprefix("psql").strip().strip("'\"")
        return {k: v for k, v in trimmed.items() if v != ""}

    @model_validator(mode="after")
    def _hide_secrets(self):
        for name in type(self).model_fields:
            value = getattr(self, name)
            if isinstance(value, SecretStr):
                remember(value.get_secret_value().strip())
        password = make_url(self.database_url).password
        if password:  # the connection string is a secret too
            remember(self.database_url)
            remember(str(password))
        return self

    database_url: str = f"sqlite:///{(ROOT / 'var' / 'app.db').as_posix()}"
    storage_dir: Path = ROOT / "var" / "storage"
    call_cache_dir: Path = ROOT / "var" / "call_cache"

    # Replay is the default so that nothing spends money or needs a network by accident.
    external_calls: ExternalMode = "replay"
    external_cache_bypass: bool = False

    sarvam_api_key: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None
    jev_model: str = "typesafe/jev-1.14"  # closed decisions; pinned for repeatable runs
    openrouter_model: str = "openai/gpt-6-luna"  # any free-text task
    openrouter_fallback_model: str | None = None
    # A signature or stamp on some page, checked from a picture of it. Unsigned is rejected.
    require_signature: bool = True
    signature_model: str = "google/gemini-decision-1"
    # The same model reads the tax rules (docs/TAX_RULES.md, editable in the app) and the pages.
    check_tax: bool = True
    # Sign-in files for the inbox. Outside the project, so they are never committed.
    gmail_dir: Path = Path.home() / ".freight-ap"
    gmail_client_secret_path: Path | None = None
    gmail_mailbox: str | None = None

    # Asked for before an invoice is marked as paid. A shared demo password, not a sign-in.
    payment_password: SecretStr = SecretStr("zampcasestudy")
    # When set, every page and call needs this password (browser sign-in box). For hosting.
    site_password: SecretStr | None = None
    bank_fingerprint_key: SecretStr = SecretStr("dev-only-change-me")


@lru_cache
def get_settings() -> Settings:
    return Settings()
