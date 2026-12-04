@echo off
set "ROOT=%~dp0.."
where uv >nul 2>nul
if %errorlevel% equ 0 (
    uv run --no-project python "%ROOT%\scripts\check_variable_names.py" %*
) else (
    python "%ROOT%\scripts\check_variable_names.py" %*
)
exit /b %errorlevel%
