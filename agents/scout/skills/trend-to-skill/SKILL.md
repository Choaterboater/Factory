---
name: trend-to-skill
description: Turn a trending repo into a reusable skill or template for a specialist.
tags: [research, trending repos, github, skills]
---

1. `factory scan --topics ai-agent,mcp,reverse-engineering` then `factory report`; read CATALOG.md.
2. `factory build --run --max 5` on promising repos to confirm they build.
3. Write agents/<specialist>/skills/<skill>/SKILL.md with frontmatter (name, description) and concrete steps; note the source repo URL.
