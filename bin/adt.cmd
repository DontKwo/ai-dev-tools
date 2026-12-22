@echo off
set "ROOT=%~dp0.."
set "PYTHONPATH=%ROOT%\src;%PYTHONPATH%"
where uv >nul 2>nul
if %errorlevel% equ 0 (
    uv run --no-project python -m adt.cli.main %*
) else (
    python -m adt.cli.main %*
)
exit /b %errorlevel%
