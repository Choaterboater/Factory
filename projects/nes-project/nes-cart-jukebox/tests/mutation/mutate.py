"""Mutation run for SPEC Part C criterion 50 (Sentinel). Usage: python tests/mutation/mutate.py M1 BACKUPDIR [pytest args]
Applies one mutant, builds, runs test_core + pytest, restores the file. Logs go to .factory/mut/ (git-ignored)."""
import pathlib, shutil, subprocess, sys, time
ROOT = pathlib.Path(__file__).resolve().parents[2]
J, C = "core/src/jukebox.c", "core/src/cartdump.c"
M = {
 "M1": (J, [("start_from(jb, (jb->track + n - 1) % n, -1);", "start_from(jb, (jb->track - 1) % n, -1);")]),
 "M2": (J, [("    case JB_BTN_NEXT:\n        start_from(jb, (jb->track + 1) % n, +1);\n        break;\n    case JB_BTN_PREV:\n        start_from(jb, (jb->track + n - 1) % n, -1);\n        break;",
             "    case JB_BTN_NEXT: { int was = jb->state;\n        start_from(jb, (jb->track + 1) % n, +1);\n        if (was == JB_PAUSED && jb->state == JB_PLAYING) jb->state = JB_PAUSED;\n        break; }\n    case JB_BTN_PREV: { int was = jb->state;\n        start_from(jb, (jb->track + n - 1) % n, -1);\n        if (was == JB_PAUSED && jb->state == JB_PLAYING) jb->state = JB_PAUSED;\n        break; }")]),
 "M3": (J, [("            return;\n        }\n        t = (t + d + n) % n;",
             "            return;\n        }\n        jb->state = JB_PLAYING; jb->track = t; jb->track_samples = 0; return;\n        t = (t + d + n) % n;")]),
 "M4": (J, [("        jb->ops.stop(jb->ops.ctx);\n        jb->loaded = 0;\n    }\n    jb->state = JB_INSERT;",
             "        jb->loaded = 0;\n    }\n    jb->state = JB_INSERT;")]),
 "M5": (J, [("        start_from(jb, (jb->track + 1) % jb->cart->track_count, +1);\n}",
             "    { uint32_t keep = jb->track_samples;\n        start_from(jb, (jb->track + 1) % jb->cart->track_count, +1);\n        if (jb->state == JB_PLAYING) jb->track_samples = keep; }\n}")]),
 "M6": (J, [(" && jb->db[i].prg_size == (uint32_t)n", "")]),
 "M7": (C, [("        read_range(&d, (uint16_t)(0x10000 - prg_size), (uint32_t)prg_size, out, 0);\n        return (long)prg_size;",
             "        read_range(&d, (uint16_t)(0x10000 - prg_size), (uint32_t)prg_size, out, 0);\n        out[out_cap] = 0xEE;\n        return (long)prg_size;"),
            ("    }\n    return (long)prg_size;\n}", "    }\n    out[out_cap] = 0xEE;\n    return (long)prg_size;\n}")]),
}
def sh(cmd, log, **kw):
    t = time.time()
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, **kw)
    log.write(f"\n$ {' '.join(cmd)}  -> exit {p.returncode} ({time.time()-t:.1f}s)\n{p.stdout}\n{p.stderr}\n")
    return p.returncode
name = sys.argv[1]
path, reps = M[name]
f = ROOT / path
orig = f.read_bytes()
bak = pathlib.Path(sys.argv[2]) / (f.name + ".orig")
bak.write_bytes(orig)
text = orig.decode().replace("\r\n", "\n")
for old, new in reps:
    assert text.count(old) == 1, (name, old)
    text = text.replace(old, new)
(ROOT / ".factory" / "mut").mkdir(parents=True, exist_ok=True)
out = ROOT / ".factory" / "mut" / (f"{name}.log" if len(sys.argv) < 4 else f"{name}-extra.log")
try:
    f.write_text(text, encoding="utf-8", newline="\n")
    with open(out, "w", encoding="utf-8") as log:
        b = sh(["pwsh", "-NoProfile", "-File", "build.ps1", "-NoTest"], log)
        c = sh([str(ROOT / "build" / "test_core.exe"), str(ROOT / "tests" / "data")], log) if b == 0 else None
        p = sh([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *(sys.argv[3:] or ["tests"])], log, timeout=1800) if b == 0 else None
    print(name, "build", b, "test_core", c, "pytest", p)
finally:
    f.write_bytes(orig)
