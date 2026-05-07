# JIA — Job Intelligence Agent

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![CI](https://github.com/job-intelligence-agent/job-intelligence-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/job-intelligence-agent/job-intelligence-agent/actions/workflows/ci.yml)
[![Python 3.11](https://img.shields.io/badge/python-3.11-blue.svg)](https://www.python.org/downloads/)
[![Docker Compose](https://img.shields.io/badge/docker-compose-2496ED.svg)](https://docs.docker.com/compose/)
[![Code of Conduct](https://img.shields.io/badge/code%20of%20conduct-Contributor%20Covenant%202.1-purple.svg)](CODE_OF_CONDUCT.md)

> A locally-run pipeline that scrapes job postings, scores skills against AI displacement risk,
> compares your resume to live market demand, and surfaces honest signal — not vanity metrics.

JIA exists for one purpose: **show people where they stand in a labor market being reshaped
by AI, what AI is replacing at what speed, and how to work alongside AI rather than compete
with it.** Every feature serves that mission. Anything that weakens signal quality —
fabricated trend lines, hardcoded "future projections", or scrapers that report success on
silent failure — is treated as a bug, not a feature.

This README is the operator's manual. Sections are ordered shallow-first (read top-down to
get running), then deep (data model + contributing). A separate **Troubleshooting** section
at the bottom collects the curl one-liners and debug snippets you'll want when something
breaks.

## 🤖 The elephant in the repo

A tool that scores how much AI is replacing humans was, in significant part, **built with AI
assistance**. Several commits in this repo's history credit "Claude" as a co-author. Yes, we
are aware of the recursion. No, we did not stop to install the irony alarm.

Here's the honest split:

- **Architectural decisions, mission, editorial calls** about what to build and what fakery
  to *delete* — those are human. ("Don't multiply `urgency_now` by 1.2 and call it a 12-month
  forecast" was a human-vetoed idea, not a machine-generated one.)
- **The code those decisions produced** — a human–AI collaboration. Every line shipped
  here was reviewed and merged by a human.
- **The displacement scores you'll see in the UI** — produced by an LLM at scan time, with
  honest confidence labels. Read [`backend/agents/displacement_agent.py`](backend/agents/displacement_agent.py)
  and the prompt it uses if you want to know exactly what's being asked.

If your reaction is *"so the tool that tells me my skills will be replaced by AI was made
by AI?"* — yes. Welcome to 2026. You will see this disclosure on more software in the
coming years; better to be early and obvious about it than late and sheepish.

If your reaction is *"can I trust the output, then?"* — JIA's pitch is the same answer any
honest tool gives: don't trust, verify. Run a scan, compare the displacement scores against
your own intuition, sanity-check the gap analysis, look at the source code. The tool's
value is in the data you can verify, not the bibliography.

## Project documents

| Document | Purpose |
|---|---|
| [`README.md`](README.md) | This file — full operator's manual |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | How to propose changes, code style, scraper review process |
| [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) | Behavioural expectations (Contributor Covenant 2.1) |
| [`SECURITY.md`](SECURITY.md) | How to report security vulnerabilities |
| [`ETHICS.md`](ETHICS.md) | Binding rules for adding scrape sources |
| [`LEGAL.md`](LEGAL.md) | Per-source ToS posture |
| [`CHANGELOG.md`](CHANGELOG.md) | Release history (Keep-a-Changelog format) |
| [`V2_ROADMAP.md`](V2_ROADMAP.md) | What's planned for v2; what's explicitly off the table for v1 |
| [`LICENSE`](LICENSE) | MIT |

---

## Table of contents

1. [What JIA does](#what-jia-does)
2. [Architecture at a glance](#architecture-at-a-glance)
3. [Quickstart](#quickstart)
4. [The 11-step pipeline](#the-11-step-pipeline)
5. [Scan tiers](#scan-tiers)
6. [External signal sources](#external-signal-sources)
7. [Data model](#data-model)
8. [Frontend pages](#frontend-pages)
9. [Configuration reference](#configuration-reference)
10. [Operating JIA](#operating-jia)
11. [Anti-detection / human-pacing layer](#anti-detection--human-pacing-layer)
12. [Contributing](#contributing)
13. [Troubleshooting](#troubleshooting)
14. [Ethics & legal](#ethics--legal)

---

## What JIA does

Given a resume and a target role, JIA:

- **Scrapes** live job postings from 8 sources: Greenhouse, Lever, Indeed, Naukri,
  LinkedIn (guest API), Glassdoor, ZipRecruiter, Google Jobs.
- **Extracts** skills via a taxonomy-first NLP layer, with optional LLM fallback for
  unresolved tokens.
- **Scores** every unique skill against AI displacement risk (LLM-based, double-scored
  for reliability, 30-day cache).
- **Plots** each skill on a 4-quadrant matrix (`future_proof` / `leverage` / `endangered` /
  `commoditized`).
- **Compares** your resume's skills against live market demand and surfaces gaps with
  bridge recommendations.
- **Tracks history** — every scan adds to a long-term `skill_observations` table that
  drives the Trending page's real hiring timeline.
- **Cross-references** hiring data against 8 external practitioner-signal sources
  (Hacker News, GitHub, Stack Overflow, arXiv, Reddit, npm/PyPI, Medium, Hacker9) to
  reveal where developer attention leads or lags actual hiring.

JIA is **single-user, self-hosted, and local by default.** Your data never leaves your
machine except for the LLM API calls (OpenRouter) and the public scrape requests.

---

## Architecture at a glance

```
┌─────────────────────────────────────────────────────────────────────────┐
│  Frontend (React + Vite + TypeScript + Recharts + D3)                  │
│  Upload · Scan · Results · Skill Forecast · Gaps · Trending · History  │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    │  REST + Server-Sent Events
┌───────────────────────────────────▼─────────────────────────────────────┐
│  Backend (FastAPI + SQLAlchemy + Alembic)                              │
│                                                                         │
│  ┌──────────┐    ┌──────────┐    ┌──────────┐    ┌──────────┐         │
│  │ Resume   │───▶│ Scrape   │───▶│   NLP    │───▶│Displace- │         │
│  │ Agent    │    │ Agent    │    │  Agent   │    │ ment     │         │
│  └──────────┘    └────┬─────┘    └────┬─────┘    └────┬─────┘         │
│                       │               │               │                │
│                       ▼               ▼               ▼                │
│                  ┌──────────┐    ┌──────────┐    ┌──────────┐         │
│                  │  Dedup + │    │skill_obs │    │ LLM      │         │
│                  │ normalise│    │ table    │    │ cache    │         │
│                  └──────────┘    └──────────┘    └──────────┘         │
│                                                       │                │
│  ┌──────────┐    ┌──────────┐                        ▼                │
│  │ Gap      │◀───│  Report  │  ◀────────────────  Skills + scan       │
│  │ Agent    │    │  Agent   │                                          │
│  └──────────┘    └──────────┘                                          │
│                                                                         │
│  Stealth: env_detect · fingerprint_rotator · block_detector ·          │
│           header_forge · human_pacing · playwright_human               │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                              SQLite (default) / Postgres
                              + Redis (Celery future use)
```

Every stage writes a checkpoint to the `scans` table, so the Server-Sent Events stream
can render live progress (`current_operation`, per-stage cursors, source-by-source
completion).

---

## Quickstart

Three minutes from `git clone` to your first scan. Runs anywhere Docker runs:

| Platform | Status | Notes |
|---|---|---|
| **Linux** (native) | ✅ Fully supported | Recommended for production scraping (host networking unlocks Workday) |
| **Windows + Docker Desktop** | ✅ Fully supported | Use the WSL2 backend in Docker Desktop's settings if available; Hyper-V backend also works |
| **Windows + WSL2 + Docker** | ✅ Fully supported | Recommended for Windows developers |
| **macOS + Docker Desktop** (Intel or Apple Silicon) | ✅ Fully supported | Same as Windows Docker Desktop |
| **Bare-metal / Linux server (no Docker)** | ⚠️ Possible | Run uvicorn + npm dev directly; not the documented path |

### Prerequisites

- **Docker** + **Docker Compose** (v2). Test with `docker compose version`.
- An **OpenRouter API key** ([openrouter.ai](https://openrouter.ai/)) for the LLM calls.
  Free tier works for several scans; the deep scan tier costs ~$0.03 in tokens.
- ~2 GB free disk for images, browser binaries, and SQLite data.

**Windows users:** the shell commands below are written for bash. The most painless
options are **Git Bash** (installs alongside Git for Windows), **WSL2** (recommended
for any Docker Desktop user), or **PowerShell 7+** (modern PowerShell ships `curl.exe`
that behaves close enough). In bare `cmd.exe` some pipes won't work as written.

### 1. Clone and configure

```bash
git clone https://github.com/job-intelligence-agent/job-intelligence-agent.git
cd job-intelligence-agent
cp .env.example .env   # if missing, see Configuration Reference below
```

Edit `.env`:

```ini
OPENROUTER_API_KEYS=sk-or-v1-your-key-here
LLM_MODEL=openai/gpt-4o-mini
DAILY_SPEND_CAP_USD=5.00
SCAN_SPEND_CAP_USD=2.00
```

The spend caps stop a runaway scan at the configured dollar amount — adjust to taste.

### 2. Bring up the stack

```bash
docker compose up --build
```

First build takes ~2 minutes (Playwright Chromium + Python deps + spaCy model). After that
restarts are under 10 seconds.

You should see four services healthy:

| Service | Port | Purpose |
|---|---|---|
| `backend` | 8000 | FastAPI — REST + SSE |
| `frontend` | 5173 | Vite dev server (React UI) |
| `redis` | 6379 (localhost) | Cache / future Celery |
| `celery` | — | Worker process (idle until tasks land) |

### 3. Run your first scan

Open **http://localhost:5173** in your browser. The flow is:

1. **Upload** — drop in a resume PDF. Parsed locally; PII is scrubbed before any LLM call.
2. **Scan** — pick a tier (Quick / Standard / Deep), confirm the role target, click Start.
   The progress bar shows real time updates via Server-Sent Events.
3. **Results** — paginated job cards filtered to your domain.
4. **Skill Forecast** — every skill placed on the displacement quadrant matrix.
5. **Gaps** — what to learn, ordered by market demand × AI-resilience.
6. **Trending** — real hiring timeline, divergence cards (Interest vs Hiring), market map.
7. **History** — every prior scan with cost, jobs, drift score.

### 4. Verify everything works

After your first scan, sanity-check the system from the Admin tab — or via the
[Troubleshooting](#troubleshooting) curl commands.

---

## The 11-step pipeline

Each scan runs the same sequence. Failures at any step are caught and surfaced via the
SSE stream + Admin source-health page.

| # | Stage | Agent | What happens |
|---|---|---|---|
| 1 | **init_scan** | checkpoint | Create scan row, init per-source progress, mark `in_progress` |
| 2 | **load resume** | resume_agent | Pull most recent parsed resume profile (skills + title) |
| 3 | **classify domain** | domain_classifier | Score user's professional domain (cybersecurity / SWE / data / finance / etc.) |
| 4 | **scrape** | scrape_agent | Fan out to all 8 sources concurrently; per-source error isolation |
| 4b | **domain filter** | domain_classifier | Confidence-scored inclusion; flag adjacent roles, drop unrelated |
| 5 | **dedup + normalise** | deduplicator | Three-layer dedup: exact-hash, identity-hash, cross-source. Stale-flag repostings |
| 6 | **NLP** | nlp_agent | Taxonomy-first skill extraction; per-job cursor for SSE |
| 6b | **observations** | skill_observations | Persist per-(skill, job, week) rows for the long-term hiring timeline |
| 7 | **displacement** | displacement_agent | LLM scores each unique skill twice; divergence-based confidence (high/medium/low) |
| 8 | **gap analysis** | gap_agent | Resume vs market — strengths, gaps, bridge recommendations |
| 9 | **report assembly** | report_agent | Final aggregate stored in `scan.source_progress_json` |
| 10 | **complete** | checkpoint | Mark `completed`, persist actual tokens + cost |

The orchestrator (`backend/agents/orchestrator.py`) wires them together. Each stage writes
its `current_operation` string before doing work, so the SSE stream always shows live
status text instead of a frozen percentage bar.

---

## Scan tiers

| Tier | Jobs target | Per-source budget (fresh) | Per-source budget (cumulative) | Typical duration | Typical cost |
|---|---|---|---|---|---|
| Quick | 20 | 15 | 38 | 1–3 min | ~$0.005 |
| Standard | 50 | 20 | 50 | 3–6 min | ~$0.015 |
| Deep | 100 | 40 | 100 | 5–10 min | ~$0.030 |

**Cumulative scans** (when a recent scan for the same role exists within 24 h) oversample
~2.5× to compensate for cross-scan exact-hash dedup. The results endpoint unions the
new scan's deltas with the base scan's jobs.

Sources that consistently return zero (Glassdoor, ZipRecruiter, Google Jobs, sometimes
LinkedIn) get budget anyway but are flagged `degraded` in source health if they keep
failing — see Admin page.

---

## External signal sources

In addition to the hiring data we scrape ourselves, JIA pulls from **8 external practitioner
signals** to detect divergence between developer attention and hiring market reality.
The Trending page's "Interest vs Hiring" panel renders these as divergence cards.

| Source | What it tells you | Cost | Reliability |
|---|---|---|---|
| **Hacker News** (Algolia API) | Story / comment count by skill | Free, official | High |
| **GitHub Search** | Repo creation by topic | Free, official | High (paced) |
| **Stack Overflow Tags** | Question volume by tag | Free, official | High |
| **arXiv** | Research paper count (emerging tech) | Free, official | High |
| **Reddit** (curated subs per domain) | Practitioner discussion, score-weighted | Free, gray-zone | Medium |
| **npm + PyPI registries** | Library download counts (lib-tied skills) | Free, official | High |
| **Medium tag feeds** | Long-form practitioner blogging | Free, RSS | Medium |
| **Hacker9** | Cybersecurity-news article count | Free, RSS | Medium (security only) |
| (optional) **Google Trends** | Search interest over time | pytrends, unofficial | Low |

Each source is **independently toggleable** via env vars (`JIA_SIGNAL_HACKERNEYS`,
`JIA_SIGNAL_GITHUB`, etc.). All results are cached server-side for 24 h. Failures are
soft — one source going down never blocks the others.

---

## Data model

JIA uses SQLite by default (single file at `backend/data/jia.db`). A Postgres migration
is planned for v2; the schema works on both.

### Core tables

| Table | Rows per | Purpose |
|---|---|---|
| `resumes` | one per upload | Raw text + parsed profile JSON, PII scrubbed |
| `scans` | one per scan | Status, tier, role, tokens, cost, cursors, current_operation, base_scan_id |
| `jobs` | one per unique listing | Title, company, description, source, posted_at, is_stale, is_adjacent, domain_confidence |
| `skills` | one per (scan, canonical skill) | Frequency, hard-req %, displacement scores, cluster_id, confidence |
| `skill_history` | one per (scan, skill) | Time-series for velocity tracking |
| `skill_observations` | one per (job, skill, week) | Long-term hiring timeline — survives across scans |
| `source_health` | one per scraper source | Status (healthy / degraded / failed), last_checked, consecutive_failures |
| `llm_cache` | one per cached call | Operation + content_hash + model + prompt_version → response |

### Key relationships

```
resumes ─┐
         └───▶ scans ─┬───▶ jobs ─────┐
                     ├───▶ skills    └─▶ skill_observations
                     └───▶ skill_history
```

Migrations live in `backend/alembic/versions/`. Run `alembic upgrade head` inside the
backend container to apply pending migrations.

---

## Frontend pages

Every page reads from REST endpoints plus the SSE stream for live updates.

| Page | Route | Renders |
|---|---|---|
| **Upload** | `/upload` | Drop a resume PDF; live parsing feedback |
| **Scan** | `/scan` | Tier picker, role override, source toggle, live progress with `current_operation` |
| **Results** | `/results/:scan_id` | Paginated job cards with stale + adjacent badges |
| **Skill Forecast** | `/forecast/:scan_id` | 4-quadrant matrix + per-skill detail with confidence |
| **Gaps** | `/gaps/:scan_id` | Strengths, gaps, learning paths with bridge recommendations |
| **Trending** | `/trending` | Skill Constellation, Skill Domain Flow, Market Map, Velocity Trends, Market Urgency Fuse, Interest vs Hiring divergence cards, word cloud |
| **History** | `/history` | All past scans with timeline + drift score |
| **Admin** | `/admin` | System health, env warnings, source health, token usage, key vault, log stream |

---

## Configuration reference

### `.env` keys

| Key | Default | Purpose |
|---|---|---|
| `APP_PORT` | 8000 | Backend FastAPI port |
| `FRONTEND_PORT` | 5173 | Frontend Vite port |
| `DATABASE_URL` | `sqlite+aiosqlite:///./data/jia.db` | SQLite path or Postgres URL |
| `REDIS_URL` | `redis://redis:6379/0` | Redis broker |
| `OPENROUTER_API_KEYS` | (required) | Comma-separated key pool for LLM rotation |
| `LLM_MODEL` | `openai/gpt-4o-mini` | OpenRouter model identifier |
| `DAILY_SPEND_CAP_USD` | 5.00 | Hard stop across all scans in 24 h |
| `SCAN_SPEND_CAP_USD` | 2.00 | Hard stop for a single scan |
| `DEFAULT_SCAN_TIER` | 50 | Default tier shown on scan page |
| `SCAN_COOLDOWN_MINUTES` | 10 | Min gap between scans (override via Admin) |
| `PLAYWRIGHT_HEADLESS` | true | Visible browser only useful for debugging |
| `PLAYWRIGHT_TIMEOUT_MS` | 30000 | Per-page navigation timeout |
| `JIA_HUMAN_PACING` | 1 | Master switch for the anti-detection layer |
| `JIA_NETWORK_MODE` | `bridge` (Docker) / `host` (Linux server) | Set automatically by docker-compose |
| `JIA_TAXONOMY_DIR` | (auto-located) | Override only for tests / non-standard layouts |
| `JIA_SIGNAL_*` | 1 each | Enable/disable individual external sources |
| `GITHUB_TOKEN` | unset | Optional — raises GitHub Search rate from 10/min to 30/min |

### Taxonomy files

| File | Purpose |
|---|---|
| `taxonomy/skills.json` | Canonical skills + synonyms used by NLP extraction |
| `taxonomy/companies.json` | Tier-grouped company names for display |
| `taxonomy/greenhouse_boards.json` | Per-domain Greenhouse tokens |
| `taxonomy/lever_boards.json` | Per-domain Lever slugs |

Add new ATS tokens / slugs by editing the JSON file directly — no code changes required.

---

## Operating JIA

### Daily flow

- Run a **Quick scan** for a fast pulse (1–3 min).
- Run a **Deep scan** when you want broader coverage (5–10 min).
- Within 24 h of a previous scan for the same role, scans automatically run in
  **cumulative mode** — you'll see "Building on your scan from N minutes ago" in the UI.
  The new scan adds delta jobs only; results page unions both.

### Spend safety

The system enforces three caps:

1. `SCAN_SPEND_CAP_USD` — pre-flight estimate; if it exceeds, the scan is rejected with
   a clear error before any LLM call.
2. `DAILY_SPEND_CAP_USD` — running tally across 24 h.
3. **Per-key spend tracking** — multiple OpenRouter keys are rotated so no one key
   eats the whole budget.

### Calibration

The token-cost estimator self-calibrates from your scan history. After your 5th
completed scan, the estimate accuracy moves from "± 40%" to "± 20%". After 20 scans
it's "± 8%". The geometric mean of recent actual/estimated ratios drives the
calibration multiplier.

### Source health

The Admin page shows a health badge per source. Statuses:

| Status | Meaning |
|---|---|
| `healthy` | Last scrape returned jobs (>0) within a normal duration |
| `degraded` | 1–2 consecutive failures, or returned 0 jobs in <5 s (silent failure) |
| `failed` | 3+ consecutive failures — banner shown on Scan page |

A `failed` source isn't blocked from running; it's just visible. Many failures are
expected (Glassdoor / ZipRecruiter aggressively block scrapers).

---

## Anti-detection / human-pacing layer

Beyond the standard stealth stack (procedural fingerprint rotation,
`playwright-stealth`, header forging), JIA includes a **human-pacing** layer that
makes scraper traffic look organic:

- **Request jitter** — gaussian-weighted random sleep between calls
- **Per-domain politeness budget** — token bucket with per-host rate caps
- **robots.txt honoring** — fetched + parsed, `Disallow` and `Crawl-delay` respected
- **Retry-After parsing** — 429/503 responses trigger header-driven backoff
- **Playwright session warm-up** — browse the homepage before drilling into job pages
- **Reading delays** — wait 1.5–4 s after page load to look like reading
- **Mouse + scroll simulation** — small organic-feeling pointer movements
- **Cookie persistence** — per-host storage state survives across sessions

Master switch: `JIA_HUMAN_PACING=1` (default on). Per-host budget overrides live in
`backend/scrapers/stealth/human_pacing.py:_HOST_BUDGET_RPM`.

**This layer reduces detection rate but doesn't defeat enterprise-grade bot
detection.** LinkedIn, Glassdoor, and ZipRecruiter remain unreliable regardless of
pacing — that's an arms race a small project shouldn't try to win. JIA leans on
the public APIs (Greenhouse, Lever, RSS feeds) where it matters and accepts the
gray sites' partial coverage as honest.

See `LEGAL.md` for ToS posture and `ETHICS.md` for the contributor rules around
adding new scrapers.

---

## Contributing

### Adding a new scraper

1. Create `backend/scrapers/<source>.py` extending `BaseScraper`.
2. Implement `async def fetch(self, role: str, limit: int) -> list[dict]`.
3. Use `self._get(url, ...)` for HTTP calls — automatically goes through the
   stealth + pacing layers.
4. Register in `backend/agents/scrape_agent.py:_SCRAPER_MAP`.
5. Add to the default `sources` list in `backend/api/schemas.py:ScanStartRequest`.
6. Update the README scraper table and `taxonomy/*.json` if it's an ATS.

### Adding a new external signal

1. Create `backend/services/external_signals/<source>.py`. Mirror the existing
   modules' shape: `async def fetch_skill_signal(skill, weeks)` returning the
   standard `{skill, source, weeks, counts, total, ...}` dict.
2. Register in `backend/services/external_signals/aggregator.py`.
3. Wire env flag `JIA_SIGNAL_<NAME>`.
4. Add to the frontend `SOURCE_LABEL` + `SOURCE_ICON` maps in `Trending.tsx`.

### Adding a database field / migration

```bash
docker exec job-intelligence-agent-backend-1 alembic revision -m "add_my_field"
# edit the generated file in backend/alembic/versions/
docker exec job-intelligence-agent-backend-1 alembic upgrade head
```

Migrations are applied automatically on container startup in production builds.

### Code quality

- Comments stay sparse. Document **why**, not what — the reader can read code.
- Honest empty states beat synthetic data. If we don't have a number, render `—`,
  not a multiplied-up estimate.
- New scrapers go through `ETHICS.md` review before merge.

---

## Troubleshooting

Useful curl one-liners and `docker exec` snippets for diagnosing problems.
Group is roughly health → scan lifecycle → data inspection.

### System health

```bash
# Confirm backend is reachable and report platform / warnings
curl -s http://localhost:8000/api/admin/environment | python3 -m json.tool

# Container statuses
docker compose ps

# All services' logs (live)
docker compose logs -f
```

`/admin/environment` returns `platform: docker-host | docker-bridge | wsl2 | linux`
and any warnings about which scrapers may not work in the current environment.

### Scan lifecycle

```bash
# Pre-flight cost estimate
curl -s "http://localhost:8000/api/scan/estimate?tier=100" | python3 -m json.tool

# Rate limiter status (active scans, cooldown remaining)
curl -s http://localhost:8000/api/scan/status | python3 -m json.tool

# Override cooldown (admin)
curl -s -X POST http://localhost:8000/api/admin/scan/override-cooldown

# Live SSE stream for an in-flight scan
curl -N http://localhost:8000/api/scan/<SCAN_ID>/stream

# Final state of a scan
curl -s "http://localhost:8000/api/scan/<SCAN_ID>/status" | python3 -m json.tool
```

### Source health & external signals

```bash
# Per-source operational health
curl -s http://localhost:8000/api/admin/source-health | python3 -m json.tool

# Real hiring timeline (12-week window)
curl -s "http://localhost:8000/api/history/hiring-timeline?weeks=12" | python3 -m json.tool

# Combined external signals + hiring (cold cache: ~30-60 s)
curl -s --max-time 90 http://localhost:8000/api/history/interest-vs-hiring | python3 -m json.tool
```

### Common failures

**Container build fails on `playwright install --with-deps`**
> The base image moved to Debian trixie which lacks the Ubuntu 20.04 fallback fonts.
> The Dockerfile pins to `python:3.11-slim-bookworm` and installs Chromium deps via apt
> directly. If you've forked, ensure your Dockerfile matches.

**`http://localhost:8000` connects but never responds**
> Probably a stale uvicorn process from a previous session bound to port 8000.
> Find it: `ss -tlnp | grep :8000`. Kill: `pkill -u $USER uvicorn` or `fuser -k 8000/tcp`.

**Workday / LinkedIn / Glassdoor returns 0 jobs**
> Expected — these sites have aggressive bot detection. Check Admin source-health for
> `degraded` / `failed` status. The architecture is designed to keep working with the
> sources that do (Greenhouse, Lever, Indeed, Naukri, RSS feeds).

**`current_operation: null` and `nlp_cursor: null` after scan completes**
> You're looking at an old scan that ran before the live-cursor migration. New scans
> populate these fields throughout. Run a fresh scan to see live progress.

**Scan failed with `[Errno 2] No such file or directory: '/taxonomy/skills.json'`**
> A path-resolution regression. The fix uses `find_taxonomy_dir()` which searches
> known locations. If you see this, it means an older agent file is still using the
> raw `Path(__file__).parent.parent.parent / ...` pattern — grep for `_TAXONOMY_PATH =`
> and migrate to the helper.

**Trending page Interest-vs-Hiring shows "Run a scan to populate skills…" after a scan**
> Cold-cache fetch can take 30–60 s (8 sources × N skills, paced). Wait for the
> per-call 90-second timeout to elapse, then it'll populate. Subsequent loads use
> the 24-hour cache and are instant.

### Database inspection

```bash
# Latest 5 scans
docker exec job-intelligence-agent-backend-1 python3 -c "
import asyncio
from database import AsyncSessionLocal
from models.scan import Scan
from sqlalchemy import select, desc
async def t():
    async with AsyncSessionLocal() as db:
        r = await db.execute(select(Scan).order_by(desc(Scan.id)).limit(5))
        for s in r.scalars().all():
            print(f'id={s.id} status={s.status} tier={s.tier} role={s.role_target!r}')
asyncio.run(t())
"

# Skill observation count + week distribution
docker exec job-intelligence-agent-backend-1 python3 -c "
import asyncio
from database import AsyncSessionLocal
from models.skill_observation import SkillObservation
from sqlalchemy import select, func
async def t():
    async with AsyncSessionLocal() as db:
        r = await db.execute(select(func.count(SkillObservation.id)))
        print('total observations:', r.scalar_one())
        r = await db.execute(select(SkillObservation.posted_at_week, func.count(SkillObservation.id)).group_by(SkillObservation.posted_at_week).order_by(SkillObservation.posted_at_week))
        for w, n in r.fetchall():
            print(f'{w.date()}: {n}')
asyncio.run(t())
"

# Re-run all migrations
docker exec job-intelligence-agent-backend-1 alembic upgrade head
```

---

## Ethics & legal

- **`ETHICS.md`** — contributor rules for adding scrapers, robots.txt compliance,
  rate-limit etiquette, and the no-CAPTCHA-bypass policy.
- **`LEGAL.md`** — per-source ToS posture (Greenhouse / Lever public APIs are
  legal; Indeed and Glassdoor are gray-zone; LinkedIn is high-risk and disabled
  by default in some configurations).

JIA does not solve CAPTCHAs, does not rotate IPs through residential proxy networks,
does not use credential-stuffing tools, and does not steal browser cookies from real
profiles. The human-pacing layer is about being polite, not about evasion.

---

## License

See `LICENSE` (MIT for the application code; respect each upstream API / scraper's own
terms of service).

---

*JIA is a research project. Use it to learn the market, not to scrape it into oblivion.*
