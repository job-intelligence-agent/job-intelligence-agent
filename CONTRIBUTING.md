# Contributing to JIA

Thanks for considering a contribution. JIA is a research project with a clear
mission: help people see where they stand in a labor market reshaped by AI.
Anything that strengthens that signal is welcome; anything that fakes it isn't.

This guide explains how to work with the codebase. For ground rules around what
JIA will and won't do, read [`ETHICS.md`](ETHICS.md) first.

---

## Quick links

- [`README.md`](README.md) — the operator's manual; setup, architecture, troubleshooting
- [`ETHICS.md`](ETHICS.md) — the rules we follow when adding new scrape sources
- [`LEGAL.md`](LEGAL.md) — per-source ToS posture
- [`SECURITY.md`](SECURITY.md) — how to report vulnerabilities
- [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) — how we treat each other
- [`V2_ROADMAP.md`](V2_ROADMAP.md) — what's planned for v2 and explicitly off the table for v1

---

## Ways to contribute

| Kind | What it looks like |
|---|---|
| **Bug report** | Open an issue using the `bug` template. Include scan id, logs, steps to reproduce. |
| **Feature proposal** | Open an issue using the `feature` template. Explain the problem first, then the proposal. |
| **New scraper proposal** | Open an issue using the `scraper-proposal` template. **Required before any code** — see the rules below. |
| **New external signal source** | Open an issue describing the source, its API, rate limits, and what unique signal it adds. |
| **Bug fix** | Direct PR is fine for clear bugs. Reference the bug list in `JIA_V1_HARDENING_AUDIT.md` if applicable. |
| **Documentation** | Always welcome. Especially troubleshooting recipes and "what I wish I'd known". |
| **Tests** | The test suite is thin. Tests for any uncovered code path are gold. |

---

## Setup for development

```bash
git clone https://github.com/job-intelligence-agent/job-intelligence-agent.git
cd job-intelligence-agent
cp .env.example .env  # fill in OPENROUTER_API_KEYS
docker compose up --build
```

See the [Quickstart section of the README](README.md#quickstart) for env-var
details and first-scan walkthrough.

### Working on a feature locally

The default `docker-compose.yml` mounts the source tree into the containers
(`./backend:/app`, `./frontend:/app`), so changes hot-reload automatically. You
typically do not need to rebuild for code changes. You DO need to rebuild when:

- `requirements.txt` changes (Python deps)
- `package.json` changes (npm deps)
- `Dockerfile` changes
- A new file added to a directory that wasn't in the volume mount

Rebuild explicitly: `docker compose up --build`.

### Running migrations

```bash
docker exec job-intelligence-agent-backend-1 alembic upgrade head
docker exec job-intelligence-agent-backend-1 alembic revision -m "your_change"
```

### Running tests

```bash
docker exec job-intelligence-agent-backend-1 pytest
```

The test suite is in `backend/tests/`. Add tests next to the code they exercise.

---

## Code style

### Python (backend)

- **Line length:** ~100 chars (we use `ruff` for linting if configured; otherwise just be sensible)
- **Imports:** ordered stdlib, third-party, local. `isort`-compatible.
- **Type hints:** required on public functions. Pydantic 2 models for everything that crosses a boundary (DB row, API request/response, agent input/output).
- **Async by default** in the backend; sync only when it's genuinely sync (CPU-bound work like NLP tokenisation).
- **Docstrings:** required on classes, public functions, and any module that does something non-obvious.
- **Comments:** sparse. Document **why** the code does what it does, not what it does. The reader can read code.
- **Never use bare `except:`**; catch specific exceptions and handle each case.

### TypeScript (frontend)

- **Strict TypeScript.** No `any` outside D3 / library interop boundaries.
- **Functional components with hooks.** No class components.
- **Inline styles for one-off layout** (matches existing pattern); CSS variables for tokens.
- **Use `client` from `src/api/client.ts`** for all backend calls. Never write a bare `fetch`.

### Honest empty states

JIA's mission depends on signal honesty. **Never invent data to fill empty UI:**

- ❌ Don't render `urgency_now * 1.2` as "12-month projection".
- ❌ Don't interpolate between two scan datapoints to draw 8 weeks of trend.
- ❌ Don't show "Other Skills" when you really mean "we have nothing yet".
- ✅ Render `—` or an explicit "Not enough data" empty state.
- ✅ Tell the user what threshold needs to be reached before the data appears.

---

## Adding a new scraper

This is the most-regulated kind of change in JIA. Read [`ETHICS.md`](ETHICS.md)
first; it has the binding rules. The summary:

### 1. Open a `scraper-proposal` issue

Before writing code, open an issue answering:

- What source is it? (URL, API documentation if any)
- Does it have a public API or are we scraping HTML?
- What does its `robots.txt` say?
- What does its Terms of Service say about automated access?
- What unique signal does it add that our existing 8 sources don't?
- Estimated request volume per scan? Per day?

A maintainer will respond with one of:

- ✅ **Approved** — go write the code, link the issue from the PR
- 🤔 **Needs more info** — answer the follow-ups in the same thread
- ❌ **Declined** — explained reason, e.g., ToS hostile, signal duplicates existing source, project ethics rules

### 2. Implement following the existing pattern

```python
# backend/scrapers/<source>.py
from scrapers.base import BaseScraper

class MySourceScraper(BaseScraper):
    source_name = "mysource"

    async def fetch(self, role: str, limit: int) -> list[dict]:
        # use self._get(url, ...) — runs through the stealth + pacing layers
        # return list of normalised job dicts (see _normalise_job)
        ...
```

Then register in `backend/agents/scrape_agent.py:_SCRAPER_MAP`.

### 3. Required code patterns

- **Use `self._get(url, ...)`** for HTTP. Don't bypass the stealth layer.
- **Set `api_call=True`** when hitting JSON APIs (skips honeypot HTML detection).
- **Use `self._matches_role(...)`** for per-job role filtering — keeps behavior consistent with other scrapers.
- **Use `self._normalise_job(...)`** to construct return dicts — keeps the schema consistent.
- **Per-host pacing** is automatic via `BaseScraper._get`. If your source has unusual rate limits, add an entry to `human_pacing._HOST_BUDGET_RPM`.

### 4. Required tests

- A unit test verifying `_matches_role` filters correctly for sample titles.
- A test that the scraper handles an empty response, a 403, and a 429 gracefully (returns `[]` rather than raising).
- A test using a recorded fixture response (no live network calls in CI).

### 5. Required docs

- Update `README.md` table of sources.
- Update `LEGAL.md` with this source's ToS posture.
- Add to the `_SCRAPER_MAP` dispatcher comment with one line of context.

---

## Adding a new external signal source

Less regulated than scrapers (most are public APIs). Pattern:

```python
# backend/services/external_signals/<source>.py
from services.external_signals.cache import get_or_fetch

async def fetch_skill_signal(skill: str, weeks: int = 12) -> dict:
    return await get_or_fetch(
        source="<source>",
        key=f"{skill.lower()}:{weeks}",
        fetcher=lambda: _fetch(skill, weeks),
        ttl_hours=24.0,
        fail_value={...},
    )
```

Then:

1. Register in `backend/services/external_signals/aggregator.py`.
2. Add env flag `JIA_SIGNAL_<NAME>` to control enable/disable.
3. Update `frontend/src/pages/Trending.tsx`'s `SOURCE_LABEL` and `SOURCE_ICON` maps.
4. Update README's external signals table.
5. Document the source's rate limits and any caveats in the module docstring.

---

## Database schema changes

```bash
docker exec job-intelligence-agent-backend-1 alembic revision -m "add_my_field"
# Edit the generated file in backend/alembic/versions/
docker exec job-intelligence-agent-backend-1 alembic upgrade head
```

Rules:

- Always provide a **`downgrade()`** that reverses the migration cleanly.
- Never edit a migration that's been applied to a deployed environment. Add a new migration that does the additional change.
- Test the migration on both an empty database and a populated one before opening the PR.

---

## Pull request flow

1. **Fork the repo** and create a feature branch (`feat/your-thing` or `fix/your-thing`).
2. **Make your changes.** Keep PRs focused — one logical change per PR is much easier to review than a kitchen-sink PR.
3. **Add or update tests.**
4. **Update documentation** if behavior changes (README, CHANGELOG, etc.).
5. **Run tests locally:** `docker exec ... pytest`.
6. **Open a PR** using the PR template. Link any related issues with `Fixes #123` or `Refs #456`.
7. **Respond to review feedback.** A maintainer will review within a week. Bugfixes typically merge faster; larger changes may iterate.
8. **Squash before merge** — final commit message should be the PR title prefixed with `fix:` / `feat:` / `docs:` / `refactor:` / `test:` / `chore:`.

### What gets a PR rejected

- Adding a scraper without an approved scraper-proposal issue first
- Bypassing the stealth layer (raw `httpx` calls in scraper code)
- Adding synthetic / interpolated / multiplied data to fill UI gaps
- Skipping migration `downgrade()` paths
- Reducing code-comment quality (deleting "why" comments)
- Adding hardcoded company lists or other data that should be in `taxonomy/*.json`

---

## Releases

Releases are tagged on `main` using semver:

- **Major (X.0.0)** — breaking changes to public APIs, data model, or env-var contract
- **Minor (1.X.0)** — new features, backward-compatible
- **Patch (1.0.X)** — bugfixes only

Maintainers cut releases. Contributors don't tag — but you can request a release if your fix is needed urgently.

The `CHANGELOG.md` is updated on every release using the [Keep a Changelog](https://keepachangelog.com/) format.

---

## Communication

- **Issues:** the primary venue. Use the templates.
- **Pull requests:** for code changes.
- **Discussions:** for open-ended questions, design conversations, or "is this in scope?" questions.

Don't ping maintainers in unrelated PRs. Don't repost the same issue across multiple channels. Be patient — this is a small project run on volunteer time.

---

## Acknowledgements

If your contribution makes it in, you'll be listed in `CHANGELOG.md` for that
release. Major contributors will be invited to join the maintainers list with
review rights.

Thanks for caring enough to read this far.
