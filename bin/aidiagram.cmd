@echo off
where uv >nul 2>&1
if %errorlevel% equ 0 (
    uv run --no-project python "%~dp0..\scripts\diagram_generator.py" %*
) else (
    python "%~dp0..\scripts\diagram_generator.py" %*
)
