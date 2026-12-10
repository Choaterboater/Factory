from pathlib import Path

import pytest

from shortlinks_api import store
from shortlinks_api.store import CodeTakenError, LinkRepository


@pytest.fixture
def repo(tmp_path: Path):
    repository = LinkRepository(tmp_path / "store.db")
    yield repository
    repository.close()


def test_create_get_delete(repo: LinkRepository) -> None:
    record = repo.create("https://example.com", "abc")
    assert repo.get("abc") == record
    assert repo.delete("abc") is True
    assert repo.get("abc") is None
    assert repo.delete("abc") is False


def test_custom_code_taken(repo: LinkRepository) -> None:
    repo.create("https://example.com", "abc")
    with pytest.raises(CodeTakenError):
        repo.create("https://example.org", "abc")


def test_generated_code_retries_on_collision(
    repo: LinkRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo.create("https://example.com", "AAAAAAA")
    candidates = iter(["AAAAAAA", "BBBBBBB"])
    monkeypatch.setattr(store, "generate_code", lambda: next(candidates))
    assert repo.create("https://example.org").code == "BBBBBBB"


def test_generated_code_gives_up(repo: LinkRepository, monkeypatch: pytest.MonkeyPatch) -> None:
    repo.create("https://example.com", "AAAAAAA")
    monkeypatch.setattr(store, "generate_code", lambda: "AAAAAAA")
    with pytest.raises(RuntimeError):
        repo.create("https://example.org")


def test_record_click(repo: LinkRepository) -> None:
    repo.create("https://example.com", "abc")
    assert repo.record_click("abc") == "https://example.com"
    assert repo.record_click("missing") is None
    record = repo.get("abc")
    assert record is not None and record.clicks == 1 and record.last_clicked_at
