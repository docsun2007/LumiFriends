param([string]$Compiler = "${env:ProgramFiles(x86)}\NSIS\makensis.exe")
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
if (!(Test-Path $Compiler)) { throw 'Set -Compiler to NSIS 3.11 makensis.exe' }
py -3.12 -c "import sys; assert sys.version_info[:3] == (3,12,10), sys.version"
if ($LASTEXITCODE) { throw 'CPython 3.12.10 x64 is required for the recorded build' }
py -3.12 -m venv .buildenv
$Python = Join-Path $PWD '.buildenv\Scripts\python.exe'
& $Python -m pip install --disable-pip-version-check -r requirements-build.txt
if ($LASTEXITCODE) { throw 'Dependency setup failed' }
& $Python scripts\prepare_runtime.py
if ($LASTEXITCODE) { throw 'Animation preparation failed' }
& $Python scripts\collect_licenses.py
if ($LASTEXITCODE) { throw 'License collection failed' }
& $Python -m PyInstaller --clean --noconfirm --workpath .build --distpath dist packaging\LumiFriends.spec
if ($LASTEXITCODE) { throw 'PyInstaller failed' }
Copy-Item '用户说明.md' dist\LumiFriends
& $Compiler packaging\LumiFriends.nsi
if ($LASTEXITCODE) { throw 'NSIS failed' }
& $Python scripts\make_portable.py
if ($LASTEXITCODE) { throw 'Portable archive creation failed' }
