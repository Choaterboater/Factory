---
name: bug-hunt
description: Hunt our own app for exploitable bugs and write SECURITY.md with a PASS/FAIL verdict.
tags: [code review, testing, qa, ci]
---

Only this app's own code and local behaviour. Use the claude-bughunter skills if installed. Check injection (SQL, command, template), XSS, path traversal, SSRF, broken access control, unsafe deserialization, committed secrets, unsafe eval/shell, weak crypto/JWT. Do not change the code. SECURITY.md: verdict line, then findings with class, file:line, exploit and fix, rated critical/high/medium/low; only medium and above fail. The first line of the report is exactly PASS or exactly FAIL; the loop reads only that line. On FAIL, Patch fixes and you check again.
