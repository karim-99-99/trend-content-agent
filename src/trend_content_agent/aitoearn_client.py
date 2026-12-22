"""AiToEarn International HTTP client (create / schedule / publish / engage stubs).

Public docs used:
- Site: https://aitoearn.ai (international — NOT https://aitoearn.cn)
- API key: https://docs.aitoearn.ai/en/use/api-key.md  (header: ``X-Api-Key``)
- Base URLs: https://docs.aitoearn.ai/en/api.md
- Publish flow: https://docs.aitoearn.ai/en/use/publish-flow.md
- Create flow: POST /api/v2/channels/publish/flows
- Publish now: POST /api/v2/channels/publish/tasks/{taskId}/publish-now
- Reschedule: PATCH /api/v2/channels/publish/tasks/{taskId}/publish-at
- Accounts: GET /api/v2/channels/accounts
- OpenAPI: https://docs.aitoearn.ai/openapi/zh/aitoearn.openapi.json

Engage (auto-replies / comment mining) is documented as a product capability via
the AiToEarn browser extension / MCP agent tools. The public OpenAPI snapshot
used for this scaffold has **no** comment/engage REST routes — ``engage()`` is
therefore an explicit stub until those endpoints are published or MCP is wired.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import httpx

from .config import Settings
from .models import ContentOutline, PublishResult

logger = logging.getLogger(__name__)


class AiToEarnClient:
    def __init__(self, settings: Settings, *, timeout: float = 60.0) -> None:
        self.settings = settings
        self.base_url = settings.aitoearn_base_url.rstrip("/")
        if "aitoearn.cn" in self.base_url.lower():
            raise ValueError("Refusing China site aitoearn.cn — use https://aitoearn.ai")
        self.last_stub_reason: str | None = None
        self._client = httpx.Client(
            base_url=self.base_url,
            timeout=timeout,
            headers=self._headers(),
        )

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        key = self.settings.aitoearn_api_key.strip()
        if key:
            headers["X-Api-Key"] = key
        return headers

    @property
    def configured(self) -> bool:
        return bool(self.settings.aitoearn_api_key.strip())

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> AiToEarnClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _ok(self, data: dict[str, Any]) -> dict[str, Any]:
        # AiToEarn business success is typically code === 0.
        code = data.get("code")
        if code not in (None, 0, "0"):
            raise RuntimeError(f"AiToEarn API business error: code={code} message={data.get('message')}")
        return data

    # --- Account / platform helpers -------------------------------------

    def list_accounts(self, types: list[str] | None = None) -> dict[str, Any]:
        if not self.configured:
            self.last_stub_reason = "AITOEARN_API_KEY not set; skipped list_accounts"
            return {"data": [], "stubbed": True, "reason": self.last_stub_reason}
        params: dict[str, Any] = {}
        if types:
            params["types"] = types
        resp = self._client.get("/api/v2/channels/accounts", params=params)
        resp.raise_for_status()
        return self._ok(resp.json())

    def list_platforms(self) -> dict[str, Any]:
        if not self.configured:
            self.last_stub_reason = "AITOEARN_API_KEY not set; skipped list_platforms"
            return {"data": [], "stubbed": True, "reason": self.last_stub_reason}
        resp = self._client.get("/api/v2/channels/platforms")
        resp.raise_for_status()
        return self._ok(resp.json())

    # --- Create / schedule / publish ------------------------------------

    def create_publish_flow(
        self,
        outline: ContentOutline,
        *,
        channels: list[str],
        publish_at: datetime | None = None,
        media_urls: list[str] | None = None,
        dry_run: bool | None = None,
    ) -> PublishResult:
        """Create a multi-platform publish flow (Facebook, Instagram, TikTok).

        ``content.media[].url`` must be publicly reachable when not dry-running.
        ``items[].accountId`` must come from ``list_accounts``.
        """
        dry = self.settings.dry_run if dry_run is None else dry_run
        caption = outline.as_caption()
        body: dict[str, Any] = {
            "content": {
                "title": outline.hook[:100],
                "body": caption,
                "media": [{"url": url} for url in (media_urls or [])],
            },
            "items": self._build_items(channels, outline),
        }
        if publish_at is not None:
            if publish_at.tzinfo is None:
                publish_at = publish_at.replace(tzinfo=timezone.utc)
            body["publishAt"] = publish_at.isoformat()

        if dry or not self.configured:
            reason = (
                "DRY_RUN=true; did not call AiToEarn"
                if dry
                else "AITOEARN_API_KEY not set; stubbed create_publish_flow"
            )
            self.last_stub_reason = reason
            return PublishResult(
                channel=",".join(channels),
                status="STUBBED" if not dry else "DRY_RUN",
                message=reason,
                stubbed=not dry,
                dry_run=dry,
                payload=body,
            )

        resp = self._client.post("/api/v2/channels/publish/flows", json=body)
        resp.raise_for_status()
        data = self._ok(resp.json())
        result = data.get("data") or {}
        tasks = result.get("tasks") or []
        task_id = tasks[0].get("id") if tasks else None
        return PublishResult(
            channel=",".join(channels),
            status="CREATED",
            flow_id=result.get("flowId") or result.get("flow_id"),
            task_id=task_id,
            message="Publish flow created",
            payload=data,
        )

    def publish_now(self, task_id: str, *, dry_run: bool | None = None) -> PublishResult:
        dry = self.settings.dry_run if dry_run is None else dry_run
        if dry or not self.configured:
            reason = "DRY_RUN or missing AITOEARN_API_KEY; skipped publish_now"
            return PublishResult(
                channel="unknown",
                status="DRY_RUN" if dry else "STUBBED",
                task_id=task_id,
                message=reason,
                stubbed=not dry,
                dry_run=dry,
            )
        resp = self._client.post(f"/api/v2/channels/publish/tasks/{task_id}/publish-now")
        resp.raise_for_status()
        data = self._ok(resp.json())
        return PublishResult(
            channel="unknown",
            status="PUBLISH_NOW",
            task_id=task_id,
            message="publish-now requested",
            payload=data,
        )

    def schedule(self, task_id: str, publish_at: datetime, *, dry_run: bool | None = None) -> PublishResult:
        dry = self.settings.dry_run if dry_run is None else dry_run
        if publish_at.tzinfo is None:
            publish_at = publish_at.replace(tzinfo=timezone.utc)
        body = {"publishAt": publish_at.isoformat()}
        if dry or not self.configured:
            return PublishResult(
                channel="unknown",
                status="DRY_RUN" if dry else "STUBBED",
                task_id=task_id,
                message="DRY_RUN or missing key; skipped schedule",
                stubbed=not dry,
                dry_run=dry,
                payload=body,
            )
        resp = self._client.patch(
            f"/api/v2/channels/publish/tasks/{task_id}/publish-at",
            json=body,
        )
        resp.raise_for_status()
        data = self._ok(resp.json())
        return PublishResult(
            channel="unknown",
            status="SCHEDULED",
            task_id=task_id,
            message=f"Rescheduled to {publish_at.isoformat()}",
            payload=data,
        )

    def get_flow(self, flow_id: str) -> dict[str, Any]:
        if not self.configured:
            return {"stubbed": True, "reason": "AITOEARN_API_KEY not set"}
        resp = self._client.get(f"/api/v2/channels/publish/flows/{flow_id}")
        resp.raise_for_status()
        return self._ok(resp.json())

    def engage(
        self,
        *,
        channel: str,
        post_ref: str | None = None,
        action: str = "monitor_comments",
        dry_run: bool | None = None,
    ) -> PublishResult:
        """Stub: public OpenAPI has no engage/comment REST routes yet.

        Product engage features (smart replies, comment mining) are available via
        AiToEarn MCP / browser extension. Wire those separately when ready.
        """
        dry = self.settings.dry_run if dry_run is None else dry_run
        msg = (
            "Engage REST not in public OpenAPI; use AiToEarn MCP/extension for "
            f"channel={channel} action={action} post_ref={post_ref or '-'}"
        )
        self.last_stub_reason = msg
        logger.warning(msg)
        return PublishResult(
            channel=channel,
            status="STUBBED_ENGAGE",
            message=msg,
            stubbed=True,
            dry_run=bool(dry),
            payload={"action": action, "post_ref": post_ref},
        )

    def _build_items(self, channels: list[str], outline: ContentOutline) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        caption = outline.as_caption()
        for channel in channels:
            account_id = self._account_id_for(channel)
            if channel == "facebook":
                items.append(
                    {
                        "platform": "facebook",
                        "accountId": account_id or "REPLACE_WITH_FACEBOOK_ACCOUNT_ID",
                        "option": {"content_category": "post"},
                        "overrides": {"title": outline.hook[:100], "body": caption},
                    }
                )
            elif channel == "instagram":
                items.append(
                    {
                        "platform": "instagram",
                        "accountId": account_id or "REPLACE_WITH_INSTAGRAM_ACCOUNT_ID",
                        "option": {
                            "media_type": "IMAGE",
                            "caption": caption[:2200],
                            "alt_text": outline.angle[:1000],
                        },
                        "overrides": {"body": caption},
                    }
                )
            elif channel == "tiktok":
                # Schema: https://docs.aitoearn.ai/openapi/zh/aitoearn.openapi.json
                # TikTok live publish typically needs video (or photo) media URLs.
                items.append(
                    {
                        "platform": "tiktok",
                        "accountId": account_id or "REPLACE_WITH_TIKTOK_ACCOUNT_ID",
                        "option": {
                            "privacy_level": "PUBLIC_TO_EVERYONE",
                            "disable_duet": False,
                            "disable_stitch": False,
                            "disable_comment": False,
                            "brand_organic_toggle": True,
                            "is_aigc": True,
                            "source": "PULL_FROM_URL",
                        },
                        "overrides": {
                            "title": outline.hook[:100],
                            "body": caption,
                        },
                    }
                )
        if not items:
            raise ValueError(
                "No supported channels in request (expected facebook, instagram, and/or tiktok)"
            )
        return items

    def _account_id_for(self, channel: str) -> str:
        if channel == "facebook":
            return self.settings.aitoearn_facebook_account_id.strip()
        if channel == "instagram":
            return self.settings.aitoearn_instagram_account_id.strip()
        if channel == "tiktok":
            return self.settings.aitoearn_tiktok_account_id.strip()
        return ""
