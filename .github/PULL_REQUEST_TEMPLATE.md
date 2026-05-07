<!--
Thanks for the PR. Quick checklist before you submit; full guide is in CONTRIBUTING.md.
-->

## What this PR does

<!-- One-paragraph summary of the change. Not "what files I touched" —
what behavior changed for a user. -->

## Why

<!-- The problem this solves. Link the issue with `Fixes #123` or `Refs #456`. -->

Fixes #

## Type of change

- [ ] Bug fix (non-breaking; fixes an issue)
- [ ] New feature (non-breaking; adds capability)
- [ ] Breaking change (fixes or features that break existing behavior)
- [ ] New scraper (requires linked, approved scraper-proposal issue)
- [ ] New external signal source
- [ ] Documentation update
- [ ] Test coverage improvement
- [ ] Refactor (no behavior change)
- [ ] CI / tooling change

## Checklist

- [ ] My code follows the code style described in `CONTRIBUTING.md`
- [ ] I added or updated tests covering the changed behavior
- [ ] I ran `pytest` locally and tests pass
- [ ] I updated documentation where needed (README / CHANGELOG / docstrings)
- [ ] I did not bypass the stealth + pacing layer (scraper PRs only)
- [ ] I did not introduce synthetic / interpolated / multiplied "data" to fill UI gaps
- [ ] I did not add hardcoded company lists or other taxonomy data in source code
- [ ] If this changes the data model, I added an Alembic migration with a working `downgrade()`

## How I tested this

<!-- What manual / automated checks did you run? Paste relevant logs or screenshots. -->

## Screenshots (if UI change)

<!-- Before / after if applicable. -->

## Additional context

<!-- Anything reviewers should know — design tradeoffs, follow-up issues you'd
suggest, related work in flight. -->
