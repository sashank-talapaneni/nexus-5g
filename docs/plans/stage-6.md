# Stage 6 plan: Open5GS pathway (T20, T62-T65)

Goal: a credible real-5G pathway that never blocks the demo. Live lab is time-boxed and cannot be run by Claude (no WSL2 lab here); everything else is built and tested without it.

## Files
- `backend/app/ingest/open5gs.py`: PromQL query table, per-node metric map with quality, response mapper, `PrometheusClient`, `PrometheusAdapter` (live), `RecordedSessionAdapter` (replay), `capture_session`, `write_placeholder_session`.
- `backend/app/runtime.py`: source pipeline built per source, `switch_source`, dynamic `source_label`, real status for the two Open5GS cards, fallback offer.
- `backend/app/collector.py`: a source that is unreachable is recorded, never replaced by synthetic frames.
- `backend/app/api.py`: `POST /api/sources/switch`; `SourceStatus` gains `offer_fallback`, `placeholder`.
- `scripts/capture_open5gs.py`, `scripts/make_placeholder_session.py`, `scripts/lab/*.ps1|*.sh`.
- `fixtures/open5gs_session.jsonl` (clearly marked placeholder until a real capture exists).
- Docs: `docs/OPEN5GS_METRICS.md`, `docs/LAB_SETUP.md`.
- Frontend: Sources cards (status, switch, fallback offer, amber), Audit table gets a Source column.

## Tests (backend/tests/test_stage6_open5gs.py)
Mapping from sample Prometheus responses; quality flags; out-of-range -> unavailable; recorded replay equals expected frames; unavailable-source fallback and label; "Open5GS disconnected" scenario end to end through the API; capture round trip; placeholder labelling.
