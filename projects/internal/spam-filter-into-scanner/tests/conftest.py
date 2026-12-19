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

# Part 2 (SPEC.md Fixture 2): 21 live rows from the 2026-12-18 HTML star-farm wave and its look-alikes,
# with forks_count/size measured 2026-12-19 added where the table says so.
WAVE_FIXTURE = Path(__file__).parent / "fixtures" / "registry_wave.json"
_WAVE = json.loads(WAVE_FIXTURE.read_text(encoding="utf-8"))
_CL, _NF, _TNF, _UK = "same-day-cluster", "no-forks", "tiny-no-forks", "unsafe-keyword"
WAVE_EXPECTED: dict[str, tuple[int, list[str]]] = {
    "NawazHamza/arma4-radar": (3, [_CL, _NF]),
    "Whaaaazzuupppp/aion-2-lenoron-radar-hack": (2, [_CL]),
    "abboumlikdj21-blip/eve-online-venolen-radar": (2, [_CL]),
    "ashu001-001/ai-video-generator": (2, [_CL]),
    "ismaco324/elden-ring-nsfw-mod": (5, [_CL, _UK]),
    "arkanapatrick/AI-Waifu-Generator": (5, [_CL, _NF, _TNF]),
    "anbianpatrick/AI-Manga-Girl-Generator": (5, [_CL, _NF, _TNF]),
    "erlansandi76/AI-Futa-Manhwa-Generator": (5, [_CL, _UK]),
    "MemoryRookTunnel/Lossless-Scaling-Desktop": (2, ["dup-description"]),
    "feralsharkprovide/Lossless-Scaling-Desktop": (2, ["dup-description"]),
    "veristack-ai/face-recognition-api-javascript": (0, []),
    "veristack-ai/id-document-verification-api-javascript": (0, []),
    "veristack-ai/synthetic-test-documents-api-javascript": (0, []),
    "veristack-ai/synthetic-test-documents-api-python": (0, []),
    "Linus-Ma/CryptoPerpML": (0, []),
    "oil-oil/xhs-check": (0, []),
    "directed-games/charbaby": (0, []),
    "adiprmx/Muse-Red": (0, []),
    "d3m3nk0/attack-shark-r2-r3-linux": (0, []),
    "wisky3107/awesome-gta-vi-localize": (0, []),
    "wkyzx/binscope-re": (0, []),
}
WAVE_FLAGGED = {n for n, (s, _) in WAVE_EXPECTED.items() if s >= 2}
WAVE_CLEAN = set(WAVE_EXPECTED) - WAVE_FLAGGED


@pytest.fixture
def sample() -> dict:
    """A fresh deep copy of the 19-row fixture registry."""
    return copy.deepcopy(_SAMPLE)


@pytest.fixture
def wave() -> dict:
    """A fresh deep copy of the 21-row HTML-wave fixture registry."""
    return copy.deepcopy(_WAVE)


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
