---
name: Bug report
about: Something is broken or behaves unexpectedly
title: "[bug] "
labels: bug
assignees: ''
---

## What happened

<!-- Plain language: what did you see? What did you expect instead? -->

## Steps to reproduce

1.
2.
3.

## Scan id (if relevant)

<!-- e.g. 15. Helps cross-reference the logs. -->

## Logs / error output

<!-- Paste relevant logs, stacktraces, SSE event payloads. Use ``` fences. -->

```

```

## Environment

- **OS:** <!-- Linux / macOS / Windows-WSL2 -->
- **Docker version:** <!-- `docker compose version` -->
- **JIA commit / version:** <!-- `git rev-parse HEAD` or release tag -->
- **`/api/admin/environment` output:** <!-- platform field is most useful -->

```json
{
  "platform": "...",
  "warnings": []
}
```

## Source health (if scrape-related)

<!-- `curl -s http://localhost:8000/api/admin/source-health | python3 -m json.tool` -->

```json

```

## Anything else

<!-- Screenshots, stack traces, hunches, suspected root cause. -->
