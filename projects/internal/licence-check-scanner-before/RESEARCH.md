# RESEARCH: licence check in the scanner before a repo becomes an idea or skill

Job: idea #32. Customer: internal (the factory itself). Researched 2026-12-21 by Scout.

## How much evidence there is

`research/` came back **empty**: Reddit and Bluesky returned 403, X and Firecrawl were skipped
(no keys), and Hacker News, GitHub and Stack Overflow returned 0 items (see `research/SOURCES.md`).
So this report rests on:

1. **Our own data**, queried today: `registry.json` on `main` and in this worktree, `factory.db`
   `ideas`, and the scanner and daemon code.
2. **Licence texts read directly** through the GitHub API: 22 of the `NOASSERTION` repos and 8 of
   the repos with no licence, sorted by stars per day (raw responses kept outside the repo and
   treated as untrusted).
3. **My own web searches**: five queries on licence-detection tools and the anti-AI licence trend.

The first two count for more than the web results. The problem is specific to this factory.

---

## 1. Who wants this and why

- **Scout and the daily `scout_job`.** It files the five fastest-rising repos as ideas with **no
  licence check at all** (`factory/daemon.py:380-383`). Of the 8 repos at the top of stars-per-day
  on `main` today, **6 are not permissive**: `the-shop/mitnc` (NOASSERTION, MITNC), plus
  `gamingwithhomie/larp`, `wrong-nebula/forma`, `wrong-nebula/sculta`, `tiann/iDroid` and
  `larpcity/larp` (all GPL-3.0).
- **Atlas.** It promotes `new` ideas to goals (`atlas_job`), so an unchecked idea can become a
  build.
- **Every builder agent.** `managed.py:29` tells builders to clone trending repos and "respect
  its license", but they only see the bare `license` string the registry stores. For 32% of repos
  that string is `""` or `NOASSERTION`, which tells them nothing.
- **The user and the business.** The factory runs on Claude. Learning from a repo whose licence
  grants **no rights at all to Anthropic or anyone acting for it** (MITNC §2(a)(ii) names
  "contractor, or agent when acting for… Anthropic") is a risk the user didn't choose. It also
  wastes a research run and a build.

### What already went wrong (from `factory.db`, today)

| Idea | Repo | Licence | What happened |
|---|---|---|---|
| #29 | the-shop/mitnc | NOASSERTION, actually **MITNC-1.0 (no Claude)** | Still `new`. **Research has already run on it** (`meta.research = research/idea-29`). |
| #32 | (this job) | | Filed because of #29. |
| #24 | wrong-nebula/sculta | GPL-3.0 | `new` and researched. Nothing records that its code can't be copied. |
| #33 | krisgfx9/Wireless-Device-Battery-Monitor | GPL-3.0 | Scout wrote "reimplement, don't copy" by hand. That's correct, but the scanner didn't enforce it. |
| #1-4 | iDroid, larp ×2, forma | GPL-3.0 | Filed automatically, then dismissed by hand. |
| #5 | RitOnchain/awesome-claude-trading | NOASSERTION (actually MIT + CC-BY-4.0) | Dismissed. That was a false alarm, which shows NOASSERTION is not the same as "bad". |

**Every one of the 16 ideas with a repo has `url: null`.** `scout_job` reads `e.get("html_url")`,
but `merge()` stores the field as `url` (`scanner.py:137`). This is a small, related bug that the
build should fix, because the gate's verdict needs a link back to the repo.

---

## 2. Pain points, with sources

### P1. `NOASSERTION` hides very different licences, including one that excludes Claude
I sampled 22 of the 58 `NOASSERTION` repos on `main` and read each one's LICENSE text:

| What the file actually says | Repos | Verdict for us |
|---|---|---|
| **MITNC-1.0, "MIT + NO CLAUDE"** | the-shop/mitnc, **web-casa/divemakeup** | **Block.** The licence has already spread to a second repo in our registry. |
| Non-commercial (PolyForm NC, CC BY-NC-SA, custom NC, "community licence") | Futureppo/fuck_baidunetdisk, NebuSec/ArtexPot, datawhalechina/how-agentic, hesreallyhim/awesome-claude-code (CC BY-NC), challmy/Sharkode, fishaudio/fish-realtime, shengshu-ai/Vidu-S3 | Ideas only. Never copy code or content. |
| Source-available or BSL, or "modified Apache" with a hosting ban | sfumato-ai/tela (BSL 1.1), simplexai-labs/linger | Ideas only. |
| Proprietary or "all rights reserved" | FaceOnLive SDK, 11charts/11charts-app, matedor159/almacen-mvp | Ideas only, or skip. |
| Custom licence with no-resale terms (a **skill pack**) | DanteboIz420/immersive-section-skill ("don't put the skill inside a paid product… prompt library") | Ideas only. Don't copy it into `skills/`. |
| Split licence: MIT for code, CC for docs or art | RitOnchain ×2, cayden970207/nb3-pixel-character-craft, crispens/fanqiecli | OK, with attribution. Note which parts are which. |
| Standard licence that GitHub failed to match | atomsprout/vphone-windows (MIT), Sudhendra/pretrain-index (CC0) | OK |
| Mixed per-directory licences | AFK-surf/xnulinux | Needs a human to read it. |

Out of 22, **2 must be blocked, about 14 are ideas-only, 4 are fine, and 2 need a human**. So
`NOASSERTION` can't simply be blocked or allowed. The file has to be read.

Why GitHub says `NOASSERTION`: it uses `licensee`, which needs a 98% Dice-similarity match to a
known licence. It returns NOASSERTION for "too little and too much licence information", and for
paraphrased text
([licensee customizing docs](https://github.com/licensee/licensee/blob/master/docs/customizing.md),
[Tidelift: debugging license problems](https://support.tidelift.com/hc/en-us/articles/4406287851924)).
A single extra clause, like MITNC's §2, is enough to fail the match. The repo API calls this
`key: "other"`, and the web UI shows "Other".

### P2. The MITNC trend is new, fast and aimed squarely at us
MITNC-1.0 was published around 2026-12-19 and reached **17,970 stars in 3 days** (the API reports
`size: 4`, so the repo is a licence file). Press reports say projects are switching to it, for
example OpenAgents replacing Apache-2.0
([OfficeChai](https://officechai.com/ai/mit-no-claude-license-crosses-3900-github-stars-as-projects-begin-banning-anthropic-from-their-code/),
[AppDeveloper Magazine](https://appdevelopermagazine.com/open-source-license-mitnc-excludes-anthropic/),
[note.com write-up](https://note.com/mandalay/n/nce8a718270cb?hl=en)). Its own text declares
`SPDX-License-Identifier: LicenseRef-MITNC-1.0` and an explicit text-and-data-mining opt-out under
EU Directive 2019/790 Art. 4(3).

There are earlier versions of the same idea: a 2022 "No-AI 3-Clause" BSD variant
([HN 33739386](https://news.ycombinator.com/item?id=33739386),
[Ask HN 33458374](https://news.ycombinator.com/item?id=33458374)) and a 2025 "MIT Non-AI" draft
([UBOS summary](https://ubos.tech/news/mit-non%E2%80%91ai-license-sparks-debate-on-hacker-news/)).
**Expect copies with different names and wording.** Matching only the "MITNC" string won't hold
up. Match the *clause*: Anthropic, Claude, or "AI" named as an excluded party, or as a
training/TDM opt-out.

### P3. An empty licence means "all rights reserved", and those repos are mostly bait
GitHub's docs say that without a licence file the owner keeps all rights
([GitHub: licensing a repository](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)).
Of the top 8 empty-licence repos by stars per day, **3 have already been deleted** (the whole repo
returns 404: philschmidd/veyra-wallet, MeshInfiltratorGuide/Lossless-Scaling-2026,
CustodianSpire/Lossless-Scaling-2026). The others are cracked-app or "uncensored AI" bait, plus
LEXUGE/robotic and QwenLM/Qwen-SVG, which are real projects with no licence. **None of the 5 that
still exist mention a licence in their README.** So an empty licence is a strong spam signal (see
the `trending-spam-filter` skill) and should never become an idea that copies code.

### P4. GPL and AGPL are already handled by hand, which isn't reliable
The registry has 84 copyleft repos (GPL-3.0 60, AGPL-3.0 16, GPL-2.0 7, LGPL-3.0 1). The rule
"technique only, never code" exists in `pipeline.json` (reverse step), `roster.py:20` and the
`license-gate-before-learning` skill. **But nothing writes that rule onto the idea**, so Atlas and
the build agents only see it if someone remembers, as Scout did for #33.

### P5. Rate limits and auth
`gh auth status` fails today (the token is invalid) and `GITHUB_TOKEN` is unset, so the
**unauthenticated core limit is 60 requests per hour** (`gh api rate_limit` shows `limit: 60`).
Fetching every LICENSE file (186 repos) in one scan would hit that limit. The search API already
returns `license.spdx_id` and `license.key` for free, so **only `NOASSERTION` repos (and `""`
repos about to become ideas) need the extra `/repos/{r}/license` call**, and each result should be
cached.

---

## 3. Existing tools and what we'd take from each

| Tool | What it is | Strengths | Weaknesses for us |
|---|---|---|---|
| **GitHub API `license` field** (licensee underneath) | `spdx_id`, `key` on every repo; `/repos/{r}/license` returns the file (base64) | Free, already in every search result; `/license` gives the exact file path | `NOASSERTION` lumps together "MIT + no Claude", BSL, CC-NC and "MIT with a typo"; no idea of restrictions ([licensee](https://github.com/licensee/licensee/blob/master/docs/customizing.md)) |
| **licensee** (Ruby gem) | Dice-coefficient matcher against choosealicense texts, default threshold 98 | `licensee diff` shows *what* differs from the closest known licence, which would catch MITNC's added §2 | Needs Ruby; doesn't classify restrictions |
| **ScanCode toolkit + LicenseDB** (aboutcode) | Rule-based detector plus a database of 2,000+ licences with **categories**: Permissive, Copyleft, Copyleft Limited, Free Restricted, Proprietary Free, Source-available, Commercial… ([LicenseDB help](https://scancode-licensedb.aboutcode.org/help.html), [blog](https://aboutcode.org/blog/scancode-licensedb/)) | The most thorough; the **category list is the right vocabulary** for our verdicts; it knows PolyForm, BSL, CC-NC and similar | Heavy (many Python dependencies, slow on large trees, per the [Fedora thread](https://lists.fedoraproject.org/archives/list/devel@lists.fedoraproject.org/thread/RWXYJKZD6TA7RXBVBYUTOI3YGTB7BKAO)); no "AI-excluding" category yet (only an [open proposal](https://github.com/aboutcode-org/aboutcode/issues/207)); far too much for 186 files a day; our scanner is stdlib-only |
| **askalono** (Rust) | Fast n-gram matcher | Light, single binary | 87% in [go-license-detector's own benchmark](https://github.com/jpeddicord/askalono); identification only |
| **go-license-detector** (src-d) | Fuzzy detector | 99% detection in its own benchmark | **Abandoned**; "no legal guarantees" |
| **Our `license-gate-before-learning` skill** | Prose rule for Scout | Has the right policy (block AI exclusion; GPL means technique only) | **Uncommitted on `main`** (`git status` shows `?? skills/license-gate-before-learning/`), so **this worktree doesn't have it**. It's a habit, not a gate in code. |

**Conclusion:** none of these tools detects "excludes AI or Claude", and the heavy ones don't
fit a stdlib scanner that makes at most 60 calls an hour. The right approach is a **small
stdlib classifier**: trust GitHub's `spdx_id` when it names a known licence, and for
`NOASSERTION` or `""` fetch the file once, cache it, and classify it with a short list of
keyword rules that uses ScanCode's category names. The 22 texts sampled above are a ready-made
test corpus.

---

## 4. Recommendations: what we must build

1. **A `licence_verdict()` in `scanner.py`, stdlib only, with ScanCode-style categories and one
   extra category for AI exclusion.** It returns
   `{"verdict": "ok"|"ideas-only"|"block"|"review", "category": …, "spdx": …, "reason": …, "source": "spdx"|"file"|"none"}`.
   - `spdx_id` in the permissive allow-list (MIT, Apache-2.0, BSD-2/3-Clause, ISC, CC0-1.0,
     0BSD, Unlicense, MIT-0, Zlib, CC-BY-4.0) → `ok`.
   - GPL, AGPL, LGPL, MPL, EPL, CC-BY-SA → `ideas-only` ("copyleft: technique only, never code").
   - `""` → `ideas-only` with reason "no licence: all rights reserved". Combined with the spam
     filter this usually ends up as a skip.
   - `NOASSERTION` → fetch the file and classify it (see 2). If the fetch fails or nothing
     matches → `review`, **never `ok`**.
   - **Block before allow:** run the AI-exclusion check on the text before any "looks like MIT"
     match, so that MITNC (which contains the full MIT grant) is never matched as MIT.

2. **Text rules for fetched licence files, tested against real texts.**
   - `block`: an excluded-party or no-AI clause, using case-insensitive patterns such as
     `exclud\w* part(y|ies)` near `anthropic|claude`, `NO CLAUDE`, `LicenseRef-MITNC`, or
     "no license… granted to" plus any AI company. Also prohibitions on use with AI or LLMs.
     **Don't** block on a bare mention of "Claude": awesome-claude-trading and awesome-claude-code
     mention Claude and are not exclusions.
   - `ideas-only`: `non-?commercial`, `PolyForm`, `Business Source`, `Commons Clause`, `all rights
     reserved` without a grant, `proprietary`, "may not sell/sublicense", a hosting-service ban,
     and community or model licence agreements.
   - `ok`: text that is a standard permissive licence once whitespace is normalised (that catches
     atomsprout and Sudhendra), or a split MIT plus CC-BY/CC0 licence with no NC or ND anywhere.
   - Anything else → `review`.
   - Store the 22 sampled texts (or small excerpts if their licences don't allow storing them in
     full; for MITNC store only the clause) as fixtures. Make pytest cases for **MITNC → block,
     PolyForm NC → ideas-only, BSL → ideas-only, CC BY-NC → ideas-only, MIT that failed to match
     → ok, MIT + CC-BY split → ok, xnulinux mixed → review**.

3. **Gate idea filing and skill harvesting in the daemon, and say why.**
   - `scout_job`: skip `block` repos (log one `state.event` naming the repo and the reason, so the
     skip is visible) and move on to the next riser, so five ideas are still filed. For
     `ideas-only` and `review`, file the idea with `meta.licence = {verdict, category, reason}` and
     add a suffix to the text such as "(GPL-3.0: technique only, don't copy code)". That puts the
     rule where Atlas and the builders will read it.
   - Fix the `html_url` → `url` bug at the same time (every idea currently has `url: null`).
   - `harvest()` `SKILL:` lines: if the line names an `owner/repo` that the registry says is
     `block`, don't create the skill. `SKILL.md` source notes should carry the verdict.
   - **Clean up existing data:** re-check `new` ideas that have a `meta.repo`. #29 (MITNC) should
     become `dismissed` with `meta.licence.verdict = "block"`. Leave `built` and `dismissed` rows
     alone.

4. **Store the verdict in the registry and cache fetches within the rate limit.** Add a
   `licence_check: {verdict, category, reason, checked_at, path}` field to each registry entry.
   Re-fetch only when `spdx_id` changes or the check is older than about 14 days (licences do
   change: OpenAgents moved from Apache to MITNC). Limit LICENSE fetches per scan (for example
   20) and leave the rest as `review` for the next run. Use `GITHUB_TOKEN` when it's set, as
   `gh_get` already does. Treat HTTP 404 on the *repo* as "deleted" (3 of 8 sampled were), not as
   "no licence".

5. **Make it visible.** Add a `Licence` verdict column (ok / ideas-only / block / review) next to
   the raw SPDX in `CATALOG.md` and the HTML report (`scanner.py:274`, `:354`), plus
   `factory list --licence block|review` so a human can work through the `review` pile. The badge
   CSS must use new class names; check `style.css` first, because `b-unshipped` was already
   reused once.

6. **Commit the policy where builds can see it.** `skills/license-gate-before-learning/` is
   uncommitted on `main` and missing from this worktree. Either the build commits that skill
   (with updated wording: "the scanner now enforces this; `meta.licence` on the idea is the source
   of truth"), or the planner asks for it to be committed first. **Don't recreate it from memory
   in the worktree:** that would cause a merge conflict with the untracked copy on `main`.

### Out of scope / don't do
- Don't add ScanCode, licensee (Ruby) or askalono as dependencies. The scanner is stdlib-only by
  design (`scanner.py:2`).
- Don't treat this as legal advice, and don't try to judge whether MITNC can be enforced. The
  policy is to **stay away from anything that excludes us**, which is cheap.
- Don't block every `NOASSERTION`. In the sample, 4 of 22 were fine and two of the
  non-commercial ones still had useful *ideas*.

---

## 5. Notes for the planner and builder

- **Idea #32's text is cut off** after "Changes:". `IDEA_RE` captures only one line, so the
  original list of changes was lost. Section 4 above is the spec to use.
- Registry counts differ: **`main`** has 582 repos (128 empty + 58 NOASSERTION = 186, 7 of them
  skill packs). **This worktree** has 576 (133 + 62 = 195). Tests must not depend on either file;
  use fixtures.
- The existing tests are in `tests/test_scanner.py` (merge or licence fixtures at lines 10-23)
  and `tests/test_idea_research.py:61` (`scout_job` with `scan=lambda: None`). Extend those, and
  stub the LICENSE fetch the same way `research_get` is stubbed, so tests make no network calls.
- `factory/hunt.py` and `templates/hunt-*` are also uncommitted on `main`. Don't touch them.
- `gh` auth is broken (invalid token). Unauthenticated calls still work, at 60 per hour. Don't
  make the gate depend on `gh`; use `gh_get` (urllib), as the scanner already does.
- Before shipping, run `git -C worktrees/internal-licence-check-scanner-before status --short -- factory tests skills`
  and make sure the code changes are committed on the branch, not just present in the worktree.

## Sources
- Internal: `factory/daemon.py:374-406`, `factory/scanner.py:126-146,274,354`,
  `factory/engines/managed.py:29`, `factory/roster.py:20`, `factory/pipeline.json:27`,
  `factory.db` `ideas` table, `registry.json` (worktree and `main`), GitHub API
  `/repos/{r}/license` for 22 + 8 repos (2026-12-21).
- [licensee customizing docs (confidence threshold 98)](https://github.com/licensee/licensee/blob/master/docs/customizing.md)
- [Tidelift: Debugging license problems (NOASSERTION meaning)](https://support.tidelift.com/hc/en-us/articles/4406287851924)
- [GitHub Docs: Licensing a repository (no licence = all rights reserved)](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)
- [OfficeChai: "MIT + No Claude" licence crosses 3,900 stars](https://officechai.com/ai/mit-no-claude-license-crosses-3900-github-stars-as-projects-begin-banning-anthropic-from-their-code/)
- [AppDeveloper Magazine: MITNC excludes Anthropic](https://appdevelopermagazine.com/open-source-license-mitnc-excludes-anthropic/)
- [note.com: The "MIT but No Claude" License is Born](https://note.com/mandalay/n/nce8a718270cb?hl=en)
- [HN: lawyers wrote a clause to protect OSS from AI training (2022)](https://news.ycombinator.com/item?id=33739386)
- [Ask HN: License to prohibit training of Copilot-like systems](https://news.ycombinator.com/item?id=33458374)
- [UBOS: MIT Non-AI License debate](https://ubos.tech/news/mit-non%E2%80%91ai-license-sparks-debate-on-hacker-news/)
- [ScanCode LicenseDB help (categories)](https://scancode-licensedb.aboutcode.org/help.html)
- [AboutCode: ScanCode LicenseDB blog](https://aboutcode.org/blog/scancode-licensedb/)
- [aboutcode issue #207: proposed AI / Ethical categories](https://github.com/aboutcode-org/aboutcode/issues/207)
- [askalono](https://github.com/jpeddicord/askalono)
- [Fedora devel thread on scancode cost vs askalono / go-license-detector](https://lists.fedoraproject.org/archives/list/devel@lists.fedoraproject.org/thread/RWXYJKZD6TA7RXBVBYUTOI3YGTB7BKAO)
