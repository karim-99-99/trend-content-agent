"""Score Monid trend items into ranked hooks for men's backpack branding/sales."""

from __future__ import annotations

import math
import re

from .models import ScoredHook, TrendItem

# Lightweight niche lexicon for men's backpack branding / sales content.
NICHE_TERMS = {
    "backpack",
    "bag",
    "edc",
    "carry",
    "commute",
    "travel",
    "laptop",
    "workbag",
    "rucksack",
    "daypack",
    "mens",
    "men's",
    "men",
    "style",
    "brand",
    "durable",
    "leather",
    "canvas",
    "waterproof",
    "pack",
}

BUY_INTENT = {
    "buy",
    "link",
    "price",
    "sale",
    "discount",
    "shop",
    "order",
    "where",
    "recommend",
    "worth",
    "review",
}


def _tokenize(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9']+", text.lower()) if len(t) > 1}


def _first_hook_line(item: TrendItem) -> str:
    for source in (item.transcript_excerpt, item.caption, item.title):
        if not source:
            continue
        line = source.strip().split("\n")[0].strip()
        # Prefer the opening sentence.
        sentence = re.split(r"(?<=[.!?])\s+", line)[0].strip()
        if sentence:
            return sentence[:180]
    return f"What if your everyday backpack actually worked as hard as you do?"


def score_hook(item: TrendItem) -> ScoredHook:
    """Heuristic score: reach + engagement + niche fit + buy-intent comments."""
    reasons: list[str] = []
    views = max(item.views, 0)
    likes = max(item.likes, 0)
    comments = max(item.comments_count, 0)

    reach = math.log10(views + 10)
    eng_rate = (likes + 2 * comments) / max(views, 1)
    engagement = min(eng_rate * 100.0, 15.0)

    blob = " ".join(
        [
            item.title,
            item.caption,
            item.transcript_excerpt,
            " ".join(item.top_comments),
        ]
    )
    tokens = _tokenize(blob)
    niche_hits = NICHE_TERMS & tokens
    niche = min(len(niche_hits) * 1.5, 12.0)
    if niche_hits:
        reasons.append(f"niche terms: {', '.join(sorted(niche_hits)[:6])}")

    buy_hits = BUY_INTENT & tokens
    intent = min(len(buy_hits) * 2.0, 10.0)
    if buy_hits:
        reasons.append(f"buy-intent signals: {', '.join(sorted(buy_hits)[:5])}")

    if views >= 50_000:
        reasons.append(f"strong reach ({views:,} views)")
    elif views >= 5_000:
        reasons.append(f"solid reach ({views:,} views)")

    if eng_rate >= 0.05:
        reasons.append(f"high engagement rate ({eng_rate:.1%})")

    # Prefer items that already have a sharp opening line.
    hook_line = _first_hook_line(item)
    opening_bonus = 2.0 if len(hook_line.split()) >= 6 else 0.0

    score = reach + engagement + niche + intent + opening_bonus
    if not reasons:
        reasons.append("baseline metrics only — enrich with transcript/comments when key is set")

    return ScoredHook(trend=item, score=round(score, 3), reasons=reasons, hook_line=hook_line)


def rank_hooks(items: list[TrendItem], *, top_n: int = 5) -> list[ScoredHook]:
    scored = [score_hook(item) for item in items]
    scored.sort(key=lambda h: h.score, reverse=True)
    return scored[:top_n]
