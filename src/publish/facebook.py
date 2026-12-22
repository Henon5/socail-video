"""Facebook Page publisher via Graph API. Dry-run safe.

VERIFY against docs/API_CONSTRAINTS.md before live use:
  * Page access token must be long-lived (60 days) and refreshable.
  * Endpoint shape: POST /{page_id}/videos (multipart, file field 'source').
  * Optional reels path: /{page_id}/video_reels (3-step init/upload/publish).
"""
from __future__ import annotations

import logging
from pathlib import Path

import requests

from .base import Publisher, PublishResult, classify_http

log = logging.getLogger(__name__)

_API = "https://graph.facebook.com"
_TIMEOUT_UPLOAD = 600
_TIMEOUT_API = 60


class FacebookPagePublisher(Publisher):
    def __init__(
        self,
        page_id: str,
        access_token: str,
        *,
        api_version: str = "v27.0",
        dry_run: bool = False,
    ) -> None:
        self.page_id = page_id
        self.access_token = access_token
        self.api_version = api_version
        self.dry_run = dry_run

    def publish(self, media_path: Path, caption: str, *, idempotency_key: str) -> PublishResult:
        media_path = Path(media_path)
        if not media_path.exists():
            return PublishResult(
                ok=False, error_class="media_rejected",
                error_message=f"missing file: {media_path}", retryable=False,
            )

        if self.dry_run:
            log.info("[DRY-RUN][facebook] post %s caption=%r key=%s",
                     media_path.name, caption[:80], idempotency_key[:12])
            return PublishResult(ok=True, platform_post_id=f"DRYRUN-FB-{idempotency_key[:8]}")

        url = f"{_API}/{self.api_version}/{self.page_id}/videos"
        data = {"description": caption, "access_token": self.access_token}

        try:
            with media_path.open("rb") as fh:
                files = {"source": (media_path.name, fh, "video/mp4")}
                resp = requests.post(url, data=data, files=files, timeout=_TIMEOUT_UPLOAD)
        except requests.RequestException as e:
            return PublishResult(
                ok=False, error_class="transient",
                error_message=f"network error: {e}", retryable=True,
            )

        if resp.status_code == 200:
            try:
                body = resp.json()
                post_id = body.get("id") or body.get("video_id") or "unknown"
            except ValueError:
                post_id = "unknown"
            return PublishResult(ok=True, platform_post_id=str(post_id))

        cls, retry = classify_http(resp.status_code)
        return PublishResult(
            ok=False, error_class=cls, retryable=retry,
            error_message=f"HTTP {resp.status_code}: {resp.text[:400]}",
        )
