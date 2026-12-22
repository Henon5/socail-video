"""Publisher interface + result type + error taxonomy."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

ErrorClass = Literal["auth", "rate_limit", "media_rejected", "transient", "unknown"]


@dataclass
class PublishResult:
    ok: bool
    platform_post_id: str | None = None
    error_class: ErrorClass | None = None
    error_message: str | None = None
    retryable: bool = False


class Publisher(ABC):
    """Common interface for every platform adapter.

    Contract:
      * `publish` never raises. All failures surface as PublishResult.
      * `error_class` must be one of the five values in ErrorClass.
      * `retryable` is True only for transient/rate_limit/unknown errors.
      * `idempotency_key` is passed through so adapters can embed it in the
        request where the platform supports it (TikTok publish_id) or refuse
        duplicate work locally (Facebook — we check the DB first, see queue).
    """

    @abstractmethod
    def publish(self, media_path: Path, caption: str, *, idempotency_key: str) -> PublishResult:
        ...


def classify_http(status_code: int) -> tuple[ErrorClass, bool]:
    """Map an HTTP status to (error_class, retryable)."""
    if status_code in (401, 403):
        return "auth", False
    if status_code == 429:
        return "rate_limit", True
    if 400 <= status_code < 500:
        return "media_rejected", False
    if 500 <= status_code < 600:
        return "transient", True
    return "unknown", True
