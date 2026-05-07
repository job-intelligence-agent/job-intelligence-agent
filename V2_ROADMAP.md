# JIA v2 Roadmap

This document records v2-only features that are intentionally NOT built in v1.
The v1 architecture should not block these — that's it. Do not build any of
this until v1 has shipped, hosted, and accumulated user accounts.

---

## 1. Feedback Loop (Return-Visit Triggered)

**When**: After v2 user accounts ship.

**Behavior**: When a returning user (account-keyed, 30–60 days since prior
scan) lands on the dashboard, surface:
> "Last time you scanned, **[skill]** was your top gap. Has anything changed?"

**Why return visits**: Day-1 prompts ask people who haven't done anything yet
to "rate" the tool. Returning users have invested motivation; their feedback
is reliable. Self-selection is the filter.

**Architecture requirement**: scan records must be user-keyed.
Today (v1): `scans` table has no `user_id`.
v2 migration: add `user_id` FK on `scans` and `resumes`.
Do **NOT** add `user_id` to v1 — premature columns rot. Plan the migration,
don't run it.

---

## 2. Open-Source Contributor Governance (Pre-Launch)

Before the first public GitHub commit:

- `CONTRIBUTING.md` — defines scraping ethics rules
- CI check rejecting PRs that add new scrapers without an ethics review label
- Rate-limiting unit tests that must pass for any change touching `scrapers/`
- `LEGAL.md` — per-source ToS posture:
  - Greenhouse / Lever: legal (public job board APIs)
  - Indeed / Glassdoor: grey area (jobspy-scraped, watch ToS changes)
  - LinkedIn: high risk, off by default
- Automated pre-merge check: any new domain in scraper code must have a
  preceding `robots.txt` fetch in the PR description.

---

## 3. Multi-User Account System

FastAPI + SQLAlchemy already supports this; the migration path is well-trodden.

1. Add `users` table with auth (FastAPI-Users library is the standard pick).
2. Add `user_id` FK on `scans` and `resumes` (see #1).
3. Add session management (cookie + refresh, not JWT).
4. **Migrate SQLite → PostgreSQL**. SQLite's single-writer limit becomes a
   bottleneck once concurrent scans run from different users.

Do **NOT** build any of this in v1. v1 is single-user, local, hosted by the
operator on their own machine. The whole architecture assumes one user.

---

## 4. Hosted SaaS Considerations (Long-Term)

Captured here so v1 doesn't accidentally block them:

- **Per-user spend caps**: today `SCAN_SPEND_CAP_USD` is global. v2 makes
  it per-account, optionally with a tiered free/paid plan.
- **Asynchronous job ownership**: scans should be queueable per-user and
  inspectable by other users-of-the-org (for v3 team plans). v1's
  "background task in same process" pattern needs to migrate to a real
  queue. Celery is already wired — this part is reusable.
- **Resume storage**: today resumes are stored with PII-scrubbed text in
  `resumes.parsed_profile_json`. For multi-user we need per-user resume
  isolation and explicit retention policy (delete after N days). Plan to
  add `resumes.expires_at` and a daily reaper.
- **Audit log**: every LLM call is currently logged via structlog. For v2
  we need a `audit_log` table keyed on user_id so users can see their own
  spend and request a full export.

---

## 5. Sequencing

Ship v1 first. Period. No partial v2 features in v1. The temptation to
"just add a `user_id` column now so we don't have to migrate later" is the
exact instinct that produces dead columns and confused future engineers.
Plan migrations, don't preempt them.
