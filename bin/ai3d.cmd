@echo off
set "ROOT=%~dp0.."
where uv >nul 2>nul
if %errorlevel% equ 0 (
    uv run --no-project python "%ROOT%\scripts\model3d_tool.py" %*
) else (
    python "%ROOT%\scripts\model3d_tool.py" %*
)
exit /b %errorlevel%
