---
name: New scraper proposal
about: Propose adding a new job-board / ATS scraper. REQUIRED before code.
title: "[scraper] "
labels: scraper-proposal, needs-review
assignees: ''
---

> **Read [`ETHICS.md`](../ETHICS.md) before filing this.** That doc has the binding
> rules JIA follows for new sources. This issue is the review gate to ensure
> we only ship scrapers that comply.

## Source identity

- **Name:** <!-- e.g. Workable, BambooHR, Recruitee -->
- **Public URL:** <!-- e.g. https://example.com/jobs -->
- **Type:** <!-- ATS / aggregator / company-direct / other -->
- **Has a public, documented API?** <!-- Yes (link) / No / Sort of (link) -->

## Legal / ToS posture

- **Link to Terms of Service:**
- **Link to robots.txt:**
- **Does the ToS prohibit automated access or "scraping"?** <!-- Quote the relevant clause if so. -->
- **Does robots.txt Disallow the paths we'd hit?**
- **Is there a rate-limit or `Retry-After` policy documented?**

If the ToS hostile to automation and there's no public API, this proposal will
likely be declined regardless of how useful the data would be.

## Signal value

- **What unique signal does this source add over our existing 8 sources?**
  <!-- Example: "covers European tech companies underrepresented in current ATS list" -->

- **Estimated jobs per scan from this source:** <!-- realistic range -->

- **Geographic / industry / role-type coverage:** <!-- where does this fill a gap? -->

## Technical plan

- **Proposed module path:** `backend/scrapers/<source>.py`
- **Authentication required?** <!-- API key / session / none -->
- **Estimated request volume per scan:**
- **Estimated request volume per day across the typical user:**
- **Pagination handling:**
- **Anti-detection considerations:** <!-- Cloudflare? Datadome? Custom? -->

## Sample response

<!-- Paste a representative API response or HTML snippet so reviewers can see
the data shape. Redact anything sensitive. Use ``` fences. -->

```json

```

## Open questions

<!-- Anything you're unsure about. Reviewers may have answers. -->

---

**Maintainer review checklist** *(do not modify; we'll fill this in)*

- [ ] ToS posture acceptable given JIA's ETHICS.md
- [ ] robots.txt does not Disallow our target paths (or we have a documented exception)
- [ ] Source adds unique signal vs existing 8
- [ ] Estimated volume within polite-scraping bounds
- [ ] No CAPTCHA / WAF bypass implied
- [ ] No residential-proxy or credential-stuffing dependency
- [ ] Decision: ✅ approve / 🤔 needs-info / ❌ decline
