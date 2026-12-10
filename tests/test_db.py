import tempfile, unittest
from pathlib import Path
from unittest import mock

import _home  # noqa: F401  isolates FACTORY_HOME; must precede factory imports
from factory import db
from factory.engines import EngineResult


class DbTest(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")

    def test_migrations_apply_once_and_extend(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "f.db"
            conn = db.connect(path)
            first = [r[0] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY 1")]
            self.assertEqual(first, sorted(db.MIGRATIONS))  # core (1) plus layer C runtime state (200)
            conn.close()
            with mock.patch.dict(db.MIGRATIONS, {}):
                db.MIGRATIONS.update({1: ("core: agents, tasks, runs", "")})
                db.register_migration(100, "crm: customers", "CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT);")
                conn = db.connect(path)  # only the new migration runs
                self.assertEqual([r[0] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY 1")], sorted({*first, 100}))
                conn.execute("INSERT INTO customers (name) VALUES ('acme')")
                with self.assertRaises(ValueError):
                    db.register_migration(100, "something else", "")
                conn.close()

    def test_task_run_lifecycle_and_billing(self):
        db.upsert_agent(self.conn, "forge", "Forge", role="web", budget_usd_month=1.0, specialties=["react"])
        tid = db.create_task(self.conn, "todo app", "build it", agent="forge", meta={"k": 1})
        db.update_task(self.conn, tid, status="running")
        self.assertEqual(db.list_tasks(self.conn, status="running")[0]["id"], tid)
        rid = db.start_run(self.conn, "claude", agent="forge", model="opus", prompt="p", task_id=tid, cwd=Path("."))
        run = db.finish_run(self.conn, rid, EngineResult("claude", "opus", 0, "ok!", 1.5, {"t": 1}, 0.6))
        self.assertEqual((run["status"], run["output"], run["usage"], run["cost_usd"]), ("ok", "ok!", '{"t": 1}', 0.6))
        self.assertFalse(db.over_budget(self.conn, "forge"))
        db.finish_run(self.conn, db.start_run(self.conn, "claude", agent="forge"),
                      {"exit_code": 1, "output": "", "cost_usd": 0.5})
        self.assertAlmostEqual(db.get_agent(self.conn, "forge")["spent_usd_month"], 1.1)
        self.assertTrue(db.over_budget(self.conn, "forge"))
        self.assertEqual([r["status"] for r in db.list_runs(self.conn, agent="forge")], ["failed", "ok"])
        with self.assertRaises(ValueError):
            db.update_task(self.conn, tid, status="bogus")

    def test_spend_resets_each_month(self):
        db.upsert_agent(self.conn, "a", budget_usd_month=1.0)
        self.conn.execute("UPDATE agents SET spent_usd_month = 5, budget_month = '2000-01' WHERE name = 'a'")
        self.assertFalse(db.over_budget(self.conn, "a"))
        db.add_spend(self.conn, "a", 0.25)
        self.assertEqual(db.get_agent(self.conn, "a")["spent_usd_month"], 0.25)

    def test_rename_cascades_to_tasks_runs_and_org_chart(self):
        db.upsert_agent(self.conn, "atlas")
        db.upsert_agent(self.conn, "forge", reports_to="atlas")
        tid = db.create_task(self.conn, "t", agent="atlas")
        db.start_run(self.conn, "fake", agent="atlas", task_id=tid)
        db.rename_agent(self.conn, "atlas", "boss", "Boss")
        self.assertEqual(db.get_task(self.conn, tid)["agent"], "boss")
        self.assertEqual(db.list_runs(self.conn)[0]["agent"], "boss")
        self.assertEqual(db.get_agent(self.conn, "forge")["reports_to"], "boss")
        self.assertEqual(db.get_agent(self.conn, "boss")["display_name"], "Boss")

    def test_status_and_upsert_keeps_runtime_columns(self):
        db.upsert_agent(self.conn, "a", "A", role="r")
        db.set_agent_status(self.conn, "a", "working", "busy")
        db.upsert_agent(self.conn, "a", "A2", role="r2")
        row = db.get_agent(self.conn, "a")
        self.assertEqual((row["status"], row["status_detail"], row["display_name"], row["role"]),
                         ("working", "busy", "A2", "r2"))
        self.assertIsNotNone(row["last_heartbeat"])
        with self.assertRaises(ValueError):
            db.set_agent_status(self.conn, "a", "sleeping")


if __name__ == "__main__":
    unittest.main()
