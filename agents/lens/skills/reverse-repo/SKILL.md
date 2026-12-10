---
name: reverse-repo
description: Reverse engineer a reference GitHub repo into REVERSE.md before we build on it.
tags: [reverse engineering, rea, decompile, binaries]
---

Clone with `git clone --depth 1` into ref/. Without building our app, document: folder layout, entry points and key modules; data model and main flows; dependencies and how it builds and runs; what it does well and what is weak or missing (check its open issues). Note its license: if it is not permissive (MIT, Apache, BSD...), say its code must not be copied, only its ideas. Write REVERSE.md.
