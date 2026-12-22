"""CLI entrypoints for the Trend → Content Agent."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.markdown import Markdown

from .config import get_settings
from .pipeline import run_pipeline

app = typer.Typer(
    name="trend-content-agent",
    help="Monid discovers trends → local Qwen drafts → AiToEarn publishes to FB/IG/TikTok.",
    add_completion=False,
)
console = Console()


def _configure_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(level=level, format="%(levelname)s %(name)s: %(message)s")


@app.callback()
def main_callback() -> None:
    """Trend → Content Agent CLI."""


@app.command("run")
def run_cmd(
    dry_run: Optional[bool] = typer.Option(
        None,
        "--dry-run/--live",
        help="Override DRY_RUN from env. Default: use .env / DRY_RUN.",
    ),
    no_enrich: bool = typer.Option(False, help="Skip transcript/comment enrichment."),
    no_publish: bool = typer.Option(False, help="Stop after drafting outlines."),
    no_engage: bool = typer.Option(False, help="Skip engage stubs after publish."),
    schedule_minutes: Optional[int] = typer.Option(
        None,
        help="If set, schedule publish this many minutes ahead instead of publish-now.",
    ),
    report_dir: Path = typer.Option(
        Path("reports"),
        help="Directory for markdown run reports.",
    ),
    verbose: bool = typer.Option(False, "--verbose", "-v"),
) -> None:
    """Full loop: discover → draft → publish → report."""
    _configure_logging(verbose)
    settings = get_settings()
    if dry_run is not None:
        settings = settings.model_copy(update={"dry_run": dry_run})

    report = run_pipeline(
        settings,
        enrich=not no_enrich,
        publish=not no_publish,
        engage=not no_engage,
        schedule_minutes=schedule_minutes,
        report_dir=report_dir,
    )
    console.print(Markdown(report.to_markdown()))


@app.command("discover")
def discover_cmd(
    verbose: bool = typer.Option(False, "--verbose", "-v"),
) -> None:
    """Only run Monid discovery + hook scoring (no publish)."""
    _configure_logging(verbose)
    settings = get_settings()
    report = run_pipeline(
        settings,
        enrich=True,
        publish=False,
        engage=False,
        report_dir=Path("reports"),
    )
    console.print(Markdown(report.to_markdown()))


@app.command("check-config")
def check_config_cmd() -> None:
    """Print non-secret config status (keys present/missing only)."""
    settings = get_settings()
    rows = [
        ("MONID_API_KEY", "set" if settings.monid_api_key else "MISSING"),
        ("MONID_BASE_URL", settings.monid_base_url),
        ("MONID_FREE_PROVIDER", settings.monid_free_provider),
        ("AITOEARN_API_KEY", "set" if settings.aitoearn_api_key else "MISSING"),
        ("AITOEARN_BASE_URL", settings.aitoearn_base_url),
        ("AITOEARN_FACEBOOK_ACCOUNT_ID", "set" if settings.aitoearn_facebook_account_id else "MISSING"),
        ("AITOEARN_INSTAGRAM_ACCOUNT_ID", "set" if settings.aitoearn_instagram_account_id else "MISSING"),
        ("AITOEARN_TIKTOK_ACCOUNT_ID", "set" if settings.aitoearn_tiktok_account_id else "MISSING"),
        ("OLLAMA_BASE_URL", settings.ollama_base_url),
        ("OLLAMA_MODEL", settings.ollama_model),
        ("LLM_ENABLED", str(settings.llm_enabled)),
        ("NICHE_PROMPT", settings.niche_prompt),
        ("CONTENT_CHANNELS", ",".join(settings.channels)),
        ("DRY_RUN", str(settings.dry_run)),
    ]
    for key, value in rows:
        console.print(f"{key}: {value}")

    from .qwen_client import QwenClient

    with QwenClient(settings) as qwen:
        ping = qwen.ping()
    if ping.get("ok"):
        console.print(f"OLLAMA_STATUS: ready ({settings.ollama_model})")
    else:
        console.print(f"OLLAMA_STATUS: {ping.get('error')}")


if __name__ == "__main__":
    app()
