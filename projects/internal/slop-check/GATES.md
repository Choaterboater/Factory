PASS

# Gates

## install: `python -m pip install -e ".[dev]"` -> exit 0 (5.8s)
```
Obtaining file:///D:/factory/worktrees/internal-slop-check/projects/internal/slop-check
  Installing build dependencies: started
  Installing build dependencies: finished with status 'done'
  Checking if build backend supports build_editable: started
  Checking if build backend supports build_editable: finished with status 'done'
  Getting requirements to build editable: started
  Getting requirements to build editable: finished with status 'done'
  Installing backend dependencies: started
  Installing backend dependencies: finished with status 'done'
  Preparing editable metadata (pyproject.toml): started
  Preparing editable metadata (pyproject.toml): finished with status 'done'
Requirement already satisfied: pytest>=8 in d:\factory\worktrees\internal-slop-check\projects\internal\slop-check\.venv\lib\site-packages (from slop-check==0.1.0) (9.2.0)
Requirement already satisfied: ruff>=0.6 in d:\factory\worktrees\internal-slop-check\projects\internal\slop-check\.venv\lib\site-packages (from slop-check==0.1.0) (0.17.8)
Requirement already satisfied: colorama>=0.4 in d:\factory\worktrees\internal-slop-check\projects\internal\slop-check\.venv\lib\site-packages (from pytest>=8->slop-check==0.1.0) (0.4.6)
Requirement already satisfied: iniconfig>=2 in d:\factory\worktrees\internal-slop-check\projects\internal\slop-check\.venv\lib\site-packages (from pytest>=8->slop-check==0.1.0) (2.3.1)
Requirement already satisfied: packaging>=24 in d:\factory\worktrees\internal-slop-check\projects\internal\slop-check\.venv\lib\site-packages (from pytest>=8->slop-check==0.1.0) (26.4)
Requirement already satisfied: pluggy<2,>=1.6 in d:\factory\worktrees\internal-slop-check\projects\internal\slop-check\.venv\lib\site-packages (from pytest>=8->slop-check==0.1.0) (1.7.0)
Requirement already satisfied: pygments>=2.15 in d:\factory\worktrees\internal-slop-check\projects\internal\slop-check\.venv\lib\site-packages (from pytest>=8->slop-check==0.1.0) (2.21.1)
Building wheels for collected packages: slop-check
  Building editable for slop-check (pyproject.toml): started
  Building editable for slop-check (pyproject.toml): finished with status 'done'
  Created wheel for slop-check: filename=slop_check-0.1.0-py3-none-any.whl size=3624 sha256=24f5a2fdecd6d0bc7896d8cef7aeffeff2d01fa4f78e54e9e7f5f69263be269a
  Stored in directory: C:\Users\choat\AppData\Local\Temp\pip-ephem-wheel-cache-fm5yqbgq\wheels\0d\69\73\ecc8a570bd565ba0e1e99626fd8e7869002936cfb1283c7a16
Successfully built slop-check
Installing collected packages: slop-check
  Attempting uninstall: slop-check
    Found existing installation: slop-check 0.1.0
    Uninstalling slop-check-0.1.0:
      Successfully uninstalled slop-check-0.1.0
Successfully installed slop-check-0.1.0

[notice] A new release of pip is available: 25.2 -> 26.3.1
[notice] To update, run: python.exe -m pip install --upgrade pip
```

## build: `python -m ruff check . && python -m compileall -q src` -> exit 0 (0.2s)
```
All checks passed!
```

## test: `python -m pytest -q` -> exit 0 (0.6s)
```
.....................................................                    [100%]
53 passed in 0.18s
```

