PASS

# Gates

## install: `python -m pip install -e ".[dev]"` -> exit 0 (7.2s)
```
:///D:/factory/worktrees/internal-registry-audit/projects/internal/registry-audit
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
Requirement already satisfied: pytest>=8 in d:\factory\worktrees\internal-registry-audit\projects\internal\registry-audit\.venv\lib\site-packages (from registry-audit==0.1.0) (9.2.0)
Requirement already satisfied: ruff>=0.6 in d:\factory\worktrees\internal-registry-audit\projects\internal\registry-audit\.venv\lib\site-packages (from registry-audit==0.1.0) (0.17.8)
Requirement already satisfied: colorama>=0.4 in d:\factory\worktrees\internal-registry-audit\projects\internal\registry-audit\.venv\lib\site-packages (from pytest>=8->registry-audit==0.1.0) (0.4.6)
Requirement already satisfied: iniconfig>=2 in d:\factory\worktrees\internal-registry-audit\projects\internal\registry-audit\.venv\lib\site-packages (from pytest>=8->registry-audit==0.1.0) (2.3.1)
Requirement already satisfied: packaging>=24 in d:\factory\worktrees\internal-registry-audit\projects\internal\registry-audit\.venv\lib\site-packages (from pytest>=8->registry-audit==0.1.0) (26.4)
Requirement already satisfied: pluggy<2,>=1.6 in d:\factory\worktrees\internal-registry-audit\projects\internal\registry-audit\.venv\lib\site-packages (from pytest>=8->registry-audit==0.1.0) (1.7.0)
Requirement already satisfied: pygments>=2.15 in d:\factory\worktrees\internal-registry-audit\projects\internal\registry-audit\.venv\lib\site-packages (from pytest>=8->registry-audit==0.1.0) (2.21.1)
Building wheels for collected packages: registry-audit
  Building editable for registry-audit (pyproject.toml): started
  Building editable for registry-audit (pyproject.toml): finished with status 'done'
  Created wheel for registry-audit: filename=registry_audit-0.1.0-py3-none-any.whl size=6060 sha256=2c3874f3f932838c384cce510d9fe8263328d8a01924e19a225f74ed9074ac48
  Stored in directory: C:\Users\choat\AppData\Local\Temp\pip-ephem-wheel-cache-5s1hxm4f\wheels\3d\9e\1b\9b110cfdfb2d17ee36ffcae7c085f60e3c9780827e280b215f
Successfully built registry-audit
Installing collected packages: registry-audit
  Attempting uninstall: registry-audit
    Found existing installation: registry-audit 0.1.0
    Uninstalling registry-audit-0.1.0:
      Successfully uninstalled registry-audit-0.1.0
Successfully installed registry-audit-0.1.0

[notice] A new release of pip is available: 25.2 -> 26.3.1
[notice] To update, run: python.exe -m pip install --upgrade pip
```

## build: `python -m ruff check . && python -m compileall -q src` -> exit 0 (0.2s)
```
All checks passed!
```

## test: `python -m pytest -q` -> exit 0 (3.5s)
```
........................................................................ [ 93%]
.....                                                                    [100%]
77 passed in 3.08s
```

