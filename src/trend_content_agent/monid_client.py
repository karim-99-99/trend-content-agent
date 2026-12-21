"""Monid HTTP client for Free Social trend discovery.

Public docs used:
- API overview: https://monid.ai/docs/api/overview
- Run: https://monid.ai/docs/api/run
- Free Social landing (endpoint paths): https://monid.ai/lp/free-social-api
- OpenAPI: https://monid.ai/openapi.json

Auth: ``Authorization: Bearer <MONID_API_KEY>`` against ``https://api.monid.ai``.

Free Social paths advertised on the landing page (called via ``POST /v1/run``):
- /free/tiktok/search, /free/tiktok/transcript, /free/tiktok/comments
- /free/youtube/search, /free/youtube/transcript, /free/youtube/comments
- /free/reddit/search, /free/reddit/comments

Without a live key we cannot confirm the exact ``provider`` slug or input schema
via ``POST /v1/discover`` / ``POST /v1/inspect``. Defaults are documented stubs;
set ``MONID_FREE_PROVIDER`` after you inspect the live catalog.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from .config import Settings
from .models import Platform, TrendItem

logger = logging.getLogger(__name__)

# Paths from https://monid.ai/lp/free-social-api
FREE_ENDPOINTS = {
    "tiktok_search": "/free/tiktok/search",
    "tiktok_transcript": "/free/tiktok/transcript",
    "tiktok_comments": "/free/tiktok/comments",
    "youtube_search": "/free/youtube/search",
    "youtube_transcript": "/free/youtube/transcript",
    "youtube_comments": "/free/youtube/comments",
    "reddit_search": "/free/reddit/search",
    "reddit_comments": "/free/reddit/comments",
}


class MonidClient:
    """Thin wrapper around Monid discover / inspect / run.

    When ``MONID_API_KEY`` is empty, methods return empty/stub results and set
    ``last_stub_reason`` so the pipeline can report the gap without inventing data.
    """

    def __init__(self, settings: Settings, *, timeout: float = 60.0) -> None:
        self.settings = settings
        self.base_url = settings.monid_base_url.rstrip("/")
        self.provider = settings.monid_free_provider
        self.last_stub_reason: str | None = None
        self._client = httpx.Client(
            base_url=self.base_url,
            timeout=timeout,
            headers=self._headers(),
        )

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        key = self.settings.monid_api_key.strip()
        if key:
            headers["Authorization"] = f"Bearer {key}"
        return headers

    @property
    def configured(self) -> bool:
        return bool(self.settings.monid_api_key.strip())

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> MonidClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # --- Core Monid API -------------------------------------------------

    def discover(self, query: str, *, limit: int = 5, tags: list[str] | None = None) -> dict[str, Any]:
        """POST /v1/discover — find endpoints (prefer tags=['free'] for Free Social)."""
        if not self.configured:
            self.last_stub_reason = "MONID_API_KEY not set; skipped discover"
            return {"results": [], "stubbed": True, "reason": self.last_stub_reason}
        body: dict[str, Any] = {"query": query, "limit": limit}
        if tags:
            body["tags"] = tags
        # Prefer the richer catalog endpoint; fall back to legacy /v1/discover.
        for path in ("/v1/discover/endpoints", "/v1/discover"):
            resp = self._client.post(path, json=body)
            if resp.status_code == 404 and path.endswith("/endpoints"):
                continue
            resp.raise_for_status()
            return resp.json()
        return {"results": []}

    def inspect(self, provider: str, endpoint: str) -> dict[str, Any]:
        """POST /v1/inspect — schema + price for one endpoint before run."""
        if not self.configured:
            self.last_stub_reason = "MONID_API_KEY not set; skipped inspect"
            return {"stubbed": True, "reason": self.last_stub_reason}
        resp = self._client.post(
            "/v1/inspect",
            json={"provider": provider, "endpoint": endpoint},
        )
        resp.raise_for_status()
        return resp.json()

    def run(
        self,
        endpoint: str,
        input_data: dict[str, Any] | None = None,
        *,
        provider: str | None = None,
        poll: bool = True,
        poll_interval: float = 3.0,
        max_polls: int = 40,
    ) -> dict[str, Any]:
        """POST /v1/run — execute an endpoint; poll when the provider is async (202)."""
        if not self.configured:
            self.last_stub_reason = (
                f"MONID_API_KEY not set; stubbed run for {provider or self.provider}{endpoint}"
            )
            return {
                "status": "STUBBED",
                "stubbed": True,
                "reason": self.last_stub_reason,
                "provider": provider or self.provider,
                "endpoint": endpoint,
                "output": None,
            }

        payload = {
            "provider": provider or self.provider,
            "endpoint": endpoint,
            "input": input_data or {},
        }
        resp = self._client.post("/v1/run", json=payload)
        if resp.status_code == 202 and poll:
            data = resp.json()
            run_id = data.get("runId") or data.get("run_id")
            if not run_id:
                resp.raise_for_status()
                return data
            return self._poll_run(str(run_id), interval=poll_interval, max_polls=max_polls)

        # Sync providers mirror provider HTTP status; still parse JSON body.
        try:
            data = resp.json()
        except ValueError:
            resp.raise_for_status()
            raise
        if resp.status_code >= 400 and not data.get("status"):
            resp.raise_for_status()
        return data

    def _poll_run(self, run_id: str, *, interval: float, max_polls: int) -> dict[str, Any]:
        import time

        terminal = {"COMPLETED", "FAILED", "BLOCKED", "STOPPED", "TIMED_OUT"}
        last: dict[str, Any] = {}
        for _ in range(max_polls):
            resp = self._client.get(f"/v1/runs/{run_id}")
            resp.raise_for_status()
            last = resp.json()
            if last.get("status") in terminal:
                return last
            time.sleep(interval)
        last["status"] = last.get("status", "TIMED_OUT")
        last["reason"] = last.get("reason") or "poll max_polls exceeded"
        return last

    # --- Free Social helpers --------------------------------------------

    def search_trends(self, query: str, *, platforms: list[str] | None = None) -> list[TrendItem]:
        """Search Free Social endpoints for a niche query and normalize results.

        Input field names (``query`` / ``q`` / ``search``) are best-effort until
        ``inspect`` confirms the live schema with a real key.
        """
        platforms = platforms or ["tiktok", "youtube", "reddit"]
        items: list[TrendItem] = []
        endpoint_map = {
            "tiktok": FREE_ENDPOINTS["tiktok_search"],
            "youtube": FREE_ENDPOINTS["youtube_search"],
            "reddit": FREE_ENDPOINTS["reddit_search"],
        }
        for platform in platforms:
            endpoint = endpoint_map.get(platform)
            if not endpoint:
                continue
            # Common input shapes; live schema should be confirmed via inspect().
            result = self.run(endpoint, {"query": query, "q": query, "search": query})
            if result.get("stubbed"):
                logger.warning("Monid search stubbed for %s: %s", platform, result.get("reason"))
                continue
            items.extend(self._normalize_search_output(result.get("output"), platform=platform))  # type: ignore[arg-type]
        return items

    def fetch_transcript(self, platform: Platform, video_id_or_url: str) -> str:
        key = {
            "tiktok": "tiktok_transcript",
            "youtube": "youtube_transcript",
        }.get(platform)
        if not key:
            return ""
        result = self.run(
            FREE_ENDPOINTS[key],
            {"id": video_id_or_url, "url": video_id_or_url, "videoId": video_id_or_url},
        )
        if result.get("stubbed"):
            return ""
        return self._extract_transcript(result.get("output"))

    def fetch_comments(self, platform: Platform, post_id_or_url: str) -> list[str]:
        key = {
            "tiktok": "tiktok_comments",
            "youtube": "youtube_comments",
            "reddit": "reddit_comments",
        }.get(platform)
        if not key:
            return []
        result = self.run(
            FREE_ENDPOINTS[key],
            {"id": post_id_or_url, "url": post_id_or_url, "postId": post_id_or_url},
        )
        if result.get("stubbed"):
            return []
        return self._extract_comments(result.get("output"))

    def enrich_item(self, item: TrendItem) -> TrendItem:
        """Attach transcript excerpt + top comments when IDs/URLs are available."""
        ref = item.url or item.id
        if not ref:
            return item
        if not item.transcript_excerpt:
            item.transcript_excerpt = self.fetch_transcript(item.platform, ref)[:800]
        if not item.top_comments:
            item.top_comments = self.fetch_comments(item.platform, ref)[:10]
        return item

    # --- Normalization --------------------------------------------------

    def _normalize_search_output(self, output: Any, *, platform: Platform) -> list[TrendItem]:
        if output is None:
            return []
        rows: list[Any]
        if isinstance(output, list):
            rows = output
        elif isinstance(output, dict):
            for key in ("results", "items", "data", "videos", "posts"):
                if isinstance(output.get(key), list):
                    rows = output[key]
                    break
            else:
                rows = [output]
        else:
            return []

        trends: list[TrendItem] = []
        for i, row in enumerate(rows):
            if not isinstance(row, dict):
                continue
            trends.append(
                TrendItem(
                    id=str(row.get("id") or row.get("videoId") or row.get("url") or f"{platform}-{i}"),
                    platform=platform,
                    title=str(row.get("title") or row.get("name") or ""),
                    caption=str(row.get("caption") or row.get("description") or row.get("text") or ""),
                    url=str(row.get("url") or row.get("link") or row.get("shareUrl") or ""),
                    creator=str(
                        row.get("creator")
                        or row.get("author")
                        or row.get("channel")
                        or row.get("username")
                        or ""
                    ),
                    views=int(row.get("views") or row.get("playCount") or row.get("viewCount") or 0),
                    likes=int(row.get("likes") or row.get("likeCount") or row.get("diggCount") or 0),
                    comments_count=int(
                        row.get("comments") or row.get("commentCount") or row.get("comments_count") or 0
                    ),
                    raw=row,
                )
            )
        return trends

    @staticmethod
    def _extract_transcript(output: Any) -> str:
        if output is None:
            return ""
        if isinstance(output, str):
            return output
        if isinstance(output, dict):
            for key in ("transcript", "text", "content", "fullText"):
                val = output.get(key)
                if isinstance(val, str):
                    return val
            segments = output.get("segments") or output.get("chunks")
            if isinstance(segments, list):
                parts = []
                for seg in segments:
                    if isinstance(seg, dict) and seg.get("text"):
                        parts.append(str(seg["text"]))
                    elif isinstance(seg, str):
                        parts.append(seg)
                return " ".join(parts)
        return ""

    @staticmethod
    def _extract_comments(output: Any) -> list[str]:
        if output is None:
            return []
        rows: list[Any]
        if isinstance(output, list):
            rows = output
        elif isinstance(output, dict):
            rows = output.get("comments") or output.get("items") or output.get("data") or []
        else:
            return []
        comments: list[str] = []
        for row in rows:
            if isinstance(row, str):
                comments.append(row)
            elif isinstance(row, dict):
                text = row.get("text") or row.get("body") or row.get("content") or row.get("comment")
                if text:
                    comments.append(str(text))
        return comments
