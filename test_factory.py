import datetime as dt, json, tempfile, unittest
from pathlib import Path
from unittest import mock
import factory

REPO = {"full_name": "a/b", "html_url": "https://github.com/a/b", "clone_url": "https://github.com/a/b.git",
        "description": None, "language": "Go", "stargazers_count": 5,
        "created_at": "2026-11-30T00:00:00Z", "license": {"spdx_id": "MIT"}, "topics": ["cli"]}


class FactoryTest(unittest.TestCase):
    def test_merge_dedupes_and_tags_periods(self):
        reg = {}
        T1, T2 = "2026-12-01T00:00:00+00:00", "2026-12-04T00:00:00+00:00"
        factory.merge(reg, REPO, "daily", T1)
        e = factory.merge(reg, {**REPO, "stargazers_count": 9}, "weekly", T2)
        factory.merge(reg, REPO | {"stargazers_count": 9, "license": None}, "weekly", T2)
        self.assertEqual(list(reg), ["a/b"])
        self.assertEqual(e["periods"], ["daily", "weekly"])
        self.assertEqual((e["first_seen"], e["last_seen"], e["stars"], e["description"]), (T1, T2, 9, ""))
        self.assertEqual((e["license"], e["topics"], e["stars_per_day"]), ("", ["cli"], 2.2))  # 9 stars / 4 days
        self.assertEqual(factory.merge({}, REPO, "daily", T1)["stars_per_day"], 5.0)  # under a day counts as one

    def test_trending_query_window(self):
        with mock.patch.object(factory, "gh_get", return_value={"items": []}) as g:
            factory.trending("weekly", 25, "rust", today=dt.date(2026, 12, 4))
        self.assertIn("created%3A%3E%3D2026-11-27+language%3Arust", g.call_args[0][0])
        self.assertIn("sort=stars", g.call_args[0][0])

    def test_trending_drops_bait_forks_archived(self):
        items = [{"name": ".github", "fork": False, "archived": False}, {"name": "ok", "fork": False, "archived": False},
                 {"name": "f", "fork": True, "archived": False}, {"name": "a", "fork": False, "archived": True},
                 {"name": "Game-Trainer", "fork": False, "archived": False},
                 {"name": "x", "description": "Valorant External Menu Cheat", "fork": False, "archived": False}]
        with mock.patch.object(factory, "gh_get", return_value={"items": items}):
            self.assertEqual([r["name"] for r in factory.trending("daily", 10)], ["ok"])

    def test_selected_filters_and_sorts(self):
        reg = {"x/low": {"stars": 1, "periods": ["daily"]}, "x/high": {"stars": 50, "periods": ["monthly"]}}
        self.assertEqual([k for k, _ in factory.selected(reg, None)], ["x/high", "x/low"])
        self.assertEqual([k for k, _ in factory.selected(reg, "daily")], ["x/low"])

    def test_recipe_detection(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            self.assertEqual(factory.recipe(p)["system"], "none")
            (p / "Makefile").touch(); (p / "package.json").write_text(json.dumps({"scripts": {"build": "x"}}))
            (p / "pnpm-lock.yaml").touch()
            self.assertEqual(factory.recipe(p), {"system": "node", "build": "pnpm install && pnpm run build", "test": ""})
            (p / "package.json").write_text("not json")
            self.assertEqual(factory.recipe(p)["build"], "pnpm install")
            (p / "Cargo.toml").touch()
            self.assertEqual(factory.recipe(p)["system"], "cargo")
            q = p / "sub"; q.mkdir(); (q / "App.csproj").touch()
            self.assertEqual(factory.recipe(q)["system"], "dotnet")

    def test_report_ages_out_and_ranks_by_velocity(self):
        base = {"url": "u", "stars": 1, "language": "", "description": "a|b", "license": ""}
        reg = {"x/old": {**base, "periods": ["daily"], "created_at": "2026-11-01T00:00:00Z", "stars_per_day": 99},
               "x/slow": {**base, "periods": ["daily"], "created_at": "2026-12-03T00:00:00Z", "stars_per_day": 1},
               "x/fast": {**base, "periods": ["daily"], "created_at": "2026-12-04T00:00:00Z", "stars_per_day": 50,
                          "recipe": {"system": "go", "build": "go build ./...", "test": ""}},
               "x/mine": {**base, "periods": ["manual"], "created_at": "2020-01-01T00:00:00Z"}}
        md = factory.report(reg, 10, dt.date(2026, 12, 4))
        self.assertNotIn("x/old", md)  # tagged daily a month ago, no longer in the window
        self.assertLess(md.index("x/fast"), md.index("x/slow"))
        self.assertIn("`go build ./...`", md)
        self.assertIn("a\\|b", md)
        self.assertIn("## Manual", md)
        self.assertNotIn("## Weekly", md)

    def test_build_skips_oversized_repos(self):
        reg = {"x/huge": {"stars": 1, "periods": ["daily"], "size_mb": 30000, "clone_url": "u"}}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(factory, "REPOS", Path(d)), \
                mock.patch.object(factory, "load", return_value=reg), mock.patch.object(factory, "save"), \
                mock.patch.object(factory.subprocess, "run") as run:
            factory.main(["build", "--max-mb", "500"])
        run.assert_not_called()
        self.assertNotIn("recipe", reg["x/huge"])

    def test_run_build_ok_failed_timeout_missing(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(factory, "HERE", Path(d)):
            dest = Path(d) / "a__b"; dest.mkdir()
            run = lambda cmd, timeout=30: factory.run_build(dest, {"build": cmd}, timeout)
            self.assertEqual(run("python3 -c 'print(42)'")["status"], "ok")
            self.assertIn("42", (Path(d) / "a__b.build.log").read_text())
            self.assertEqual(run("python3 -c 'raise SystemExit(3)'")["status"], "failed")
            self.assertEqual(run("python3 -c 'import time; time.sleep(30)'", timeout=1)["status"], "timeout")
            self.assertEqual(run("no-such-tool-xyz build")["status"], "no-toolchain")


if __name__ == "__main__":
    unittest.main()
