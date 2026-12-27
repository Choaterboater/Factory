from pathlib import Path

from ai_history_search_your import paths


def test_default_db_path_windows_and_posix():
    home = Path("/h")
    assert paths.default_db_path({"LOCALAPPDATA": "C:/L"}, "nt", home) == Path("C:/L/ai-history/index.db")
    assert paths.default_db_path({}, "nt", home) == home / "AppData/Local/ai-history/index.db"
    assert paths.default_db_path({"XDG_DATA_HOME": "/x"}, "posix", home) == Path("/x/ai-history/index.db")
    assert paths.default_db_path({}, "posix", home) == home / ".local/share/ai-history/index.db"


def test_flags_beat_env():
    env = {"AI_HISTORY_ROOT": "/env/root", "AI_HISTORY_DB": "/env/db",
           "AI_HISTORY_EXCLUDE_SESSION": "a, b,,"}
    assert paths.resolve_root("/flag", env) == Path("/flag")
    assert paths.resolve_root(None, env) == Path("/env/root")
    assert paths.resolve_db("/flag.db", env) == Path("/flag.db")
    assert paths.resolve_db(None, env) == Path("/env/db")
    assert paths.resolve_excludes(None, env) == ["a", "b"]
    assert paths.resolve_excludes(["c"], env) == ["c"]


def test_is_inside(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    assert paths.is_inside(root / "x.db", root)
    assert paths.is_inside(root / "a" / ".." / "b" / "x.db", root)
    assert paths.is_inside(root, root)
    assert not paths.is_inside(tmp_path / "rootx" / "x.db", root)
    assert not paths.is_inside(tmp_path / "x.db", root)
