import hashlib
import json

import pytest

from fixtures import example_gguf, kv_str, valid_safetensors
from helpers import checks, run, scan_json, write

TEMPLATE = "{% for m in messages %}{{ m['content'] }}{% endfor %}"


def model_dir(root):
    d = root / "model"
    write(d / "m.gguf", example_gguf(kv=[kv_str("tokenizer.chat_template", TEMPLATE)]))
    write(d / "sub" / "w.safetensors", valid_safetensors())
    write(d / "sub" / "chat_template.jinja", TEMPLATE)
    write(d / "big.bin", b"\xab" * (3 * 1024 * 1024 + 7))
    write(d / ".hidden" / "secret.gguf", b"junk")
    write(d / ".git" / "HEAD", "ref")
    return d


def lock_json(d):
    return json.loads((d / "model-lock.json").read_text(encoding="utf-8"))


def save_lock(d, lock):
    (d / "model-lock.json").write_text(json.dumps(lock, indent=2), encoding="utf-8")


def flip_byte(path, index=-1):
    data = bytearray(path.read_bytes())
    data[index] ^= 0x01
    path.write_bytes(bytes(data))


def test_c27_lock_contents(tmp_path, capsys):
    d = model_dir(tmp_path)
    code, out, _ = run(capsys, "lock", d, "--source", "hf:org/model@abc123")
    assert code == 0
    assert "scan verdict" in out
    lock = lock_json(d)
    assert lock["schema"] == 1
    assert lock["tool"] == "model-safety-check 0.1.0"
    assert lock["source"] == "hf:org/model@abc123"
    assert lock["ignore"] == []
    assert list(lock["files"]) == ["big.bin", "m.gguf", "sub/chat_template.jinja",
                                   "sub/w.safetensors"]
    for rel, entry in lock["files"].items():
        data = (d / rel).read_bytes()
        assert entry["sha256"] == hashlib.sha256(data).hexdigest()
        assert entry["size"] == len(data)
    assert lock["files"]["big.bin"]["size"] == 3 * 1024 * 1024 + 7
    assert lock["files"]["big.bin"]["format"] == "pickle"
    assert lock["files"]["m.gguf"]["format"] == "gguf"
    tsha = hashlib.sha256(TEMPLATE.encode()).hexdigest()
    assert lock["files"]["m.gguf"]["templates"] == {"tokenizer.chat_template": tsha}
    assert lock["files"]["sub/chat_template.jinja"]["templates"] == {"chat_template": tsha}
    assert lock["files"]["sub/w.safetensors"]["templates"] == {}


def test_c27_lock_output_elsewhere(tmp_path, capsys):
    d = model_dir(tmp_path)
    out = tmp_path / "locks" / "x.json"
    assert run(capsys, "lock", d, "--output", out, "--json")[0] == 0
    assert "m.gguf" in json.loads(out.read_text())["files"]
    assert run(capsys, "verify", d, "--lock", out)[0] == 0


def test_c28_lock_twice_and_force_keeps_ignore(tmp_path, capsys):
    d = model_dir(tmp_path)
    assert run(capsys, "lock", d)[0] == 0
    lock = lock_json(d)
    lock["ignore"] = [{"file": "big.bin", "check": "pickle.refused", "reason": "reviewed"}]
    save_lock(d, lock)
    before = (d / "model-lock.json").read_bytes()
    code, _, err = run(capsys, "lock", d)
    assert code == 2 and "--force" in err
    assert (d / "model-lock.json").read_bytes() == before
    assert run(capsys, "lock", d, "--force")[0] == 0
    assert lock_json(d)["ignore"] == lock["ignore"]


def test_c29_verify(tmp_path, capsys):
    d = model_dir(tmp_path)
    run(capsys, "lock", d)
    code, out, _ = run(capsys, "verify", d)
    assert code == 0 and "verify: ok" in out
    flip_byte(d / "m.gguf")
    (d / "sub" / "chat_template.jinja").unlink()
    write(d / "new.bin", b"x")
    code, out, _ = run(capsys, "verify", d, "--json")
    assert code == 1
    rep = json.loads(out)
    assert rep["ok"] is False
    assert rep["changed"] == ["m.gguf"]
    assert rep["missing"] == ["sub/chat_template.jinja"]
    assert rep["extra"] == ["new.bin"]
    code, out, _ = run(capsys, "verify", d)
    assert code == 1 and "CHANGED  m.gguf" in out and "verify: FAILED" in out


def test_c30_lock_usage_errors(tmp_path, capsys):
    d = model_dir(tmp_path)
    code, _, err = run(capsys, "verify", d)
    assert code == 2 and "does not exist" in err
    code, _, err = run(capsys, "scan", d, "--lock", d / "model-lock.json")
    assert code == 2 and err
    write(d / "model-lock.json", "{broken")
    code, _, err = run(capsys, "verify", d)
    assert code == 2 and "not valid JSON" in err
    save_lock(d, {"schema": 1, "files": {}, "ignore": [{"file": "m.gguf", "check": "x"}]})
    code, _, err = run(capsys, "verify", d)
    assert code == 2 and "reason" in err
    code, _, err = run(capsys, "scan", d, "--lock", d / "model-lock.json")
    assert code == 2 and "reason" in err
    for cmd in ("lock", "verify"):
        code, out, err = run(capsys, cmd, d / "m.gguf")
        assert code == 2 and out == "" and "directory" in err


def test_c31_scan_usage_errors(tmp_path, capsys):
    code, out, err = run(capsys, "scan", tmp_path / "nope")
    assert code == 2 and out == "" and "does not exist" in err
    (tmp_path / "empty").mkdir()
    code, _, err = run(capsys, "scan", tmp_path / "empty")
    assert code == 2 and "no files to scan" in err


def url_dir(root):
    d = root / "m"
    write(d / "chat_template.jinja", "Model card: https://example.org/card {{ x }}")
    write(d / "notes.txt", "hello")
    return d


def test_c32_ignore_bound_to_hash(tmp_path, capsys):
    d = url_dir(tmp_path)
    code, rep = scan_json(capsys, d)
    assert code == 1 and checks(rep) == {"template.url"}
    run(capsys, "lock", d)
    lock = lock_json(d)
    lock["ignore"] = [{"file": "chat_template.jinja", "check": "template.url",
                       "source": "chat_template", "reason": "reviewed 2026-12-18: model card"}]
    save_lock(d, lock)
    code, rep = scan_json(capsys, d, "--lock", d / "model-lock.json")
    assert code == 0, rep
    (f,) = rep["findings"]
    assert f["ignored"] is True
    assert f["ignore_reason"] == "reviewed 2026-12-18: model card"
    assert rep["lock"]["ok"] is True
    assert all(x["sha256"] for x in rep["files"])
    flip_byte(d / "chat_template.jinja", 0)
    code, rep = scan_json(capsys, d, "--lock", d / "model-lock.json")
    assert code == 1
    assert checks(rep) == {"lock.changed", "template.url"}
    assert rep["lock"]["changed"] == ["chat_template.jinja"]


def test_c32_ignore_wrong_source_does_not_apply(tmp_path, capsys):
    d = url_dir(tmp_path)
    run(capsys, "lock", d)
    lock = lock_json(d)
    lock["ignore"] = [{"file": "chat_template.jinja", "check": "template.url",
                       "source": "other", "reason": "x"}]
    save_lock(d, lock)
    assert scan_json(capsys, d, "--lock", d / "model-lock.json")[0] == 1


def test_c33_malicious_cannot_be_ignored(tmp_path, capsys):
    d = tmp_path / "m"
    write(d / "m.gguf", example_gguf(data_tail=b"\0" * 28 + b"MZ"))
    run(capsys, "lock", d)
    lock = lock_json(d)
    lock["ignore"] = [{"file": "m.gguf", "check": "gguf.trailing_data", "reason": "please"}]
    save_lock(d, lock)
    code, rep = scan_json(capsys, d, "--lock", d / "model-lock.json")
    assert code == 1
    assert rep["verdict"] == "malicious"
    assert rep["findings"][0]["ignored"] is False


FINDING_KEYS = {"file", "check", "severity", "source", "offset", "message", "evidence",
                "ignored", "ignore_reason"}


def test_c34_json_shape_and_stable_order(tmp_path, capsys):
    d = model_dir(tmp_path)
    write(d / "z" / "chat_template.jinja", "see https://x and https://y {{ 'lruc'|reverse }}")
    _, first = scan_json(capsys, d)
    _, second = scan_json(capsys, d)
    assert first == second
    assert list(first) == ["tool", "version", "verdict", "files", "findings", "lock", "note"]
    assert first["tool"] == "model-safety-check" and first["version"] == "0.1.0"
    assert first["lock"] is None
    for f in first["findings"]:
        assert set(f) == FINDING_KEYS
    for f in first["files"]:
        assert set(f) == {"path", "format", "verdict", "sha256"}
    keys = [(f["file"], -1 if f["offset"] is None else f["offset"], f["check"])
            for f in first["findings"]]
    assert keys == sorted(keys)
    assert [f["path"] for f in first["files"]] == sorted(f["path"] for f in first["files"])
    assert ".hidden/secret.gguf" not in [f["path"] for f in first["files"]]


def test_c35_sarif(tmp_path, capsys):
    d = url_dir(tmp_path)
    write(d / "x.gguf", example_gguf(data_tail=b"\0" * 28 + b"\1"))
    write(d / "w.pt", b"PK\x03\x04")
    run(capsys, "lock", d)
    lock = lock_json(d)
    lock["ignore"] = [{"file": "chat_template.jinja", "check": "template.url", "reason": "ok"}]
    save_lock(d, lock)
    out = tmp_path / "out.sarif"
    assert run(capsys, "scan", d, "--lock", d / "model-lock.json", "--sarif", out)[0] == 1
    sarif = json.loads(out.read_text(encoding="utf-8"))
    assert sarif["version"] == "2.1.0"
    (run_,) = sarif["runs"]
    assert run_["tool"]["driver"]["name"] == "model-safety-check"
    rule_ids = [r["id"] for r in run_["tool"]["driver"]["rules"]]
    assert sorted(rule_ids) == ["gguf.trailing_data", "pickle.refused", "template.url"]
    levels = {r["ruleId"]: r["level"] for r in run_["results"]}
    assert levels == {"gguf.trailing_data": "error", "pickle.refused": "warning",
                      "template.url": "warning"}
    for r in run_["results"]:
        uri = r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"]
        assert "\\" not in uri
        assert uri.endswith("m/" + ("chat_template.jinja" if r["ruleId"] == "template.url"
                                    else "x.gguf" if r["ruleId"] == "gguf.trailing_data"
                                    else "w.pt"))
    (url,) = [r for r in run_["results"] if r["ruleId"] == "template.url"]
    assert url["suppressions"] == [{"kind": "external", "justification": "ok"}]


def test_c35_sarif_incomplete_is_note(tmp_path, capsys):
    f = write(tmp_path / "m.gguf", example_gguf(tensors=[("a", [4, 2], 0, 0), ("x", [1], 99, 32)]))
    out = tmp_path / "o.sarif"
    run(capsys, "scan", f, "--sarif", out)
    (r,) = json.loads(out.read_text())["runs"][0]["results"]
    assert r["level"] == "note"
    assert r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == f.as_posix()


def test_c36_text_output(tmp_path, capsys):
    d = url_dir(tmp_path)
    code, out, err = run(capsys, "scan", d)
    assert code == 1 and err == ""
    lines = out.strip().splitlines()
    assert lines[0].startswith("SUSPICIOUS") and lines[0].endswith("chat_template.jinja")
    assert any("template.url" in line for line in lines)
    assert lines[-2] == "overall: suspicious (2 files, 1 findings, 0 ignored)"
    assert lines[-1].startswith("Template checks are pattern-based.")


def test_c36_text_output_lock_missing(tmp_path, capsys):
    d = url_dir(tmp_path)
    run(capsys, "lock", d)
    (d / "notes.txt").unlink()
    code, out, _ = run(capsys, "scan", d, "--lock", d / "model-lock.json")
    assert code == 1
    assert "LOCK        notes.txt" in out and "lock.missing" in out


def test_symlink_not_followed(tmp_path, capsys):
    d = url_dir(tmp_path)
    try:
        (d / "link.gguf").symlink_to(d / "notes.txt")
    except OSError:
        pytest.skip("symlinks not permitted here")
    _, rep = scan_json(capsys, d)
    assert "file.symlink" in checks(rep)


def test_scan_skips_lockfile(tmp_path, capsys):
    d = url_dir(tmp_path)
    run(capsys, "lock", d)
    _, rep = scan_json(capsys, d)
    assert "model-lock.json" not in [f["path"] for f in rep["files"]]
