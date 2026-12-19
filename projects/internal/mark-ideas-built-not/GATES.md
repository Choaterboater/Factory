PASS

# Gates

## install: `npm install --no-audit --no-fund` -> exit 0 (13.1s)
```
added 118 packages in 13s
npm warn install-scripts 1 package has install scripts not yet covered by allowScripts:
npm warn install-scripts   esbuild@0.28.2 (postinstall: node install.js)
npm warn install-scripts
npm warn install-scripts Run `npm install-scripts ls` to review, or `npm install-scripts approve <pkg>` to allow.
```

## build: `npm run build` -> exit 0 (1.7s)
```
> mark-ideas-built-not@0.1.0 build
> tsc --noEmit && vite build && tsc -p tsconfig.server.json

[36mvite v8.4.4 [32mbuilding client environment for production...[36m[39m
transforming...
✓ 17 modules transformed.
rendering chunks...
computing gzip size...
dist/index.html                   0.71 kB │ gzip:  0.44 kB
dist/assets/index-C9ewGmJF.css    0.54 kB │ gzip:  0.32 kB
dist/assets/index-BHpECKQm.js   219.69 kB │ gzip: 68.75 kB

[32m✓ built in 116ms[39m
```

## test: `npm test` -> exit 0 (2.0s)
```
> mark-ideas-built-not@0.1.0 test
> vitest run


 RUN  v5.1.2 D:/factory/worktrees/internal-mark-ideas-built-not/projects/internal/mark-ideas-built-not


 Test Files  2 passed (2)
      Tests  7 passed (7)
   Start at  09:07:38
   Duration  1.27s (environment 68%, import 17%, tests 11%, transform 4%, worker 1%)
```

