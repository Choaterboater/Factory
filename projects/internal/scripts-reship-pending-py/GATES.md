PASS

# Gates

## install: `python -m pip install -e ".[dev]"` -> exit 0 (6.4s)
```
ble: started
  Getting requirements to build editable: finished with status 'done'
  Installing backend dependencies: started
  Installing backend dependencies: finished with status 'done'
  Preparing editable metadata (pyproject.toml): started
  Preparing editable metadata (pyproject.toml): finished with status 'done'
Requirement already satisfied: pytest>=8 in d:\factory\worktrees\internal-scripts-reship-pending-py\projects\internal\scripts-reship-pending-py\.venv\lib\site-packages (from scripts-reship-pending-py==0.1.0) (9.2.0)
Requirement already satisfied: ruff>=0.6 in d:\factory\worktrees\internal-scripts-reship-pending-py\projects\internal\scripts-reship-pending-py\.venv\lib\site-packages (from scripts-reship-pending-py==0.1.0) (0.17.8)
Requirement already satisfied: colorama>=0.4 in d:\factory\worktrees\internal-scripts-reship-pending-py\projects\internal\scripts-reship-pending-py\.venv\lib\site-packages (from pytest>=8->scripts-reship-pending-py==0.1.0) (0.4.6)
Requirement already satisfied: iniconfig>=2 in d:\factory\worktrees\internal-scripts-reship-pending-py\projects\internal\scripts-reship-pending-py\.venv\lib\site-packages (from pytest>=8->scripts-reship-pending-py==0.1.0) (2.3.1)
Requirement already satisfied: packaging>=24 in d:\factory\worktrees\internal-scripts-reship-pending-py\projects\internal\scripts-reship-pending-py\.venv\lib\site-packages (from pytest>=8->scripts-reship-pending-py==0.1.0) (26.4)
Requirement already satisfied: pluggy<2,>=1.6 in d:\factory\worktrees\internal-scripts-reship-pending-py\projects\internal\scripts-reship-pending-py\.venv\lib\site-packages (from pytest>=8->scripts-reship-pending-py==0.1.0) (1.7.0)
Requirement already satisfied: pygments>=2.15 in d:\factory\worktrees\internal-scripts-reship-pending-py\projects\internal\scripts-reship-pending-py\.venv\lib\site-packages (from pytest>=8->scripts-reship-pending-py==0.1.0) (2.21.1)
Building wheels for collected packages: scripts-reship-pending-py
  Building editable for scripts-reship-pending-py (pyproject.toml): started
  Building editable for scripts-reship-pending-py (pyproject.toml): finished with status 'done'
  Created wheel for scripts-reship-pending-py: filename=scripts_reship_pending_py-0.1.0-py3-none-any.whl size=3305 sha256=0e858216118d810927f4d6a1f76739123039ecc69fd51e66dc75473f5a7021b1
  Stored in directory: C:\Users\choat\AppData\Local\Temp\pip-ephem-wheel-cache-86o5qtpk\wheels\d2\97\aa\ef99355cb043ef5b51d7979cb4f61f98b18bd3cc7b2d77e3f3
Successfully built scripts-reship-pending-py
Installing collected packages: scripts-reship-pending-py
  Attempting uninstall: scripts-reship-pending-py
    Found existing installation: scripts-reship-pending-py 0.1.0
    Uninstalling scripts-reship-pending-py-0.1.0:
      Successfully uninstalled scripts-reship-pending-py-0.1.0
Successfully installed scripts-reship-pending-py-0.1.0

[notice] A new release of pip is available: 25.2 -> 26.3.1
[notice] To update, run: python.exe -m pip install --upgrade pip
```

## build: `python -m ruff check . && python -m compileall -q src` -> exit 0 (0.2s)
```
All checks passed!
```

## test: `python -m pytest -q` -> exit 0 (23.5s)
```
........................                                                 [100%]
24 passed in 23.05s
```

