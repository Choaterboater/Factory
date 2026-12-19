PASS

# Gates

## build: `pwsh -NoProfile -File build.ps1` -> exit 0 (3.5s)
```
-- Configuring done (0.1s)
-- Generating done (0.0s)
-- Build files have been written to: D:/factory/worktrees/nes-project-nes-cart-jukebox/projects/nes-project/nes-cart-jukebox/build
ninja: no work to do.
Test project D:/factory/worktrees/nes-project-nes-cart-jukebox/projects/nes-project/nes-cart-jukebox/build
    Start 1: core
1/1 Test #1: core .............................   Passed    0.90 sec

100% tests passed out of 1

Total Test time (real) =   0.90 sec
```

## test: `python -m pytest -q tests` -> exit 0 (11.4s)
```
........................................................................ [ 75%]
........................                                                 [100%]
96 passed in 10.52s
```

