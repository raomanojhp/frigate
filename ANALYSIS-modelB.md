# ANALYSIS-modelB

## What changed

**Backend** (`frigate/`)

- `api/defs/query/review_query_parameters.py` — new `ReviewDistributionQueryParams`
  (`cameras`, `labels`, `zones`, `severity`, `before`, `after`, `timezone`),
  matching the spelling/defaults of the rest of the review API.
- `api/defs/response/review_response.py` — new `HourDistribution`
  (`alert: int`, `detection: int`) and `ReviewDistributionResponse`
  (`root: Dict[str, HourDistribution]`).
- `api/review.py` — new shared helper `_review_distribution(camera_list, params)`
  plus two handlers:
  - `GET /review/distribution` — any authenticated user; scoped to the caller's
    allowed cameras.
  - `GET /review/distribution/all` — admin only (`require_role(["admin"])`);
    spans every configured camera, no per-user intersection.
- `test/http_api/test_http_review.py` — 11 new tests for the two endpoints.

**Endpoint contract (both endpoints)**

A flat JSON object with every hour key `"00"`..`"23"` present, each value
`{"alert": <int>, "detection": <int>}`. Hours with no activity come back as
zero buckets, never missing keys. Buckets are computed in the requested
`timezone` (IANA, default `"utc"`), DST-aware. Query params: `cameras`
(default `all`), `labels` (default `all`, any-match), `zones` (default `all`,
any-match), `severity` (optional; restricts counts, both keys still present),
`before`/`after` (unix seconds; default window = last 7 days). Endpoint 1
intersects requested cameras with the caller's allowed set — an empty
intersection yields the all-zero histogram. Endpoint 2 rejects non-admins with
the standard 403.

**Frontend** (`web/`)

- `src/pages/AdminActivity.tsx` — new admin-only `/admin/activity` page.
- `src/components/graph/ActivityDistributionGraph.tsx` — 24-bar grouped
  histogram (alert vs detection) via `react-apexcharts`.
- `src/types/review.ts` — `HourDistribution` / `ReviewDistribution` types.
- `src/App.tsx` — `/admin/activity` route inside the existing
  `ProtectedRoute requiredRoles={["admin"]}` block.
- `src/hooks/use-navigation.ts` + `public/locales/en/common.json` — sidebar
  "Activity" link (admin-only, convenience only).
- `public/locales/en/views/activity.json` — new i18n namespace.

The page has a my/all toggle (switches between the two endpoints), a camera
select, a time-window select (24h / 7d / 30d), and shows the active timezone
(from `config.ui.timezone`, falling back to the browser zone).

## What was verified

Commands were run from the repo root unless noted. The backend targets Linux;
this dev host is Windows, so a local-only sitecustomize shim (`.venv/winshim`,
**not committed**) polyfills the POSIX-only import-time surfaces
(`os.register_at_fork`, `fcntl`, `resource`) and redirects the container path
`/labelmap.txt` to the repo copy. A per-test process runner (`.venv/run_tests.py`,
**not committed**) reproduces CI's per-test DB isolation, because the
`SqliteQueueDatabase` writer thread keeps `test.db` locked on Windows so the
suite's own `tearDown` cannot delete it between tests in one process.

- **Backend tests** — `python -u -m unittest frigate.test.http_api.test_http_review`
  via the per-test runner: the 11 new distribution tests pass —
  `Ran 11 tests: 11 passed, 0 failed`. The full review module is 33 tests; 32
  pass and the one failure is the pre-existing `test_review_activity_motion`,
  which is unrelated to this change (it fails only on Windows because
  `df.index.astype(int)` defaults to int32 there — `review.py:844`, the motion
  endpoint I did not touch).
- **Ruff** — `ruff check` → `All checks passed!`; `ruff format --check` →
  `4 files already formatted`, on all touched Python.
- **Frontend build** — `npm run build` (`tsc && vite build`) → `✓ built in 1m 39s`,
  exit 0. `tsc` passed clean; the first run OOM'd in vite's bundler, succeeding
  with `NODE_OPTIONS=--max-old-space-size=8192` (environment memory, not a code
  issue).
- **Prettier / ESLint** — `prettier --write` then `--check` clean; `eslint`
  exit 0 on all touched TS.
- **i18n** — `npm run i18n:extract:ci` → `Extraction complete!` (no drift).

## Assumptions

- **Default window**: last 7 days when `before`/`after` are omitted, as the task
  specified. (`/review/summary` uses 24h; the distribution view is a
  "typical day across a week" so 7 days is the right default here.)
- **Bound inclusivity**: `after` inclusive, `before` exclusive
  (`start_time >= after AND start_time < before`), and the same half-open rule
  on DST period sub-windows, so a segment at a boundary is counted exactly once.
- **Bucketing key**: a segment is placed by its `start_time`, matching how
  `/review/summary` rolls segments into days.
- **Admin "all cameras"** = every camera in `request.app.frigate_config.cameras`.
  In practice segments only exist for configured cameras, so this is equivalent
  to "all segments" while still being an explicit, deliberate span rather than a
  copy-paste of the per-user path.
- **Frontend filters**: shipped camera + time-window + timezone + my/all toggle.
  `labels`/`zones`/`severity` are fully supported by the endpoints and types but
  are not surfaced as dedicated UI controls yet (see Remaining tasks); this keeps
  the first version focused and matches the System page's restrained look.
- **Chart styling**: grouped (non-stacked) 24-bar histogram, alert in red and
  detection in orange to match the review UI's severity colors.

## Design decisions

- **Bucket in SQL, zero-fill in Python.** Hour extraction and severity counting
  happen in SQL (`strftime("%H", datetime(start_time,'unixepoch',...))` +
  `SUM(CASE ...)`), reusing the exact bucketing primitive the summary endpoint
  uses. A `GROUP BY` only emits hours that had rows, so the 24 buckets are seeded
  to zero in Python first and query rows are merged on top — that is what
  guarantees the zero-fill contract.
- **Timezone / DST.** `get_dst_transitions(timezone, after, before)` splits the
  window into constant-offset periods; each period is queried with its own
  hour/minute SQLite modifiers and merged. So "hour of day" follows the requested
  zone and the offset is correct on both sides of a daylight-saving change —
  exactly the approach `/review/summary` already takes, rather than a second
  hand-rolled scheme.
- **Shared logic.** Both endpoints call one `_review_distribution(camera_list,
  params)` helper; the only difference is how `camera_list` is resolved
  (allowed-camera intersection for endpoint 1, all configured cameras for
  endpoint 2). The empty-list short-circuit lives in the helper so endpoint 1's
  "asked for cameras I can't see → all zeros" behavior is structural, not a
  copy-paste accident.
- **Route gating.** The admin endpoint enforces the role server-side via the
  existing `require_role(["admin"])` dependency (covered by the non-admin 403
  test). The page gates through the existing `ProtectedRoute requiredRoles=
  ["admin"]` wrapper in `App.tsx`, so a viewer is redirected to `/unauthorized`.
  The sidebar link's `isAdmin` check is cosmetic only — the access control is the
  route and the endpoint, not the hidden link.
- **Async / peewee.** Handlers are `async def` and do peewee work inline the same
  way the neighboring review handlers (`review`, `review_summary`) do; no new
  blocking I/O patterns were introduced.

## Remaining tasks

- Surface `labels`, `zones`, and `severity` as dedicated dashboard filter
  controls (the endpoints, query model, and TS types already support them; only
  the UI controls are missing).
- Optional: a component/render test for the gated `/admin/activity` page (the
  task marks this welcome-but-not-required; the backend tests are the
  requirement and are complete).
- The Windows test shims (`.venv/winshim`, `.venv/run_tests.py`) are local
  scaffolding and intentionally not committed; on Linux CI the suite runs
  natively with no shim.
