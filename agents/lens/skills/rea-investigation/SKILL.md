---
name: rea-investigation
description: Investigate a target with the REA MCP tools and write an evidence-backed report.
tags: [reverse engineering, rea, decompile, binaries]
---

1. Identify the artifact type (native, managed, Electron/JS, web, APK, firmware) and open it with REA (open_binary / inspect_artifact / analyze_javascript_application / inspect_web_page).
2. Trace the feature in question (trace_feature, trace_call_path, observe_web_session).
3. Record unknowns and resolve them; export an evidence bundle and summarize findings in REPORT.md.
