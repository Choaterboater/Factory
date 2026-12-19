"""pytest configuration: Hypothesis profiles for the model-based tests (SPEC Part C, E8).

`default` runs on every `python -m pytest -q tests` (deterministic, fast gate).
`deep` is the "thousands of orders" run: `python -m pytest -q tests --hypothesis-profile deep`.
"""
from hypothesis import HealthCheck, settings

_COMMON = {"deadline": None, "derandomize": True, "suppress_health_check": [HealthCheck.too_slow]}
settings.register_profile("default", max_examples=100, **_COMMON)
settings.register_profile("deep", max_examples=5000, **_COMMON)
settings.load_profile("default")
