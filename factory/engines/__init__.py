"""Pluggable coding-agent engines.

    from factory.engines import get_engine
    result = get_engine("claude").run(prompt, cwd="D:/factory/projects/acme/site", model="opus", timeout=1800)
    result.ok, result.exit_code, result.output, result.duration_secs, result.usage, result.cost_usd

The registry and fallback order come from harnesses.json (shipped beside this file, adapted from PR #1)
merged with FACTORY_HOME/harnesses.json. run_with_fallback() tries engines in order, skipping missing
ones and moving on after a failure. Register another engine class with register_engine(MyEngine)."""
import json
from dataclasses import dataclass, field
from pathlib import Path

from .. import config
from .adapters import ClaudeEngine, CodexEngine, CopilotEngine, FakeEngine
from .base import MISSING, Engine, EngineResult
from .cli import CliEngine, make_cli_engine
from .managed import ManagedEngine

DEFAULT_ENGINE = "claude"
HARNESSES = Path(__file__).with_name("harnesses.json")
BUILTIN: dict[str, type[Engine]] = {c.name: c for c in (ClaudeEngine, CopilotEngine, CodexEngine, ManagedEngine, FakeEngine)}
ENGINES: dict[str, type[Engine]] = {}
_CUSTOM: dict[str, type[Engine]] = {}


def register_engine(cls: type[Engine]) -> type[Engine]:
    _CUSTOM[cls.name] = ENGINES[cls.name] = cls
    return cls


def load_harnesses() -> dict:
    """Shipped harnesses.json with FACTORY_HOME/harnesses.json layered on top (per-engine keys merge,
    `order` and `aliases` replace)."""
    data = json.loads(HARNESSES.read_text(encoding="utf-8"))
    override = config.home() / "harnesses.json"
    if override.exists():
        extra = json.loads(override.read_text(encoding="utf-8"))
        if "engines" not in extra:  # PR #1's flat format: {"gemini": {"cmd": [...]}, ...}
            extra = {"engines": {k: v for k, v in extra.items() if not k.startswith("_") and isinstance(v, dict)}}
        for name, spec in extra["engines"].items():
            data["engines"][name] = {**data["engines"].get(name, {}), **spec}
        for k in ("order", "aliases"):
            if k in extra:
                data[k] = extra[k]
    return data


def _register_all() -> dict:
    h = load_harnesses()
    ENGINES.clear()
    ENGINES["fake"] = FakeEngine
    for name, spec in h["engines"].items():
        if spec.get("builtin") and name in BUILTIN:
            ENGINES[name] = BUILTIN[name]
        elif spec.get("cmd"):
            ENGINES[name] = make_cli_engine(name, spec)
    ENGINES.update(_CUSTOM)
    return h


_register_all()


def resolve(name: str | None) -> str:
    name = name or DEFAULT_ENGINE
    return load_harnesses().get("aliases", {}).get(name, name)


def get_engine(name: str | None = None, **kwargs) -> Engine:
    name = resolve(name)
    if name not in ENGINES:
        _register_all()  # pick up a harnesses.json edited since import
    if name not in ENGINES:
        raise KeyError(f"unknown engine {name!r}; known: {', '.join(sorted(ENGINES))}")
    return ENGINES[name](**kwargs)


def default_order() -> list[str]:
    h = load_harnesses()
    return [n for n in h.get("order", []) if h["engines"].get(n, {}).get("enabled", True)]


def usable(name: str, role: str | None = None) -> bool:
    """Enabled in harnesses.json, allowed for this pipeline role, its `needs` file present, installed."""
    spec = load_harnesses()["engines"].get(name, {})
    if not spec.get("enabled", True) or (role and spec.get("roles") and role not in spec["roles"]):
        return False
    if spec.get("needs") and not (config.home() / spec["needs"]).exists():
        return False
    try:
        return get_engine(name).available()
    except KeyError:
        return False


def chain(primary: str | None = None, fallback: list | None = None) -> list[str]:
    """Primary engine first, then the agent's fallback list (or the default order), de-duplicated."""
    out = []
    for n in [resolve(primary)] + [resolve(x) for x in (default_order() if fallback is None else fallback)]:
        if n not in out:
            out.append(n)
    return out


@dataclass
class FallbackResult:
    result: EngineResult
    attempts: list = field(default_factory=list)  # EngineResult per engine tried, in order

    @property
    def ok(self) -> bool:
        return self.result.ok


def run_with_fallback(prompt: str, cwd=None, engines: list | None = None, model: str | None = None,
                      timeout: float | None = None, role: str | None = None, env: dict | None = None,
                      factory=None) -> FallbackResult:
    """Run on the first engine of `engines` (default: chain()); if it is missing or fails, the next one
    takes over, as PR #1's loop did. `model` only applies to the first engine (it is usually a model
    name that engine understands); later engines use their own default. `factory(name)` builds the
    engine instance (tests pass fakes)."""
    names = engines or chain()
    make = factory or get_engine
    attempts = []
    for i, name in enumerate(names):
        try:
            engine = make(name)
        except KeyError:
            continue
        if factory is None and not usable(name, role):
            attempts.append(EngineResult(name, None, MISSING, "", 0.0, error="not available"))
            continue
        res = engine.run(prompt, cwd=cwd, model=model if i == 0 else None, timeout=timeout, env=env)
        attempts.append(res)
        if res.ok:
            return FallbackResult(res, attempts)
    last = next((a for a in reversed(attempts) if a.status != "missing-engine" and a.error != "not available"), None)
    return FallbackResult(last or EngineResult(names[0] if names else DEFAULT_ENGINE, model, MISSING, "", 0.0,
                                               error="no engine available: " + ", ".join(names)), attempts)


def engine_status() -> list[dict]:
    """Every registered engine (fake excluded) in fallback order, with availability."""
    h = load_harnesses()
    order = h.get("order", [])
    names = sorted((n for n in ENGINES if n != "fake"), key=lambda n: (order.index(n) if n in order else 999, n))
    out = []
    for name in names:
        e = get_engine(name)
        spec = h["engines"].get(name, {})
        out.append({"name": name, "binary": e.binary, "default_model": e.default_model,
                    "enabled": spec.get("enabled", True), "roles": spec.get("roles") or [],
                    "available": usable(name), "path": e.executable()})
    return out


__all__ = ["DEFAULT_ENGINE", "ENGINES", "MISSING", "ClaudeEngine", "CliEngine", "CodexEngine", "CopilotEngine",
           "Engine", "EngineResult", "FakeEngine", "FallbackResult", "ManagedEngine", "chain", "default_order",
           "engine_status", "get_engine", "load_harnesses", "register_engine", "resolve", "run_with_fallback",
           "usable"]
