@echo off
setlocal
cd /d "%~dp0"

REM Studio runs on 8090: a Windows svchost holds 127.0.0.1:8080 on this machine.
set STUDIO_PORT=8090
set PG_PORT=54329
set ENGINE_PORT=8765
set VENV=backend\.venv

echo [denpdf] studio will use port %STUDIO_PORT%

REM --- node deps (skip if already installed) ---
if not exist node_modules (
  echo [denpdf] installing node deps...
  call npm install --no-audit --no-fund
)

REM --- python venv (rebuild if missing) ---
if not exist "%VENV%\Scripts\python.exe" (
  echo [denpdf] creating python venv...
  python -m venv "%VENV%"
)

REM uvloop won't build on Windows; install everything else from a filtered list
REM so a fresh clone that still pins uvloop also works here.
findstr /v /i "uvloop" backend\requirements.txt > backend\requirements.windows.txt
"%VENV%\Scripts\python.exe" -m pip install --upgrade pip -q
"%VENV%\Scripts\python.exe" -m pip install -r backend\requirements.windows.txt -q
del backend\requirements.windows.txt 2>nul

REM --- 1. postgres wire (pglite) ---
echo [denpdf] starting postgres wire on :%PG_PORT%
start "denpdf-pg" /min cmd /c "node scripts\pglite-pg.mjs"
call :waitport %PG_PORT%

REM --- 2. engine (fastapi) ---
echo [denpdf] starting engine on :%ENGINE_PORT%
set DENPDF_DATABASE_URL=postgresql://postgres:***@127.0.0.1:%PG_PORT%/postgres
set DENPDF_STORE=data/denpdf/store
set PYTHONPATH=backend
start "denpdf-engine" /min cmd /c ""%VENV%\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port %ENGINE_PORT%"
call :waitport %ENGINE_PORT%

REM --- 3. studio (vite) ---
echo [denpdf] starting studio on :%STUDIO_PORT%
set VITE_AUTH_ENABLED=false
start "denpdf-studio" /min cmd /c "node node_modules\vite\bin\vite.js dev --host 0.0.0.0 --port %STUDIO_PORT%"

echo.
echo denPDF is up:
echo   Studio   http://127.0.0.1:%STUDIO_PORT%/
echo   Engine   http://127.0.0.1:%ENGINE_PORT%/health
echo   Postgres 127.0.0.1:%PG_PORT%
echo.
echo (stop with stop.bat — these run in their own windows)
goto :eof

:waitport
set PORT=%1
set /a N=0
:wp
  powershell -NoProfile -Command "try { (New-Object System.Net.Sockets.TcpClient('127.0.0.1',%PORT%)).Close(); exit 0 } catch { exit 1 }" >nul 2>&1
  if %errorlevel%==0 goto :eof
  timeout /t 1 >nul
  set /a N+=1
  if %N% gtr 40 (
    echo [denpdf] WARNING: port %PORT% did not open within 40s
    goto :eof
  )
goto :wp
