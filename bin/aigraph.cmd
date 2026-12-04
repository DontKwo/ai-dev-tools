@echo off
set "ROOT=%~dp0.."
where uv >nul 2>nul
if %errorlevel% equ 0 (
    uv run --no-project python "%ROOT%\scripts\code_review_graph.py" %*
) else (
    python "%ROOT%\scripts\code_review_graph.py" %*
)
exit /b %errorlevel%
