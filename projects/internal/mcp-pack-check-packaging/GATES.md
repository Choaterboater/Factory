PASS

# Gates

## install: `python -m pip install -e ".[dev]"` -> exit 0 (6.1s)
```
ack-check-packaging==0.1.0) (26.1.0)
Requirement already satisfied: jsonschema-specifications>=2023.03.6 in d:\factory\worktrees\internal-mcp-pack-check-packaging\projects\internal\mcp-pack-check-packaging\.venv\lib\site-packages (from jsonschema>=4.18->mcp-pack-check-packaging==0.1.0) (2025.9.1)
Requirement already satisfied: referencing>=0.28.4 in d:\factory\worktrees\internal-mcp-pack-check-packaging\projects\internal\mcp-pack-check-packaging\.venv\lib\site-packages (from jsonschema>=4.18->mcp-pack-check-packaging==0.1.0) (0.37.0)
Requirement already satisfied: rpds-py>=0.25.0 in d:\factory\worktrees\internal-mcp-pack-check-packaging\projects\internal\mcp-pack-check-packaging\.venv\lib\site-packages (from jsonschema>=4.18->mcp-pack-check-packaging==0.1.0) (2026.12.2)
Requirement already satisfied: colorama>=0.4 in d:\factory\worktrees\internal-mcp-pack-check-packaging\projects\internal\mcp-pack-check-packaging\.venv\lib\site-packages (from pytest>=8->mcp-pack-check-packaging==0.1.0) (0.4.6)
Requirement already satisfied: iniconfig>=2 in d:\factory\worktrees\internal-mcp-pack-check-packaging\projects\internal\mcp-pack-check-packaging\.venv\lib\site-packages (from pytest>=8->mcp-pack-check-packaging==0.1.0) (2.3.1)
Requirement already satisfied: packaging>=24 in d:\factory\worktrees\internal-mcp-pack-check-packaging\projects\internal\mcp-pack-check-packaging\.venv\lib\site-packages (from pytest>=8->mcp-pack-check-packaging==0.1.0) (26.4)
Requirement already satisfied: pluggy<2,>=1.6 in d:\factory\worktrees\internal-mcp-pack-check-packaging\projects\internal\mcp-pack-check-packaging\.venv\lib\site-packages (from pytest>=8->mcp-pack-check-packaging==0.1.0) (1.7.0)
Requirement already satisfied: pygments>=2.15 in d:\factory\worktrees\internal-mcp-pack-check-packaging\projects\internal\mcp-pack-check-packaging\.venv\lib\site-packages (from pytest>=8->mcp-pack-check-packaging==0.1.0) (2.21.1)
Building wheels for collected packages: mcp-pack-check-packaging
  Building editable for mcp-pack-check-packaging (pyproject.toml): started
  Building editable for mcp-pack-check-packaging (pyproject.toml): finished with status 'done'
  Created wheel for mcp-pack-check-packaging: filename=mcp_pack_check_packaging-0.1.0-py3-none-any.whl size=5103 sha256=39f7a20053922e03fb04db0ae04e460dede90f9660dc459772cafc303e1b2100
  Stored in directory: C:\Users\choat\AppData\Local\Temp\pip-ephem-wheel-cache-5j8a9pli\wheels\16\51\41\2fca80a370cf4ce420ae3059ecd2f51ebae33b0749ece0cb4b
Successfully built mcp-pack-check-packaging
Installing collected packages: mcp-pack-check-packaging
  Attempting uninstall: mcp-pack-check-packaging
    Found existing installation: mcp-pack-check-packaging 0.1.0
    Uninstalling mcp-pack-check-packaging-0.1.0:
      Successfully uninstalled mcp-pack-check-packaging-0.1.0
Successfully installed mcp-pack-check-packaging-0.1.0

[notice] A new release of pip is available: 25.2 -> 26.3.1
[notice] To update, run: python.exe -m pip install --upgrade pip
```

## build: `python -m ruff check . && python -m compileall -q src` -> exit 0 (0.2s)
```
All checks passed!
```

## test: `python -m pytest -q` -> exit 0 (67.8s)
```
....................................................                     [100%]
52 passed in 67.40s (0:01:07)
```

