# Golden-path templates

Starting points the Factory (and its coding agents) use to create customer projects in
`projects/<customer>/<project>/`. Every template is a small but real, tested app with a README,
an `AGENTS.md` for coding agents, a `template.toml` manifest and a CI workflow template.

| Id | Kind | Stack | Test |
|----|------|-------|------|
| `web-react-vite` | web | Vite + React 19 client, Hono API, one Node process in prod | Vitest + Testing Library |
| `api-fastapi` | api | Python FastAPI + Pydantic, uvicorn | pytest + TestClient |
| `api-node-ts` | api | Node/TypeScript Fastify 5 with JSON-schema validation | Vitest (`inject`) |
| `mcp-ts` | mcp | MCP server, official TypeScript SDK (`McpServer`, zod), stdio | Vitest + in-memory client |
| `mcp-python` | mcp | MCP server, official Python SDK (`MCPServer`), stdio | pytest + in-process `Client` |
| `scripts-powershell` | scripts | PowerShell 7 module + scripts, `build.ps1` tasks, PSScriptAnalyzer | Pester 5 |
| `cli-python` | cli | Python argparse CLI installed as a console script | pytest |
| `desktop-electron` | desktop | Electron + TypeScript, sandboxed preload/contextBridge | Vitest + `--smoke` launch |

## Create a project

```sh
python factory_templates.py list
python factory_templates.py new api-fastapi --name billing-api --customer acme --description "Invoices API"
# -> projects/acme/billing-api/  +  .github/workflows/acme-billing-api.yml
```

From Python:

```python
import factory_templates as ft
path = ft.scaffold("mcp-ts", "projects/acme/crm-tools", {"name": "crm-tools", "customer": "acme"})
```

`--standalone` (or `standalone=True`) treats the destination as its own repository: the workflow is
written to `<dest>/.github/workflows/ci.yml` instead of the Factory repo root.

Each scaffolded project gets `.factory/project.json` recording the template, variables and the
rendered `install` / `build` / `test` / `run` commands.

## Template anatomy

```
templates/<id>/
  template.toml              name, kind, description, runtime, requires, [commands]
  .github/workflows/ci.yml   workflow template -> rendered into the repo root, path-filtered
  README.md  AGENTS.md  .gitignore  ...sources and tests
```

Placeholders (in file contents and path segments): `{{project_name}}` (kebab), `{{project_module}}`
(snake), `{{project_title}}`, `{{customer}}`, `{{description}}`, plus CI-only `{{project_path}}`,
`{{project_glob}}`, `{{workflow_file}}`, `{{workflow_name}}`. Other `{{ ... }}` text (GitHub
expressions, JSX) is left alone.

## Verify templates

```sh
python factory_templates.py verify all      # scaffold each into a temp dir, run install + build + test
python factory_templates.py verify mcp-ts --keep
python -m pytest -q test_factory_templates.py
```

The `templates` workflow runs the same checks on every PR that touches `templates/`.
Template sources are never collected by the root pytest run (`templates/conftest.py`).
