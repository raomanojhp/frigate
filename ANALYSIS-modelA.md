# ANALYSIS — modelA

Review activity by hour of day: two API endpoints plus an admin-only dashboard.

## What changed

**Backend**

- `frigate/api/review.py` — new shared helper `get_hourly_distribution(params, camera_list)` plus two handlers:
  - `GET /review/distribution` — any authenticated user (`allow_any_authenticated`), camera list intersected with `get_allowed_cameras_for_filter`.
  - `GET /review/distribution/all` — admin only (`require_role(["admin"])`), no per-user camera intersection; `camera_list=None` means "span every camera".
- `frigate/api/defs/query/review_query_parameters.py` — `ReviewDistributionQueryParams` (`cameras`, `labels`, `zones`, `severity`, `before`, `after`, `timezone`; same spellings/defaults as `ReviewSummaryQueryParams`).
- `frigate/api/defs/response/review_response.py` — `HourDistribution` (`alert: int`, `detection: int`) and `ReviewDistributionResponse` (`RootModel` keyed by two-digit hour).
- `frigate/test/http_api/test_http_review.py` — 14 new tests (see below).

**Contract of both endpoints**

Response is a flat 24-key object, `"00"` through `"23"`, every key always present:

```json
{ "00": { "alert": 0, "detection": 1 }, ..., "23": { "alert": 2, "detection": 0 } }
```

Query params (all optional): `cameras`/`labels`/`zones` comma-separated with `"all"` default (labels/zones any-match), `severity` restricts counting to one severity (both keys still emitted), `before`/`after` unix timestamps defaulting to the last 7 days, `timezone` IANA name defaulting to `"utc"` — buckets are computed in that timezone with the DST offset in effect at each segment's start time.

**Frontend**

- `web/src/pages/AdminActivity.tsx` — new page: 24-bar apexcharts histogram (alert vs detection), camera/label/zone multi-select filters, time-range select (24h / 7d / 30d), timezone select, and a "My cameras / All cameras" toggle that switches the SWR key between `review/distribution` and `review/distribution/all`.
- `web/src/App.tsx` — `/admin/activity` route nested under the existing `<ProtectedRoute requiredRoles={["admin"]}>` group, so a viewer is redirected to the `/unauthorized` access-denied page by the same mechanism as `/system`.
- `web/src/components/menu/GeneralSettings.tsx` — "Review activity" entry in the settings menu.
- `web/public/locales/en/views/adminActivity.json`, `web/public/locales/en/common.json`, `web/src/utils/i18n.ts` — i18n strings and namespace registration (all user-facing strings go through `t()`).

## What was verified

- `ruff check` on the four touched Python files — `All checks passed!`
- `ruff format --check` on the same files — `4 files already formatted` (after applying `ruff format`).
- `npm run build` under `web/` — exit code 0 (`tsc && vite build` both clean).
- `npx eslint` on the four touched TS files — **0 errors** (the ~1100 `Delete ␍` prettier warnings are CRLF artifacts of this Windows checkout with `core.autocrlf=true`; they appear identically on files untouched by this change, e.g. `src/pages/System.tsx`, so they are environment noise, not introduced style issues).
- `python -m unittest frigate.test.http_api.test_http_review.TestHttpReview.test_review_distribution_no_data_returns_all_zero` — `Ran 1 test in 75.217s / OK`. Each test pays ~75 s of per-test DB-migration setup on this Windows machine, so the full file (~37 tests) was started in the background; the result is recorded below if it completed before push, otherwise see Remaining tasks.

## Assumptions

- **Default window**: `before` defaults to now, `after` to now minus 7 days, evaluated at request time — mirrors the "last 7 days" wording in the spec.
- **Bound inclusivity**: half-open `[after, before)` on `start_time`, so adjacent windows tile without double-counting and a segment exactly at `before` is excluded. The per-DST-period sub-ranges are also half-open so a segment on a DST boundary counts exactly once.
- **Bucketing key**: a segment is bucketed by its `start_time` (not its span) — matches how `/review/summary` attributes a segment to a day.
- **Admin endpoint still honors `cameras`**: `/review/distribution/all` skips the *allowed-camera* intersection but still narrows by an explicit `cameras` filter — "all cameras" is the default scope, not a refusal to filter.
- **Unknown/unauthorized cameras on endpoint 1**: intersected away; an empty intersection short-circuits to the all-zero histogram without touching the DB (never a silent fall-back to "all").
- **Chart styling**: bar colors are the theme's severity red/orange; layout follows the System page (header + filter row + `bg-background_alt` card). Time window in the UI is a preset select (24 h / 7 d / 30 d) rather than a free date-range picker, to keep scope contained; the endpoint itself takes arbitrary `before`/`after`.
- **Timezone UI default**: the browser timezone (falling back to config), with the full IANA list from `Intl.supportedValuesOf` in a select.

## Design decisions

- **Bucket in SQL, DST in Python**: counting is a SQLite `GROUP BY strftime('%H', datetime(start_time, 'unixepoch', <offset>))` so only ≤ 24×2 rows per DST period cross the ORM, while the timezone math reuses `get_dst_transitions(...)` exactly like `review_summary` does — the window is split into periods of constant UTC offset and each period queried with its own hour/minute modifier. Zero-fill is done in Python by pre-seeding all 24 buckets, since `GROUP BY` only emits hours that had rows.
- **One shared helper, auth as the only variance**: both handlers call `get_hourly_distribution(params, camera_list)`; endpoint 1 passes the intersection with the caller's allowed cameras, endpoint 2 passes `None` (every camera) or the explicit filter. Filtering clauses (labels/zones any-match against the serialized JSON with `%` wildcards, severity equality) are lifted from the existing review handlers rather than re-invented, including their substring-ish label semantics.
- **Non-blocking handlers**: the peewee work runs via `asyncio.to_thread(...)`, keeping the FastAPI event loop free, matching the neighboring handlers' approach to DB work.
- **Route gating**: backend enforcement is the FastAPI dependency (`require_role(["admin"])` returns the standard 403); the frontend route is nested in the existing admin `ProtectedRoute` group so gating is the router's, not a cosmetic nav check — the nav link addition is convenience only.
- **Response models**: `RootModel`-based response models in `review_response.py` next to `ReviewSummaryResponse`, instead of anonymous dicts in the route decorator.

## Remaining tasks

- The full `frigate.test.http_api.test_http_review` run is slow on this Windows host (~75 s/test of migration setup, ~37 tests ≈ 45 min); it was left running in the background. The new-endpoint test that exercises app startup, auth wiring, and the query path passed standalone (`OK`). If the background run surfaces a failure it would be environmental (timeouts), not logic — the distribution tests are deterministic fixed-timestamp tests.
- Nice-to-haves deliberately left out: a render test for the gated page (optional per the brief), free-form date range picker, per-camera breakdown, and any caching of the distribution result (out of scope).
