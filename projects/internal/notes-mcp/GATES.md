PASS

# Gates

## install: `python -m pip install -e ".[dev]"` -> exit 0 (13.6s)
```
otes-mcp\.venv\lib\site-packages (from pydantic>=2.12.0->mcp<3,>=2.3->notes-mcp==0.1.0) (0.8.0)
Requirement already satisfied: pydantic-core==2.50.5 in d:\factory\worktrees\internal-notes-mcp\projects\internal\notes-mcp\.venv\lib\site-packages (from pydantic>=2.12.0->mcp<3,>=2.3->notes-mcp==0.1.0) (2.50.5)
Requirement already satisfied: cryptography>=3.4.0 in d:\factory\worktrees\internal-notes-mcp\projects\internal\notes-mcp\.venv\lib\site-packages (from pyjwt[crypto]>=2.10.1->mcp<3,>=2.3->notes-mcp==0.1.0) (51.0.1)
Requirement already satisfied: cffi>=2.0.0 in d:\factory\worktrees\internal-notes-mcp\projects\internal\notes-mcp\.venv\lib\site-packages (from cryptography>=3.4.0->pyjwt[crypto]>=2.10.1->mcp<3,>=2.3->notes-mcp==0.1.0) (2.1.1)
Requirement already satisfied: pycparser in d:\factory\worktrees\internal-notes-mcp\projects\internal\notes-mcp\.venv\lib\site-packages (from cffi>=2.0.0->cryptography>=3.4.0->pyjwt[crypto]>=2.10.1->mcp<3,>=2.3->notes-mcp==0.1.0) (3.12)
Requirement already satisfied: colorama>=0.4 in d:\factory\worktrees\internal-notes-mcp\projects\internal\notes-mcp\.venv\lib\site-packages (from pytest>=8->notes-mcp==0.1.0) (0.4.6)
Requirement already satisfied: iniconfig>=2 in d:\factory\worktrees\internal-notes-mcp\projects\internal\notes-mcp\.venv\lib\site-packages (from pytest>=8->notes-mcp==0.1.0) (2.3.1)
Requirement already satisfied: packaging>=24 in d:\factory\worktrees\internal-notes-mcp\projects\internal\notes-mcp\.venv\lib\site-packages (from pytest>=8->notes-mcp==0.1.0) (26.4)
Requirement already satisfied: pluggy<2,>=1.6 in d:\factory\worktrees\internal-notes-mcp\projects\internal\notes-mcp\.venv\lib\site-packages (from pytest>=8->notes-mcp==0.1.0) (1.7.0)
Requirement already satisfied: pygments>=2.15 in d:\factory\worktrees\internal-notes-mcp\projects\internal\notes-mcp\.venv\lib\site-packages (from pytest>=8->notes-mcp==0.1.0) (2.21.0)
Requirement already satisfied: click>=7.0 in d:\factory\worktrees\internal-notes-mcp\projects\internal\notes-mcp\.venv\lib\site-packages (from uvicorn>=0.31.1->mcp<3,>=2.3->notes-mcp==0.1.0) (8.5.1)
Building wheels for collected packages: notes-mcp
  Building editable for notes-mcp (pyproject.toml): started
  Building editable for notes-mcp (pyproject.toml): finished with status 'done'
  Created wheel for notes-mcp: filename=notes_mcp-0.1.0-py3-none-any.whl size=3214 sha256=ffdc95d59dd7d5ee1570f159e7b0a1d5ff588c268958307422cb59813b529cc3
  Stored in directory: C:\Users\choat\AppData\Local\Temp\pip-ephem-wheel-cache-8iab60br\wheels\41\b4\ed\adf66f42517358c69f6aa7380862019cdb9047418f8191464c
Successfully built notes-mcp
Installing collected packages: notes-mcp
  Attempting uninstall: notes-mcp
    Found existing installation: notes-mcp 0.1.0
    Uninstalling notes-mcp-0.1.0:
      Successfully uninstalled notes-mcp-0.1.0
Successfully installed notes-mcp-0.1.0

[notice] A new release of pip is available: 25.2 -> 26.3.1
[notice] To update, run: python.exe -m pip install --upgrade pip
```

## build: `python -m ruff check . && python -m compileall -q src` -> exit 0 (0.6s)
```
All checks passed!
```

## test: `python -m pytest -q` -> exit 0 (37.9s)
```
........................................................................ [ 57%]
.....................................................                    [100%]
125 passed in 36.10s
```

