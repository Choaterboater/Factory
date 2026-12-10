PASS

# Gates

## install: `python -m pip install -e ".[dev]"` -> exit 0 (6.4s)
```
ady satisfied: httpcore==1.* in d:\factory\worktrees\internal-shortlinks-api\projects\internal\shortlinks-api\.venv\lib\site-packages (from httpx>=0.27->shortlinks-api==0.1.0) (1.0.9)
Requirement already satisfied: h11>=0.16 in d:\factory\worktrees\internal-shortlinks-api\projects\internal\shortlinks-api\.venv\lib\site-packages (from httpcore==1.*->httpx>=0.27->shortlinks-api==0.1.0) (0.16.0)
Requirement already satisfied: annotated-types>=0.6.0 in d:\factory\worktrees\internal-shortlinks-api\projects\internal\shortlinks-api\.venv\lib\site-packages (from pydantic>=2.9.0->fastapi>=0.115->shortlinks-api==0.1.0) (0.8.0)
Requirement already satisfied: pydantic-core==2.50.5 in d:\factory\worktrees\internal-shortlinks-api\projects\internal\shortlinks-api\.venv\lib\site-packages (from pydantic>=2.9.0->fastapi>=0.115->shortlinks-api==0.1.0) (2.50.5)
Requirement already satisfied: colorama>=0.4 in d:\factory\worktrees\internal-shortlinks-api\projects\internal\shortlinks-api\.venv\lib\site-packages (from pytest>=8->shortlinks-api==0.1.0) (0.4.6)
Requirement already satisfied: iniconfig>=2 in d:\factory\worktrees\internal-shortlinks-api\projects\internal\shortlinks-api\.venv\lib\site-packages (from pytest>=8->shortlinks-api==0.1.0) (2.3.1)
Requirement already satisfied: packaging>=24 in d:\factory\worktrees\internal-shortlinks-api\projects\internal\shortlinks-api\.venv\lib\site-packages (from pytest>=8->shortlinks-api==0.1.0) (26.4)
Requirement already satisfied: pluggy<2,>=1.6 in d:\factory\worktrees\internal-shortlinks-api\projects\internal\shortlinks-api\.venv\lib\site-packages (from pytest>=8->shortlinks-api==0.1.0) (1.7.0)
Requirement already satisfied: pygments>=2.15 in d:\factory\worktrees\internal-shortlinks-api\projects\internal\shortlinks-api\.venv\lib\site-packages (from pytest>=8->shortlinks-api==0.1.0) (2.21.0)
Requirement already satisfied: click>=7.0 in d:\factory\worktrees\internal-shortlinks-api\projects\internal\shortlinks-api\.venv\lib\site-packages (from uvicorn>=0.30->shortlinks-api==0.1.0) (8.5.1)
Building wheels for collected packages: shortlinks-api
  Building editable for shortlinks-api (pyproject.toml): started
  Building editable for shortlinks-api (pyproject.toml): finished with status 'done'
  Created wheel for shortlinks-api: filename=shortlinks_api-0.1.0-py3-none-any.whl size=2630 sha256=50aabb0eb17cdbbca9ae3e90c4967a2983c44e87ec2678a77f279c6efe193de8
  Stored in directory: C:\Users\choat\AppData\Local\Temp\pip-ephem-wheel-cache-kcvw0ftx\wheels\35\f5\ed\a24a76e08ebb015ce3e51840720a766203b01a74741ac94887
Successfully built shortlinks-api
Installing collected packages: shortlinks-api
  Attempting uninstall: shortlinks-api
    Found existing installation: shortlinks-api 0.1.0
    Uninstalling shortlinks-api-0.1.0:
      Successfully uninstalled shortlinks-api-0.1.0
Successfully installed shortlinks-api-0.1.0

[notice] A new release of pip is available: 25.2 -> 26.3
[notice] To update, run: python.exe -m pip install --upgrade pip
```

## build: `python -m ruff check . && python -m compileall -q src` -> exit 0 (0.3s)
```
All checks passed!
```

## test: `python -m pytest -q` -> exit 0 (5.9s)
```
........................................................................ [ 45%]
........................................................................ [ 91%]
.............                                                            [100%]
============================== warnings summary ===============================
.venv\Lib\site-packages\fastapi\testclient.py:1
  D:\factory\worktrees\internal-shortlinks-api\projects\internal\shortlinks-api\.venv\Lib\site-packages\fastapi\testclient.py:1: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
    from starlette.testclient import TestClient as TestClient  # noqa

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
157 passed, 1 warning in 5.12s
```

