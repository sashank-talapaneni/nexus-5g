# Stage 11: (i) explain icons

Goal: an (i) icon next to technical terms and key numbers; clicking it opens a small popover in plain words.

## Files
- `frontend/src/explain/glossary.ts`: typed glossary, single source of truth. Each entry: `title`, `def`, `why`, `here`.
- `frontend/src/explain/live.ts`: pure template functions that explain the current value from data the
  backend already returns (diagnosis, gate decision, each check, forecast and time to breach, confidence,
  interval). Each returns `{ text, numbers }`; `numbers` are the figures the text must keep.
- `frontend/src/components/InfoTip.tsx`: the one reusable component. Button (focus, Enter/Space), popover in a
  portal with fixed position (no layout shift, not clipped), Esc and outside click close it.
- Backend `POST /api/explain/rephrase` (API endpoint, not a page route): optional rephrase with the local
  Ollama model, same settings and 90 s budget as the reasoner, output validated against the numbers.
- Icons on the six pages, next to labels and headings only. No label or number text changes.

## Tests
- vitest: glossary (every key resolves, no empty fields, no duplicates), InfoTip behaviour, live templates on fixtures.
- pytest: rephrase endpoint (offline -> fallback, model output with a changed number -> fallback, valid -> rephrased).
- Playwright `npm run e2e:explain`: 10+ icons across six pages, live values match, Esc closes, no rephrase
  button with Offline rules; screenshots into docs/evidence/.

## Decision
T101 in docs/DECISIONS.md.
