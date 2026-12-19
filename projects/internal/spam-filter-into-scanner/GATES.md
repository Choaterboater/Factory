PASS

# Gates

## install: `python -m pip install -e ".[dev]"` -> exit 0 (6.0s)
```
ter-into-scanner==0.1.0) (0.16.0)
Requirement already satisfied: annotated-types>=0.6.0 in d:\factory\worktrees\internal-spam-filter-into-scanner\projects\internal\spam-filter-into-scanner\.venv\lib\site-packages (from pydantic>=2.9.0->fastapi>=0.115->spam-filter-into-scanner==0.1.0) (0.8.0)
Requirement already satisfied: pydantic-core==2.50.5 in d:\factory\worktrees\internal-spam-filter-into-scanner\projects\internal\spam-filter-into-scanner\.venv\lib\site-packages (from pydantic>=2.9.0->fastapi>=0.115->spam-filter-into-scanner==0.1.0) (2.50.5)
Requirement already satisfied: colorama>=0.4 in d:\factory\worktrees\internal-spam-filter-into-scanner\projects\internal\spam-filter-into-scanner\.venv\lib\site-packages (from pytest>=8->spam-filter-into-scanner==0.1.0) (0.4.6)
Requirement already satisfied: iniconfig>=2 in d:\factory\worktrees\internal-spam-filter-into-scanner\projects\internal\spam-filter-into-scanner\.venv\lib\site-packages (from pytest>=8->spam-filter-into-scanner==0.1.0) (2.3.1)
Requirement already satisfied: packaging>=24 in d:\factory\worktrees\internal-spam-filter-into-scanner\projects\internal\spam-filter-into-scanner\.venv\lib\site-packages (from pytest>=8->spam-filter-into-scanner==0.1.0) (26.4)
Requirement already satisfied: pluggy<2,>=1.6 in d:\factory\worktrees\internal-spam-filter-into-scanner\projects\internal\spam-filter-into-scanner\.venv\lib\site-packages (from pytest>=8->spam-filter-into-scanner==0.1.0) (1.7.0)
Requirement already satisfied: pygments>=2.15 in d:\factory\worktrees\internal-spam-filter-into-scanner\projects\internal\spam-filter-into-scanner\.venv\lib\site-packages (from pytest>=8->spam-filter-into-scanner==0.1.0) (2.21.0)
Requirement already satisfied: click>=7.0 in d:\factory\worktrees\internal-spam-filter-into-scanner\projects\internal\spam-filter-into-scanner\.venv\lib\site-packages (from uvicorn>=0.30->spam-filter-into-scanner==0.1.0) (8.5.1)
Building wheels for collected packages: spam-filter-into-scanner
  Building editable for spam-filter-into-scanner (pyproject.toml): started
  Building editable for spam-filter-into-scanner (pyproject.toml): finished with status 'done'
  Created wheel for spam-filter-into-scanner: filename=spam_filter_into_scanner-0.1.0-py3-none-any.whl size=3276 sha256=36ea586699ff9716e7346807de8b225d5741992346f76af268296268b87dc4e8
  Stored in directory: C:\Users\choat\AppData\Local\Temp\pip-ephem-wheel-cache-cm1o6pue\wheels\a8\aa\44\2cb3622d17adc44041aae86da60ad18fea9350056630a6a396
Successfully built spam-filter-into-scanner
Installing collected packages: spam-filter-into-scanner
  Attempting uninstall: spam-filter-into-scanner
    Found existing installation: spam-filter-into-scanner 0.1.0
    Uninstalling spam-filter-into-scanner-0.1.0:
      Successfully uninstalled spam-filter-into-scanner-0.1.0
Successfully installed spam-filter-into-scanner-0.1.0

[notice] A new release of pip is available: 25.2 -> 26.3.1
[notice] To update, run: python.exe -m pip install --upgrade pip
```

## build: `python -m ruff check . && python -m compileall -q src` -> exit 0 (0.2s)
```
All checks passed!
```

## test: `python -m pytest -q` -> exit 0 (2.1s)
```
...........................................                              [100%]
============================== warnings summary ===============================
.venv\Lib\site-packages\fastapi\testclient.py:1
  D:\factory\worktrees\internal-spam-filter-into-scanner\projects\internal\spam-filter-into-scanner\.venv\Lib\site-packages\fastapi\testclient.py:1: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
    from starlette.testclient import TestClient as TestClient  # noqa

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
43 passed, 1 warning in 1.56s
```

