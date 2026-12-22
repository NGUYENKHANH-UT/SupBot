from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

# Constants
CLEAN_VERSION = "1"

# chunk size and overlap
CHUNKING_PRESETS: dict[str, tuple[int, int]] = {
    "small": (400, 200),
    "auto": (800, 400),
    "large": (1200, 600),
}
IMAGE_MODES = ("strip", "vlm_caption")
DEFAULT_ZENDESK_BASE_URL = "https://support.optisigns.com"


class ConfigError(ValueError):
    """Configuration error (invalid environment variable, etc.)"""


@dataclass(frozen=True)
class Settings:
    openai_api_key: str | None
    zendesk_base_url: str
    chunking: str
    image_mode: str
    gcs_bucket: str | None
    gcp_region: str

    @property
    def chunk_size(self) -> int:
        return CHUNKING_PRESETS[self.chunking][0]

    @property
    def chunk_overlap(self) -> int:
        return CHUNKING_PRESETS[self.chunking][1]

    def config_fingerprint(self) -> str:
        return (
            f"v{CLEAN_VERSION}-c{self.chunk_size}o{self.chunk_overlap}"
            f"-{self.image_mode}"
        )


def load_settings(
    env: Mapping[str, str] | None = None,
    *,
    require_openai: bool,
) -> Settings:
    env = os.environ if env is None else env

    chunking = env.get("CHUNKING", "auto").strip().lower()
    if chunking not in CHUNKING_PRESETS:
        raise ConfigError(
            f"CHUNKING must be one of {list(CHUNKING_PRESETS)}, "
            f"received '{chunking}'"
        )

    image_mode = env.get("IMAGE_MODE", "strip").strip().lower()
    if image_mode not in IMAGE_MODES:
        raise ConfigError(
            f"IMAGE_MODE must be one of {list(IMAGE_MODES)}, "
            f"received '{image_mode}'"
        )

    base_url = env.get("ZENDESK_BASE_URL", DEFAULT_ZENDESK_BASE_URL).rstrip("/")
    if not base_url.startswith("https://"):
        raise ConfigError("ZENDESK_BASE_URL must start with https://")

    api_key = env.get("OPENAI_API_KEY") or None
    if require_openai and not api_key:
        raise ConfigError("OPENAI_API_KEY is missing (not needed when using --dry-run)")

    return Settings(
        openai_api_key=api_key,
        zendesk_base_url=base_url,
        chunking=chunking,
        image_mode=image_mode,
        gcs_bucket=env.get("GCS_BUCKET") or None,
        gcp_region=env.get("GCP_REGION", "asia-southeast1"),
    )