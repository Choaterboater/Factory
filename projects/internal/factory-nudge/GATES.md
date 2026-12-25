PASS

# Gates

## install: `python -m pip install -e ".[dev]"` -> exit 0 (6.6s)
```
tarted
  Getting requirements to build editable: finished with status 'done'
  Installing backend dependencies: started
  Installing backend dependencies: finished with status 'done'
  Preparing editable metadata (pyproject.toml): started
  Preparing editable metadata (pyproject.toml): finished with status 'done'
Requirement already satisfied: hypothesis>=6 in d:\factory\worktrees\internal-factory-nudge\projects\internal\factory-nudge\.venv\lib\site-packages (from factory-nudge==0.1.0) (6.179.0)
Requirement already satisfied: pytest>=8 in d:\factory\worktrees\internal-factory-nudge\projects\internal\factory-nudge\.venv\lib\site-packages (from factory-nudge==0.1.0) (9.2.0)
Requirement already satisfied: ruff>=0.6 in d:\factory\worktrees\internal-factory-nudge\projects\internal\factory-nudge\.venv\lib\site-packages (from factory-nudge==0.1.0) (0.17.8)
Requirement already satisfied: sortedcontainers<3.0.0,>=2.1.0 in d:\factory\worktrees\internal-factory-nudge\projects\internal\factory-nudge\.venv\lib\site-packages (from hypothesis>=6->factory-nudge==0.1.0) (2.4.0)
Requirement already satisfied: colorama>=0.4 in d:\factory\worktrees\internal-factory-nudge\projects\internal\factory-nudge\.venv\lib\site-packages (from pytest>=8->factory-nudge==0.1.0) (0.4.6)
Requirement already satisfied: iniconfig>=2 in d:\factory\worktrees\internal-factory-nudge\projects\internal\factory-nudge\.venv\lib\site-packages (from pytest>=8->factory-nudge==0.1.0) (2.3.1)
Requirement already satisfied: packaging>=24 in d:\factory\worktrees\internal-factory-nudge\projects\internal\factory-nudge\.venv\lib\site-packages (from pytest>=8->factory-nudge==0.1.0) (26.4)
Requirement already satisfied: pluggy<2,>=1.6 in d:\factory\worktrees\internal-factory-nudge\projects\internal\factory-nudge\.venv\lib\site-packages (from pytest>=8->factory-nudge==0.1.0) (1.7.0)
Requirement already satisfied: pygments>=2.15 in d:\factory\worktrees\internal-factory-nudge\projects\internal\factory-nudge\.venv\lib\site-packages (from pytest>=8->factory-nudge==0.1.0) (2.21.1)
Building wheels for collected packages: factory-nudge
  Building editable for factory-nudge (pyproject.toml): started
  Building editable for factory-nudge (pyproject.toml): finished with status 'done'
  Created wheel for factory-nudge: filename=factory_nudge-0.1.0-py3-none-any.whl size=3912 sha256=199aefbbccfb0223fc0956a7684d8af2216e3dc38c8d881a7f6e3aab3ed7b136
  Stored in directory: C:\Users\choat\AppData\Local\Temp\pip-ephem-wheel-cache-6e6lluhd\wheels\41\a1\2a\1d650f674e8a86208c8f864df455c02df57037c73541d79c3d
Successfully built factory-nudge
Installing collected packages: factory-nudge
  Attempting uninstall: factory-nudge
    Found existing installation: factory-nudge 0.1.0
    Uninstalling factory-nudge-0.1.0:
      Successfully uninstalled factory-nudge-0.1.0
Successfully installed factory-nudge-0.1.0

[notice] A new release of pip is available: 25.2 -> 26.3.1
[notice] To update, run: python.exe -m pip install --upgrade pip
```

## build: `python -m ruff check .` -> exit 0 (0.1s)
```
All checks passed!
```

## test: `python -m pytest -q` -> exit 0 (28.5s)
```
........................................................................ [ 72%]
...........................                                              [100%]
99 passed in 28.03s
```

