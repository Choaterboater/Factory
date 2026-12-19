import re, sys, pathlib
for p in sys.argv[1:]:
    t = pathlib.Path(p).read_text(encoding="utf-8").splitlines()
    for i, ln in enumerate(t):
        if "Failing test case:" in ln or "Failing explicit example:" in ln:
            kind = "generated" if "test case" in ln else "pinned"
            test = ln.split("(")[0].split(":")[-1].strip()
            j = i
            while j > 0 and "events:" not in t[j]: j -= 1
            evs = []
            k = j + 1
            while k < len(t) and re.match(r"E\s{9}\S", t[k]) and "DB:" not in t[k]:
                evs.append(t[k][1:].strip()); k += 1
            msg = next((x for x in t[j-6:j] if "InvariantError:" in x), "").split("InvariantError:")[-1].strip()
            print(f"{pathlib.Path(p).stem} {kind:9} {test}: {len(evs)} events {evs} -- {msg}")
