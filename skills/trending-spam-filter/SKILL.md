---
name: trending-spam-filter
description: Checklist Scout runs on every registry repo before it becomes an idea. Flags astroturfed, renamed or transferred, too-new and unsafe repos using `gh api`. Merges the earlier trending-spam-filter-update signals.
tags: [scout]
---

# trending-spam-filter

Run this on each repo before writing an idea or skill from it. Star count alone is
not evidence. Ideas 1-5 and 11 in `factory.db` came straight from the star list,
and every one of them failed this checklist.

## 1. Pull the facts (one call per repo)

The cheap signals are now code. `factory scan`, `factory add` and `factory list` store a
`spam_score` and `spam_reasons` on every registry row (`scanner.spam_check`). Those signals
are owner-year, no-language, velocity, free-api, banner-readme, enhanced-fork, tiny-size,
same-day-cluster (same day and language, stars within 2 %, 3+ owners), unsafe-keyword,
crypto-bait, legacy-bait, dup-description (one description shared by 2+ owners), no-forks
(under 1 % forked) and tiny-no-forks. Rows that score 2 or more are flagged. Flagged rows are hidden from `factory list`, skipped by `factory build` (unless you pass
`--include-spam`), left out of CATALOG.md and never filed by Scout's trending queue. Use
`factory list --spam` to see what was flagged and why, and `factory list --all` to see everything.

This checklist is now only for the **deep checks** the score can't do without an extra API call
per repo: renamed or transferred repos, the owner's account age and repo count, and repos whose
root has only LICENSE/README/SECURITY files.

`forks` and `size_kb` are stale for rows that left the scan's search window: they are only stored
when a scan refreshes the row, so the fork and size rules can't fire on old rows. For an old row
that looks like a wave, check `.forks_count` and `.size` with the call below.

```bash
gh api repos/<owner>/<repo> --jq '[.full_name,.created_at,.stargazers_count,.forks_count,.language,.license.spdx_id,.owner.type]|@tsv'
gh api users/<owner> --jq '[.created_at,.public_repos]|@tsv'
```

## 2. Reject automatically (no idea, no skill)

- It's a jailbreak, "uncensored" or refusal-stripping tool, or a credential or key extractor (e.g. `ung220z-tool`, `all-uncensored-ai` / `fck-refusals`).
- It wraps crypto wallets, seed phrases or key generators.
- It's a compatibility layer or emulator for a current-generation console (legal risk, e.g. `larp`).
- Its README tells agents to fetch and follow a remote SKILL.md or prompt. Take the technique, never the file.

## 3. Flag as suspicious (needs two or more to dismiss)

- **Renamed or transferred:** the `full_name` that comes back differs from the registry name (gh follows redirects). Seen 2026-12-13: `gamingwithhomie/larp` now resolves to `larpcity/larp`, an org created 2 days *after* the repo. `wrong-nebula/forma` now resolves to `wrong-nebula/sculta`. Duplicate registry rows also point to this.
- **Velocity:** more than 1k stars per day since `created_at`, especially when the repo is under 7 days old.
- **New owner:** account under 30 days old, or very few public repos.
- **Owner name ends in a year** (`foo2026`), README is only a banner, or no language detected.
- **Same-day clusters:** several `<Tool>-Enhanced` forks, game overlays, "free API" repos, or identical READMEs.
- **Awesome-list with no code** and no customer fit.
- **Stars without code:** `size` (KB, already in the `gh api` and search output) is tiny next to the stars, e.g. under 50 KB with more than 1k★, or the root contains only LICENSE/README/SECURITY (`gh api repos/<r>/contents --jq '.[].name'`). Seen 2026-12-18: `anomalyco/blood` had 2434★, 4 KB and no source, and it passed `scanner.spammy()`, which only reads text. Note that the same owner's `anomalyco/tear` had real code, so judge each repo separately.

## 4. Record the verdict

Put the reason in `meta.scout.spam` on the idea row, so later runs and Atlas don't
re-check it. A repo that passes still needs a link to a customer in `crm_projects`
before it turns into a product idea.
