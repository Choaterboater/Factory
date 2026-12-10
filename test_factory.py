import datetime as dt, json, tempfile, unittest
import urllib.error, urllib.request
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

    def test_capabilities_tagging(self):
        repo = {"topics": ["mcp", "ghidra"], "description": "MCP server for Ghidra binary analysis"}
        caps = factory.capabilities(repo)
        self.assertIn("reverse-engineering", caps)
        self.assertIn("mcp", caps)
        self.assertNotIn("app-building", caps)
        self.assertEqual(factory.capabilities({"topics": [], "description": None}), [])
        # word boundaries: "clinical" is not a CLI repo
        self.assertNotIn("cli", factory.capabilities({"topics": [], "description": "clinical trials tool"}))

    def test_merge_records_capabilities(self):
        e = factory.merge({}, REPO | {"topics": ["ghidra", "cli"]}, "daily", "2026-12-01T00:00:00+00:00")
        self.assertIn("reverse-engineering", e["capabilities"])
        self.assertIn("cli", e["capabilities"])

    def test_capabilities_match_hyphenated_topics(self):
        # topics use hyphens, keyword phrases use spaces; normalization must bridge them
        self.assertEqual(factory.capabilities({"topics": ["reverse-engineering"], "description": ""}), ["reverse-engineering"])
        self.assertEqual(factory.capabilities({"topics": ["ai-agents"], "description": ""}), ["ai-agent"])
        self.assertEqual(factory.capabilities({"topics": ["coding-agent"], "description": ""}), ["ai-agent"])
        self.assertEqual(factory.capabilities({"topics": ["agent-skills"], "description": ""}), ["skill-pack"])
        self.assertEqual(factory.capabilities({"topics": ["binary-analysis"], "description": ""}), ["reverse-engineering"])
        self.assertEqual(factory.capabilities({"topics": ["claude-code"], "description": ""}), ["ai-agent", "model-provider"])
        self.assertEqual(factory.capabilities({"topics": ["codex"], "description": ""}), ["ai-agent"])
        # research fixture: a morluto/rea-style repo gets its full tag set
        caps = factory.capabilities({"topics": ["reverse-engineering", "mcp", "agent-skills", "claude-code"],
                                     "description": "RE toolkit"})
        self.assertEqual(sorted(caps), sorted(["reverse-engineering", "ai-agent", "mcp", "skill-pack", "model-provider"]))

    def test_merge_records_models(self):
        e = factory.merge({}, REPO | {"description": "Runs on Claude and Gemini"}, "daily", "2026-12-01T00:00:00+00:00")
        self.assertEqual(e["models"], ["claude", "gemini"])
        self.assertEqual(factory.models({"description": None}), [])
        self.assertEqual(factory.models({"description": "Claude Opus 5.5, GPT-5.2"}), ["claude", "gpt-5.2", "opus"])

    def test_trending_query_window(self):
        with mock.patch.object(factory, "gh_get", return_value={"items": []}) as g:
            factory.trending("weekly", 25, "rust", today=dt.date(2026, 12, 4))
        self.assertIn("created%3A%3E%3D2026-11-27+language%3Arust", g.call_args[0][0])
        self.assertIn("sort=stars", g.call_args[0][0])

    def test_trending_topic_query(self):
        with mock.patch.object(factory, "gh_get", return_value={"items": []}) as g:
            factory.trending("weekly", 25, topic="mcp", today=dt.date(2026, 12, 4))
        self.assertIn("topic%3Amcp", g.call_args[0][0])
        self.assertIn("created%3A%3E%3D2026-11-27", g.call_args[0][0])

    def test_trending_drops_bait_forks_archived(self):
        items = [{"name": ".github", "fork": False, "archived": False}, {"name": "ok", "fork": False, "archived": False},
                 {"name": "f", "fork": True, "archived": False}, {"name": "a", "fork": False, "archived": True},
                 {"name": "Game-Trainer", "fork": False, "archived": False},
                 {"name": "mod-menu", "fork": False, "archived": False},
                 {"name": "x", "description": "Premium Account Unlocker", "fork": False, "archived": False},
                 {"name": "x", "description": "Valorant External Menu Cheat", "fork": False, "archived": False}]
        with mock.patch.object(factory, "gh_get", return_value={"items": items}):
            self.assertEqual([r["name"] for r in factory.trending("daily", 10)], ["ok"])

    def test_spam_filters_bait_patterns(self):
        items = [{"name": "ok", "fork": False, "archived": False,
                  "description": "Face recognition API examples: face matching, face search, face login"},
                 {"name": "dl", "fork": False, "archived": False,
                  "description": "Download Spoofer for RUST, APEX, FORTNITE, VALORANT"},
                 {"name": "port", "fork": False, "archived": False,
                  "description": "Sniper Bot is a portable Windows x64 utility with local configuration"},
                 {"name": "stuff", "fork": False, "archived": False,
                  "description": "rust, rust windows, rust linux, rust guide, rust tools, rust cli"},
                 {"name": "frag", "fork": False, "archived": False,
                  "description": "ai, ml vision, llm tools, gpt agents, bot scripts"},
                 {"name": "plain", "fork": False, "archived": False}]
        with mock.patch.object(factory, "gh_get", return_value={"items": items}):
            self.assertEqual([r["name"] for r in factory.trending("daily", 10)], ["ok", "plain"])

    def test_scan_topic_pass_merges_and_dedupes(self):
        base = {"full_name": "a/one", "name": "one", "html_url": "u", "clone_url": "c", "description": None,
                "language": "Go", "stargazers_count": 5, "created_at": "2026-12-01T00:00:00Z", "license": None,
                "topics": [], "fork": False, "archived": False}
        topic_repo = base | {"full_name": "b/two", "name": "two", "topics": ["reverse-engineering"]}
        def gh(path):  # topic-qualified pass finds b/two (plus a duplicate of the base result)
            return {"items": [topic_repo, base] if "topic%3A" in path else [base]}
        reg = {}
        with mock.patch.object(factory, "gh_get", side_effect=gh) as g, \
                mock.patch.object(factory, "load", return_value=reg), mock.patch.object(factory, "save"):
            factory.main(["scan", "--period", "weekly", "--topics", "reverse-engineering"])
        self.assertEqual(g.call_count, 2)
        self.assertEqual(sorted(reg), ["a/one", "b/two"])
        self.assertIn("reverse-engineering", reg["b/two"]["capabilities"])
        self.assertEqual(reg["b/two"]["periods"], ["weekly"])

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

    def test_skill_pack_and_mcp_recipes(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "SKILL.md").touch()
            self.assertEqual(factory.recipe(p), {"system": "skill-pack", "build": "", "test": ""})
            (p / "Cargo.toml").touch()  # a real build system wins over agent-ecosystem markers
            self.assertEqual(factory.recipe(p)["system"], "cargo")
        with tempfile.TemporaryDirectory() as d:
            q = Path(d)
            (q / ".mcp.json").write_text("{}")
            self.assertEqual(factory.recipe(q)["system"], "mcp-server")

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

    def test_report_capability_sections(self):
        base = {"url": "u", "stars": 1, "language": "", "description": "", "license": "",
                "periods": ["daily"], "created_at": "2026-12-03T00:00:00Z"}
        reg = {"x/re-slow": {**base, "stars_per_day": 5, "capabilities": ["reverse-engineering"]},
               "x/re-fast": {**base, "stars_per_day": 50, "capabilities": ["reverse-engineering"]},
               "x/app": {**base, "stars_per_day": 10, "capabilities": ["app-building"]},
               "x/plain": {**base, "stars_per_day": 1}}  # no capabilities key: predates tagging
        md = factory.report(reg, 10, dt.date(2026, 12, 4))
        self.assertIn("## Reverse engineering", md)
        self.assertIn("## App building", md)
        self.assertLess(md.index("x/re-fast"), md.index("x/re-slow"))  # velocity-sorted, not star-sorted
        re_section = md.split("## Reverse engineering")[1].split("## App building")[0]
        self.assertNotIn("x/plain", re_section)
        self.assertNotIn("x/app", re_section)

    def test_report_models_column(self):
        base = {"url": "u", "stars": 1, "language": "", "description": "", "license": "",
                "periods": ["daily"], "created_at": "2026-12-03T00:00:00Z", "stars_per_day": 1,
                "capabilities": ["model-provider"]}
        reg = {"x/modern": {**base, "models": ["claude", "gemini"]},
               "x/legacy": {k: v for k, v in base.items() if k != "capabilities"}}  # predates tagging
        md = factory.report(reg, 10, dt.date(2026, 12, 4))
        self.assertIn("| Models |", md)
        self.assertIn("claude,gemini", md)
        self.assertIn("x/legacy", md)  # renders with empty caps/models cells, never crashes

    def test_build_skips_oversized_repos(self):
        reg = {"x/huge": {"stars": 1, "periods": ["daily"], "size_mb": 30000, "clone_url": "u"}}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(factory, "REPOS", Path(d)), \
                mock.patch.object(factory, "load", return_value=reg), mock.patch.object(factory, "save"), \
                mock.patch.object(factory.subprocess, "run") as run:
            factory.main(["build", "--max-mb", "500"])
        run.assert_not_called()
        self.assertNotIn("recipe", reg["x/huge"])


    def test_serve_dashboard_renders_registry(self):
        reg = {"x/repo": {"url": "https://github.com/x/repo", "stars": 42, "stars_per_day": 7.0,
                          "language": "Rust", "license": "MIT", "description": "Ghidra MCP server & toolkit",
                          "capabilities": ["reverse-engineering", "mcp"], "models": ["claude"],
                          "periods": ["daily"], "recipe": {"system": "cargo"}},
               "x/plain": {"url": "u", "stars": 3}}  # predates tagging: no caps/models/recipe keys
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(factory, "REGISTRY", Path(d) / "registry.json"), \
                    mock.patch.object(factory, "CATALOG", Path(d) / "CATALOG.md"):
                factory.save(reg)
                srv = factory.serve(("127.0.0.1", 0))
                url = f"http://127.0.0.1:{srv.server_address[1]}"
                try:
                    page = urllib.request.urlopen(url + "/", timeout=5).read().decode("utf-8")
                    self.assertIn("x/repo", page)
                    self.assertIn("reverse-engineering", page)
                    self.assertIn("Ghidra MCP server &amp; toolkit", page)  # HTML-escaped
                    self.assertIn("x/plain", page)  # renders without caps, never crashes
                    self.assertIn('value="mcp"', page)  # capability filter option built from data
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        urllib.request.urlopen(url + "/nope", timeout=5)
                    self.assertEqual(ctx.exception.code, 404)
                finally:
                    srv.shutdown(); srv.server_close()

    def test_serve_refresh_guarded(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(factory, "REGISTRY", Path(d) / "registry.json"), \
                    mock.patch.object(factory, "CATALOG", Path(d) / "CATALOG.md"):
                factory.save({})
                srv = factory.serve(("127.0.0.1", 0))
                url = f"http://127.0.0.1:{srv.server_address[1]}"
                try:
                    req = urllib.request.Request(url + "/refresh", data=b"", method="POST")
                    with mock.patch.object(factory, "cmd_scan") as scan, mock.patch.object(factory, "cmd_report") as rep:
                        self.assertEqual(json.loads(urllib.request.urlopen(req, timeout=5).read()), {"ok": True})
                        scan.assert_called_once(); rep.assert_called_once()
                    factory.REFRESH.acquire()  # simulate a refresh already in flight
                    try:
                        with self.assertRaises(urllib.error.HTTPError) as ctx:
                            urllib.request.urlopen(req, timeout=5)
                        self.assertEqual(ctx.exception.code, 409)
                    finally:
                        factory.REFRESH.release()
                finally:
                    srv.shutdown(); srv.server_close()


if __name__ == "__main__":
    unittest.main()
