import pytest

from mcp_pack_check_packaging.checks import (
    FAIL,
    PASS,
    check_description,
    check_schema,
    minimal_env,
    pick_script,
    read_scripts,
)


@pytest.mark.parametrize(
    "schema",
    [
        {"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]},
        {"type": "object"},
        {"type": "object", "propertys": {}},  # unknown keywords are legal JSON Schema
        {"$schema": "http://json-schema.org/draft-07/schema#", "type": "object"},
    ],
)
def test_check_schema_pass(schema):
    assert check_schema(schema)[0] == PASS


@pytest.mark.parametrize(
    ("schema", "needle"),
    [
        ({"type": "objekt"}, "objekt"),
        ({"type": "object", "properties": {"a": {"type": "strng"}}}, "strng"),
        ({"type": "object", "required": "a"}, "invalid"),
        ({"type": "array"}, 'root type must be "object"'),
        ({}, 'root type must be "object"'),
        (None, "missing/null"),
        ([], "list"),
    ],
)
def test_check_schema_fail(schema, needle):
    status, detail = check_schema(schema)
    assert status == FAIL
    assert needle in detail
    assert len(detail) <= 200


@pytest.mark.parametrize(("desc", "size"), [("x", 1), ("a" * 1024, 1024), ("é" * 512, 1024)])
def test_check_description_pass(desc, size):
    assert check_description(desc) == (PASS, f"{size} bytes")


@pytest.mark.parametrize(
    ("desc", "needle"),
    [(None, "missing"), ("", "missing"), ("a" * 1025, "1025"), ("é" * 513, "1026"), (42, "missing")],
)
def test_check_description_fail(desc, needle):
    status, detail = check_description(desc)
    assert status == FAIL
    assert needle in detail


def _write(tmp_path, body):
    p = tmp_path / "pyproject.toml"
    p.write_text(body, encoding="utf-8")
    return p


def test_read_scripts_none(tmp_path):
    scripts = read_scripts(_write(tmp_path, '[project]\nname = "x"\n'))
    assert scripts == {}
    assert pick_script(scripts, None)[0] == FAIL


def test_read_scripts_one(tmp_path):
    scripts = read_scripts(_write(tmp_path, '[project]\nname = "x"\n[project.scripts]\nx = "x.server:main"\n'))
    assert pick_script(scripts, None) == (PASS, "x = x.server:main", "x")


def test_pick_script_several(tmp_path):
    scripts = read_scripts(
        _write(tmp_path, '[project]\nname = "x"\n[project.scripts]\nalpha = "x:a"\nbeta = "x:b"\n')
    )
    status, detail, chosen = pick_script(scripts, None)
    assert status == FAIL and chosen is None
    assert "alpha" in detail and "beta" in detail
    assert pick_script(scripts, "beta") == (PASS, "beta = x:b", "beta")
    status, detail, chosen = pick_script(scripts, "gamma")
    assert status == FAIL and chosen is None and "gamma" in detail


def test_minimal_env_filters_and_adds():
    base = {"PATH": "/bin", "SECRET_TOKEN": "s3cr3t", "Temp": "/t"}
    env = minimal_env({"EXTRA": "1"}, base=base)
    assert env == {"PATH": "/bin", "TEMP": "/t", "PYTHONIOENCODING": "utf-8", "EXTRA": "1"}
