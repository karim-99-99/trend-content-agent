"""Shared domain models for the discover → draft → publish → report loop."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


Platform = Literal["tiktok", "youtube", "reddit", "facebook", "instagram", "unknown"]


class TrendItem(BaseModel):
    """Normalized item from Monid search / transcript / comments calls."""

    id: str
    platform: Platform = "unknown"
    title: str = ""
    caption: str = ""
    url: str = ""
    creator: str = ""
    views: int = 0
    likes: int = 0
    comments_count: int = 0
    transcript_excerpt: str = ""
    top_comments: list[str] = Field(default_factory=list)
    raw: dict[str, Any] = Field(default_factory=dict)


class ScoredHook(BaseModel):
    trend: TrendItem
    score: float
    reasons: list[str] = Field(default_factory=list)
    hook_line: str = ""


class ContentOutline(BaseModel):
    """Draft outline ready for AiToEarn create / schedule / publish."""

    hook: str
    angle: str
    body: str
    cta: str
    hashtags: list[str] = Field(default_factory=list)
    channels: list[str] = Field(default_factory=list)
    source_url: str = ""
    source_score: float = 0.0

    def as_caption(self) -> str:
        tags = " ".join(f"#{t.lstrip('#')}" for t in self.hashtags)
        parts = [self.hook, "", self.body, "", self.cta]
        if tags:
            parts.extend(["", tags])
        return "\n".join(parts).strip()


class PublishResult(BaseModel):
    channel: str
    status: str
    flow_id: str | None = None
    task_id: str | None = None
    message: str = ""
    stubbed: bool = False
    dry_run: bool = False
    payload: dict[str, Any] = Field(default_factory=dict)


class RunReport(BaseModel):
    started_at: datetime
    finished_at: datetime
    niche: str
    queries: list[str]
    trends_found: int
    hooks_selected: int
    outlines: list[ContentOutline]
    publishes: list[PublishResult]
    notes: list[str] = Field(default_factory=list)

    def to_markdown(self) -> str:
        lines = [
            f"# Trend → Content run report",
            "",
            f"- Started: `{self.started_at.isoformat()}`",
            f"- Finished: `{self.finished_at.isoformat()}`",
            f"- Niche: {self.niche}",
            f"- Queries: {', '.join(self.queries)}",
            f"- Trends found: {self.trends_found}",
            f"- Hooks selected: {self.hooks_selected}",
            "",
            "## Outlines",
        ]
        for i, o in enumerate(self.outlines, 1):
            lines.extend(
                [
                    f"### {i}. {o.hook}",
                    f"- Angle: {o.angle}",
                    f"- CTA: {o.cta}",
                    f"- Channels: {', '.join(o.channels)}",
                    f"- Source: {o.source_url or '(none)'}",
                    f"- Score: {o.source_score:.2f}",
                    "",
                    o.body,
                    "",
                ]
            )
        lines.append("## Publish results")
        for p in self.publishes:
            lines.append(
                f"- **{p.channel}**: {p.status}"
                f"{' (dry-run)' if p.dry_run else ''}"
                f"{' [stub]' if p.stubbed else ''}"
                f" — {p.message}"
            )
        if self.notes:
            lines.extend(["", "## Notes", *[f"- {n}" for n in self.notes]])
        return "\n".join(lines) + "\n"
