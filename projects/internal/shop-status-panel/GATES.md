PASS

# Gates

## install: `python -m pip install -e ".[dev]"` -> exit 0 (6.6s)
```
te-packages (from httpx>=0.27->shop-status-panel==0.1.0) (1.0.9)
Requirement already satisfied: h11>=0.16 in d:\factory\worktrees\internal-shop-status-panel\projects\internal\shop-status-panel\.venv\lib\site-packages (from httpcore==1.*->httpx>=0.27->shop-status-panel==0.1.0) (0.16.0)
Requirement already satisfied: annotated-types>=0.6.0 in d:\factory\worktrees\internal-shop-status-panel\projects\internal\shop-status-panel\.venv\lib\site-packages (from pydantic>=2.9.0->fastapi>=0.115->shop-status-panel==0.1.0) (0.8.0)
Requirement already satisfied: pydantic-core==2.50.5 in d:\factory\worktrees\internal-shop-status-panel\projects\internal\shop-status-panel\.venv\lib\site-packages (from pydantic>=2.9.0->fastapi>=0.115->shop-status-panel==0.1.0) (2.50.5)
Requirement already satisfied: colorama>=0.4 in d:\factory\worktrees\internal-shop-status-panel\projects\internal\shop-status-panel\.venv\lib\site-packages (from pytest>=8->shop-status-panel==0.1.0) (0.4.6)
Requirement already satisfied: iniconfig>=2 in d:\factory\worktrees\internal-shop-status-panel\projects\internal\shop-status-panel\.venv\lib\site-packages (from pytest>=8->shop-status-panel==0.1.0) (2.3.1)
Requirement already satisfied: packaging>=24 in d:\factory\worktrees\internal-shop-status-panel\projects\internal\shop-status-panel\.venv\lib\site-packages (from pytest>=8->shop-status-panel==0.1.0) (26.4)
Requirement already satisfied: pluggy<2,>=1.6 in d:\factory\worktrees\internal-shop-status-panel\projects\internal\shop-status-panel\.venv\lib\site-packages (from pytest>=8->shop-status-panel==0.1.0) (1.7.0)
Requirement already satisfied: pygments>=2.15 in d:\factory\worktrees\internal-shop-status-panel\projects\internal\shop-status-panel\.venv\lib\site-packages (from pytest>=8->shop-status-panel==0.1.0) (2.21.0)
Requirement already satisfied: click>=7.0 in d:\factory\worktrees\internal-shop-status-panel\projects\internal\shop-status-panel\.venv\lib\site-packages (from uvicorn>=0.30->shop-status-panel==0.1.0) (8.5.1)
Building wheels for collected packages: shop-status-panel
  Building editable for shop-status-panel (pyproject.toml): started
  Building editable for shop-status-panel (pyproject.toml): finished with status 'done'
  Created wheel for shop-status-panel: filename=shop_status_panel-0.1.0-py3-none-any.whl size=4132 sha256=c9ba096fc1408f1344d1f9da842c61f932d0d392af86fe7f8e70ad59b88e92b8
  Stored in directory: C:\Users\choat\AppData\Local\Temp\pip-ephem-wheel-cache-x1kbwl8z\wheels\69\e9\21\ea4cb6a8059fa2871d00e30f43de2340027465c6e711f87a7c
Successfully built shop-status-panel
Installing collected packages: shop-status-panel
  Attempting uninstall: shop-status-panel
    Found existing installation: shop-status-panel 0.1.0
    Uninstalling shop-status-panel-0.1.0:
      Successfully uninstalled shop-status-panel-0.1.0
Successfully installed shop-status-panel-0.1.0

[notice] A new release of pip is available: 25.2 -> 26.3.1
[notice] To update, run: python.exe -m pip install --upgrade pip
```

## build: `python -m ruff check . && python -m compileall -q src` -> exit 0 (0.2s)
```
All checks passed!
```

## test: `python -m pytest -q` -> exit 0 (2.6s)
```
.............................................................            [100%]
============================== warnings summary ===============================
.venv\Lib\site-packages\fastapi\testclient.py:1
  D:\factory\worktrees\internal-shop-status-panel\projects\internal\shop-status-panel\.venv\Lib\site-packages\fastapi\testclient.py:1: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
    from starlette.testclient import TestClient as TestClient  # noqa

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
61 passed, 1 warning in 1.39s
```

