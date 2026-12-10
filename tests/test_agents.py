import tempfile, tomllib, unittest
from pathlib import Path

import _home  # noqa: F401  isolates FACTORY_HOME; must precede factory imports
from factory import agents, db
from factory.roster import ROSTER


class AgentsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "agents"
        agents.seed(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_seed_writes_full_roster(self):
        roster = agents.list_agents(self.root)
        self.assertEqual({a.slug for a in roster}, {r["slug"] for r in ROSTER})
        self.assertEqual(len(roster), len(ROSTER))
        for a in roster:
            for f in ("AGENT.md", "MEMORY.md", "agent.toml", "icon.svg"):
                self.assertTrue((a.path / f).exists(), f"{a.slug}/{f}")
            self.assertTrue(a.skills, a.slug)
            self.assertEqual((a.engine, a.model), ("claude", "opus"))
        self.assertEqual(agents.seed(self.root), [])  # idempotent

    def test_pipeline_roles_map_to_agents(self):
        """PR #1's pipeline.json roles are owned by named agents."""
        expect = {"researcher": "scout", "reverse-engineer": "lens", "planner": "atlas", "tester": "sentinel",
                  "reviewer": "sentinel", "security": "sentinel", "fixer": "patch", "shipper": "herald"}
        for role, slug in expect.items():
            self.assertEqual(agents.agent_for_role(role, self.root).slug, slug, role)
        self.assertEqual(agents.find_best_agent("a react dashboard web app", "builder", self.root).slug, "forge")
        self.assertEqual(agents.find_best_agent("fastapi rest api", "builder", self.root).slug, "bolt")
        with self.assertRaises(KeyError):
            agents.agent_for_role("juggler", self.root)
        sentinel = agents.find_agent("sentinel", self.root)
        verdict = next(s for s in sentinel.skills if s.name == "test-verdict")
        self.assertIn("exactly PASS or exactly FAIL", verdict.body)

    def test_find_by_slug_or_display_name(self):
        self.assertEqual(agents.find_agent("Forge", self.root).slug, "forge")
        self.assertEqual(agents.find_agent("ledger", self.root).name, "Ledger")
        with self.assertRaises(KeyError):
            agents.find_agent("nobody", self.root)

    def test_build_prompt_sections_and_skill_relevance(self):
        relay = agents.find_agent("relay", self.root)
        agents.append_memory(relay, "Always pin the MCP SDK version.", section="Pinned")
        agents.append_memory(relay, "stdio transport is simplest for local tools.")
        relay = agents.load_agent("relay", self.root)
        p = agents.build_prompt(relay, "build an mcp server for jira", "customer acme",
                                agents.list_agents(self.root), "acme/jira-mcp")
        order = [p.index(h) for h in ("# Persona", "# Memory", "# Skills", "# Team", "# Project", "# Task",
                                      "# Context", "## Reflection")]
        self.assertEqual(order, sorted(order))
        self.assertIn("full access", p)
        self.assertIn("## Skill: mcp-server", p)
        self.assertIn("Always pin the MCP SDK version.", p)
        self.assertIn("- Forge (forge)", p)
        self.assertNotIn("- Relay (relay)", p)

    def test_relevant_skills_prefers_overlap_and_always(self):
        a = agents.find_agent("bolt", self.root)
        sk = a.path / "skills"
        (sk / "graphql").mkdir()
        (sk / "graphql" / "SKILL.md").write_text("---\nname: graphql\ndescription: GraphQL schema design\n---\nbody", encoding="utf-8")
        (sk / "house").mkdir()
        (sk / "house" / "SKILL.md").write_text("---\nname: house-style\ndescription: x\nalways: true\n---\nrules", encoding="utf-8")
        a = agents.load_agent("bolt", self.root)
        names = [s.name for s in agents.relevant_skills(a, "add a graphql endpoint")]
        self.assertEqual(names, ["house-style", "graphql"])

    def test_top_memory_keeps_pinned_and_newest(self):
        a = agents.find_agent("shell", self.root)
        agents.append_memory(a, "pinned fact", section="Pinned")
        for i in range(200):
            agents.append_memory(a, f"lesson number {i} " + "x" * 40)
        mem = agents.top_memory(a, limit=600)
        self.assertTrue(mem.startswith("- ") and "pinned fact" in mem.splitlines()[0])
        self.assertIn("lesson number 199", mem)
        self.assertNotIn("lesson number 0 ", mem)
        self.assertLessEqual(len(mem), 600)

    def test_new_and_rename(self):
        conn = db.connect(":memory:")
        agents.sync_db(conn, self.root)
        tid = db.create_task(conn, "t", agent="atlas")
        n = agents.new_agent("Pixel", "Designer", ["ui", "figma"], root=self.root)
        self.assertEqual(tomllib.loads((n.path / "agent.toml").read_text())["icon"]["emblem"], "window")
        with self.assertRaises(FileExistsError):
            agents.new_agent("Pixel", "Designer", root=self.root)
        r = agents.rename_agent("Atlas", "Maestro", root=self.root, conn=conn)
        self.assertEqual((r.slug, r.name), ("maestro", "Maestro"))
        self.assertFalse((self.root / "atlas").exists())
        self.assertIn("# Maestro", r.persona)
        self.assertIn("Maestro", (r.path / "icon.svg").read_text(encoding="utf-8"))
        self.assertEqual(agents.load_agent("forge", self.root).reports_to, "maestro")
        self.assertEqual(db.get_task(conn, tid)["agent"], "maestro")
        self.assertEqual(db.get_agent(conn, "forge")["reports_to"], "maestro")

    def test_frontmatter(self):
        meta, body = agents.parse_frontmatter("---\nname: x\ntags: [a, b]\nalways: true\n---\nhello")
        self.assertEqual((meta, body), ({"name": "x", "tags": ["a", "b"], "always": True}, "hello"))
        self.assertEqual(agents.parse_frontmatter("no fm"), ({}, "no fm"))


if __name__ == "__main__":
    unittest.main()
