"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    """Runtime settings for the local prospecting server."""

    google_maps_api_key: str = ""
    prospecting_api_key: str = ""
    http_timeout_seconds: float = 8.0
    max_concurrent_checks: int = 5
    exports_dir: Path = Path("exports")


def get_settings() -> Settings:
    """Load `.env` and return current runtime settings."""
    load_dotenv()

    raw_timeout = os.getenv("HTTP_TIMEOUT_SECONDS", "8.0").strip()
    raw_concurrent = os.getenv("MAX_CONCURRENT_CHECKS", "5").strip()
    raw_exports = os.getenv("EXPORTS_DIR", "exports").strip() or "exports"

    try:
        timeout = max(1.0, float(raw_timeout))
    except ValueError:
        timeout = 8.0

    try:
        max_concurrent = max(1, int(raw_concurrent))
    except ValueError:
        max_concurrent = 5

    return Settings(
        google_maps_api_key=os.getenv("GOOGLE_MAPS_API_KEY", "").strip(),
        prospecting_api_key=os.getenv("PROSPECTING_API_KEY", "").strip(),
        http_timeout_seconds=timeout,
        max_concurrent_checks=max_concurrent,
        exports_dir=Path(raw_exports),
    )
