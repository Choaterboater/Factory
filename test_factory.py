import datetime as dt, unittest
from unittest import mock
import factory

REPO = {"full_name": "a/b", "html_url": "https://github.com/a/b", "clone_url": "https://github.com/a/b.git",
        "description": None, "language": "Go", "stargazers_count": 5}


class FactoryTest(unittest.TestCase):
    def test_merge_dedupes_and_tags_periods(self):
        reg = {}
        factory.merge(reg, REPO, "daily", "t1")
        e = factory.merge(reg, {**REPO, "stargazers_count": 9}, "weekly", "t2")
        factory.merge(reg, REPO | {"stargazers_count": 9}, "weekly", "t2")
        self.assertEqual(list(reg), ["a/b"])
        self.assertEqual(e["periods"], ["daily", "weekly"])
        self.assertEqual((e["first_seen"], e["last_seen"], e["stars"], e["description"]), ("t1", "t2", 9, ""))

    def test_trending_query_window(self):
        with mock.patch.object(factory, "gh_get", return_value={"items": []}) as g:
            factory.trending("weekly", 25, "rust", today=dt.date(2026, 12, 4))
        self.assertIn("created%3A%3E%3D2026-11-27+language%3Arust", g.call_args[0][0])
        self.assertIn("sort=stars", g.call_args[0][0])

    def test_trending_drops_bait_forks_archived(self):
        items = [{"name": ".github", "fork": False, "archived": False}, {"name": "ok", "fork": False, "archived": False},
                 {"name": "f", "fork": True, "archived": False}, {"name": "a", "fork": False, "archived": True}]
        with mock.patch.object(factory, "gh_get", return_value={"items": items}):
            self.assertEqual([r["name"] for r in factory.trending("daily", 10)], ["ok"])

    def test_selected_filters_and_sorts(self):
        reg = {"x/low": {"stars": 1, "periods": ["daily"]}, "x/high": {"stars": 50, "periods": ["monthly"]}}
        self.assertEqual([k for k, _ in factory.selected(reg, None)], ["x/high", "x/low"])
        self.assertEqual([k for k, _ in factory.selected(reg, "daily")], ["x/low"])


if __name__ == "__main__":
    unittest.main()
