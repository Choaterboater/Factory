PASS

# Gates

## install: `python -m pip install -e ".[dev]"` -> exit 0 (6.8s)
```
rement already satisfied: cryptography>=3.4.0 in d:\factory\worktrees\internal-windows-admin-mcp\projects\internal\windows-admin-mcp\.venv\lib\site-packages (from pyjwt[crypto]>=2.10.1->mcp<3,>=2.3->windows-admin-mcp==0.1.0) (51.0.1)
Requirement already satisfied: cffi>=2.0.0 in d:\factory\worktrees\internal-windows-admin-mcp\projects\internal\windows-admin-mcp\.venv\lib\site-packages (from cryptography>=3.4.0->pyjwt[crypto]>=2.10.1->mcp<3,>=2.3->windows-admin-mcp==0.1.0) (2.1.1)
Requirement already satisfied: pycparser in d:\factory\worktrees\internal-windows-admin-mcp\projects\internal\windows-admin-mcp\.venv\lib\site-packages (from cffi>=2.0.0->cryptography>=3.4.0->pyjwt[crypto]>=2.10.1->mcp<3,>=2.3->windows-admin-mcp==0.1.0) (3.12)
Requirement already satisfied: colorama>=0.4 in d:\factory\worktrees\internal-windows-admin-mcp\projects\internal\windows-admin-mcp\.venv\lib\site-packages (from pytest>=8->windows-admin-mcp==0.1.0) (0.4.6)
Requirement already satisfied: iniconfig>=2 in d:\factory\worktrees\internal-windows-admin-mcp\projects\internal\windows-admin-mcp\.venv\lib\site-packages (from pytest>=8->windows-admin-mcp==0.1.0) (2.3.1)
Requirement already satisfied: packaging>=24 in d:\factory\worktrees\internal-windows-admin-mcp\projects\internal\windows-admin-mcp\.venv\lib\site-packages (from pytest>=8->windows-admin-mcp==0.1.0) (26.4)
Requirement already satisfied: pluggy<2,>=1.6 in d:\factory\worktrees\internal-windows-admin-mcp\projects\internal\windows-admin-mcp\.venv\lib\site-packages (from pytest>=8->windows-admin-mcp==0.1.0) (1.7.0)
Requirement already satisfied: pygments>=2.15 in d:\factory\worktrees\internal-windows-admin-mcp\projects\internal\windows-admin-mcp\.venv\lib\site-packages (from pytest>=8->windows-admin-mcp==0.1.0) (2.21.0)
Requirement already satisfied: click>=7.0 in d:\factory\worktrees\internal-windows-admin-mcp\projects\internal\windows-admin-mcp\.venv\lib\site-packages (from uvicorn>=0.31.1->mcp<3,>=2.3->windows-admin-mcp==0.1.0) (8.5.1)
Building wheels for collected packages: windows-admin-mcp
  Building editable for windows-admin-mcp (pyproject.toml): started
  Building editable for windows-admin-mcp (pyproject.toml): finished with status 'done'
  Created wheel for windows-admin-mcp: filename=windows_admin_mcp-0.1.0-py3-none-any.whl size=14381 sha256=4f2bb5581abc5001a834351b8893b3aa633bdecdb6d5722ffb6001a8eec999f1
  Stored in directory: C:\Users\choat\AppData\Local\Temp\pip-ephem-wheel-cache-vz0o5xdp\wheels\49\ed\b5\20dc0efb0edd269e7b9538d5a42c21049422e101fbfa131f32
Successfully built windows-admin-mcp
Installing collected packages: windows-admin-mcp
  Attempting uninstall: windows-admin-mcp
    Found existing installation: windows-admin-mcp 0.1.0
    Uninstalling windows-admin-mcp-0.1.0:
      Successfully uninstalled windows-admin-mcp-0.1.0
Successfully installed windows-admin-mcp-0.1.0

[notice] A new release of pip is available: 25.2 -> 26.3.1
[notice] To update, run: python.exe -m pip install --upgrade pip
```

## build: `python -m ruff check . && python -m compileall -q src` -> exit 0 (0.3s)
```
All checks passed!
```

## test: `python -m pytest -q` -> exit 0 (85.0s)
```
.........s...........................................                    [100%]
52 passed, 1 skipped in 84.00s (0:01:24)
```

