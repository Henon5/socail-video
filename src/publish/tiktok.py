"""TikTok publisher via Content Posting API. Draft-first (D2). Dry-run safe.

VERIFY against docs/API_CONSTRAINTS.md before live use:
  * OAuth access token + refresh token flow.
  * Init endpoint: POST /v2/post/publish/inbox/video/init/ (draft)
    or /v2/post/publish/video/init/ (direct)
  * Upload: PUT to returned upload_url with Content-Range.
  * Mode: draft (Upload-to-inbox) requires 'upload' scope; direct post
    requires audit + 'video.publish' scope. Default mode=draft.
  * publish_id returned by init; call /v2/post/publish/status/fetch/ to poll
    completion (deferred — we record publish_id and move on; a Phase 5 job
    can poll it).
"""
from __future__ import annotations

import logging
from pathlib import Path

import requests

from .base import Publisher, PublishResult, classify_http

log = logging.getLogger(__name__)

_TT_API = "https://open.tiktokapis.com"
_TIMEOUT = 600


class TikTokPublisher(Publisher):
    def __init__(
        self,
        access_token: str,
        *,
        mode: str = "draft",           # "draft" | "direct"  (D2)
        dry_run: bool = False,
    ) -> None:
        if mode not in ("draft", "direct"):
            raise ValueError(f"mode must be 'draft' or 'direct', got {mode!r}")
        self.access_token = access_token
        self.mode = mode
        self.dry_run = dry_run

    def publish(self, media_path: Path, caption: str, *, idempotency_key: str) -> PublishResult:
        media_path = Path(media_path)
        if not media_path.exists():
            return PublishResult(
                ok=False, error_class="media_rejected",
                error_message=f"missing file: {media_path}", retryable=False,
            )

        if self.dry_run:
            log.info("[DRY-RUN][tiktok:%s] post %s caption=%r key=%s",
                     self.mode, media_path.name, caption[:80], idempotency_key[:12])
            return PublishResult(ok=True, platform_post_id=f"DRYRUN-TT-{idempotency_key[:8]}")

        size = media_path.stat().st_size
        init_url = f"{_TT_API}/v2/post/publish/inbox/video/init/"
        init_body = {
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": size,
                "chunk_size": size,
                "total_chunk_count": 1,
            },
        }
        if self.mode == "direct":   # a draft takes the file only; you add the rest in TikTok
            init_url = f"{_TT_API}/v2/post/publish/video/init/"
            init_body["post_info"] = {
                "title": caption[:2200],
                "privacy_level": "PUBLIC_TO_EVERYONE",
                "disable_duet": False,
                "disable_comment": False,
                "disable_stitch": False,
                "video_cover_timestamp_ms": 1000,
            }

        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }

        try:
            init_resp = requests.post(
                init_url,
                json=init_body, headers=headers, timeout=_TIMEOUT,
            )
        except requests.RequestException as e:
            return PublishResult(
                ok=False, error_class="transient",
                error_message=f"network error: {e}", retryable=True,
            )

        if init_resp.status_code != 200:
            cls, retry = classify_http(init_resp.status_code)
            return PublishResult(
                ok=False, error_class=cls, retryable=retry,
                error_message=f"init HTTP {init_resp.status_code}: {init_resp.text[:400]}",
            )

        try:
            data = init_resp.json().get("data", {})
            upload_url = data["upload_url"]
            publish_id = data["publish_id"]
        except (ValueError, KeyError) as e:
            return PublishResult(
                ok=False, error_class="unknown", retryable=True,
                error_message=f"unexpected init response: {e}",
            )

        # Single-shot upload (chunk_count=1)
        try:
            with media_path.open("rb") as fh:
                up_resp = requests.put(
                    upload_url,
                    data=fh,
                    headers={
                        "Content-Type": "video/mp4",
                        "Content-Range": f"bytes 0-{size - 1}/{size}",
                        "Content-Length": str(size),
                    },
                    timeout=_TIMEOUT,
                )
        except requests.RequestException as e:
            return PublishResult(
                ok=False, error_class="transient",
                error_message=f"upload network error: {e}", retryable=True,
            )

        if up_resp.status_code not in (200, 201, 204):
            cls, retry = classify_http(up_resp.status_code)
            return PublishResult(
                ok=False, error_class=cls, retryable=retry,
                error_message=f"upload HTTP {up_resp.status_code}: {up_resp.text[:400]}",
            )

        return PublishResult(ok=True, platform_post_id=str(publish_id))
