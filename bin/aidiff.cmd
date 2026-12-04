@echo off
set "ROOT=%~dp0.."
where uv >nul 2>nul
if %errorlevel% equ 0 (
    uv run --no-project python "%ROOT%\scripts\redact_diff.py" %*
) else (
    python "%ROOT%\scripts\redact_diff.py" %*
)
exit /b %errorlevel%
