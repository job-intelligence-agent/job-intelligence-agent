# Ethics & Privacy Policy

## Design Principles

Job Intelligence Agent is built around three non-negotiable privacy principles:

1. **PII is stripped before AI.** Resume text is scrubbed of personally identifiable information before any LLM call. This is enforced at the code level, not just policy.
2. **Local-first.** Your resume and career data never leave your machine except as anonymised prompts to LLM APIs.
3. **Minimal collection.** We scrape only what is necessary for market intelligence. No personal profiles, no candidate tracking, no social graph analysis.

---

## PII Scrubbing

Before any resume text is sent to an LLM, the `services/pii_scrubber.py` module removes:

| Category | Examples removed |
|---|---|
| Full name | Detected via Title Case header heuristic in first 5 lines |
| Email addresses | `user@domain.com` |
| Phone numbers | US and international formats |
| URLs | LinkedIn, GitHub, personal sites |
| Street addresses | `123 Main St, City, ST 12345` |
| City / State / ZIP | Standalone geographic identifiers |

After scrubbing, an `assert_no_pii()` check runs a second pass to catch anything missed. If PII is still present, the operation is blocked — the data does not reach the LLM.

**What is NOT scrubbed:** Job titles, skill names, company names (employer history), years of experience, education institution names. These are necessary for the analysis to function.

---

## Web Scraping Ethics

### Grey-Area Sources

Indeed and Naukri have Terms of Service that may prohibit automated access. This tool:

- Scrapes only publicly visible, non-login-required job listings
- Identifies itself via standard browser fingerprints (not deceptively as human)
- Rate-limits requests to avoid overloading servers
- Does not bypass paywalls, login walls, or CAPTCHA

**You are responsible** for deciding whether scraping a particular site aligns with that site's ToS for your use case. The 10-minute scan cooldown exists specifically to discourage high-frequency automated use.

### API-Based Sources

Greenhouse and Lever expose free public JSON APIs for job listings. These are intended to be accessed programmatically. We use them within reasonable request limits and do not cache across users.

### What We Do Not Do

- Scrape candidate profiles or any personal data about job seekers
- Cross-reference job postings with employee data
- Re-sell, redistribute, or publish scraped job data
- Access anything behind authentication or paywalls

---

## LLM Usage

### What is sent to LLMs

- **Skill extraction**: Anonymised job description snippets (company names retained, no candidate data)
- **Displacement scoring**: Single skill names + co-occurrence context (no personal data)
- **Gap analysis bridges**: Skill names only, no resume content
- **Resume parsing**: Scrubbed resume text (PII removed, employer names retained)

### What is never sent to LLMs

- Full raw resume text before PII scrubbing
- Names, contact information, or social profiles
- Inferred demographic or protected-class information

### Model selection

This tool uses OpenRouter to access LLMs. Model choice affects cost and quality. The default model is configured in `.env`. We recommend models with published data retention policies of 0 days for prompts.

---

## Data Retention

| Data | Location | Retention |
|---|---|---|
| Resume text | Local SQLite (`data/jobs.db`) | Until you delete via UI or `DELETE /api/resume` |
| Job postings | Local SQLite | Retained per scan; you can drop the DB at any time |
| LLM cache | Local SQLite (`llm_cache` table) | 30 days (displacement scores); permanent (taxonomy) |
| API keys | `.env` file | Managed by you; never logged |
| Logs | `logs/` directory | Structured JSON; no PII; rotate manually |

---

## Responsible Use Commitment

By using this tool, you agree to:

1. Use scraped data for personal career intelligence only — not for commercial resale, spam, or mass targeting
2. Respect the bandwidth and infrastructure of job platforms by keeping scan frequency reasonable
3. Not share API keys or scan outputs in ways that could expose others' personal data
4. Report privacy or security concerns via the project's issue tracker

If you believe this tool is being used in a way that harms job seekers, workers, or any individual, please open an issue.
