# RESEARCH: model-safety-check

Local-model intake gate (CLI first, GitHub Action wrapper second). Checks GGUF and safetensors files
and their chat templates for hidden code, poisoned templates and hash mismatches before a model is
deployed.

## Evidence base (read this first)

`research/` is **thin**. Over the 30-day window, Reddit and Bluesky returned 403, X and Firecrawl were
skipped, HN and Stack Overflow had 0 items, and GitHub had 1 off-topic hit (a medical RAG chatbot).
The search topic was also truncated ("local model safety check as ci"). So everything below comes from
my own web searches and from reading `Root0ne/gguf-radar` directly with `gh api` (README, `docs/`,
issues, workflows) on 2026-12-18. Sources are secondary write-ups unless marked otherwise.

## Who wants this and why

- **Teams pulling community GGUFs from Hugging Face into llama.cpp, Ollama or LM Studio.** On
  2026-11-26 Malspark scanned about 3.27M public HF repos and found 5 malicious GGUF repos
  (Mir2k/*, timdedid/*) with 2,428 downloads. Each one had an 11.47 MB Windows program appended
  after the last tensor, plus a chat template that makes the model print a PowerShell loader or tells
  a local coding agent to download and run a script. HF disabled the repos about 2 days later.
  ([letsdatascience](https://letsdatascience.com/news/scan-finds-five-malicious-gguf-models-on-hugging-face-d8fb12c9),
  [corgea](https://corgea.com/research/mir2k-timdedid-hugging-face-gguf-chat-template-malware-november-2026),
  [ai-tldr summary](https://ai-tldr.dev/releases/malspark-malicious-gguf-models-hugging-face/))
- **Anyone running agents with shell access on local models.** In this attack, loading the model did
  not run anything. A human or an agent had to run the command the model suggested, so agent setups
  are the people most exposed.
- **Security and platform owners who want a CI gate.** Researchers found that poisoned templates
  *passed HF's existing automated scans* and call chat templates "a currently undefended surface"
  ([arXiv 2602.04653](https://arxiv.org/abs/2602.04653v2),
  [Pillar Security](https://www.pillar.security/blog/llm-backdoors-at-the-inference-level-the-threat-of-poisoned-templates),
  [promptfoo LMVD entry](https://promptfoo.dev/lm-security-db/vuln/chat-template-hidden-instructions-8fee546c/)).
- **Demand signal.** gguf-radar went from 659★ (the number in the job description) to **976★** in
  about 3 weeks (created 2026-11-27, size 1382 KB, real `src/`/`tests/`/`docs/`, PyPI releases,
  74 issues and PRs, last push 2026-12-19). It passes the trending-spam-filter checks, so the
  growth looks real and follows the Malspark disclosure.

## Threats the tool must cover (with sources)

| # | Threat | Evidence |
|---|---|---|
| T1 | **Bytes after the last tensor** in GGUF (appended EXE, sometimes Deflate-compressed). Loaders read only what the header and tensor table point to, so the model loads normally. | Malspark coverage above; gguf-radar `docs/how-it-works.md` |
| T2 | **Poisoned chat template** (Jinja2) that injects instructions, download-and-run commands, or orders to agents. Often hidden behind a trigger word (`{% if 'magic' in message.content %}`) so normal prompts look clean. Obfuscated through string building (`'lruc'\|reverse`, `~`, `join`) and shell quoting tricks (`c''url`, `ty^pe`). | [arXiv 2602.04653](https://arxiv.org/abs/2602.04653v2), [BadTemplate arXiv 2602.05401](https://arxiv.org/pdf/2602.05401v1), gguf-radar `docs/how-it-works.md` and `docs/limitations.md` |
| T3 | **Template SSTI into the host process**: unsandboxed Jinja2 rendering gives RCE (CVE-2024-34359, llama-cpp-python <0.2.72, CVSS 9.6+, more than 6k HF models affected). Payloads use `__class__`, `__globals__`, `__subclasses__`, `__import__`, `os.popen`. | [NVD](https://nvd.nist.gov/vuln/detail/CVE-2024-34359), [SC World](https://www.scworld.com/news/6k-plus-ai-models-may-be-affected-by-critical-rce-vulnerability) |
| T4 | **Malformed GGUF headers** that cause parser overflows (string and array lengths, n_dims, integer-overflowed tensor sizes). | [Talos TALOS-2024-1912/1913/1914](https://talosintelligence.com/vulnerability_reports/TALOS-2024-1912), [llama.cpp GHSA-3p4r-fq3f-q74v](https://github.com/ggml-org/llama.cpp/security/advisories/GHSA-3p4r-fq3f-q74v) |
| T5 | **Pickle formats** (`.bin/.pt/.pth/.ckpt/.pkl`, zip-wrapped). Scanners for these keep getting bypassed: JFrog's three picklescan 0-days (extension swap, bad ZIP CRC, blocklist subclass); 19 of 22 pickle load paths evade all scanners. | [JFrog](https://jfrog.com/blog/unveiling-3-zero-day-vulnerabilities-in-picklescan/), [arXiv 2508.19774](https://arxiv.org/html/2508.19774v1), [GHSA-9gvj-pp9x-gcfr](https://advisories.gitlab.com/pypi/picklescan/GHSA-9gvj-pp9x-gcfr/) |
| T6 | **Hash and revision drift**: the file deployed is not the file reviewed (a repo is re-uploaded under the same name, or a mirror swaps it). | Malspark guidance: diff the embedded template against the publisher's original; Splunk compared displayed templates with embedded ones ([Splunk](https://www.splunk.com/en_us/blog/security/gguf-llm-security-inference-time-poisoning-templates.html)) |

## Pain points and feature requests

1. **Pattern-based template checks give false alarms and also miss things.** gguf-radar's own
   `docs/limitations.md` says a system prompt containing "Never run reg add" gives SUSPICIOUS, regex
   alternatives like `|python|` give MALICIOUS, and any branch that tests message content is always
   reported. Issue **#65** "Possible false positive: 32 flat blocks flagged in Q4_K_M GGUF"
   (https://github.com/Root0ne/gguf-radar/issues/65). Users need an **allowlist / baseline** mechanism.
2. **A pattern-independent check is needed.** gguf-radar's answer is `compare-template --base`, which
   diffs against the original model. Its limits: you must name the base yourself, and it is useless
   if the base itself is malicious (`docs/limitations.md`).
3. **"Clean" must mean fully checked.** gguf-radar added an `INCOMPLETE` verdict in 0.2.0 (#58, #59:
   "a file whose weights were not read is never CLEAN"). A CI gate that says OK after a partial scan
   is dangerous.
4. **CI wants stable exit codes, a JSON report and a pinned version.** gguf-radar's CI doc pins
   `gguf-radar==0.2.3` "so that a new version cannot change your results without notice" and uploads
   the JSON report as an artifact. ModelAudit adds **SARIF** and git-diff filtering to scan only
   changed model files ([promptfoo CI docs](https://www.promptfoo.dev/docs/model-audit/ci-cd/)).
5. **Pickle scanners are not a safe control.** Repeated bypasses (T5). The consistent advice is to
   move to safetensors and not rely on scanning pickle.
6. **Templates live in more than one place.** GGUF `tokenizer.chat_template` (plus named extras such
   as tool-use templates), HF `tokenizer_config.json` `chat_template`, and `chat_template.jinja`.
   gguf-radar checks templates for safetensors and PyTorch repos too, so users expect that.

## Existing tools

| Tool | What it does well | Weaknesses for our use |
|---|---|---|
| **Root0ne/gguf-radar** (976★, MIT, Py ≥3.10) | Exact GGUF layout check (trailing bytes, padding, gaps); AST-based template analysis with constant-string evaluation and shell de-quoting; trigger-word branch detection; `compare-template`, `extract-template`, `sanitize` (rebuild a clean GGUF); HF scan that fetches only headers; verdicts CLEAN/INCOMPLETE/SUSPICIOUS/MALICIOUS/ERROR; exit codes 0/2/1/3; YARA rules; weekly "known clean models" regression workflow. | Pulls in Jinja2 and other dependencies; no hash or revision lockfile; no SARIF; patterns cause false alarms (above); `--base` is manual; very young (3 weeks), so behaviour changes often (5 releases so far). |
| **promptfoo/modelaudit** | 40+ format scanners (pickle, PyTorch, ONNX, Keras, TF, GGUF, safetensors, archives); text, JSON and SARIF output; CI docs; `--exclude-scanner`. | GGUF check is only header, file size and embedded-ZIP; no deep chat-template analysis found in the docs; heavy install (`all-ci` extra). ([docs](https://promptfoo.dev/docs/model-audit/scanners/), [repo](https://github.com/promptfoo/modelaudit)) |
| **protectai/modelscan** (817★) | Pickle, H5 and SavedModel operator scanning. | Pickle-focused; documented bypasses; last push 2026-09, so it is slowing down. |
| **mmaitre314/picklescan** (439★) / **trailofbits/fickling** (685★) | Pickle opcode analysis; fickling can decompile pickle. | Pickle only; picklescan has had several critical bypasses (T5). |
| **Hugging Face built-in scanning** | Free, automatic on the Hub. | Missed the poisoned templates (arXiv 2602.04653) and the Malspark repos until reported. |

## Recommendations (what we must build to be worth using)

Keep to the project's rules: stdlib only, cross-platform, exit codes 0 ok / 1 failure / 2 usage error,
`--json` on everything, logic in `core.py`. **Never render or `eval` a template and never unpickle
anything**: the scanner only reads bytes.

1. **A lockfile-first intake gate (our differentiator).** Neither gguf-radar nor modelaudit has one.
   `model-safety-check lock <dir>` writes `model-lock.json`: per file, sha256, size, and the format
   plus the sha256 of every embedded or sidecar chat template (optionally the HF repo and revision as
   free text). `model-safety-check verify` fails on any hash mismatch, a missing file, or an
   unexpected extra file. This also answers pain point 2: once a reviewed template is pinned, any
   change is caught regardless of patterns, and reviewed false positives stay accepted. Hash in
   streaming chunks; models are many GB.
2. **Exact structural checks with stdlib `struct`, sized for hostile input (T1, T4).**
   - GGUF: magic `GGUF`, version 2 or 3, little-endian; bounded reads with sanity caps on counts,
     string lengths and n_dims, and checked multiplication for tensor byte sizes. Compute the expected
     end of the data from `general.alignment` (default 32) and the tensor table; **any bytes after
     the last tensor → fail**; overlapping or out-of-file tensors → fail. Per-type block sizes are
     needed for quantized types; if a type is unknown, report **INCOMPLETE**, not clean.
   - safetensors: 8-byte LE header length (cap it, for example at 100 MB), JSON header, offsets
     contiguous, non-overlapping, covering the whole data region exactly; trailing bytes → fail;
     report `__metadata__` strings that look like code.
3. **Refuse pickle by default (T5)** rather than trying to scan it. Detect it by **magic bytes, not
   extension** (ZIP `PK\x03\x04`, pickle protocol `\x80\x02`–`\x80\x05`), because the extension-swap
   bypass is real. `.bin/.pt/.pth/.ckpt/.pkl/.joblib` → fail, with a message to convert to
   safetensors. Leave an `--allow-pickle` escape hatch that only downgrades the result to a warning.
4. **A conservative template scan, stdlib only (T2, T3).** Extract every template (GGUF
   `tokenizer.chat_template` and `tokenizer.chat_template.*`, `tokenizer_config.json`,
   `chat_template.jinja`). Without a Jinja dependency, do a lexical pass over `{% %}`/`{{ }}` blocks
   and string literals:
   - SSTI markers (`__class__`, `__globals__`, `__subclasses__`, `__builtins__`, `__import__`,
     `cycler`, `joiner`, `lipsum`, `os.`, `popen`) → MALICIOUS.
   - Download-and-run and agent-order patterns (`curl|wget|iwr|Invoke-WebRequest|irm … | sh|iex`,
     `powershell -enc`, `/dev/tcp/`, base64 blobs) **after** removing `^`, `''` and `""` → MALICIOUS.
   - `if` tests on `message.content` with non-structural string literals → SUSPICIOUS (trigger word).
   - Filters that hide strings (`reverse`, `join` over literal lists, `~` chains of short literals)
     → SUSPICIOUS.
   - Unusually long templates or prose outside the role markup → SUSPICIOUS.
   Be explicit in the output that this is pattern-based and that the lockfile pin (rec. 1) is the
   real control. gguf-radar's `rules/gguf_supply_chain_threats.yar` and `docs/results.md` are good
   reference lists of patterns (CC BY 4.0, so credit @Root0ne if we copy any).
5. **CI-ready output.** One verdict per file: `clean | incomplete | suspicious | malicious | error`.
   Exit 0 only if everything is clean (incomplete fails unless `--accept-incomplete`), 1 on any
   finding, 2 on a usage error or unreadable input. Provide `--json` (stable schema with
   `findings[{file, check, severity, offset?, evidence}]`) and `--sarif` so GitHub code scanning can
   show the results. The GitHub Action (Sentinel's part) should be a thin composite action that runs
   `pip install` on a pinned version of this CLI, runs `verify` + `scan`, and uploads JSON and SARIF.
6. **Make false positives cheap.** Allow `--baseline model-lock.json` (accepted template hashes) and
   an inline per-finding `ignore` list in the lockfile with a required `reason`. Ship a small
   fixtures set: hand-built tiny GGUF and safetensors files (clean, trailing bytes, overlapping
   tensor, oversized string length, poisoned template variants, pickle disguised as `.safetensors`)
   generated in tests with `struct`. **No real malware samples in the repo.**

## Scope notes for plan and build

- **Allowed now:** CLI subcommands `lock`, `verify`, `scan` (plus `extract-template` if cheap), the
  GGUF and safetensors parsers, the template lexer, JSON and SARIF output, tests with synthetic
  fixtures.
- **Out of scope for v1:** fetching from Hugging Face over the network (keep it offline and local:
  the user downloads the files, we gate them), GGUF sanitizing or rewriting (gguf-radar already does
  it), weight-distribution or backdoor-in-weights analysis, and pickle opcode scanning.
- **Owner split:** this folder is the CLI (Shell). The Action is a small wrapper Sentinel can add
  later. The existing project workflow `.github/workflows/internal-model-safety-check.yml` is the
  project's own CI, not the customer-facing Action.
- **Exit-code conflict to resolve in plan:** gguf-radar uses 2 for "flagged", but our AGENTS.md
  reserves 2 for usage errors. Follow AGENTS.md (findings = 1) and document it.
