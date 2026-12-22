"""Turn scored hooks into FB/IG/TikTok outlines for men's backpack branding + sales."""

from __future__ import annotations

from .models import ContentOutline, ScoredHook
from .qwen_client import QwenClient

DEFAULT_HASHTAGS = [
    "MensBackpack",
    "EverydayCarry",
    "EDCbag",
    "MensStyle",
    "WorkBag",
    "TravelBackpack",
    "TikTokMadeMeBuyIt",
]


def draft_outline(hook: ScoredHook, *, channels: list[str]) -> ContentOutline:
    trend = hook.trend
    angle = _angle_from_reasons(hook.reasons)
    body = _body(hook)
    cta = (
        "Ready to upgrade your everyday carry? "
        "Shop the men's backpack that matches your commute — link in bio / comments."
    )
    return ContentOutline(
        hook=hook.hook_line,
        angle=angle,
        body=body,
        cta=cta,
        hashtags=DEFAULT_HASHTAGS[:7],
        channels=list(channels),
        source_url=trend.url,
        source_score=hook.score,
    )


def draft_outlines(
    hooks: list[ScoredHook],
    *,
    channels: list[str],
    llm: QwenClient | None = None,
) -> list[ContentOutline]:
    outlines: list[ContentOutline] = []
    for hook in hooks:
        outline = draft_outline(hook, channels=channels)
        if llm is not None:
            outline = llm.rewrite_outline(hook, outline)
        outlines.append(outline)
    return outlines


def _angle_from_reasons(reasons: list[str]) -> str:
    joined = " | ".join(reasons[:3]) if reasons else "brand story + product proof"
    return f"Men's backpack branding/sales — {joined}"


def _body(hook: ScoredHook) -> str:
    trend = hook.trend
    proof = ""
    if trend.transcript_excerpt:
        proof = f'Inspired by a top-performing opener: "{hook.hook_line}"'
    elif trend.caption:
        proof = f"Adapted from a high-signal caption on {trend.platform}."
    else:
        proof = "Built from niche trend signals for men's backpack shoppers."

    comment_line = ""
    if trend.top_comments:
        comment_line = f"\nAudience is asking things like: “{trend.top_comments[0][:120]}”"

    return (
        f"{proof}\n\n"
        "Show the bag in a real commute: laptop sleeve, weather-ready shell, "
        "clean silhouette that still looks sharp after 5pm.\n\n"
        "Brand beat: durability you feel on day one, not a logo shout.\n"
        "Sales beat: one clear offer (bundle / free shipping / limited colorway)."
        f"{comment_line}"
    )
