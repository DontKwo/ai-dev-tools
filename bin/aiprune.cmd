@echo off
set "ROOT=%~dp0.."
where uv >nul 2>nul
if %errorlevel% equ 0 (
    uv run --no-project python "%ROOT%\scripts\prune_dead_code.py" %*
) else (
    python "%ROOT%\scripts\prune_dead_code.py" %*
)
exit /b %errorlevel%
