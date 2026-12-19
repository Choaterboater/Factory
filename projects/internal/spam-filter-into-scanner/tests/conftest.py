"""Acceptance tests for the spam score that lives in the root `factory` package (factory/scanner.py,
factory/daemon.py). Puts the repo root on sys.path and gives every test its own FACTORY_HOME, so nothing
reads or writes the live registry.json / factory.db and nothing touches the network."""

import copy
import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]  # tests -> project -> internal -> projects -> repo root
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
# factory modules compute some paths at import time: point them at a throwaway home before importing
os.environ["FACTORY_HOME"] = tempfile.mkdtemp(prefix="spam-filter-tests-")
os.environ.pop("FACTORY_DB", None)

from factory import scanner  # noqa: E402

FIXTURE = Path(__file__).parent / "fixtures" / "registry_sample.json"
_SAMPLE = json.loads(FIXTURE.read_text(encoding="utf-8"))

# The SPEC.md contract: (score, reasons) for every fixture row when the whole fixture is scored.
EXPECTED: dict[str, tuple[int, list[str]]] = {
    "peroroti1973/biomewright": (4, ["owner-year", "no-language", "banner-readme"]),
    "AlchemistModify/Sparrow-Wallet-Enhanced": (3, ["no-language", "enhanced-fork"]),
    "51bodila/all-uncensored-ai": (4, ["velocity", "unsafe-keyword"]),
    "anomalyco/blood": (3, ["no-language", "tiny-size"]),
    "chordloadercleanse/crypto-wallet-recovery": (4, ["no-language", "crypto-bait"]),
    "AnalogLouseLodge/PumpFun-Sniper-Bot": (7, ["no-language", "crypto-bait", "legacy-bait"]),
    "rinbayconra1977/mit-institute-free-ai-api": (3, ["owner-year", "no-language", "free-api"]),
    "UniteArrowChaos/GTA6-Vice-City-PC-Research": (3, ["no-language", "same-day-cluster"]),
    "Villageuepincers/GTA6-Vice-City-Port-Research": (3, ["no-language", "same-day-cluster"]),
    "WraithRegentBeam/GTA6-Vice-City-Windows-Research": (3, ["no-language", "same-day-cluster"]),
    "YottaFlamingo/GTA6-Vice-City-Desktop-Research": (3, ["no-language", "same-day-cluster"]),
    "morluto/rea": (1, ["velocity"]),
    "QwenLM/Qwen-SVG": (1, ["no-language"]),
    "kiyo2010/Fujitsu-Kozuchi-PHOTON-Rebuilt-Ver": (1, ["owner-year"]),
    "RitOnchain/awesome-free-ai-apis": (1, ["free-api"]),
    "LaurieWired/GhidraMCP": (0, []),
    "baidu/Unlimited-SVG": (0, []),
    "anomalyco/tear": (0, []),
    "huami1314/Facet": (0, []),
}
FLAGGED = {n for n, (s, _) in EXPECTED.items() if s >= 2}
CLEAN = set(EXPECTED) - FLAGGED


@pytest.fixture
def sample() -> dict:
    """A fresh deep copy of the 19-row fixture registry."""
    return copy.deepcopy(_SAMPLE)


@pytest.fixture(autouse=True)
def factory_home(tmp_path, monkeypatch) -> Path:
    """Per-test FACTORY_HOME plus scanner paths inside it."""
    monkeypatch.setenv("FACTORY_HOME", str(tmp_path))
    monkeypatch.delenv("FACTORY_DB", raising=False)
    monkeypatch.setattr(scanner, "HERE", tmp_path)
    monkeypatch.setattr(scanner, "REGISTRY", tmp_path / "registry.json")
    monkeypatch.setattr(scanner, "REPOS", tmp_path / "repos")
    monkeypatch.setattr(scanner, "CATALOG", tmp_path / "CATALOG.md")
    return tmp_path
