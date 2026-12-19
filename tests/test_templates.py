"""Tests for the stdlib template scaffolder (runs under pytest or ``python -m unittest``)."""
import json
import re
import tempfile
import unittest
from pathlib import Path

import _home  # noqa: F401  isolates FACTORY_HOME; must precede factory imports
from factory import templates as ft

EXPECTED_KINDS = {
    "web-react-vite", "api-fastapi", "api-node-ts", "mcp-ts",
    "mcp-python", "scripts-powershell", "cli-python", "desktop-electron", "firmware-esp32",
}
LEFTOVER = re.compile(r"\{\{\s*(" + "|".join(ft.PLACEHOLDERS) + r")\s*\}\}")


def _texts(root: Path):
    for path in root.rglob("*"):
        if path.is_file():
            try:
                yield path, path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue


class TemplateTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.repo = self.tmp / "repo"
        (self.repo / ".git").mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()


class ListAndRenderTests(TemplateTestCase):
    def test_lists_all_golden_path_templates(self):
        templates = {t["id"]: t for t in ft.list_templates()}
        self.assertEqual(set(templates), EXPECTED_KINDS)
        for kind, meta in templates.items():
            with self.subTest(kind=kind):
                for step in ("install", "build", "test", "run"):
                    self.assertIn(step, meta["commands"])
                tdir = meta["path"]
                for required in ("README.md", "AGENTS.md", ".gitignore", ".github/workflows/ci.yml"):
                    self.assertTrue((tdir / required).is_file(), f"{kind} is missing {required}")

    def test_render_only_touches_known_placeholders(self):
        text = "{{project_name}} {{ customer }} ${{ github.ref }} {{other}} style={{ color: 1 }}"
        out = ft.render(text, {"project_name": "app", "customer": "acme"})
        self.assertEqual(out, "app acme ${{ github.ref }} {{other}} style={{ color: 1 }}")

    def test_build_vars_slugs_and_sanitises(self):
        v = ft.build_vars("api-fastapi", {"name": "My Cool App", "customer": "ACME Corp",
                                          "description": 'Says "hi" {x} <b> $5 \\o/'},
                          self.repo / "projects" / "acme-corp" / "my-cool-app", self.repo)
        self.assertEqual(v["project_name"], "my-cool-app")
        self.assertEqual(v["project_module"], "my_cool_app")
        self.assertEqual(v["customer"], "acme-corp")
        self.assertEqual(v["description"], "Says 'hi' (x) b 5 /o/")
        self.assertEqual(v["project_path"], "projects/acme-corp/my-cool-app")
        self.assertEqual(v["workflow_file"], ".github/workflows/acme-corp-my-cool-app.yml")

    def test_module_name_must_start_with_a_letter(self):
        v = ft.build_vars("cli-python", {"name": "3d tools"}, self.tmp / "x", None)
        self.assertEqual(v["project_module"], "app_3d_tools")

    def test_pio_env_fences_git_and_finds_pio(self):
        project = self.tmp / "work" / "blinky"
        scripts = self.tmp / "appdata" / "Python" / "Python314" / "Scripts"
        scripts.mkdir(parents=True)
        (scripts / ("pio.exe" if ft.os.name == "nt" else "pio")).write_text("")
        core = self.tmp / "pio-core"
        env = ft.pio_env({"PATH": str(self.tmp / "empty"), "APPDATA": str(self.tmp / "appdata"),
                          "PLATFORMIO_CORE_DIR": str(core), "GIT_CEILING_DIRECTORIES": "kept"}, project)
        fences = env["GIT_CEILING_DIRECTORIES"].split(ft.os.pathsep)
        self.assertEqual(fences, [str(project.resolve().parent), str(core / "packages"), "kept"])
        if ft.os.name == "nt":  # a per-user pip install is found even though PATH does not have it
            self.assertEqual(env["PATH"].split(ft.os.pathsep)[0], str(scripts))

    def test_unknown_template(self):
        with self.assertRaises(ft.TemplateError):
            ft.scaffold("nope", self.tmp / "x", {"name": "x"})


class ScaffoldTests(TemplateTestCase):
    def test_every_template_renders_completely_in_repo(self):
        for kind in sorted(EXPECTED_KINDS):
            with self.subTest(kind=kind):
                dest = self.repo / "projects" / "acme" / f"demo-{kind}"
                project = ft.scaffold(kind, dest, {"name": f"demo-{kind}", "customer": "acme"})
                self.assertEqual(project, dest.resolve())
                self.assertFalse((project / "template.toml").exists())
                self.assertFalse((project / ".github").exists(), "CI must go to the repo root")
                for path, text in _texts(project):
                    self.assertIsNone(LEFTOVER.search(text), f"unrendered placeholder in {path}")
                    self.assertNotIn("{{", path.name)

                wf = self.repo / ".github" / "workflows" / f"acme-demo-{kind}.yml"
                self.assertTrue(wf.is_file())
                wf_text = wf.read_text(encoding="utf-8")
                self.assertIsNone(LEFTOVER.search(wf_text))
                self.assertIn(f'"projects/acme/demo-{kind}/**"', wf_text)
                self.assertIn(f'".github/workflows/acme-demo-{kind}.yml"', wf_text)
                self.assertIn(f'working-directory: "projects/acme/demo-{kind}"', wf_text)
                self.assertIn("${{ github.workflow }}", wf_text)

                record = json.loads((project / ".factory" / "project.json").read_text(encoding="utf-8"))
                self.assertEqual(record["template"], kind)
                self.assertEqual(record["vars"]["project_path"], f"projects/acme/demo-{kind}")
                self.assertIn("test", record["commands"])

    def test_placeholders_in_paths(self):
        project = ft.scaffold("api-fastapi", self.repo / "p" / "billing-api",
                              {"name": "billing-api", "customer": "acme"})
        self.assertTrue((project / "src" / "billing_api" / "main.py").is_file())
        self.assertIn('name = "billing-api"', (project / "pyproject.toml").read_text(encoding="utf-8"))

    def test_standalone_writes_workflow_inside_project(self):
        project = ft.scaffold("mcp-ts", self.repo / "projects" / "x" / "tools",
                              {"name": "tools", "customer": "x"}, standalone=True)
        wf = project / ".github" / "workflows" / "ci.yml"
        self.assertTrue(wf.is_file())
        self.assertIn('working-directory: "."', wf.read_text(encoding="utf-8"))
        self.assertFalse((self.repo / ".github").exists())

    def test_no_enclosing_repo_is_standalone(self):
        plain = self.tmp / "plain" / "svc"
        if ft.find_repo_root(self.tmp) is not None:
            self.skipTest("temp dir is inside a git repository on this machine")
        project = ft.scaffold("api-node-ts", plain, {"name": "svc"}, repo_root=None)
        self.assertTrue((project / ".github" / "workflows" / "ci.yml").is_file())

    def test_refuses_non_empty_destination_and_existing_workflow(self):
        dest = self.repo / "projects" / "acme" / "app"
        ft.scaffold("cli-python", dest, {"name": "app", "customer": "acme"})
        with self.assertRaises(ft.TemplateError):
            ft.scaffold("cli-python", dest, {"name": "app", "customer": "acme"})
        other = self.repo / "elsewhere" / "app"
        with self.assertRaisesRegex(ft.TemplateError, "workflow"):
            ft.scaffold("cli-python", other, {"name": "app", "customer": "acme"})
        ft.scaffold("cli-python", dest, {"name": "app", "customer": "acme"}, force=True)

    def test_dest_outside_repo_root_is_rejected(self):
        with self.assertRaises(ft.TemplateError):
            ft.scaffold("cli-python", self.tmp / "outside", {"name": "x"}, repo_root=self.repo)

    def test_cli_new(self):
        dest = self.repo / "projects" / "acme" / "ops"
        rc = ft.main(["new", "scripts-powershell", str(dest), "--name", "ops",
                      "--customer", "acme", "--repo-root", str(self.repo)])
        self.assertEqual(rc, 0)
        self.assertTrue((dest / "build.ps1").is_file())
        self.assertTrue((self.repo / ".github" / "workflows" / "acme-ops.yml").is_file())
        self.assertEqual(ft.main(["new", "missing-kind", str(self.tmp / "m"), "--name", "m"]), 2)


if __name__ == "__main__":
    unittest.main()
