"""SPEC feature 2: groups sort by (-size, first_seen, stars). Pins the tiebreaks the fixture can't reach."""

from __future__ import annotations

from registry_audit.core import star_packs


def _pack(prefix: str, n: int, day: str, stars: int) -> dict:
    return {f"{prefix}{i}/r": {"first_seen": f"{day}T07:00:00+00:00", "stars": stars, "size_mb": 0}
            for i in range(n)}


def test_sort_size_then_day_then_stars():
    reg = {}
    reg.update(_pack("a", 5, "2026-12-10", 300))
    reg.update(_pack("b", 5, "2026-12-10", 7))
    reg.update(_pack("c", 5, "2026-12-09", 900))
    reg.update(_pack("d", 6, "2026-12-11", 50))
    got = [(g["size"], g["first_seen"], g["stars"]) for g in star_packs(reg)["groups"]]
    assert got == [(6, "2026-12-11", 50), (5, "2026-12-09", 900), (5, "2026-12-10", 7),
                   (5, "2026-12-10", 300)]
