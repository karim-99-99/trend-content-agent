"""Local Qwen client via Ollama.

The user runs ``qwen2.5:7b`` on their own machine. That string is an Ollama
**model name**, not an API key. Default Ollama URL: ``http://127.0.0.1:11434``.

Docs: https://github.com/ollama/ollama/blob/main/docs/api.md
- GET  /api/tags
- POST /api/chat  (stream=false)
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

from .config import Settings
from .models import ContentOutline, ScoredHook

logger = logging.getLogger(__name__)


class QwenClient:
    def __init__(self, settings: Settings, *, timeout: float = 120.0) -> None:
        self.settings = settings
        self.base_url = settings.ollama_base_url.rstrip("/")
        self.model = settings.ollama_model.strip() or "qwen2.5:7b"
        self.last_error: str | None = None
        self._client = httpx.Client(base_url=self.base_url, timeout=timeout)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> QwenClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @property
    def enabled(self) -> bool:
        return bool(self.settings.llm_enabled and self.model)

    def ping(self) -> dict[str, Any]:
        """Return {ok, models, error} without raising."""
        if not self.enabled:
            return {"ok": False, "models": [], "error": "LLM_ENABLED=false"}
        try:
            resp = self._client.get("/api/tags")
            resp.raise_for_status()
            data = resp.json()
            models = [m.get("name", "") for m in data.get("models") or []]
            has_model = any(
                name == self.model or name.startswith(f"{self.model}")
                for name in models
            )
            if not has_model:
                return {
                    "ok": False,
                    "models": models,
                    "error": (
                        f"Ollama is up but model {self.model!r} is not pulled. "
                        f"Run: ollama pull {self.model}"
                    ),
                }
            return {"ok": True, "models": models, "error": None}
        except Exception as exc:  # noqa: BLE001
            self.last_error = str(exc)
            return {
                "ok": False,
                "models": [],
                "error": (
                    f"Cannot reach Ollama at {self.base_url}: {exc}. "
                    "Start it with `ollama serve` on the machine that has qwen2.5:7b."
                ),
            }

    def rewrite_outline(
        self,
        hook: ScoredHook,
        base: ContentOutline,
    ) -> ContentOutline:
        """Ask local Qwen to rewrite the outline. Returns ``base`` on any failure."""
        if not self.enabled:
            return base

        prompt = _build_prompt(hook, base)
        try:
            resp = self._client.post(
                "/api/chat",
                json={
                    "model": self.model,
                    "stream": False,
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "You write short social posts for a men's backpack brand. "
                                "Return ONLY valid JSON with keys: hook, angle, body, cta, hashtags. "
                                "hashtags is an array of strings without the # sign. "
                                "Keep TikTok energy: first line is a scroll-stopping hook. "
                                "No markdown fences."
                            ),
                        },
                        {"role": "user", "content": prompt},
                    ],
                },
            )
            resp.raise_for_status()
            content = (resp.json().get("message") or {}).get("content") or ""
            parsed = _parse_json_object(content)
            if not parsed:
                self.last_error = "Qwen returned non-JSON; kept template draft"
                logger.warning(self.last_error)
                return base
            hashtags = parsed.get("hashtags") or base.hashtags
            if isinstance(hashtags, str):
                hashtags = [h.strip().lstrip("#") for h in hashtags.split() if h.strip()]
            return ContentOutline(
                hook=str(parsed.get("hook") or base.hook)[:180],
                angle=str(parsed.get("angle") or base.angle),
                body=str(parsed.get("body") or base.body),
                cta=str(parsed.get("cta") or base.cta),
                hashtags=[str(h).lstrip("#") for h in hashtags][:8] or base.hashtags,
                channels=list(base.channels),
                source_url=base.source_url,
                source_score=base.source_score,
            )
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"Qwen rewrite failed: {exc}"
            logger.warning(self.last_error)
            return base


def _build_prompt(hook: ScoredHook, base: ContentOutline) -> str:
    trend = hook.trend
    comments = "; ".join(trend.top_comments[:5]) or "(none)"
    return (
        f"Niche: men's backpack branding and sales.\n"
        f"Channels: {', '.join(base.channels)}.\n"
        f"Viral source ({trend.platform}): {trend.title or trend.caption}\n"
        f"Opening line from trend: {hook.hook_line}\n"
        f"Transcript excerpt: {trend.transcript_excerpt[:500]}\n"
        f"Audience comments: {comments}\n"
        f"Current draft hook: {base.hook}\n"
        f"Current draft body: {base.body}\n"
        f"Current CTA: {base.cta}\n"
        "Rewrite so the first line can work as a TikTok hook, then still read well "
        "as a Facebook/Instagram caption. Sell the bag without sounding spammy."
    )


def _parse_json_object(text: str) -> dict[str, Any] | None:
    text = text.strip()
    if not text:
        return None
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.S)
    if fenced:
        text = fenced.group(1)
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            try:
                data = json.loads(text[start : end + 1])
                return data if isinstance(data, dict) else None
            except json.JSONDecodeError:
                return None
        return None
