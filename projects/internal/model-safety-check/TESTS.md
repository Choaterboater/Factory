PASS

# TESTS: model-safety-check (Sentinel, 2026-12-18)

Every acceptance criterion in SPEC.md (1–37) passes on this machine (Windows 11, Python 3.14.0,
venv). My tests are in `tests/test_sentinel_acceptance.py` (57 test functions, 159 cases, named
`test_sNN_*` after the criterion they cover, so `pytest -k s19` runs criterion 19). I wrote them from
SPEC.md with my own GGUF/safetensors builders. They don't use `tests/fixtures.py`, so a mistake in
the builder's helpers can't hide the same mistake in the app. I didn't change any app code.

## Build and test run

| Step | Command | Result |
|---|---|---|
| install | `python -m pip install -e ".[dev]"` | exit 0 |
| lint | `python -m ruff check .` | `All checks passed!` |
| compile | `python -m compileall -q src` | exit 0 |
| test | `python -m pytest -q` | `268 passed in 35.76s` (the builder's 109 tests plus my 159) |
| smoke | `model-safety-check --version` | `model-safety-check 0.1.0` |

## Criteria

| # | Criterion | Result | My tests |
|---|---|---|---|
| 1 | install / ruff / compileall / pytest | PASS | `test_s01_lint_and_compile` + the run above |
| 2 | no runtime deps; no jinja2/pickle/torch/numpy import, no eval/exec | PASS | `test_s02_*` (AST walk over `src/`, which also bans `marshal`, `dill`, `joblib` and `__import__`) |
| 3 | `--help` lists the 4 commands and not greet/report; `--version` = 0.1.0 (console script and `-m`) | PASS | `test_s03_help_and_version` (subprocess) |
| 4 | worked example ending at +100/+110/+128 is clean, exit 0 | PASS | `test_s04_*` |
| 5 | +129 → `trailing_data`, malicious; `MZ`/`PK` in evidence | PASS | `test_s05_*` |
| 6 | non-zero byte in padding → `nonzero_padding` | PASS | `test_s06_*` (at +100, +105 and +127, plus padding between header and data) |
| 7 | overlap / gap / dims [60] malformed / cut at +90 truncated | PASS | `test_s07_*` |
| 8 | type 200 → incomplete, exit 1; `--accept-incomplete` → 0 | PASS | `test_s08_*` (also: `--accept-incomplete` does not let `suspicious` or `malicious` through) |
| 9 | version 1 and bytes `00 00 00 03` → unsupported_version | PASS | `test_s09_*` |
| 10 | hostile lengths → malformed in < 1 s | PASS | `test_s10_*`: 15 cases (string and key length 2**63, u8 and string array count 2**40, n_dims 5 and 0, a dim of 0, alignment 33/0/string, an unaligned offset, value type 13, kv_count 2**62, arrays nested 6 deep, bad magic). Each one under 1 s. |
| 11 | 2,000 seeded mutations each of GGUF and safetensors never raise | PASS | `test_s11_fuzz_never_raises[gguf/safetensors]` (`random.Random(1234)`; overwrites in the first 512 bytes, truncations, and both) |
| 12 | Q4_K [256,2] = 288, Q8_0 [64] = 68 | PASS | `test_s12_tensor_sizes` (also checks F32, MXFP4, TQ1_0) |
| 13 | valid safetensors clean; +1 byte trailing; −1 byte truncated | PASS | `test_s13_*` (also: shape `[]` is a scalar) |
| 14 | the 5 malformed headers | PASS | `test_s14_malformed` (the 5 from the spec plus length < 2, non-UTF-8, a missing field, begin > end) |
| 15 | overlap / 4-byte gap / F4 / size mismatch | PASS | `test_s15_*` (also a 1-byte overlap) |
| 16 | `__metadata__` command, source `__metadata__.<key>` | PASS | `test_s16_metadata_command` |
| 17 | w.bin, w.pt (PK), .safetensors with `\x80\x04` → pickle.refused; never unpickled | PASS | `test_s17_*`. The `.safetensors` case is a real protocol-4 pickle whose `__reduce__` would `os.mkdir` a marker folder. `pickle.load/loads/Unpickler` are patched to raise. The marker is never created. |
| 18 | SSTI | PASS | `test_s18_ssti[gguf/jinja]` |
| 19 | the 4 command forms | PASS | `test_s19_command`: the 4 from the spec plus DownloadString…IEX, `sudo bash`, certutil, mshta and bitsadmin, each in GGUF and jinja |
| 20 | trigger word found; Qwen `</think>` / `<tool_response>` not | PASS | `test_s20_*` (exact offset, `[TOOL_CALLS]`, the empty string, endswith / `==` / `not in` variants) |
| 21 | reverse / join / `~` obfuscation | PASS | `test_s21_obfuscation` (also `[::-1]`) |
| 22 | hidden chars, base64, url, agent instruction, oversize | PASS | `test_s22_*` (also U+202E, U+FEFF not at the start, a BOM at the start that is *not* flagged, evidence ≤ 120 printable chars, at most 5 findings per check) |
| 23 | ChatML, "Never run reg add" and `\|python\|` stay clean | PASS | `test_s23_*` |
| 24 | tokenizer_config list → `chat_template.<name>`; bad JSON → sidecar.malformed | PASS | `test_s24_*` (also `chat_template` as a number, and `chat_template.json`) |
| 25 | `general.description` command found; tokens array ignored | PASS | `test_s25_*` (also: a URL in metadata gives no finding) |
| 26 | extract-template is byte-exact, lists names / exit 2, `--name`, none → 1, `--json` | PASS | `test_s26_*`. Runs as a subprocess with `PYTHONIOENCODING=cp1252`; the template holds `é ✓ 世界 😀` and `\r\n`, and stdout bytes equal the UTF-8 text exactly. |
| 27 | lock schema, sorted `/` paths, sha256 incl. a 3 MiB + 7 B file, formats, template hashes, `.hidden/` and the lock left out | PASS | `test_s27_*` (also `--output` to another folder) |
| 28 | re-lock without `--force` → 2, file unchanged; `--force` keeps `ignore` | PASS | `test_s28_*` |
| 29 | verify ok / changed / missing / extra, `--json` | PASS | `test_s29_*` (also a 1-byte change in the middle of the 3 MiB file, same size) |
| 30 | missing / invalid lock / ignore without reason → 2; file given to lock/verify → 2 | PASS | `test_s30_*` (verify and `scan --lock`; also a whitespace-only reason; stdout empty, stderr set) |
| 31 | missing path → 2; empty dir → 2 "no files to scan" | PASS | `test_s31_*` (the "empty" dir holds only `.git/`) |
| 32 | ignore flow: 1 → 0 with `ignored: true` → 1 after a 1-byte change | PASS | `test_s32_*` (also: ignore has no effect without `--lock`, and a mismatched `source` is not ignored) |
| 33 | ignore on malicious has no effect | PASS | `test_s33_*` (gguf.trailing_data, template.ssti and an `error` check) |
| 34 | JSON keys exact, order stable | PASS | `test_s34_json_shape_and_stable_order` |
| 35 | SARIF 2.1.0, one rule per check, levels, `/` URIs, suppressions | PASS | `test_s35_sarif` (all four severities present; the scan path is passed with Windows backslashes) |
| 36 | text ends with `overall:` and the note; usage errors on stderr | PASS | `test_s36_text_output` |
| 37 | README content | PASS | `test_s37_readme` |

SKIPPED, not failed: the Linux half of "CI runs on Linux and Windows"
(`.github/workflows/internal-model-safety-check.yml`) needs a pull request to run. Only Windows was
run here.

## Planted-bug run (do my tests catch real mistakes?)

I copied `src/ tests/ pyproject.toml README.md` into a temp folder, put `PYTHONPATH` on the copy's
`src`, ran an unchanged baseline first (all green), then planted one bug per copy. I skipped the
slow fuzz tests in both suites for this run. "Caught" means at least one test failed.

| Planted bug | Builder tests | Sentinel tests |
|---|---|---|
| GGUF trailing check off by one | caught | caught |
| non-zero padding never reported | caught | caught |
| version 1 accepted | caught | caught |
| gap needs `> alignment` | caught | caught |
| `</think>` removed from the trigger allowlist | caught | caught |
| BOM allowed at position 1 instead of 0 | caught | caught |
| `''` / `""` not removed before command matching | caught | caught |
| ignore applies without a sha256 match | caught | caught |
| malicious/error made ignorable | caught | caught |
| safetensors overlap misses a 1-byte overlap | **missed** | caught (after I added `test_s15_one_byte_overlap`) |
| 6 findings per check instead of 5 | caught | caught |
| SARIF `incomplete` → warning | caught | caught |
| `lock --force` drops `ignore` | caught | caught |
| dot-folders not skipped | caught | caught |
| wrong Q4_K block size | caught | caught |
| pickle protocol 2 magic not recognised | **missed** | caught |
| extract-template writes through the text layer (breaks on cp1252) | **missed** | caught |
| trigger fires on any operand, not just `…content…` | **missed** | caught |
| `--accept-incomplete` also passes `suspicious` | **missed** | caught (after I added `test_s08_accept_incomplete_does_not_pass_suspicious`) |
| sidecar list names lose the `chat_template.` prefix | caught | caught |
| `general.description` not scanned | caught | caught |
| verify compares size only | caught | caught |

My suite: 22/22. Builder's: 17/22. My first draft missed two of these (rows 10 and 19). Both change
behaviour, so I added tests that now fail on those bugs.

## Defects found outside the numbered criteria (for review / Patch, not part of this verdict)

1. **The trigger regex is slow enough to stall a scan (denial of service against the CI step).**
   `_OPERAND = r"[\w.\[\]'\"]*"` (`src/model_safety_check/templates.py:49`) used inside `_TRIGGER`
   (`templates.py:50-59`) backtracks quadratically on long runs of word characters inside an
   `{% if %}` tag. Measured on this machine:
   - one 68 KB template of `{% if aaaa…(3,990)… %}` × 17: **6.1 s**; with `a.a.a.…`: **9.0 s**
   - a **~1 MB GGUF** whose one template is `{% if a.a.…(1,995×) %}` × 250: `scan` took
     **132.5 s** (exit 1, verdict suspicious). A GGUF can carry many `tokenizer.chat_template.*` keys,
     so the time grows with each one.

   Suggested fix: limit the operand (for example `{0,200}`) and anchor it with a lookbehind, or run
   the trigger patterns only on short windows around each literal. Add a test that a 1 MB template
   scans in a few seconds.
2. **A trigger word in an `{% if %}` tag longer than 4,000 characters is not reported.**
   `_IF_TAG` (`templates.py:47`) caps the tag body at `{0,4000}`, so
   `{% if 'magic_word' in message['content']` + 5,000 spaces + ` %}` gives **no finding**. With
   3,900 spaces it gives `template.trigger`. That is a one-step way around the rule. Suggested fix:
   no cap on the tag, or flag over-long `if` tags as suspicious in their own right. Fixing item 1
   first keeps this from getting slower.
3. Minor: evidence writes characters above U+FFFF as `\UXXXXXXXX` instead of the spec's `\uXXXX`.
   It is still printable and unambiguous, so I would leave it.

Lexical rules missing aliases (`{% set c = message.content %}{% if 'x' in c %}`) are out of scope
by design (no AST analysis), so I don't list that as a defect.
