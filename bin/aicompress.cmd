@echo off
set "ROOT=%~dp0.."
where uv >nul 2>nul
if %errorlevel% equ 0 (
    uv run --no-project python "%ROOT%\scripts\token_compressor.py" %*
) else (
    python "%ROOT%\scripts\token_compressor.py" %*
)
exit /b %errorlevel%
