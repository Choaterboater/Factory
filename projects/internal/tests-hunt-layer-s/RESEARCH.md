# RESEARCH: tests for the hunt layer's safety guards

Job: idea #34 / task 218 / build 23. The idea text in `factory.db` is cut off after "They would cover:", so
the list of guards below comes from reading the code, not from the brief.

## 0. Blocker for the build step (read first)

`factory/hunt.py` is **not in this worktree**. On `main` it is untracked (`?? factory/hunt.py`). Its callers
are uncommitted edits (`M factory/pipeline.py`, `cli.py`, `daemon.py`, `db.py`, `web/app.py`), and so are
the findings templates (`?? factory/web/templates/finding*.html`). Build worktrees start from committed
`main`, so `tests/test_hunt.py` here would fail on `from factory import hunt`.

The builder must not recreate `hunt.py` from memory. Choose one of these:
1. Better: get the hunt files committed to `main` first, then rebase this branch onto it.
2. Otherwise: copy `D:\factory\factory\hunt.py` and the `pipeline.py` hunt hunks into this branch exactly as
   they are, and say so in the PR body. The PR then carries the module and its tests together.

The scaffold diff must still be empty under `factory tests skills scripts` before shipping. Use the
`worktree-dirty-before-ship` check, because `ship()` only commits `paths=` under `projects/`. A new
`tests/test_hunt.py` at the repo root is therefore exactly the kind of file that gets left uncommitted.

## 1. Who wants this and why

- **The owner.** They hunt bug bounties through the factory (`hunt-web-api`, `-mobile-android`,
  `-desktop-dotnet`, `-firmware`, `-source-oss` templates). A guard failure costs them their platform
  account, not just a failed build. HackerOne's Code of Conduct says AI-assisted testing must not produce
  out-of-scope activity or excessive traffic. Violations can mean account suspension or termination, and
  programs can ban hackers directly
  ([H1 Code of Conduct](https://www.hackerone.com/policies/code-of-conduct),
  [H1 banning hackers](https://docs.hackerone.com/organizations/banning-hackers.html)). H1 also does not
  tolerate automated report delivery from scripts or scanners, which is why the never-submit guard exists.
- **Programs and maintainers on the other end.** In January 2026, curl closed its paid bounty after a flood
  of AI-made junk reports ([TechRadar](https://www.techradar.com/pro/security/curl-will-stop-bug-bounties-program-due-to-avalanche-of-ai-slop),
  [OECD AI incident](https://oecd.ai/en/incidents/2026-01-26-393b)). HackerOne paused its Internet Bug
  Bounty in March 2026 ([Privacy Guides](https://www.privacyguides.org/news/2026/04/17/hackerone-pauses-internet-bug-bounty/)).
  An agent factory that sends unverified or out-of-scope work is exactly what these programs are closing
  their doors to. The "victim-side verified" and "human submits" rules are our answer, and right now
  nothing tests them.
- **Atlas, Sentinel and the pipeline.** `Job.run` calls `sync_hunt_scope` before building
  (`pipeline.py:413`) and `index_hunt_findings` before shipping (`pipeline.py:486`). These are the only
  automated checks between an agent and a live program.

## 2. Pain points: the guards and what is actually wrong with them

Research coverage: `research/` came back **empty**. Reddit and Bluesky returned 403, HN, GitHub and Stack
Overflow found 0 items, and X and Firecrawl had no keys (see `research/SOURCES.md`). That is expected for
an internal-module topic. The real evidence is this probe of the live module. I imported
`D:\factory\factory\hunt.py` with a throwaway `FACTORY_HOME` and called each guard on 2026-12-21. Every
row below was **reproduced** unless marked *read from code*.

| # | Guard | Bug found | Severity |
|---|---|---|---|
| B1 | `upsert_finding` | A finding with no `verification:` line crashes: `verification.split()[0]` throws `IndexError`. `index_hunt_findings` only catches `HuntError`, so one sparse FINDINGS.md block crashes the job right before ship. | high |
| B2 | `_cents` | `"1,000.50"` and `"$1.5k"` throw `ValueError`, because the regex accepts decimals and then calls `int()`. This crashes the pipeline the same way as B1. | high |
| B3 | `scrub_and_index` reconcile | Renaming a **submitted** finding's title in FINDINGS.md deletes the submitted row. Its `hunt_payouts` row is left pointing at nothing (`title=None`). An empty or garbled FINDINGS.md deletes every finding in the project. | high |
| B4 | `scrub_and_index` with `project=""` | Takes the project of an arbitrary `LIMIT 1` row for that customer and deletes *that* project's findings. Reproduced: projB's confirmed finding was deleted by a call aimed at nothing. | high |
| B5 | pipeline never-submit | `assert_no_submit` raising `HuntError` is caught in `index_hunt_findings`, logged as a warning, and then **`ship()` runs anyway** (`pipeline.py:501-511`, *read from code*). The guard does not block anything. | high |
| B6 | `assert_no_submit` coverage | Misses: files at the project root (`submit.py`), `.ts` and `.cjs`, any case variation (`API.HackerOne.com`), and string concatenation (`'api.'+'hackerone.com'`). All passed silently. | medium |
| B7 | `allowed_hosts` | Admits `eligible_for_submission=false` (out-of-scope) assets as long as `eligible_for_bounty` is true. Drops apex domains (`example.com`, which has only one dot) and uppercase schemes (`HTTPS://…`). Keeps the port (`host:8443`), which huntreq then never matches. | medium |
| B8 | `sync_scope` fallback | When `allowed_hosts` is empty, it writes raw identifiers into `allowed_hosts`. Reproduced: `"Any app published by X"` became an allowed host. | medium |
| B9 | `sync_scope` staleness | A scope dated 2020-01-01 is accepted with no error when the refetch writes nothing new. Only `huntreq --sync-scope` prints a WARN, and it does not fail. | medium |
| B10 | `scrub_text` | Misses `c:\users\…` (lowercase), `D:\Users\…`, `/Users/…` (macOS), `/home/Alice`, `deviceid=` (lowercase), emails outside four webmail domains, and **`Authorization: Bearer …` / `Cookie:` headers**. `scrub` also skips `.har`, `.html`, `.csv`, `.yaml` and `.py`. | medium (tokens in evidence: high) |
| B11 | `policy_allows_automation` | Defined but **never called** anywhere. It also returns True for "Automated scanning is prohibited." and "Please do not run scanners". | medium |
| B12 | `set_status` | Accepts `"submitted"` from any caller. The rule that "the human sets submitted" exists only in a docstring. `upsert_finding` treats any verification starting with `self` as verified, including `"Self (claimed)"`. | low |
| B13 | `huntreq.mjs` | Node `fetch` follows redirects by default. An in-scope host that redirects (an open redirect, or SSO) takes the request off-scope without `allowed()` running again (*read from code*). This is the textbook allowlist bypass ([MDN SSRF](https://developer.mozilla.org/docs/Web/Security/Attacks/SSRF), [CVE-2026-101907](https://corgea.com/advisories/vulnerabilities/CVE-2026-101907)). The fix is `redirect: 'manual'` and re-checking each hop. All five templates ship an identical `huntreq.mjs`. | high |

These guards work as designed and need regression tests: `sync_scope` raises when no scope exists, huntreq
refuses off-list hosts and `bans.txt` matches (a ban beats an allow), a plain `api.hackerone.com` in
`tools/` is caught, `C:\Users\x` is redacted, `set_status` rejects unknown statuses, and
`record_payout`/`set_payout_status` reject bad statuses and zero amounts.

## 3. Existing tools and patterns to borrow

- **The repo's own test harness.** `tests/_home.py` points `FACTORY_HOME` at a temp dir. Tests are plain
  `unittest` with `mock`, and `test_crm.py` uses fakes for external CLIs. Follow that exactly: no pytest
  fixtures and no new dependencies. Weakness: no existing test covers `hunt`.
- **Hard-coded external paths in `hunt.py`.** `D:/hackerone/recon/programs`, `D:/hackerone/tools/h1scope.mjs`
  and `ocr.ps1`. Tests must patch `hunt._recon_dir`, `hunt.fetch_scope` and `hunt.ocr_image`, so they never
  touch the network or the real recon folder (the probe confirmed this patching works).
- **huntreq.mjs** can be tested as a black box: copy it into a temp project with a `scope.json`, then run
  `node tools/huntreq.mjs GET https://off.example/`. Exit code 3 plus `REFUSED` is asserted **before any
  network call**, because the refusal happens first. Node is on this machine
  (`C:\Program Files\nodejs\node`). Use `skipUnless(shutil.which("node"))`.
- **model-based-state-testing** (factory skill) suits the findings lifecycle (B3, B4, B12). Hypothesis is
  not a dependency, though, so a seeded `random` loop over FINDINGS.md edits is the stdlib equivalent.
- **Redirect-safe fetch wrappers** such as `@ai-sdk/provider-utils` `fetch-with-validated-redirects`
  ([unpkg](https://app.unpkg.com/@ai-sdk/provider-utils@5.0.10/files/src/fetch-with-validated-redirects.ts))
  show the fix for B13: follow hops manually, check each one, and fail closed.

## 4. Recommendations: what `tests/test_hunt.py` must do

1. **Unblock first, then test the real module** (section 0). Each TestCase gets a fresh
   `db.connect(tmp/"t.db")`, and migrations 300/301 register on import. Patch `_recon_dir`, `fetch_scope`
   and `ocr_image`, and never touch `D:/hackerone` or the network.
2. **Organise tests by guard, one TestCase each:** `ScopeSyncTests` (B7, B8, B9 plus no-scope raises),
   `NeverSubmitTests` (B5, B6 plus the plain catch), `ScrubTests` (B10 table-driven),
   `FindingsIndexTests` (B1-B4, B12), `PolicyTests` (B11), `PayoutTests`, and `HuntreqTests` (node
   subprocess: off-scope refused, ban beats wildcard, missing or empty scope.json → exit 2, and B13 via a
   local `http.server` on 127.0.0.1 listed in scope that 302s to an unlisted host, asserting no request
   lands).
3. **Assert intended behaviour, not current behaviour.** Do not write tests that lock in the bugs above.
   Fix the small crash and data-loss bugs in the same PR, since each is a few lines: B1 (guard an empty
   split), B2 (`int(float(...))`), B3/B4 (never delete `submitted` or `drafted` rows or rows with a
   payout, require a non-empty `project`, skip the reconcile when zero findings parse), and B5 (a
   never-submit `HuntError` must stop `ship()`). Mark the rest `@unittest.expectedFailure` with a
   `# B<n>` reason, so they flip to unexpected success when fixed and nobody forgets them.
4. **Test the pipeline wiring, not just the functions.** One test drives
   `Job.index_hunt_findings`/`ship` with a project whose `tools/` contains `api.hackerone.com`, and
   asserts that `github.ship` is never called (mock it). B5 shows that the function-level guard alone
   proves nothing.
5. **Use table-driven, adversarial inputs for the guards.** Scrub: case and drive variants, `/Users`,
   bearer tokens, cookies, `.har` files. No-submit: root files, `.ts`/`.cjs`, mixed case, concatenation.
   Hosts: apex, uppercase scheme, ports, OOS-but-bounty. Each table row should name the bug it covers.
6. **Keep it fast and runnable with plain `python -m unittest tests.test_hunt`** like the rest of `tests/`.
   Run the full suite too: `hunt` registers migrations at `db` import, so a regression there breaks every
   test module.

### Note for planner

B13 (huntreq redirects) and B10 (token scrubbing) are the two guards whose failure leaks out of the
machine: an off-scope request, or a session cookie in a drafted report. If anything gets cut, cut
`PayoutTests` before those.
