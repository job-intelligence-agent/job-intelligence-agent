# Changelog

All notable changes to JIA are recorded here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

(no entries yet — open a PR to add yours)

---

## [1.0.0] — 2026-05-07

First public release. The pipeline runs end-to-end with honest signal,
calibrated cost, and a working Trending page that compares external
practitioner attention against actual hiring data.

### Added — pipeline

- Eleven-step pipeline orchestrator with per-stage cursors and live SSE updates
- `skill_observations` table + `/history/hiring-timeline` endpoint for cross-scan trend tracking
- Cumulative scan layering via `base_scan_id` — recent same-role scans build on prior runs
- Domain classifier with confidence scoring (full / adjacent / excluded)
- Displacement scoring with double-LLM evaluation and divergence-based confidence
- Self-calibrating token-cost estimator (geometric mean of recent ratios + 20% buffer)
- Per-stage progress in SSE feed (NLP cursor, displacement cursor, current_operation)

### Added — external signals (8 sources)

- Hacker News (Algolia search API)
- GitHub Search (rate-paced)
- Stack Overflow Tags
- arXiv research papers
- Reddit (curated subreddits per domain, score-weighted)
- npm + PyPI download counts
- Medium tag feeds
- Hacker9 cybersecurity-news search
- Optional: Google Trends (pytrends, off by default)
- Aggregator with concurrent fan-out, per-source enable flags, 24h cache

### Added — Trending page

- Skill Constellation bubble layout with full readable labels
- Skill Domain Flow Sankey (every skill as its own node)
- Market Map (treemap + sonar variants)
- Velocity Trends with real weekly hiring history
- Market Urgency Fuse with meaningful clusters (no more "Other Skills" black hole)
- Interest vs Hiring divergence cards (option A: story-first, not data-dump table)
- Skill ticker, alert strip, word cloud

### Added — anti-detection / human-pacing layer

- Procedural fingerprint generation with curated browser versions + sec-ch-ua
- Per-host politeness budget (token bucket, 60s window)
- Robots.txt parsing with Disallow + Crawl-delay enforcement
- `Retry-After` header honoring (delta-seconds + HTTP-date forms)
- Request jitter (gaussian-weighted random sleep)
- Playwright session warm-up (visit homepage before deep URL)
- Reading delays + mouse + scroll humanization
- Per-host cookie persistence (returning-visitor pattern)
- Master switch via `JIA_HUMAN_PACING` env var

### Added — infrastructure

- Docker Compose stack with 4 services (backend, frontend, redis, celery)
- Docker host-network mode option for production Linux scraping (defeats TCP fingerprinting)
- Environment-aware Playwright args via `env_detect.py`
- Source health table with `healthy / degraded / failed` states
- Admin endpoints: `/admin/environment`, `/admin/source-health`, `/admin/system-health`, `/admin/log-stream`
- Spend caps: per-scan and per-day, enforced before any LLM call

### Added — data model

- `scans.tokens_estimated`, `cost_usd_estimated`, `nlp_cursor`, `displacement_cursor`, `current_operation`, `base_scan_id`
- `jobs.first_seen_at`, `is_stale`, `is_adjacent`, `domain_confidence`
- `skills.confidence` (double-scoring quality)
- New tables: `source_health`, `skill_observations`
- 11 Alembic migrations applied cleanly

### Added — documentation

- Comprehensive `README.md` covering quickstart, architecture, pipeline, configuration, troubleshooting
- `ETHICS.md`, `LEGAL.md`, `V2_ROADMAP.md`
- `JIA_V1_HARDENING_AUDIT.md` — production-readiness assessment

### Fixed

- Honeypot regex no longer false-positives on JSON-embedded HTML (cybersecurity job descriptions mentioning "honeypot" no longer drop)
- Token estimation calibration loop: `tokens_estimated` now persisted at scan-start so the calibration query has data
- Source health "healthy lies" — sources returning 0 jobs in <5s now flag `degraded`
- Clustering now produces real groupings instead of 50 singleton clusters per scan
- Per-source budget scales correctly with tier (deep scan now actually deep)
- Greenhouse per-company cap unlocked, JobSpy `results_wanted` raised to 200
- Cumulative scans oversample 2.5× to compensate for cross-scan exact-hash dedup
- 18-month observation filter prevents 2017-era postings from diluting trend signal
- `source_progress_json` updates after each source completes (was stuck at "pending")
- `current_operation` cleared on completion ("Scan complete" instead of stale stage text)
- Velocity chart uses absolute `job_count` instead of volatile `frequency_pct`
- Frontend axios timeout per-call 90s for Interest-vs-Hiring (cold cache fetch)
- Datetime offset-naive vs aware comparison fixed for observation filter
- arXiv HTTPS redirect followed; GitHub + pypistats process-wide pacing
- Module-path resolver (`find_taxonomy_dir()`) handles container vs host layouts
- Naive vs aware datetime in stale-flag query
- Mid-word bubble label chopper replaced with proper word-wrap

### Removed

- Hardcoded Greenhouse company list (moved to `taxonomy/greenhouse_boards.json`)
- Hardcoded Lever company list (moved to `taxonomy/lever_boards.json`)
- Synthetic 8-week velocity interpolation
- Multiplicative urgency_6m/12m/24m projections
- "Other Skills" singleton-cluster aggregation
- One-skill-per-zone Sankey collapse
- 65% reference line on velocity chart (it was a percentage threshold; chart now plots absolute counts)

### Acknowledged limitations

- LinkedIn / Glassdoor / ZipRecruiter / Google Jobs return jobs unreliably (heavy bot detection by upstream)
- Workday requires Linux server with `network_mode: host` (datacenter IPs blocked at TCP layer by Cloudflare)
- Google Trends is unofficial (pytrends), disabled by default
- Test suite is minimal — V1 validation was driven by live scan observation
- No authentication on backend API — designed for single-user, locally-hosted use
- SQLite default storage; Postgres migration is V2 work

[Unreleased]: https://github.com/job-intelligence-agent/job-intelligence-agent/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/job-intelligence-agent/job-intelligence-agent/releases/tag/v1.0.0
