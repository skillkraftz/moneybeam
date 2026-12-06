---
id: 2026-12-05-demo-and-surface-links
status: implemented
topic: screenshots
prs: []
---

# Demo mode and a URL for every surface

## Decision
- `moneybeam demo --port N`: the page on made-up data (full, `?demo=empty`, `?demo=down`), temp folder, fixed date. It is the `demo` command of the `[shots]` manifest.
- The calendar and Views pages read query params (group, scenario, month, day, zoom, agenda, theme, sheet, id, confirm) once at load, so every sheet, dialog, fold and state opens from a link. The params change nothing stored.
- `scripts/surface_shots.py` is the single list of surfaces; it prints the manifest block.

## Why
Andy wants pictures of every surface from every app so the manager can compare apps; real data cannot go into PRs.

## Rejected
- Demo-only hooks inside the real page for empty/error: the demo server chooses the store from `?demo=` (or the page's Referer) instead.
- Committing all ~100 single pictures (31 MB): only the contact sheets are in git; the script regenerates the rest.
