@echo off
setlocal
pushd "%~dp0" || exit /b 1
where py >nul 2>nul
if errorlevel 1 (
    python -m packready ui %*
) else (
    py -3 -m packready ui %*
)
if errorlevel 1 (
    echo PackReady needs Python 3.11 or newer. See README.md for setup.
    pause
)
popd
