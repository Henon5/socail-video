"""Build publishers from config. Single place env vars are read for tokens."""
from __future__ import annotations

import os

from ..config import Config
from .base import Publisher
from .facebook import FacebookPagePublisher
from .tiktok import TikTokPublisher


def build_publishers(cfg: Config) -> dict[str, Publisher]:
    dry_run = os.getenv("PUBLISH_DRY_RUN", "true").lower() == "true"
    tiktok_mode = os.getenv("TIKTOK_MODE", "draft")

    fb = FacebookPagePublisher(
        page_id=os.getenv("FB_PAGE_ID", ""),
        access_token=os.getenv("FB_PAGE_TOKEN", ""),
        dry_run=dry_run,
    )
    tt = TikTokPublisher(
        access_token=os.getenv("TIKTOK_ACCESS_TOKEN", ""),
        mode=tiktok_mode,
        dry_run=dry_run,
    )
    return {"facebook": fb, "tiktok": tt}
