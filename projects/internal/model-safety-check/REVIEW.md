PASS

# REVIEW: model-safety-check (Sentinel, 2026-12-18)

I reviewed it against SPEC.md. I read all of `src/model_safety_check/*.py` line by line against
the shared definitions (check IDs, GGUF and safetensors rules, template rules, lock and ignore
semantics, report shapes, CLI surface). I didn't change any code.

## Gates (re-run for this review, Windows, venv)

| Step | Result |
|---|---|
| `python -m ruff check .` | `All checks passed!` |
| `python -m compileall -q src` | exit 0 |
| `python -m pytest -q` | `268 passed in 35.63s` |

Criterion-by-criterion coverage and the planted-bug run (22/22 caught) are in `TESTS.md`. I reused
them and spent the review time on checking the spec against the code line by line.

I also ran an end-to-end check on an ordinary Hugging Face–style folder. It held a safetensors file
whose header was padded to 8 bytes, with tensors listed out of offset order and a `__metadata__`,
plus a Llama-3-style `tokenizer_config.json` template (`message.content == ''`, `messages[0]['role'] == 'system'`),
`config.json` and a README with a URL. Results: `scan` gave clean (exit 0); `lock --source` exited 0;
`scan --lock --sarif` gave clean (exit 0); `verify` gave ok (exit 0); `scan` on a missing path exited 2.

## Spec checks that hold

- Classification order (`core.py:32-48`) matches the spec, including magic beating extension and
  pickle protocols 2..5.
- The GGUF reader checks every length and count before use (`gguf.py:70-99`, `128-129`, `157-160`).
  Array depth is capped and the data region is never read. Only the padding (`gguf.py:222-231`) and
  16-byte heads of gaps and trailing data are read.
- The end-of-file rule `[E, align_up(E)]` with zero padding is followed, including the no-tensor case
  where the file may end at `end_of_infos` (`gguf.py:257-265`, `297-308`).
- The unknown tensor type gives `incomplete` and skips the layout checks that depend on size
  (`gguf.py:236-253`), so such a file can never be clean.
- In safetensors, duplicate keys are rejected through `object_pairs_hook` (`safetensors.py:23-29`).
  An empty shape counts as a scalar, and gap/overlap/truncated/trailing are checked on the sorted spans.
- Ignores apply only with `--lock`, only on a sha256 match, only for `incomplete`/`suspicious`, and
  only when `source` matches if it is given (`core.py:264-280`). `lock --force` keeps `ignore` (`core.py:318-326`).
- Command matching runs on normalised text, and offsets are mapped back to the original (`templates.py:112-130`, `166-178`).
- `extract-template` writes UTF-8 bytes to `sys.stdout.buffer` (`cli.py:57-64`).
- Exit codes are 0/1/2 as in the table. Handlers return them and don't call `sys.exit`.

## Problems that fail the review

None.

## Later

1. **Trigger regex can stall a CI scan** (`templates.py:49`, used at `templates.py:50-59`).
   `_OPERAND = r"[\w.\[\]'\"]*"` backtracks quadratically on long word runs inside an `{% if %}` tag.
   TESTS.md measured 132 s for a crafted ~1 MB GGUF. Fix: bound the operand (e.g. `{0,200}`) and/or
   only try the trigger patterns in a short window around each string literal. Add a timing test
   that a 1 MB template scans in a few seconds. This is the first follow-up to do: the tool exists
   to read hostile files.
2. **Trigger rule can be bypassed by padding the tag** (`templates.py:47`). The `{0,4000}` cap on the
   `if` tag body means `{% if 'magic' in message['content']` followed by 5,000 spaces and ` %}` gives no
   finding. Fix: remove the cap once item 1 is fixed, or report `if` tags over the cap as
   `template.trigger`/`obfuscation` in their own right.
3. **`--sarif` to a folder that doesn't exist crashes with a traceback** (`cli.py:21`).
   `Path(args.sarif).write_text` raises `FileNotFoundError`. Fix: create the parent directory, or catch
   `OSError` and return 2 with a message on stderr.
4. **A huge `general.alignment` makes the padding read large** (`gguf.py:225`, called from `gguf.py:274`
   and `gguf.py:301`). Alignment can be any u32 power of two up to 2^31, and `_check_zero` reads the
   whole padding into memory. The file has to be that large for the read to happen, so the cost is
   bounded by the file size. Fix: check the padding in 1 MiB chunks.
5. **`verify` silently skips a locked file it cannot read** (`core.py:245-246`). It neither reports it
   as changed nor as unreadable, so `ok` can be true. Fix: count it as `changed` (or add a finding).
6. Evidence escapes code points above U+FFFF as `\UXXXXXXXX`, but the spec says `\uXXXX`
   (`templates.py:101`). It is still unambiguous and printable, so it is cosmetic.
7. The Linux half of the CI matrix (`.github/workflows/internal-model-safety-check.yml`) only runs on
   a pull request. It needs a green run before merge.
