@echo off
set "ROOT=%~dp0.."
where uv >nul 2>nul
if %errorlevel% equ 0 (
    uv run --no-project python "%ROOT%\scripts\smart_test_runner.py" %*
) else (
    python "%ROOT%\scripts\smart_test_runner.py" %*
)
exit /b %errorlevel%
