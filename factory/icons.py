"""Deterministic SVG avatars for agents (stdlib only).

Each avatar is a rounded tile whose gradient and dot pattern come from a hash of the agent's name
and role, with a role emblem in the middle and the name's initial in a corner badge. Same name and
role always give the same SVG; renaming changes the colors.

AI image hook: register_provider("name", fn) where fn(name, role, prompt, out_path) -> bool writes
an image and returns True on success. The built-in "command" provider runs FACTORY_ICON_CMD, a shell
template with {prompt}, {out} and {name} placeholders. Providers write icon.png next to icon.svg;
the SVG is always written so there is a fallback."""
import hashlib
import html
import os
import re
import shlex
import subprocess
from pathlib import Path

# 24x24 stroke glyphs, drawn for this project.
EMBLEMS = {
    "compass": '<circle cx="12" cy="12" r="9"/><path d="M15.5 8.5l-2 5-5 2 2-5z" fill="#fff"/>',
    "window": '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M3 9h18"/>'
              '<circle cx="6" cy="6.5" r=".6" fill="#fff"/><circle cx="8.5" cy="6.5" r=".6" fill="#fff"/>'
              '<path d="M9 13l-2 2 2 2M15 13l2 2-2 2"/>',
    "braces": '<path d="M8 4c-2 0-3 1-3 3v2c0 1.5-.8 3-2 3 1.2 0 2 1.5 2 3v2c0 2 1 3 3 3"/>'
              '<path d="M16 4c2 0 3 1 3 3v2c0 1.5.8 3 2 3-1.2 0-2 1.5-2 3v2c0 2-1 3-3 3"/><circle cx="12" cy="12" r="1.2" fill="#fff"/>',
    "plug": '<path d="M9 3v5M15 3v5"/><path d="M6 8h12v3a6 6 0 0 1-12 0z"/><path d="M12 17v4"/>',
    "terminal": '<rect x="2.5" y="4" width="19" height="16" rx="2.5"/><path d="M6.5 9.5l3 2.5-3 2.5M12 15h5.5"/>',
    "lens": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21"/><path d="M10.5 7.5v6M7.5 10.5h6"/>',
    "radar": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><path d="M12 12l6.4-6.4"/>'
             '<circle cx="12" cy="12" r="1.3" fill="#fff"/><circle cx="15.5" cy="9.2" r="1" fill="#fff"/>',
    "ledger": '<path d="M5 4.5A1.5 1.5 0 0 1 6.5 3H19v15H6.5A1.5 1.5 0 0 0 5 19.5z"/><path d="M5 19.5A1.5 1.5 0 0 0 6.5 21H19v-3"/>'
              '<path d="M9 7.5h6M9 11h4"/>',
    "shield": '<path d="M12 3l8 3v6c0 4.8-3.4 7.9-8 9-4.6-1.1-8-4.2-8-9V6z"/><path d="M8.5 12.2l2.4 2.4 4.6-4.8"/>',
    "wrench": '<path d="M14.7 6.3a4 4 0 0 1 5-5l-2.6 2.6.5 2.5 2.5.5 2.6-2.6a4 4 0 0 1-5 5L9.3 18.7a2 2 0 0 1-2.8-2.8z"/>'
              '<circle cx="7.9" cy="17.3" r=".7" fill="#fff"/>',
    "rocket": '<path d="M12 2.5c3 2.2 4.5 5.3 4.5 9V16h-9v-4.5c0-3.7 1.5-6.8 4.5-9z"/><circle cx="12" cy="9.5" r="1.6"/>'
              '<path d="M7.5 12.5L5 15v3h2.5M16.5 12.5L19 15v3h-2.5M10.5 18.5L12 21.5l1.5-3"/>',
    "spark": '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M18 6l-2.5 2.5M8.5 15.5L6 18"/>',
}
# role/specialty keyword -> emblem, first match wins
EMBLEM_KEYWORDS = [
    ("ledger", ("customer", "crm", "invoice", "account", "sales")),
    ("compass", ("orchestrat", "manager", "planner", "lead", "pm")),
    ("shield", ("review", "qa", "test", "security", "sentinel")),
    ("lens", ("reverse", "decompil", "forensic", "binar")),
    ("radar", ("research", "scout", "trend", "analyst")),
    ("wrench", ("fixer", "debug", "repair", "bugfix", "maintain")),
    ("rocket", ("ship", "release", "publish", "deploy", "launch")),
    ("plug", ("mcp", "integration", "connector", "plugin")),
    ("braces", ("api", "backend", "server", "database")),
    ("terminal", ("script", "shell", "cli", "automation", "devops", "powershell")),
    ("window", ("web", "app", "frontend", "ui", "desktop", "electron", "react")),
]

PROVIDERS = {}


def register_provider(name, fn):
    PROVIDERS[name] = fn


def _command_provider(name, role, prompt, out_path):
    tmpl = os.environ.get("FACTORY_ICON_CMD")
    if not tmpl:
        return False
    q = shlex.quote if os.name != "nt" else (lambda s: '"' + s.replace('"', "'") + '"')
    cmd = tmpl.format(prompt=q(prompt), out=q(str(out_path)), name=q(name))
    return subprocess.run(cmd, shell=True).returncode == 0 and Path(out_path).exists()


register_provider("command", _command_provider)


def emblem_for(role, specialties=()):
    """Pick an emblem from the role first, then specialties. Keywords of 3 chars or fewer must match a
    whole word ("qa", "ui"); longer ones match word prefixes ("orchestrat" -> "orchestrator")."""
    for text in (role, " ".join(specialties)):
        tokens = re.findall(r"[a-z0-9]+", text.lower())
        for emblem, words in EMBLEM_KEYWORDS:
            if any(t == w if len(w) <= 3 else t.startswith(w) for w in words for t in tokens):
                return emblem
    return "spark"


def _hsl(h, s, l):
    return f"hsl({h % 360},{s}%,{l}%)"


def svg_avatar(name, role="", specialties=(), emblem=None, size=128):
    """Return SVG markup for an agent avatar."""
    seed = hashlib.sha256(f"{name.lower()}|{role.lower()}".encode()).digest()
    hue = int.from_bytes(seed[:2], "big") % 360
    hue2 = hue + 35 + seed[2] % 70
    gid = "g" + seed[:4].hex()
    emblem = emblem if emblem in EMBLEMS else emblem_for(role, specialties)
    # mirrored 5x5 dot field: the per-name texture that keeps same-emblem agents distinct
    dots = []
    for row in range(5):
        for col in range(3):
            if seed[4 + row * 3 + col] % 2:
                for c in {col, 4 - col}:
                    r = 3 + seed[20 + row] % 4
                    dots.append(f'<circle cx="{14 + c * 25}" cy="{14 + row * 25}" r="{r}"/>')
    initial = html.escape((name.strip()[:1] or "?").upper())
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 128 128" role="img" aria-label="{html.escape(name)}">
<title>{html.escape(name)}{' - ' + html.escape(role) if role else ''}</title>
<defs>
<linearGradient id="{gid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{_hsl(hue, 78, 58)}"/><stop offset="1" stop-color="{_hsl(hue2, 72, 36)}"/></linearGradient>
<radialGradient id="{gid}h" cx=".3" cy=".2" r=".9"><stop offset="0" stop-color="#fff" stop-opacity=".35"/><stop offset=".6" stop-color="#fff" stop-opacity="0"/></radialGradient>
<clipPath id="{gid}c"><rect width="128" height="128" rx="30"/></clipPath>
</defs>
<g clip-path="url(#{gid}c)">
<rect width="128" height="128" fill="url(#{gid})"/>
<g fill="#fff" fill-opacity=".10">{''.join(dots)}</g>
<circle cx="64" cy="60" r="38" fill="#000" fill-opacity=".14"/>
<rect width="128" height="128" fill="url(#{gid}h)"/>
</g>
<g transform="translate(34 30) scale(2.5)" fill="none" stroke="#fff" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{EMBLEMS[emblem]}</g>
<circle cx="103" cy="103" r="17" fill="{_hsl(hue2 + 180, 70, 96)}" stroke="{_hsl(hue2, 60, 30)}" stroke-width="2"/>
<text x="103" y="109.5" text-anchor="middle" font-family="Segoe UI,system-ui,sans-serif" font-size="18" font-weight="700" fill="{_hsl(hue2, 65, 28)}">{initial}</text>
</svg>
"""


def generate_icon(name, role, agent_dir, specialties=(), emblem=None, provider=None):
    """Write agent_dir/icon.svg (always) and, with an AI provider, agent_dir/icon.png. Returns the
    best icon path written."""
    agent_dir = Path(agent_dir)
    agent_dir.mkdir(parents=True, exist_ok=True)
    svg = agent_dir / "icon.svg"
    svg.write_text(svg_avatar(name, role, specialties, emblem), encoding="utf-8")
    provider = provider or os.environ.get("FACTORY_ICON_PROVIDER")
    if provider and provider in PROVIDERS:
        prompt = (f"Flat vector app-icon avatar for an AI agent named {name}, the {role}. "
                  f"Bold simple emblem, rounded square, vivid gradient, no text.")
        png = agent_dir / "icon.png"
        try:
            if PROVIDERS[provider](name, role, prompt, png):
                return png
        except Exception as ex:  # a broken provider must not block agent creation
            print(f"icon provider {provider!r} failed: {ex}")
    return svg
