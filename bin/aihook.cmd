@echo off
set "ROOT=%~dp0.."
where uv >nul 2>nul
if %errorlevel% equ 0 (
    uv run --no-project python "%ROOT%\scripts\install_antigravity_hooks.py" %*
) else (
    python "%ROOT%\scripts\install_antigravity_hooks.py" %*
)
exit /b %errorlevel%
