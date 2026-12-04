@echo off
set "ROOT=%~dp0.."
where uv >nul 2>nul
if %errorlevel% equ 0 (
    uv run --no-project python "%ROOT%\scripts\cli.py" %*
) else (
    python "%ROOT%\scripts\cli.py" %*
)
exit /b %errorlevel%
