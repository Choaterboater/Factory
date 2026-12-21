PASS

# Gates

## install: `python -m pip install -e ".[dev]"` -> exit 0 (6.0s)
```
g editable metadata (pyproject.toml): finished with status 'done'
Requirement already satisfied: paho-mqtt>=2.0 in .\.venv\Lib\site-packages (from btbattery==0.1.0) (2.2.0)
Requirement already satisfied: winrt-runtime in .\.venv\Lib\site-packages (from btbattery==0.1.0) (4.2.1)
Requirement already satisfied: winrt-windows-devices-enumeration in .\.venv\Lib\site-packages (from btbattery==0.1.0) (4!10.0.28000.3231)
Requirement already satisfied: winrt-windows-foundation in .\.venv\Lib\site-packages (from btbattery==0.1.0) (4!10.0.28000.3231)
Requirement already satisfied: hypothesis>=6 in .\.venv\Lib\site-packages (from btbattery==0.1.0) (6.177.1)
Requirement already satisfied: pytest>=8 in .\.venv\Lib\site-packages (from btbattery==0.1.0) (9.2.0)
Requirement already satisfied: ruff>=0.6 in .\.venv\Lib\site-packages (from btbattery==0.1.0) (0.17.8)
Requirement already satisfied: sortedcontainers<3.0.0,>=2.1.0 in .\.venv\Lib\site-packages (from hypothesis>=6->btbattery==0.1.0) (2.4.0)
Requirement already satisfied: colorama>=0.4 in .\.venv\Lib\site-packages (from pytest>=8->btbattery==0.1.0) (0.4.6)
Requirement already satisfied: iniconfig>=2 in .\.venv\Lib\site-packages (from pytest>=8->btbattery==0.1.0) (2.3.1)
Requirement already satisfied: packaging>=24 in .\.venv\Lib\site-packages (from pytest>=8->btbattery==0.1.0) (26.4)
Requirement already satisfied: pluggy<2,>=1.6 in .\.venv\Lib\site-packages (from pytest>=8->btbattery==0.1.0) (1.7.0)
Requirement already satisfied: pygments>=2.15 in .\.venv\Lib\site-packages (from pytest>=8->btbattery==0.1.0) (2.21.0)
Requirement already satisfied: typing_extensions>=4.13.0 in .\.venv\Lib\site-packages (from winrt-runtime->btbattery==0.1.0) (4.16.0)
Requirement already satisfied: winrt-windows-foundation-collections>=4!10.0.28000.3231 in .\.venv\Lib\site-packages (from winrt-windows-devices-enumeration->btbattery==0.1.0) (4!10.0.28000.3231)
Requirement already satisfied: winrt-windows-storage-streams>=4!10.0.28000.3231 in .\.venv\Lib\site-packages (from winrt-windows-devices-enumeration->btbattery==0.1.0) (4!10.0.28000.3231)
Building wheels for collected packages: btbattery
  Building editable for btbattery (pyproject.toml): started
  Building editable for btbattery (pyproject.toml): finished with status 'done'
  Created wheel for btbattery: filename=btbattery-0.1.0-py3-none-any.whl size=4938 sha256=549961fcee300f52bfe53dafdc08c38196b07de9a439292c825c7ec7fdca9657
  Stored in directory: C:\Users\choat\AppData\Local\Temp\pip-ephem-wheel-cache-drzmp70p\wheels\f2\bd\69\772af33df9bed2d1e264fd8417a4cbb430a120e14b1d607d0d
Successfully built btbattery
Installing collected packages: btbattery
  Attempting uninstall: btbattery
    Found existing installation: btbattery 0.1.0
    Uninstalling btbattery-0.1.0:
      Successfully uninstalled btbattery-0.1.0
Successfully installed btbattery-0.1.0

[notice] A new release of pip is available: 26.2.1 -> 26.3.1
[notice] To update, run: python.exe -m pip install --upgrade pip
```

## build: `python -m ruff check . && python -m compileall -q src` -> exit 0 (0.3s)
```
All checks passed!
```

## test: `python -m pytest -q` -> exit 0 (39.9s)
```
........................................................................ [ 51%]
....................................................................     [100%]
140 passed in 39.45s
```

