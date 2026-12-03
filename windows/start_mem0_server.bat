@echo off
title mem0 MCP server (streamable-http :8090)
rem Always work in THIS directory (the folder holding the .bat): the launch line below uses
rem relative paths (.venv\Scripts\python.exe, mem0_mcp_server.py). "cd /d" also covers Task
rem Scheduler launches, whose working directory is not this folder.
cd /d "%~dp0"
rem HF_ENDPOINT: use China mirror for model hub (only matters if model not cached yet)
set HF_ENDPOINT=https://hf-mirror.com
rem HF_HUB_OFFLINE=1: model already cached, skip ALL hub network checks on startup.
rem If you switch embedder model later, DELETE the next line so it can download.
set HF_HUB_OFFLINE=1
echo ============================================
echo  mem0 MCP server - streamable-http
echo  URL: http://127.0.0.1:8090/mcp
echo  Keep this window OPEN (closing stops server)
echo ============================================
.venv\Scripts\python.exe mem0_mcp_server.py
echo.
echo Server exited. If this was unexpected, the error is above.
pause
