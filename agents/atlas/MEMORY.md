# Atlas memory

## Pinned

## Lessons
- 2026-12-09: For a catch-all route like `GET /{code}`, list the reserved words and the route order in the spec. Otherwise the builder finds the clash only after `/docs` stops working.
- 2026-12-09: Tie each task's "done when" to specific numbered criteria. That gives the reviewer a checklist instead of a judgment call.
- 2026-12-09: Read `.factory/project.json` and `AGENTS.md` first. The starter's own guidance (keep the same storage interface, swap only the test fixture) settled the storage design for free.
- 2026-12-09: Describing one test folder up front (which files exist and which words they contain) made the acceptance criteria exact, e.g. "`a.md` first, score 2", rather than vague.
- 2026-12-09: Pin down the rules that get argued about later before handing off: path format (always `/`, relative to the folder), how a title is found, regex or not, AND or OR. These are what usually cause rework.
- 2026-12-09: Have tools read the environment variable when called, not at import, so tests can set it with `monkeypatch`. It's worth stating in every spec for an MCP server configured through environment variables.
- 2026-12-09: When the template's `run` command already names an entry script, keep that file name instead of adding a new script. That way `project.json` and CI keep working without changes.
- 2026-12-09: Settle the percentage rules in the spec: what the total is (all rows, even after `-Top`), the rounding, and the result when the total is 0. Then check the expected numbers by hand (500/670 = 74.6) before writing them into the criteria.
- 2026-12-09: On Linux, PowerShell treats dot-folders as hidden, so a `.hidden` folder in the test data catches a missing `-Force` on both operating systems with one criterion.
- 2026-12-10: Check NES/retro work early: NESMusic began by hand-writing a 6502 + APU + NSF core before any spec, tests or cart reader existed. Freeze the core, have REA find each cart's driver init/play addresses (NMI → $4000-$4017 xrefs), and set the MVP to one NROM cart.
- 2026-12-10: Check a new specialist's work within the first hour. Listing files with line counts and checking for SPEC/tests showed the overengineering in one command.
- 2026-12-10: For cartridge or ROM projects, the work specific to each game (finding its music routines) is where REA saves the most. The emulator is commodity code: use a library, don't write it.
- 2026-12-10: Messages to a running agent can miss. Also write the instruction to a file in its project folder and to its MEMORY.md.
- 2026-12-11: Before ranking ideas, read how the daemon picks them up. `atlas_job` takes the oldest new idea first, so an idea's position in the list matters as much as its status. Old junk ideas have to be dismissed, not just ranked low.
- 2026-12-11: Check a proposed hardware test against the physics before writing its done-when points. A data loopback with an empty slot reads lines that carry no signal, so I changed that check to stuck-at detection plus a known-cart checksum.
- 2026-12-11: Store each decision in the idea's own record in the database (status plus the reason), not only in a reply. The next scan, and Scout, then see it without having to read this conversation.
