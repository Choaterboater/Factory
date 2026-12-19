PASS

# Gates

## install: `python -m pip install -e ".[dev]"` -> exit 0 (6.0s)
```
ing build dependencies: finished with status 'done'
  Checking if build backend supports build_editable: started
  Checking if build backend supports build_editable: finished with status 'done'
  Getting requirements to build editable: started
  Getting requirements to build editable: finished with status 'done'
  Installing backend dependencies: started
  Installing backend dependencies: finished with status 'done'
  Preparing editable metadata (pyproject.toml): started
  Preparing editable metadata (pyproject.toml): finished with status 'done'
Requirement already satisfied: pytest>=8 in d:\factory\worktrees\internal-model-safety-check\projects\internal\model-safety-check\.venv\lib\site-packages (from model-safety-check==0.1.0) (9.2.0)
Requirement already satisfied: ruff>=0.6 in d:\factory\worktrees\internal-model-safety-check\projects\internal\model-safety-check\.venv\lib\site-packages (from model-safety-check==0.1.0) (0.17.8)
Requirement already satisfied: colorama>=0.4 in d:\factory\worktrees\internal-model-safety-check\projects\internal\model-safety-check\.venv\lib\site-packages (from pytest>=8->model-safety-check==0.1.0) (0.4.6)
Requirement already satisfied: iniconfig>=2 in d:\factory\worktrees\internal-model-safety-check\projects\internal\model-safety-check\.venv\lib\site-packages (from pytest>=8->model-safety-check==0.1.0) (2.3.1)
Requirement already satisfied: packaging>=24 in d:\factory\worktrees\internal-model-safety-check\projects\internal\model-safety-check\.venv\lib\site-packages (from pytest>=8->model-safety-check==0.1.0) (26.4)
Requirement already satisfied: pluggy<2,>=1.6 in d:\factory\worktrees\internal-model-safety-check\projects\internal\model-safety-check\.venv\lib\site-packages (from pytest>=8->model-safety-check==0.1.0) (1.7.0)
Requirement already satisfied: pygments>=2.15 in d:\factory\worktrees\internal-model-safety-check\projects\internal\model-safety-check\.venv\lib\site-packages (from pytest>=8->model-safety-check==0.1.0) (2.21.0)
Building wheels for collected packages: model-safety-check
  Building editable for model-safety-check (pyproject.toml): started
  Building editable for model-safety-check (pyproject.toml): finished with status 'done'
  Created wheel for model-safety-check: filename=model_safety_check-0.1.0-py3-none-any.whl size=5936 sha256=70d44db47a1f0ea15072b9a9a867bc06654f1a611cc60e1cb7cedb219e0f09f0
  Stored in directory: C:\Users\choat\AppData\Local\Temp\pip-ephem-wheel-cache-v4oxh4vt\wheels\0d\f0\c1\fc6aa845aa486baeaa82783c557c6531dc00d8d80f1e99e066
Successfully built model-safety-check
Installing collected packages: model-safety-check
  Attempting uninstall: model-safety-check
    Found existing installation: model-safety-check 0.1.0
    Uninstalling model-safety-check-0.1.0:
      Successfully uninstalled model-safety-check-0.1.0
Successfully installed model-safety-check-0.1.0

[notice] A new release of pip is available: 25.2 -> 26.3.1
[notice] To update, run: python.exe -m pip install --upgrade pip
```

## build: `python -m ruff check . && python -m compileall -q src` -> exit 0 (0.2s)
```
All checks passed!
```

## test: `python -m pytest -q` -> exit 0 (17.2s)
```
........................................................................ [ 66%]
.....................................                                    [100%]
109 passed in 16.82s
```

