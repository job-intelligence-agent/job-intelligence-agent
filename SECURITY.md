# Security Policy

## Supported versions

JIA is in active development. Only the latest tagged release receives security
patches. Older releases are unsupported.

| Version | Supported |
|---|---|
| latest `main` | ✅ |
| previous tagged release | ⚠️ best-effort |
| anything older | ❌ |

## Reporting a vulnerability

> **⚠️ Do NOT include exploit details, proof-of-concept code, or reproduction steps
> in a public issue.** That exposes other operators of JIA before a fix can be
> released. Read this entire section before reporting.

JIA does not currently expose a private vulnerability-reporting channel through
GitHub's native feature. Until that changes, the reporting flow is a two-step
hand-off:

### Step 1 — Open a stub issue (no exploit details)

Open a [new issue](https://github.com/job-intelligence-agent/job-intelligence-agent/issues/new)
with a generic title and body. **Do NOT include reproduction steps, exploit
code, or specifics that would let an attacker reproduce the bug.** Just enough
to indicate that you have a security report:

```
Title:  Security report — please open a private contact channel

Body:   I have a potential security finding for JIA. Please reply with a
        private contact method so I can share details responsibly.

        Severity I'd assess: low / medium / high / critical
        Affected component (high level): backend API / scraper / frontend / data layer
```

A maintainer should respond within **72 hours** asking how you'd like to share
the details (the maintainer will offer at least one private channel — typically
a one-time email address, a Keybase chat, or a GitHub draft security advisory
once we have one set up).

### Step 2 — Share the details privately

Once a private channel is established, share:

- A clear description of the vulnerability
- Steps to reproduce (or a proof-of-concept)
- The affected component (scraper, API endpoint, frontend page, etc.)
- The version / commit hash you observed it on
- Your assessment of severity and potential impact
- Whether you've notified anyone else

We aim to acknowledge within **72 hours** of the initial stub issue, triage and
patch high-severity issues within **14 days**, and lower-severity issues at
best-effort speed.

## Disclosure timeline

We follow **coordinated disclosure**:

1. You report the issue privately.
2. We acknowledge and begin investigation.
3. We patch the issue and release a new version.
4. We credit you (with permission) in the release notes and CHANGELOG.
5. After **30 days** from the patch release, we publicly disclose the issue
   so other operators can verify they're protected.

If a vulnerability is being actively exploited in the wild, we may shorten this
timeline to protect users.

## Out of scope

The following are **not** considered vulnerabilities for the purposes of this
policy. Reports about them will be politely closed:

- The default `.env.example` file containing placeholder API keys (those are
  intentional fakes — see the file).
- The lack of authentication on the backend API in V1. JIA is documented as a
  single-user, locally-hosted tool. Adding auth is on the V2 roadmap; running
  V1 on a publicly-reachable interface is misuse and the resulting access risk
  is on the operator.
- Rate limits or scrape blocks imposed by upstream services (LinkedIn, Glassdoor,
  etc.). Those are working as the upstream intends; we route around them only
  through the documented stealth layer (which is itself constrained by ETHICS.md).
- "Vulnerabilities" reachable only by an attacker who already has shell access
  to the machine running JIA. That's outside our threat model — at that point
  the attacker can also read your `.env` directly.
- Issues in third-party Python or npm dependencies. Report those upstream; we
  pull in fixes via Dependabot when they're released.

## In scope

We consider the following in scope and welcome reports:

- Authentication or authorisation bypass once V2 auth ships
- SQL injection / ORM misuse leading to data exfiltration
- Path traversal in file handling (resume uploads, taxonomy paths)
- Server-Side Request Forgery via scraper inputs
- Stored or reflected XSS in the frontend
- LLM prompt-injection attacks that exfiltrate other users' data once V2
  multi-tenancy lands
- Insecure direct object references in any API endpoint
- Sensitive data exposure (API keys logged, PII unscrubbed, etc.)
- Vulnerabilities in our own scraper code that allow a malicious upstream
  response to cause RCE on the JIA host

## Bounty program

JIA does not currently offer a paid bug bounty. We do offer:

- Public credit in the release notes and CHANGELOG (with your permission)
- A line in the project README "Acknowledgements" section
- Our genuine thanks

## Hall of fame

Reporters of disclosed vulnerabilities will be listed here once any are
disclosed. Currently empty — be the first.
