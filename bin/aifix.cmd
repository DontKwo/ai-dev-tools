@echo off
set "ROOT=%~dp0.."
where uv >nul 2>nul
if %errorlevel% equ 0 (
    uv run --no-project python "%ROOT%\scripts\lint_fixer.py" %*
) else (
    python "%ROOT%\scripts\lint_fixer.py" %*
)
exit /b %errorlevel%
