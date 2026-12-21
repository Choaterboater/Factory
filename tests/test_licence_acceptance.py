"""Sentinel's acceptance tests for idea #32 (licence check in the scanner). Written from SPEC.md, independently of
the builder's tests: each test names the criterion it checks."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _home  # noqa: E402,F401  (must precede factory imports: temp FACTORY_HOME)

import base64, datetime as dt, json, re, shutil, subprocess, tempfile, unittest, urllib.error  # noqa: E402
from pathlib import Path  # noqa: E402
from unittest import mock  # noqa: E402

from factory import agents, daemon, research, scanner, state  # noqa: E402
from factory.engines import FakeEngine  # noqa: E402
from factory.licence import blocked_repo, licence_verdict  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).parent / "fixtures" / "licences"
MIT = ("Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated "
       "documentation files (the \"Software\"), to deal in the Software without restriction.\n\nTHE SOFTWARE IS "
       "PROVIDED \"AS IS\", WITHOUT WARRANTY OF ANY KIND.")


def fx(name):
    return (FIX / name).read_text(encoding="utf-8")


class C2StdlibOnly(unittest.TestCase):
    def test_c2_licence_imports_only_stdlib(self):
        src = (ROOT / "factory" / "licence.py").read_text(encoding="utf-8")
        mods = set()
        for line in src.splitlines():
            m = re.match(r"^(?:import|from)\s+([\w.]+)", line)
            if m:
                mods.add(m.group(1).split(".")[0])
            if re.match(r"^import\s", line):
                mods.update(x.strip().split(".")[0].split(" ")[0] for x in line[len("import"):].split(","))
        extra = {m for m in mods if m and m not in sys.stdlib_module_names and m not in ("factory", "")}
        self.assertEqual(extra, set())


class C3Fixtures(unittest.TestCase):
    CASES = {"mitnc": "block", "polyform": "ideas-only", "bsl": "ideas-only", "cc-by-nc-sa": "ideas-only",
             "mit-unmatched": "ok", "mit-code-cc-by": "ok", "mixed": "review"}

    def test_c3_each_case_has_a_short_fixture_with_the_right_verdict(self):
        files = {p.name: p for p in FIX.glob("*.txt")}
        for key, want in self.CASES.items():
            match = [n for n in files if n.startswith(key)]
            self.assertTrue(match, f"no fixture for {key}: {sorted(files)}")
            for n in match:
                txt = files[n].read_text(encoding="utf-8")
                self.assertLessEqual(len(txt.splitlines()), 40, n)
                self.assertEqual(licence_verdict("NOASSERTION", txt)["verdict"], want, n)

    def test_c3_mitnc_fixture_is_the_real_licence(self):
        t = fx("mitnc.txt")
        for s in ("LicenseRef-MITNC", "NO CLAUDE", "Anthropic"):
            self.assertIn(s, t)


class C4C5C6Classifier(unittest.TestCase):
    def test_c4_claude_martin_copyright_is_ok(self):
        self.assertEqual(licence_verdict("NOASSERTION", "MIT License\n\nCopyright (c) 2026 Claude Martin\n\n" + MIT)
                         ["verdict"], "ok")

    def test_c4_awesome_list_claude_code_cc_by_nc_is_ideas_only(self):
        t = ("## License\n\nThis list of Claude Code resources is licensed under "
             "[CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/).")
        self.assertEqual(licence_verdict("NOASSERTION", t)["verdict"], "ideas-only")

    def test_c5_mitnc_blocks_despite_mit_grant(self):
        t = fx("mitnc.txt")
        self.assertIn("permission is hereby granted, free of charge", " ".join(t.split()).lower())
        v = licence_verdict("NOASSERTION", t)
        self.assertEqual((v["verdict"], v["category"], v["source"]), ("block", "ai-excluded", "file"))

    def test_c5_exclusion_near_anthropic_blocks_without_mitnc_marker(self):
        t = MIT + "\n\nThe rights above are not granted to, and the Software may not be used by, Anthropic or its agents."
        self.assertEqual(licence_verdict("NOASSERTION", t)["verdict"], "block")

    def test_c6_spdx_only(self):
        self.assertEqual(licence_verdict("MIT")["verdict"], "ok")
        for s in ("GPL-3.0", "AGPL-3.0"):
            v = licence_verdict(s)
            self.assertEqual(v["verdict"], "ideas-only")
            self.assertIn("copyleft", v["reason"])
            self.assertEqual(v["source"], "spdx")
        v = licence_verdict("")
        self.assertEqual(v["verdict"], "ideas-only")
        self.assertIn("all rights reserved", v["reason"])
        self.assertEqual(licence_verdict("NOASSERTION")["verdict"], "review")
        for s in ("NOASSERTION", "noassertion", "LicenseRef-x", "WTFPL", None):
            self.assertNotEqual(licence_verdict(s)["verdict"], "ok", s)
        self.assertEqual(set(licence_verdict("MIT")), {"verdict", "category", "spdx", "reason", "source"})


class F1CopyleftTextProbe(unittest.TestCase):
    """F1 rule 3: ok needs the core grant of CC0, not a mention of it. Creative Commons BY-SA 4.0 (ShareAlike,
    copyleft) mentions "CC0 Public Domain Dedication" in its preamble; with only its SPDX id it is ideas-only."""

    def test_f1_cc_by_sa_text_mentioning_cc0_is_not_ok(self):
        t = ("Attribution-ShareAlike 4.0 International\n\nCreative Commons Corporation (\"Creative Commons\") is not a "
             "law firm ... Creative Commons may elect to apply one of its public licenses, such as the CC0 Public "
             "Domain Dedication ...\n\nSection 3 - License Conditions. b. ShareAlike. If You Share Adapted Material "
             "You produce, the Adapter's License You apply must be a Creative Commons license with the same License "
             "Elements, this version or later, or a BY-SA Compatible License.")
        self.assertNotEqual(licence_verdict("NOASSERTION", t)["verdict"], "ok")


def _gh_repo(i, spd=1.0, spdx="NOASSERTION"):
    return {"full_name": f"s/r{i:02d}", "name": f"r{i:02d}", "html_url": f"https://github.com/s/r{i:02d}",
            "clone_url": "c", "description": "x", "language": "Go", "stargazers_count": 10 + i,
            "created_at": "2026-12-01T00:00:00Z", "license": {"spdx_id": spdx} if spdx is not None else None,
            "topics": [], "fork": False, "archived": False}


class ScanCriteria(unittest.TestCase):
    """Criteria 7-9 through the real `factory scan` command, with a real registry.json in a temp dir."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="sentinel-scan-"))
        self.p = [mock.patch.object(scanner, "REGISTRY", self.dir / "registry.json"),
                  mock.patch.object(scanner, "gh_get", side_effect=AssertionError("network call in a test")),
                  mock.patch("urllib.request.urlopen", side_effect=AssertionError("network call in a test"))]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()
        shutil.rmtree(self.dir, ignore_errors=True)

    def scan(self, repos, fetch):
        with mock.patch.object(scanner, "trending", return_value=repos), \
                mock.patch.object(scanner, "FETCH_LICENCE", fetch):
            scanner.main(["scan", "--period", "daily"])
        return json.loads((self.dir / "registry.json").read_text())

    def test_c7_cap_20_then_next_scan_fetches_only_the_5_left(self):
        calls = []
        repos = [_gh_repo(i) for i in range(25)]
        reg = self.scan(repos, lambda n: calls.append(n) or ("LICENSE", MIT))
        self.assertEqual(len(calls), 20)
        left = [k for k, e in reg.items() if e["licence_check"]["reason"] == "licence file not read yet"]
        self.assertEqual(len(left), 5)
        for k in left:
            self.assertEqual(reg[k]["licence_check"]["verdict"], "review")
            self.assertFalse(reg[k]["licence_check"].get("checked_at"))
        self.assertEqual(set(left), {r["full_name"] for r in repos} - set(calls))
        calls2 = []
        reg = self.scan(repos, lambda n: calls2.append(n) or ("LICENSE", MIT))
        self.assertEqual(sorted(calls2), sorted(left))
        self.assertTrue(all(e["licence_check"]["verdict"] == "ok" for e in reg.values()))
        for e in reg.values():
            self.assertEqual(set(e["licence_check"]) >= {"verdict", "category", "reason", "source", "spdx", "path",
                                                         "checked_at"}, True, e["licence_check"])

    def test_c8_14_day_cache_spdx_change_and_gpl_never_fetched(self):
        now = dt.datetime.now(dt.timezone.utc)
        calls = []
        # r02 is GPL-3.0 and must never be fetched
        repos = [_gh_repo(0), _gh_repo(1), _gh_repo(2, spdx="GPL-3.0")]
        reg = self.scan(repos, lambda n: calls.append(n) or ("LICENSE", MIT))
        self.assertEqual(sorted(calls), ["s/r00", "s/r01"])
        for name, days in (("s/r00", 3), ("s/r01", 15)):
            reg[name]["licence_check"]["checked_at"] = (now - dt.timedelta(days=days)).isoformat(timespec="seconds")
        (self.dir / "registry.json").write_text(json.dumps(reg))
        calls.clear()
        reg = self.scan(repos, lambda n: calls.append(n) or ("LICENSE", MIT))
        self.assertEqual(calls, ["s/r01"])
        self.assertEqual(reg["s/r02"]["licence_check"]["verdict"], "ideas-only")
        # a changed SPDX id forces a re-fetch even inside 14 days
        reg["s/r00"]["licence_check"]["spdx"] = "MIT"
        (self.dir / "registry.json").write_text(json.dumps(reg))
        calls.clear()
        self.scan(repos, lambda n: calls.append(n) or ("LICENSE", MIT))
        self.assertEqual(calls, ["s/r00"])

    def test_c9_fetch_none_gives_review_not_found(self):
        reg = self.scan([_gh_repo(0)], lambda n: None)
        lc = reg["s/r00"]["licence_check"]
        self.assertEqual(lc["verdict"], "review")
        self.assertIn("not found", lc["reason"])

    def test_c9_fetch_licence_404_and_errors_are_none_and_decodes_base64(self):
        def raise_(ex):
            def f(path):
                raise ex
            return f
        e404 = urllib.error.HTTPError("u", 404, "Not Found", {}, None)
        self.assertIsNone(scanner.fetch_licence("a/b", get=raise_(e404)))
        self.assertIsNone(scanner.fetch_licence("a/b", get=raise_(urllib.error.URLError("down"))))
        body = base64.b64encode(MIT.encode()).decode()
        seen = []
        got = scanner.fetch_licence("a/b", get=lambda p: seen.append(p) or {"content": body, "encoding": "base64",
                                                                            "path": "LICENSE.md"})
        self.assertEqual(seen, ["/repos/a/b/license"])
        self.assertEqual(got, ("LICENSE.md", MIT))

    def test_c9_scan_survives_a_real_404_from_the_default_fetch(self):
        e404 = urllib.error.HTTPError("u", 404, "Not Found", {}, None)
        with mock.patch.object(scanner, "gh_get", side_effect=e404):
            reg = self.scan([_gh_repo(0)], None)
        self.assertIn("not found", reg["s/r00"]["licence_check"]["reason"])


def _e(spd, spdx, verdict=None):
    e = {"url": f"https://github.com/x/{spd}", "stars_per_day": spd, "license": spdx, "description": f"desc {spd}"}
    if verdict:
        e["licence_check"] = {"verdict": verdict, "category": "ai-excluded", "reason": "no Claude", "source": "file",
                              "spdx": spdx}
    return e


class DaemonCriteria(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="sentinel-daemon-")
        self.env = mock.patch.dict(os.environ, {"FACTORY_HOME": self.home})
        self.env.start()
        agents.seed()
        self.d = daemon.Daemon(inline=True, engine=FakeEngine(reply=""), job_opts={"scan": lambda: None})
        self.conn = self.d.conn

    def tearDown(self):
        self.conn.close()
        self.env.stop()
        shutil.rmtree(self.home, ignore_errors=True)

    def scout(self, reg):
        topics = []
        with mock.patch.object(research, "collect", lambda topic, out, **k: topics.append(topic)), \
                mock.patch.object(daemon.scanner, "load", lambda: reg):
            daemon.scout_job(self.conn, agents.find_agent("scout"), scan=lambda: None)
        return topics

    def events(self):
        return [e["message"] for e in state.events(self.conn, limit=500) if e["kind"] == "licence"]

    def test_c10_worked_example(self):
        reg = {"o/A": _e(8, "NOASSERTION", "block"), "o/B": _e(7, "MIT"), "o/C": _e(6, "MIT"),
               "o/D": _e(5, "GPL-3.0"), "o/E": _e(4, "MIT"), "o/F": _e(3, ""), "o/G": _e(2, "MIT"),
               "o/H": _e(1, "MIT")}
        c = state.add_idea(self.conn, "An older idea about C", source="scout", repo="o/C")
        self.scout(reg)
        rows = [i for i in state.list_ideas(self.conn) if i["id"] != c]
        filed = {daemon._meta(i)["repo"]: i for i in rows}
        self.assertEqual(sorted(filed), ["o/B", "o/D", "o/E", "o/F", "o/G"])
        skips = [m for m in self.events() if "o/A" in m]
        self.assertEqual(len(skips), 1, self.events())
        self.assertFalse([m for m in self.events() if "o/C" in m or "o/H" in m])
        self.assertTrue(filed["o/D"]["text"].endswith("(licence GPL-3.0: ideas-only, don't copy code)"), filed["o/D"])
        for name, i in filed.items():
            m = daemon._meta(i)
            self.assertIsNotNone(m.get("url"))
            self.assertEqual(m["url"], reg[name]["url"])
            self.assertIn("verdict", m["licence"])
        self.assertEqual(len([i for i in state.list_ideas(self.conn) if daemon._meta(i).get("repo") == "o/C"]), 1)

    def test_c11_cleanup_and_research_skip(self):
        reg = {"the-shop/mitnc": _e(3, "NOASSERTION", "block"), "z/built": _e(2, "NOASSERTION", "block"),
               "z/held": _e(1, "NOASSERTION", "block")}
        bad = state.add_idea(self.conn, "Learn from trending repo the-shop/mitnc: x", source="trending",
                             repo="the-shop/mitnc")
        built = state.add_idea(self.conn, "built one", source="trending", repo="z/built")
        state.update_idea(self.conn, built, status="built")
        held = state.add_idea(self.conn, "held one", source="trending", repo="z/held", atlas={"hold": True})
        topics = self.scout(reg)
        rows = {i["id"]: i for i in state.list_ideas(self.conn)}
        self.assertEqual(rows[bad]["status"], "dismissed")
        self.assertEqual(daemon._meta(rows[bad])["licence"]["verdict"], "block")
        self.assertEqual(rows[built]["status"], "built")
        self.assertEqual(rows[held]["status"], "new")
        self.assertEqual([m for m in self.events() if f"#{bad}" in m].__len__(), 1)
        self.assertFalse(any("mitnc" in t for t in topics), topics)

    HREG = {"the-shop/mitnc": _e(1, "NOASSERTION", "block"), "wrong-nebula/sculta": _e(1, "GPL-3.0")}

    def harvest(self, out):
        with mock.patch.object(daemon.scanner, "load", lambda: self.HREG):
            return daemon.harvest(self.conn, out, "scout")

    def test_c12_harvest_gate(self):
        self.harvest("SKILL: foo: technique from the-shop/mitnc\nIDEA: clone the-shop/mitnc\n")
        self.assertFalse((agents.shared_skills_dir() / "foo").exists())
        self.assertEqual(state.list_ideas(self.conn), [])
        ev = self.events()
        self.assertEqual(len(ev), 2)
        self.assertTrue(all("the-shop/mitnc" in m and "scout" in m for m in ev))
        self.harvest("SKILL: bar: from wrong-nebula/sculta\n")
        md = (agents.shared_skills_dir() / "bar" / "SKILL.md").read_text(encoding="utf-8")
        self.assertEqual(md.rstrip().splitlines()[-1],
                         "Licence: GPL-3.0 (ideas-only): technique only, never copy code.")
        self.harvest("SKILL: baz: plain technique\n")
        md = (agents.shared_skills_dir() / "baz" / "SKILL.md").read_text(encoding="utf-8")
        self.assertEqual(md, agents.skill_md("baz", "plain technique", "plain technique", ["scout"]))

    def test_f4_harvest_gate_catches_a_github_url_of_a_blocked_repo(self):
        """F1/F4: blocked_repo returns the owner/repo token in the text. Agents usually cite repos by URL."""
        self.assertEqual(blocked_repo("technique from https://github.com/the-shop/mitnc", self.HREG), "the-shop/mitnc")
        self.harvest("SKILL: qux: technique from https://github.com/the-shop/mitnc\n")
        self.assertFalse((agents.shared_skills_dir() / "qux").exists())


class C13Cli(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="sentinel-cli-"))
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        reg = {}
        for i, (spdx, v) in enumerate((("MIT", "ok"), ("GPL-3.0", "ideas-only"), ("NOASSERTION", "block"),
                                        ("NOASSERTION", "review"))):
            r = {**_gh_repo(i, spdx=spdx), "full_name": f"c/{v}", "name": v}
            scanner.merge(reg, r, "manual", now)
            reg[f"c/{v}"]["licence_check"] = {"verdict": v, "category": "x", "reason": "r", "source": "file",
                                              "spdx": spdx, "path": None, "checked_at": now}
        (self.home / "registry.json").write_text(json.dumps(reg))

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)

    def cli(self, *args):
        env = {**os.environ, "FACTORY_HOME": str(self.home), "PYTHONIOENCODING": "utf-8"}
        p = subprocess.run([sys.executable, "-m", "factory", *args], cwd=ROOT, env=env, capture_output=True,
                           text=True, encoding="utf-8", timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def test_c13_list_licence_block_prints_only_block(self):
        out = [l for l in self.cli("list", "--licence", "block").splitlines() if l.strip()]
        self.assertEqual(len(out), 1, out)
        self.assertIn("c/block", out[0])
        allrows = self.cli("list")
        for v in ("ok", "ideas-only", "block", "review"):
            self.assertRegex(allrows, rf"c/{v}\s.*\b{re.escape(v)}\b")

    def test_c13_report_has_verdict_column_and_html_th(self):
        self.cli("report")
        cat = (self.home / "CATALOG.md").read_text(encoding="utf-8")
        hdr = [l for l in cat.splitlines() if l.startswith("| # | Repo")]
        self.assertTrue(hdr)
        cols = [c.strip() for c in hdr[0].strip("|").split("|")]
        self.assertEqual(cols[cols.index("License") + 1], "Verdict")
        self.assertIn("| block |", cat)
        page = scanner.dashboard(json.loads((self.home / "registry.json").read_text()))
        self.assertIn("<th>License</th><th>Verdict</th>", page)
        self.assertIn(">block</td>", page)


if __name__ == "__main__":
    unittest.main()
