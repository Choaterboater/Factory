import contextlib, io, json, os, sqlite3, tempfile, unittest
from pathlib import Path
from unittest import mock

import _home  # noqa: F401  isolates FACTORY_HOME; must precede factory imports
from factory import crm

WRITES = {("issue", "create"), ("issue", "edit"), ("issue", "close"), ("issue", "reopen"),
          ("label", "create"), ("project", "item-add")}


class FakeGh:
    """In-memory stand-in for the gh CLI covering the calls factory_crm makes."""

    def __init__(self):
        self.issues, self.labels, self.calls, self.project_items = {}, {"bug"}, [], []
        self.clock = 0

    def tick(self):
        self.clock += 1
        return f"2026-12-09T00:00:{self.clock:02d}Z"

    def writes(self):
        return [a for a, _ in self.calls if tuple(a[:2]) in WRITES]

    def view(self, i, fields):
        full = {"number": i["number"], "title": i["title"], "body": i["body"], "state": i["state"],
                "labels": [{"name": l} for l in i["labels"]], "updatedAt": i["updatedAt"],
                "url": f"https://github.com/o/r/issues/{i['number']}", "comments": i["comments"]}
        return {f: full[f] for f in fields.split(",")}

    def comment(self, n, body, login="alice"):
        i = self.issues[n]
        i["comments"].append({"id": f"IC_{n}_{len(i['comments'])}", "author": {"login": login}, "body": body,
                              "createdAt": "2026-12-09T01:00:00Z"})
        i["updatedAt"] = self.tick()

    def __call__(self, args, input=None):
        self.calls.append((list(args), input))
        group, cmd, rest = args[0], args[1], args[2:]
        pos, opts, k = [], {}, 0
        while k < len(rest):
            if rest[k] == "--force":
                k += 1
            elif rest[k].startswith("--"):
                opts.setdefault(rest[k], []).append(rest[k + 1]); k += 2
            else:
                pos.append(rest[k]); k += 1
        one = lambda f: opts[f][0]
        if (group, cmd) == ("label", "list"):
            return json.dumps([{"name": l} for l in sorted(self.labels)])
        if (group, cmd) == ("label", "create"):
            self.labels.add(pos[0]); return ""
        if (group, cmd) == ("project", "item-add"):
            self.project_items.append((pos[0], one("--owner"), one("--url"))); return ""
        if (group, cmd) == ("issue", "list"):
            label = one("--label")
            return json.dumps([self.view(i, one("--json")) for i in sorted(self.issues.values(), key=lambda i: -i["number"])
                               if label in i["labels"]])
        if (group, cmd) == ("issue", "create"):
            missing = [l for l in opts.get("--label", []) if l not in self.labels]
            if missing:
                raise crm.GhError(f"could not add label: {missing[0]!r} not found")
            n = len(self.issues) + 1
            self.issues[n] = {"number": n, "title": one("--title"), "body": input, "state": "OPEN",
                              "labels": list(opts.get("--label", [])), "comments": [], "updatedAt": self.tick()}
            return f"https://github.com/o/r/issues/{n}\n"
        n = int(pos[0])
        if n not in self.issues:
            raise crm.GhError(f"issue {n} not found")
        i = self.issues[n]
        if (group, cmd) == ("issue", "view"):
            return json.dumps(self.view(i, one("--json")))
        if (group, cmd) == ("issue", "edit"):
            if "--title" in opts:
                i["title"] = one("--title")
            if "--body-file" in opts:
                i["body"] = input
            for l in opts.get("--add-label", [""])[0].split(","):
                if l and l not in i["labels"]:
                    if l not in self.labels:
                        raise crm.GhError(f"label {l} not found")
                    i["labels"].append(l)
            for l in opts.get("--remove-label", [""])[0].split(","):
                if l in i["labels"]:
                    i["labels"].remove(l)
        elif (group, cmd) in (("issue", "close"), ("issue", "reopen")):
            i["state"] = "CLOSED" if cmd == "close" else "OPEN"
        else:
            raise AssertionError(f"unexpected gh call {args}")
        i["updatedAt"] = self.tick()
        return ""


class CRMTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "factory.db"
        self.conn = crm.connect(self.db)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def seed(self):
        c = crm.add_customer(self.conn, "Acme Corp", company="Acme", email="ops@acme.test", phone="555-0100",
                             tags="web, Priority", hourly_rate_cents=12000)
        p = crm.add_project(self.conn, "acme-corp", "Marketing Site", "web-react-vite")
        r = crm.add_request(self.conn, "acme-corp", "Add pricing page", body="Three tiers", project="marketing-site")
        return c, p, r


class SchemaTest(CRMTestBase):
    def test_migrations_are_idempotent_and_leave_other_tables_alone(self):
        self.conn.execute("CREATE TABLE tasks (id INTEGER PRIMARY KEY, title TEXT)")
        self.conn.execute("INSERT INTO tasks (title) VALUES ('keep me')")
        self.conn.commit()
        self.assertEqual(crm.migrate(self.conn), [])
        self.conn.close()
        self.conn = crm.connect(self.db)
        tables = {r[0] for r in self.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertTrue({"crm_customers", "crm_contacts", "crm_projects", "crm_requests", "crm_activity",
                         "crm_time_entries", "crm_invoices", "crm_invoice_lines", "crm_settings"} <= tables)
        self.assertEqual({t for t in tables if not t.startswith(("crm_", "sqlite_"))}, {"tasks"})
        self.assertEqual(self.conn.execute("SELECT count(*) FROM crm_schema_migrations").fetchone()[0], len(crm.MIGRATIONS))
        self.assertEqual(self.conn.execute("SELECT title FROM tasks").fetchone()[0], "keep me")

    def test_default_db_lives_in_factory_home(self):
        with mock.patch.dict(os.environ, {"FACTORY_HOME": self.tmp.name}):
            self.assertEqual(crm.default_db_path(), Path(self.tmp.name) / "factory.db")

    def test_parsers(self):
        self.assertEqual([crm.parse_minutes(v) for v in ("90", "1h30m", "1.5h", "1:30", "45m", "2h", 30)],
                         [90, 90, 90, 90, 45, 120, 30])
        for bad in ("", "abc", "0", "h"):
            with self.assertRaises(crm.CRMError):
                crm.parse_minutes(bad)
        self.assertEqual([crm.parse_money(v) for v in ("120", "$1,200.5", "0.05", 3)], [12000, 120050, 5, 300])
        self.assertEqual(crm.slugify("Acme Corp, Inc."), "acme-corp-inc")
        self.assertEqual(crm.slugify("2024"), "n2024")


class RecordsTest(CRMTestBase):
    def test_customer_lifecycle(self):
        c, _, _ = self.seed()
        self.assertEqual((c["slug"], c["status"], c["tags"]), ("acme-corp", "lead", ["web", "priority"]))
        with self.assertRaises(crm.CRMError):
            crm.add_customer(self.conn, "ACME corp")  # same slug
        with self.assertRaises(crm.CRMError):
            crm.add_customer(self.conn, "X", status="vip")
        self.assertEqual(crm.get_customer(self.conn, "acme-corp")["id"], crm.get_customer(self.conn, "Acme Corp")["id"])
        crm.add_customer(self.conn, "Beta", status="active", tags=["api"])
        self.assertEqual([x["slug"] for x in crm.list_customers(self.conn, status="active")], ["beta"])
        self.assertEqual([x["slug"] for x in crm.list_customers(self.conn, tag="priority")], ["acme-corp"])
        u = crm.update_customer(self.conn, "acme-corp", status="active", tags="web")
        self.assertEqual((u["status"], u["tags"]), ("active", ["web"]))
        self.assertIn("lead -> active", crm.list_activity(self.conn, "acme-corp", kind="status")[0]["body"])
        with self.assertRaises(crm.CRMError):
            crm.update_customer(self.conn, "acme-corp", slug="other")
        with self.assertRaises(crm.NotFound):
            crm.get_customer(self.conn, "nobody")
        crm.add_contact(self.conn, "acme-corp", "Jane", role="CTO", email="jane@acme.test")
        self.assertEqual([k["name"] for k in crm.list_contacts(self.conn, "acme-corp")], ["Jane"])

    def test_projects_and_requests(self):
        c, p, r = self.seed()
        self.assertEqual((p["slug"], p["repo_path"], p["status"]), ("marketing-site", "projects/acme-corp/marketing-site", "planned"))
        with self.assertRaises(crm.CRMError):
            crm.add_project(self.conn, "acme-corp", "Thing", "cobol-mainframe")
        other = crm.add_customer(self.conn, "Other")
        crm.add_project(self.conn, other["id"], "Marketing Site", "api-fastapi")
        with self.assertRaises(crm.CRMError):
            crm.get_project(self.conn, "marketing-site")  # ambiguous across customers
        self.assertEqual(crm.get_project(self.conn, "other/marketing-site")["kind"], "api-fastapi")
        with self.assertRaises(crm.CRMError):
            crm.add_request(self.conn, "acme-corp", "x", project="other/marketing-site")
        self.assertEqual((r["status"], r["project_slug"], r["task_id"]), ("new", "marketing-site", None))
        r2 = crm.link_task(self.conn, r["id"], 42, author="atlas")
        self.assertEqual((r2["status"], r2["task_id"]), ("planned", 42))
        self.assertEqual(crm.get_request(self.conn, r["uid"])["id"], r["id"])
        crm.set_request_status(self.conn, r["id"], "delivered")
        self.assertEqual(crm.list_requests(self.conn, customer="acme-corp", status="new"), [])
        self.assertEqual(len(crm.list_requests(self.conn, status="delivered")), 1)
        crm.add_note(self.conn, "acme-corp", "Call went well", author="ledger", request=r["id"])
        kinds = [a["kind"] for a in crm.list_activity(self.conn, "acme-corp")]
        self.assertEqual(kinds[0], "note")
        self.assertTrue({"created", "project", "request", "task", "status"} <= set(kinds))
        s = crm.customer_summary(self.conn, "acme-corp")
        self.assertEqual((len(s["projects"]), len(s["requests"]), s["open_requests"]), (1, 1, []))

    def test_time_and_invoices(self):
        c, p, r = self.seed()
        t1 = crm.log_time(self.conn, "acme-corp/marketing-site", "1h30m", actor="Forge", description="pricing page")
        t2 = crm.log_time(self.conn, p["id"], 30, request=r["id"], work_date="2026-12-01")
        self.assertEqual((t1["actor_kind"], t2["actor_kind"], t1["minutes"]), ("agent", "human", 90))
        crm.log_time(self.conn, p["id"], 60, rate_cents=6000)
        inv = crm.create_invoice(self.conn, "acme-corp", items=[("Hosting setup", 25000)], tax_percent=10)
        # 90m and 30m at $120/h = 180 + 60, 60m at own $60/h = 60, plus 250 fixed -> 550, +10% tax
        self.assertEqual([l["amount_cents"] for l in inv["lines"]], [6000, 18000, 6000, 25000])
        self.assertEqual((inv["subtotal_cents"], inv["tax_cents"], inv["total_cents"]), (55000, 5500, 60500))
        self.assertTrue(inv["number"].startswith("INV-") and inv["number"].endswith("-0001"))
        self.assertEqual(crm.list_time(self.conn, customer="acme-corp", unbilled=True), [])
        with self.assertRaises(crm.CRMError):
            crm.create_invoice(self.conn, "acme-corp")  # everything already billed
        md = crm.render_invoice(self.conn, inv["number"])
        self.assertIn(f"# Invoice {inv['number']}", md)
        self.assertIn("| 4 | Hosting setup | 1 | $250.00 | $250.00 |", md)
        self.assertIn("**Total:** $605.00", md)
        sent = crm.set_invoice_status(self.conn, inv["id"], "sent")
        self.assertTrue(sent["sent_at"])
        self.assertEqual(crm.customer_summary(self.conn, "acme-corp")["outstanding_cents"], 60500)
        with self.assertRaises(crm.CRMError):
            crm.delete_invoice(self.conn, inv["id"])
        paid = crm.set_invoice_status(self.conn, inv["id"], "paid")
        self.assertTrue(paid["paid_at"])
        with self.assertRaises(crm.CRMError):
            crm.set_invoice_status(self.conn, inv["id"], "draft")
        crm.log_time(self.conn, p["id"], 15)
        draft = crm.create_invoice(self.conn, "acme-corp")
        self.assertTrue(draft["number"].endswith("-0002"))
        crm.delete_invoice(self.conn, draft["number"])
        self.assertEqual(len(crm.list_time(self.conn, customer="acme-corp", unbilled=True)), 1)


class SyncTest(CRMTestBase):
    def sync(self, gh, **kw):
        return crm.sync_github(self.conn, repo="o/r", runner=gh, **kw)

    def test_push_is_idempotent_and_private_fields_stay_local(self):
        _, _, r = self.seed()
        gh = FakeGh()
        rep = self.sync(gh, gh_project="o/7")
        self.assertEqual((rep["created"], rep["updated"]), (2, 0))
        cust = crm.get_customer(self.conn, "acme-corp")
        req = crm.get_request(self.conn, r["id"])
        ci, ri = gh.issues[cust["github_issue"]], gh.issues[req["github_issue"]]
        self.assertEqual(ci["title"], "[customer] Acme Corp")
        self.assertEqual(set(ci["labels"]), {"crm", "crm:customer", "customer:acme-corp", "status:lead"})
        self.assertEqual(set(ri["labels"]), {"crm", "crm:request", "customer:acme-corp", "status:new"})
        self.assertIn(f"(#{cust['github_issue']})", ri["body"])
        self.assertIn("<!-- factory-crm:customer:acme-corp -->", ci["body"])
        self.assertNotIn("ops@acme.test", ci["body"])
        self.assertNotIn("555-0100", ci["body"])
        self.assertEqual(len(gh.project_items), 2)
        self.assertTrue({"crm", "status:lead", "customer:acme-corp"} <= gh.labels)

        gh.calls.clear()
        rep = self.sync(gh)
        self.assertEqual(gh.writes(), [])
        self.assertEqual((rep["created"], rep["updated"], rep["unchanged"]), (0, 0, 2))
        gh.calls.clear()
        self.sync(gh)
        self.assertEqual([a[:2] for a, _ in gh.calls], [["issue", "list"], ["label", "list"]])

        self.sync(gh, include_private=True)
        self.assertIn("ops@acme.test", gh.issues[cust["github_issue"]]["body"])

    def test_local_changes_push_and_remote_changes_pull(self):
        _, _, r = self.seed()
        gh = FakeGh()
        self.sync(gh)
        n = crm.get_request(self.conn, r["id"])["github_issue"]
        crm.set_request_status(self.conn, r["id"], "delivered")
        self.sync(gh)
        self.assertEqual(gh.issues[n]["state"], "CLOSED")
        self.assertIn("status:delivered", gh.issues[n]["labels"])
        self.assertNotIn("status:new", gh.issues[n]["labels"])

        gh(["issue", "reopen", str(n)])
        gh.comment(n, "Can we also add a FAQ?")
        rep = self.sync(gh)
        self.assertEqual((rep["pulled"], rep["comments"]), (1, 1))
        self.assertEqual(crm.get_request(self.conn, r["id"])["status"], "in_progress")
        acts = crm.list_activity(self.conn, "acme-corp", kind="comment")
        self.assertEqual((acts[0]["body"], acts[0]["author"], acts[0]["request_id"]), ("Can we also add a FAQ?", "github:alice", r["id"]))
        self.assertIn("status:in_progress", gh.issues[n]["labels"])

        c = crm.get_customer(self.conn, "acme-corp")["github_issue"]
        gh.labels.add("status:active")
        gh(["issue", "edit", str(c), "--add-label", "status:active", "--remove-label", "status:lead"])
        rep = self.sync(gh)
        self.assertEqual(crm.get_customer(self.conn, "acme-corp")["status"], "active")
        self.assertEqual(rep["comments"], 0)
        gh.calls.clear()
        self.assertEqual(self.sync(gh)["updated"], 0)
        self.assertEqual(gh.writes(), [])

    def test_dry_run_writes_nothing(self):
        self.seed()
        gh = FakeGh()
        rep = self.sync(gh, dry_run=True)
        self.assertEqual(rep["created"], 2)
        self.assertEqual(gh.writes(), [])
        self.assertIsNone(crm.get_customer(self.conn, "acme-corp")["github_issue"])
        self.sync(gh)
        crm.update_customer(self.conn, "acme-corp", status="done")
        before = [dict(x) for x in self.conn.execute("SELECT * FROM crm_customers")]
        gh.calls.clear()
        rep = self.sync(gh, dry_run=True)
        self.assertEqual(rep["updated"], 1)
        self.assertEqual(gh.writes(), [])
        self.assertEqual([dict(x) for x in self.conn.execute("SELECT * FROM crm_customers")], before)

    def test_adopts_existing_issue_when_number_was_lost(self):
        self.seed()
        gh = FakeGh()
        self.sync(gh)
        self.conn.execute("UPDATE crm_customers SET github_issue = NULL")
        self.conn.commit()
        rep = self.sync(gh)
        self.assertEqual(rep["created"], 0)
        self.assertEqual(len(gh.issues), 2)
        self.assertEqual(crm.get_customer(self.conn, "acme-corp")["github_issue"], 1)

    def test_bad_project_setting(self):
        with self.assertRaises(crm.CRMError):
            self.sync(FakeGh(), gh_project="not-a-project")


class CLITest(CRMTestBase):
    def cli(self, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            code = crm.main(["--db", str(self.db), *args])
        return code, buf.getvalue()

    def test_cli_flow(self):
        self.assertEqual(self.cli("customer", "add", "Demo Customer", "--tag", "demo", "--rate", "100")[0], 0)
        self.assertIn("demo-customer", self.cli("customer", "list")[1])
        self.assertIn("projects/demo-customer/site", self.cli("project", "add", "demo-customer", "Site", "--kind", "web-react-vite")[1])
        self.assertIn("demo-customer", self.cli("project", "list")[1])
        self.assertEqual(self.cli("request", "add", "demo-customer", "Landing page", "--project", "site")[0], 0)
        self.assertIn("Landing page", self.cli("request", "list")[1])
        self.assertIn("logged 45 min (Forge, agent)", self.cli("time", "log", "demo-customer/site", "45m", "--actor", "Forge")[1])
        code, out = self.cli("invoice", "create", "demo-customer", "--item", "Domain=12.50")
        self.assertEqual((code, out.split(":")[1].strip()), (0, "$87.50"))
        number = out.split()[1].rstrip(":")
        self.assertIn("**Total:** $87.50", self.cli("invoice", "show", number)[1])
        code, out = self.cli("--json", "customer", "show", "demo-customer")
        self.assertEqual(json.loads(out)["unbilled_minutes"], 0)
        code, out = self.cli("project", "add", "demo-customer", "X", "--kind", "nope")
        self.assertEqual(code, 1)
        self.assertIn("invalid project kind", out)
        with mock.patch.object(crm, "gh_runner", FakeGh()):
            code, out = self.cli("sync", "--dry-run", "--repo", "o/r")
        self.assertEqual(code, 0)
        self.assertIn("[dry-run] customer demo-customer: create issue", out)


if __name__ == "__main__":
    unittest.main()
