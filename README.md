# Trend → Content Agent

Small Python service that turns niche trend research into Facebook & Instagram posts for **men's backpack branding and sales**.

**Product split**

| Step | Tool | Role |
|------|------|------|
| Discover | [Monid Free Social API](https://monid.ai/lp/free-social-api) | Search + transcripts + comments (TikTok / YouTube / Reddit) |
| Ship | [AiToEarn International](https://aitoearn.ai) | Create → schedule/publish → engage on FB & IG |

> **Site lock:** this project uses **AiToEarn international** (`https://aitoearn.ai`), **not** the China site (`https://aitoearn.cn`).

References:

- AiToEarn open source: https://github.com/yikart/AiToEarn
- AiToEarn docs / API key: https://docs.aitoearn.ai/en/use/api-key.md
- Monid Free Social: https://monid.ai/lp/free-social-api?utm_source=freeapi.so
- Monid API: https://monid.ai/docs/api/overview

---

## Niche defaults

| Setting | Default |
|---------|---------|
| Niche | Men's backpack branding + selling |
| Channels | `facebook`, `instagram` |
| Seed queries | `men's backpack`, `backpack for men`, `everyday carry backpack`, `travel backpack men` |

Override via `.env` (`NICHE_PROMPT`, `CONTENT_CHANNELS`, `SEARCH_QUERIES`).

---

## Flow

```text
user/niche → Monid (search + transcripts + comments)
         → score top hooks + draft outline
         → AiToEarn (create → schedule/publish → engage stub)
         → markdown report
```

---

## Setup

```bash
git clone https://github.com/karim-99-99/trend-content-agent.git
cd trend-content-agent

python3 -m venv .venv
source .venv/bin/activate
pip install -e .

cp .env.example .env
# edit .env — add real keys (never commit .env)
```

### Required env vars

| Variable | Where to get it |
|----------|-----------------|
| `MONID_API_KEY` | https://app.monid.ai/access/api-keys |
| `AITOEARN_API_KEY` | https://aitoearn.ai → Developer → API Keys (`X-Api-Key`) |
| `AITOEARN_FACEBOOK_ACCOUNT_ID` | `GET https://aitoearn.ai/api/v2/channels/accounts` after authorizing FB |
| `AITOEARN_INSTAGRAM_ACCOUNT_ID` | Same accounts list after authorizing IG |

Optional:

| Variable | Meaning |
|----------|---------|
| `MONID_BASE_URL` | Default `https://api.monid.ai` |
| `MONID_FREE_PROVIDER` | Default `free` — **confirm** via Monid `POST /v1/discover` with `tags: ["free"]` |
| `AITOEARN_BASE_URL` | Must stay on `https://aitoearn.ai` |
| `DRY_RUN` | `true` (default) skips live AiToEarn writes |
| `TOP_HOOKS` | How many scored hooks to draft (default `5`) |

No real secrets are shipped in this repo. `.env.example` only has empty placeholders.

---

## Run

```bash
# Config sanity (shows set/MISSING, never prints secret values)
trend-content-agent check-config
# or: python main.py check-config

# Full loop in dry-run (default)
trend-content-agent run
python main.py run

# Discovery + draft only
trend-content-agent discover

# Live publish (requires keys + account IDs + reachable media URLs)
DRY_RUN=false trend-content-agent run --live

# Schedule instead of publish-now
trend-content-agent run --live --schedule-minutes 60
```

Reports are written under `reports/report-*.md`.

---

## Project layout

```text
src/trend_content_agent/
  config.py           # env-backed settings
  monid_client.py     # Monid discover / inspect / run + Free Social helpers
  hooks.py            # hook scoring for backpack niche
  draft.py            # FB/IG outline builder
  aitoearn_client.py  # international create / schedule / publish / engage stub
  pipeline.py         # discover → draft → publish → report
  cli.py              # Typer CLI
main.py
.env.example
```

---

## API notes & stubs

### Monid

- Auth: `Authorization: Bearer <MONID_API_KEY>`
- Base: `https://api.monid.ai`
- Core routes: `POST /v1/discover` (or `/v1/discover/endpoints`), `POST /v1/inspect`, `POST /v1/run`
- Free Social paths from the public landing page:
  - `/free/tiktok/search`, `/free/tiktok/transcript`, `/free/tiktok/comments`
  - `/free/youtube/search`, `/free/youtube/transcript`, `/free/youtube/comments`
  - `/free/reddit/search`, `/free/reddit/comments`

Without a live key this scaffold cannot confirm the exact `provider` slug or input JSON schema. After you add a key, run discover with `tags: ["free"]` and `inspect` each endpoint, then set `MONID_FREE_PROVIDER` if needed.

### AiToEarn (international)

- Auth: `X-Api-Key: <AITOEARN_API_KEY>`
- Base: `https://aitoearn.ai`
- Create: `POST /api/v2/channels/publish/flows`
- Publish now: `POST /api/v2/channels/publish/tasks/{taskId}/publish-now`
- Reschedule: `PATCH /api/v2/channels/publish/tasks/{taskId}/publish-at`
- Accounts: `GET /api/v2/channels/accounts`

**Engage:** product engage (smart replies / comment mining) is available via AiToEarn MCP / browser extension. The public OpenAPI used for this scaffold has **no** comment/engage REST routes, so `engage()` is an explicit stub that documents the gap.

**Media:** live publish requires publicly reachable `content.media[].url` values (upload via AiToEarn asset APIs or supply your own CDN URLs). Dry-run builds the payload without sending it.

---

## License

MIT
