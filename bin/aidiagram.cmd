@echo off
set "ROOT=%~dp0.."
where uv >nul 2>nul
if %errorlevel% equ 0 (
    uv run --no-project python "%ROOT%\scripts\diagram_generator.py" %*
) else (
    python "%ROOT%\scripts\diagram_generator.py" %*
)
exit /b %errorlevel%
