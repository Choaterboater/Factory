# Build and test the host side with MSVC (Windows). On Linux/macOS: cmake -B build -G Ninja && cmake --build build && ctest --test-dir build
param([switch]$NoTest)
$ErrorActionPreference = 'Stop'
$vs = & "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe" -latest -property installationPath
$vcvars = Join-Path $vs 'VC\Auxiliary\Build\vcvars64.bat'
$root = $PSScriptRoot
$cmd = "`"$vcvars`" >nul && cmake -S `"$root`" -B `"$root\build`" -G Ninja -DCMAKE_BUILD_TYPE=Release && cmake --build `"$root\build`""
if (-not $NoTest) { $cmd += " && ctest --test-dir `"$root\build`" --output-on-failure" }
cmd /c $cmd
exit $LASTEXITCODE
