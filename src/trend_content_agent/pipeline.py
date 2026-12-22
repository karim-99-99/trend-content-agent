"""Main loop: discover → draft → publish → report."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .aitoearn_client import AiToEarnClient
from .config import Settings
from .draft import draft_outlines
from .hooks import rank_hooks
from .models import PublishResult, RunReport, TrendItem
from .monid_client import MonidClient
from .qwen_client import QwenClient

logger = logging.getLogger(__name__)


def run_pipeline(
    settings: Settings,
    *,
    enrich: bool = True,
    publish: bool = True,
    engage: bool = True,
    schedule_minutes: int | None = None,
    report_dir: Path | None = None,
) -> RunReport:
    """Execute one discover → draft → publish → report cycle."""
    started = datetime.now(timezone.utc)
    notes: list[str] = []
    trends: list[TrendItem] = []

    with (
        MonidClient(settings) as monid,
        AiToEarnClient(settings) as aitoearn,
        QwenClient(settings) as qwen,
    ):
        if not monid.configured:
            notes.append(
                "MONID_API_KEY missing — discovery returned no live trends. "
                "Get a free key: https://app.monid.ai/access/api-keys "
                "(Free Social: https://monid.ai/lp/free-social-api)."
            )
        if not aitoearn.configured:
            notes.append(
                "AITOEARN_API_KEY missing — publish/engage stubbed. "
                "Create an international key at https://aitoearn.ai "
                "(docs: https://docs.aitoearn.ai/en/use/api-key.md)."
            )
        if settings.dry_run:
            notes.append("DRY_RUN=true — AiToEarn write calls are not sent.")

        llm: QwenClient | None = None
        if settings.llm_enabled:
            ping = qwen.ping()
            if ping.get("ok"):
                llm = qwen
                notes.append(f"Local Qwen ready: {settings.ollama_model} @ {settings.ollama_base_url}")
            else:
                notes.append(
                    f"Local Qwen unavailable ({ping.get('error')}). "
                    "Using template drafts. qwen2.5:7b is a model name, not an API key."
                )
        else:
            notes.append("LLM_ENABLED=false — using template drafts.")

        # 1) Discover
        for query in settings.queries:
            logger.info("Discovering trends for query=%r", query)
            found = monid.search_trends(query)
            trends.extend(found)

        # Deduplicate by URL/id
        seen: set[str] = set()
        unique: list[TrendItem] = []
        for item in trends:
            key = item.url or item.id
            if key in seen:
                continue
            seen.add(key)
            unique.append(item)
        trends = unique

        if enrich and trends and monid.configured:
            enriched: list[TrendItem] = []
            for item in trends[: max(settings.top_hooks * 3, 10)]:
                try:
                    enriched.append(monid.enrich_item(item))
                except Exception as exc:  # noqa: BLE001 — keep pipeline resilient
                    logger.warning("Enrich failed for %s: %s", item.id, exc)
                    enriched.append(item)
            # Keep remaining unenriched items
            enriched_ids = {e.id for e in enriched}
            trends = enriched + [t for t in trends if t.id not in enriched_ids]

        if monid.last_stub_reason:
            notes.append(f"Monid: {monid.last_stub_reason}")

        # 2) Score hooks + draft outlines
        hooks = rank_hooks(trends, top_n=settings.top_hooks)
        outlines = draft_outlines(hooks, channels=list(settings.channels), llm=llm)

        if not outlines:
            # Offline-friendly sample so the loop is demonstrable without keys.
            from .hooks import score_hook
            from .models import TrendItem as TI

            sample = TI(
                id="sample-mens-backpack",
                platform="tiktok",
                title="The only backpack I take on every work trip",
                caption="Commuter-proof men's backpack — laptop, gym shoes, clean look.",
                url="",
                creator="sample",
                views=120_000,
                likes=8_400,
                comments_count=320,
                transcript_excerpt=(
                    "I used to carry a different bag every day until I found one "
                    "that actually survives my commute."
                ),
                top_comments=["link please", "what size for a 16 inch laptop?"],
            )
            hooks = [score_hook(sample)]
            outlines = draft_outlines(hooks, channels=list(settings.channels), llm=llm)
            notes.append(
                "No live Monid results — generated one sample outline so draft/publish "
                "plumbing can be verified in dry-run."
            )

        # 3) Publish (and optional engage)
        publishes: list[PublishResult] = []
        if publish:
            publish_at = None
            if schedule_minutes and schedule_minutes > 0:
                publish_at = datetime.now(timezone.utc) + timedelta(minutes=schedule_minutes)

            for outline in outlines:
                result = aitoearn.create_publish_flow(
                    outline,
                    channels=list(settings.channels),
                    publish_at=publish_at,
                )
                publishes.append(result)

                if result.task_id and schedule_minutes and not settings.dry_run and aitoearn.configured:
                    publishes.append(
                        aitoearn.schedule(
                            result.task_id,
                            datetime.now(timezone.utc) + timedelta(minutes=schedule_minutes),
                        )
                    )
                elif result.task_id and not schedule_minutes and not settings.dry_run and aitoearn.configured:
                    publishes.append(aitoearn.publish_now(result.task_id))

                if engage:
                    for channel in settings.channels:
                        publishes.append(
                            aitoearn.engage(
                                channel=channel,
                                post_ref=result.flow_id or outline.source_url or outline.hook,
                                action="monitor_comments",
                            )
                        )

        if aitoearn.last_stub_reason:
            notes.append(f"AiToEarn: {aitoearn.last_stub_reason}")

    finished = datetime.now(timezone.utc)
    report = RunReport(
        started_at=started,
        finished_at=finished,
        niche=settings.niche_prompt,
        queries=list(settings.queries),
        trends_found=len(trends),
        hooks_selected=len(hooks),
        outlines=outlines,
        publishes=publishes,
        notes=notes,
    )

    if report_dir is not None:
        report_dir.mkdir(parents=True, exist_ok=True)
        stamp = started.strftime("%Y%m%dT%H%M%SZ")
        path = report_dir / f"report-{stamp}.md"
        path.write_text(report.to_markdown(), encoding="utf-8")
        logger.info("Wrote report to %s", path)

    return report
