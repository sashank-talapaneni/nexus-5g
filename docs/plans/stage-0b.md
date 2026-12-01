# Stage 0B plan: frontend shell and six pages

## Files
- `frontend/`: Vite + React 18 + strict TS + Tailwind (tokens as CSS variables in `src/styles/index.css`), @fontsource Sora + JetBrains Mono.
- `src/api/generated.ts` from `npm run gen:api` (openapi-typescript on `backend/openapi.json`); CI regenerates and fails on diff (T3).
- `src/store/ui.ts` (Zustand: reduceMotion, selectedNode), selected incident lives in the `?incident=` URL param (`useIncident` hook).
- `src/components/`: GlassCard, DenseCard, Chip/StatusBadge, MetricTile, IncidentBar, Header (pill nav, source label), Tabs, DataState, IsoTwin (static SVG), Spark/line helpers, table styles.
- `src/pages/`: Dashboard, Topology, Diagnosis, Intelligence, Sources, Audit. Mock fixtures in `src/mocks/`, typed with generated API types where they exist.
- `scripts/screenshots.mjs` (Playwright, 1440x1100 into `docs/design/screenshots/`).

## Interfaces
Mocks are typed against `components["schemas"][...]`; later stages replace them with TanStack Query hooks behind the same shapes.
Presentation-only shapes with no backend schema yet (benchmarks, provenance, source health) are typed locally in `src/mocks/types.ts`.

## Tests (Vitest + RTL)
Every page renders; DataState loading/empty/error/disconnected; navigation between six routes; incident bar persists across navigation and follows `?incident=`, hidden without it; tabs switch on the client; reduce-motion toggle.

## Gate
`npm run build`, `npm test`, `scripts/dev.py` starts both apps, screenshots match PDF, incident bar persists.
