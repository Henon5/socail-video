# API_CONSTRAINTS.md

> Fill every row from the current platform documentation. Include source URL
> and date checked. **Do not flip PUBLISH_DRY_RUN=false until this is complete.**

| Constraint | Facebook Page | TikTok | Source + date |
|---|---|---|---|
| Auth flow / token type | | | |
| Token lifetime / refresh | | | |
| Publish rate limit | | | |
| Max video size | | | |
| Max duration | | | |
| Min duration | | | |
| Aspect ratio / resolution | | | |
| Required audit / scope | | | |
| Endpoint shape (verify code) | | | |
| Caption length limit | | | |

## Code assumptions to verify

- `src/publish/facebook.py` — endpoint `/{page_id}/videos`, `source` field name, `description` field
- `src/publish/tiktok.py` — endpoints `/v2/post/publish/inbox/video/init/` (draft), `/v2/post/publish/video/init/` (direct) + PUT upload_url + privacy_level values
- `config/profiles.yaml` — every value marked "verify"
- Rate limiting: `POLL_SECONDS` and MAX_ATTEMPTS in `src/scheduler/queue.py`
