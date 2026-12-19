# RESEARCH: shop-status-panel

*Scout, 2026-12-19. No code in this step.*

## Evidence base (read this first)

`research/` is **empty**. SOURCES.md shows Reddit 403, Bluesky 403, X and Firecrawl skipped (no keys), and 0 items
from HN, GitHub and Stack Overflow for "spare phone shop status panel" in the 30 days since 2026-11-19. The topic
string is the truncated job description, which made it worse. So this document is built from:

1. **Our own code**: `projects/internal/shortlinks-api` (the only data source that exists) and the scaffold here.
2. **The demand repo**: `ersinkoc/phonebox`, checked with `gh api` (stars, README, last 100 issues/PRs).
3. **My own web searches** on the known traps of old-tablet wall displays and on the commercial KPI-TV tools.

## Blocking facts for the plan step

| # | Fact | Consequence |
|---|---|---|
| F1 | **Only `shortlinks-api` exists.** `grep` over `projects/` finds no tasks API and no invoices API. The job says "reading data from Bolt's existing APIs" but two of the three numbers have no source. | v1 must show shortlink numbers for real; tasks and invoices are pluggable sources that show "not connected", never fake numbers. Building a tasks or invoices backend is outside this job. |
| F2 | **Template mismatch.** The job says "Forge builds it from `templates/web-react-vite`", but this folder was scaffolded from **`api-fastapi`**, and CI (`.github/workflows/internal-shop-status-panel.yml`) runs `pip install`, `ruff` and `pytest` on ubuntu-latest. A Vite/Node app here would fail CI. | Keep FastAPI. That is actually the better shape (see R1): a small server that gathers the numbers plus one static page it serves itself. |
| F3 | **shortlinks-api has no totals or "today".** `GET /links` is paged (`limit` ≤ 100, `offset`) and each link has a cumulative `clicks` plus `last_clicked_at`. No sum endpoint, no per-day counts, no CORS middleware, no auth. | The panel server must page through `/links` until a short page comes back and add up the clicks itself. "Clicks today" can only be computed as `total_now − total_at_local_midnight`, so the server must save a baseline snapshot (SQLite) at the day boundary. Calling server-to-server also avoids the missing CORS. |
| F4 | `shortlinks-api` exposes `GET`/`HEAD /health` returning `{status, version}`. | Use it as the reachability check for the "source down" state. |

## Who wants this and why

- **Demand is real and still growing.** `ersinkoc/phonebox` ("turn an old Android phone into a desk panel") was 13.3k★
  in the job description; `gh api` today shows **18,243★, 1,807 forks**, created 2026-11-07, pushed 2026-12-19, ~58 MB of
  real code (Android, .NET agent, docs). It passes the spam checks: real tree, very active merge stream (#1963–#2062 in
  two days).
- **Who:** people with a drawer phone/tablet who want a number always visible without opening a laptop: home-lab and
  smart-home users (Home Assistant wall tablets), developers (phonebox's AI-quota/CI widgets), and small teams who'd
  otherwise put Geckoboard on an office TV. Geckoboard's own reviewers are **84% small businesses**
  ([Capterra](https://www.capterra.com/p/153066/Geckoboard/)).
- **Why ours:** phonebox is a *PC companion* (desktop agent + USB/Wi-Fi pairing) aimed at PC stats and AI quotas. Our
  need is the reverse: **business numbers from our own API**, on a phone that needs no desktop agent, no adb, and no
  third-party SaaS seeing our numbers.

## Top pain points and feature requests

| Pain point | Evidence | Requirement it implies |
|---|---|---|
| **Old devices get a blank/white page** from modern JS bundles (old WebView/Chrome lacks ES modules, `globalThis`, etc.); `build.target` alone doesn't polyfill. | [Vite legacy white screen write-up](https://www.besthub.dev/articles/why-does-my-vue-app-show-a-white-screen-on-old-android-devices-fixing-vite-legacy-compatibility-add6e552d4ce), [Ionic: old WebView](https://forum.ionicframework.com/t/how-to-support-old-android-webview/224352), [HA: web server won't open on old tablet](https://community.home-assistant.io/t/web-server-doesnt-open-on-old-android-tablet/786063); phonebox [#1972](https://github.com/ersinkoc/phonebox/issues/1972) "can't old Android phones be used? Android 7 doesn't seem to work". | The panel page must run on Android 5–7 era Chrome/WebView: plain HTML + small ES5 script, no modules, no build step. |
| **Dashboard silently shows stale numbers** after Wi-Fi drops or overnight; it only "wakes up" when touched. | [HA: stops updating until you interact](https://community.home-assistant.io/t/fully-kiosk-browser-dashboard-update-issues/698493), [Node-RED: frozen after 20 s Wi-Fi off](https://discourse.nodered.org/t/ui-template-fully-kiosk-browser-update-problem-dashboard-2/87003), [HA: lost connection on old tablet](https://community.home-assistant.io/t/loosing-connection-in-kiosk-mode-on-old-android-tablet/629959), [Nodel #259: reconnect on visibility/connectivity change](https://www.github.com/museumsvictoria/nodel/issues/259). | Use plain polling (no websocket to die), retry with backoff, re-fetch on `visibilitychange`/`online`, and **show data age**: "updated 14:02" that turns into a visible STALE state after N missed polls. A wrong number that looks fresh is the worst failure. |
| **Screen sleeps.** A plain browser can't keep the screen on; people use Fully Kiosk or a keep-awake app. | [Victron forum](https://community.victronenergy.com/t/found-the-kiosk-mode-recently-and-provisioned-an-old-tablet-and-it-works-well-except/58324), [browser_mod wiki "Always On"](https://github.com/thomasloven/hass-browser_mod/wiki/Android-Devices-'Always-On'), [AndroidGuys guide](https://androidguys.com/promoted-news/how-to-turn-a-spare-android-tablet-into-a-wall-dashboard-for-your-home/). | Screen Wake Lock needs a **secure context** (HTTPS) and a recent Chrome ([MDN](https://developer.mozilla.org/docs/Web/API/Screen_Wake_Lock_API)); a LAN `http://` page won't get it. Try it when available, re-request on visibility, and otherwise document the setup: Developer options → "Stay awake while charging", or Fully Kiosk. |
| **Flicker / burn-in on a 24/7 screen.** | phonebox [#1976](https://github.com/ersinkoc/phonebox/issues/1976) "card briefly flashes on the Browser Panel about every 30 seconds" (fixed by redrawing only on change, [#1978](https://github.com/ersinkoc/phonebox/issues/1978)); [#2010](https://github.com/ersinkoc/phonebox/issues/2010) night screen text hard to read on a desk panel. | Update the text of changed numbers in place, never re-render the page; dark theme, high contrast, large digits; optional slow pixel shift or night dimming. |
| **Clock / time zone mismatch.** | phonebox [#2029](https://github.com/ersinkoc/phonebox/issues/2029) "Time on phone doesn't match desktop". | "Today" boundaries (clicks today, invoices today) are computed on the **server** in one configured time zone and the response says which; don't trust the phone's clock. |
| **Orientation and setup friction.** | phonebox [#1966](https://github.com/ersinkoc/phonebox/issues/1966) (app forced auto-rotate), [#1973](https://github.com/ersinkoc/phonebox/issues/1973); KPI-TV tools sell "send to TV" pairing ([Coefficient comparison](https://coefficient.io/best-geckoboard-alternatives)). | Layout must work in portrait and landscape from CSS alone. Setup = open one URL and add to home screen; nothing to install on the phone. |

## Existing tools people use or compare

| Tool | Key features | Weaknesses for us |
|---|---|---|
| **phonebox** (MIT, 18.2k★) | Android app + desktop agent, 160+ widgets, 35 templates, webhook values, MQTT, HA, "browser panel" for any device, paired-key HTTPS on Wi-Fi ([README](https://github.com/ersinkoc/phonebox)). | Needs a desktop agent running on a PC; aimed at PC stats and AI quotas; Android 5+ but issue #1972 shows old phones still trip. Its webhook widget could show our numbers, but we'd be pushing business data through a large third-party agent for three numbers. |
| **Fully Kiosk Browser** (+ any web dashboard) | De facto wall-tablet browser: keep screen on, motion wake, remote reload/admin API. | Paid features, closed source; just a browser, so stale-data and old-JS problems remain the page's job. Pair it with us; don't compete. |
| **Home Assistant dashboards** | Huge ecosystem of wall-tablet setups. | Needs an HA install; business numbers are not its domain; the stale-websocket threads above are mostly about it. |
| **Geckoboard / Plecto / Databox / Klipfolio** | SaaS KPI dashboards, TV pairing (Geckoboard "Send to TV", Plecto), many integrations ([Plecto's list](https://www.plecto.com/blog/dashboard-design/7-powerful-geckoboard-alternatives/), [Geckoboard buyer's guide](https://www.geckoboard.com/resources/best-dashboard-software-buyers-guide/)). | Monthly fee (Klipfolio ~$99/mo), our internal API would need exposing to the internet, Databox lacks TV mode; reviewers note limited refresh timing and that data must be prepared upstream ([Capterra](https://www.capterra.com/p/153066/Geckoboard/)). |
| **Smashing (ex-Dashing)** | Classic self-hosted TV dashboard framework. | My search returned nothing current on it; treat as dormant, not a model to copy. |

## Recommendations (what we must build to be worth using)

1. **Server gathers the numbers, phone just shows them (keep `api-fastapi`).** One endpoint, e.g. `GET /api/summary`,
   returns every tile `{key, label, value, unit, status: ok|stale|error|not_configured, updated_at}` plus `tz` and
   `generated_at`. The server calls `shortlinks-api` (base URL from an env var, e.g. `SHORTLINKS_API_URL`), pages
   `/links?limit=100&offset=…` to the end, and adds up `clicks`. One source failing must not fail the response: that
   tile becomes `error` and the others still return. Fixes F2/F3, CORS, and the old-device problem in one move.
   Tests mock the upstream with `httpx.MockTransport`/`respx`; CI has no network.
2. **"Clicks today" from a saved midnight baseline.** Store `(date, total_clicks)` in SQLite in the configured time zone
   (`PANEL_TZ`, an IANA name via `zoneinfo`, default `UTC`); today = current total − baseline. Say clearly in the response when
   the baseline was taken late (first run mid-day) and when a link deletion makes the delta negative (clamp to 0 and
   reset). Also show total clicks and top 3 links by clicks.
3. **Tasks and invoices as a source interface, off by default.** Each source is a small class with `fetch() -> Tile`.
   Ship `ShortlinksSource` for real; tasks/invoices sources read a generic JSON URL from env (`TASKS_URL`,
   `INVOICES_URL`, expecting a documented `{value}`-style shape) and report `not_configured` when unset. Never show a
   placeholder number. Write down in the README that no tasks or invoices API exists yet (F1).
4. **A no-build panel page that runs on old Android.** `GET /` serves one static HTML file with inline CSS and an ES5
   script (`XMLHttpRequest` or `fetch` with a fallback, no modules, no `globalThis`). Large digits, dark theme,
   portrait/landscape via CSS, updates changed text only (no flicker, phonebox #1976). Polls every 30–60 s with backoff,
   refetches on `visibilitychange`/`online`, shows "updated HH:MM" and a clear STALE/OFFLINE banner after missed polls;
   reloads itself once every few hours to recover from WebView leaks. A test should fetch `/` and check the page
   contains no `type="module"` / `import` and references `/api/summary`.
5. **Keep-awake that degrades honestly.** Request Screen Wake Lock when `navigator.wakeLock` exists and re-request on
   visibility; otherwise do nothing clever. The README gives the setup: open `http://<host>:8000/`, add to home screen,
   Developer options → Stay awake while charging (or Fully Kiosk), charge-limit if the device supports it.
6. **Small and safe to leave on a LAN.** Optional read-only token (`PANEL_TOKEN`, passed as `?token=` once and kept in
   `localStorage`) because invoice totals are business data; cache the summary for ~15 s server-side so several panels
   don't hammer `shortlinks-api`; `/health` stays open.

**Out of scope for this job:** building a tasks or invoices backend, an Android app, touch controls, a widget editor.
phonebox has those; we win by being one URL that shows our own three numbers correctly and says loudly when they're stale.
