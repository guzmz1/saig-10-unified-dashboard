@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  Unified Alert Dashboard & Human Review Loop (Port 8010)
echo  100%% Local Offline | Zero Face Recognition | Human Review
echo ============================================================

set "PY_CMD=python"
where python >nul 2>&1
if errorlevel 1 (
    if exist "C:\Users\bloom\AppData\Local\Programs\Python\Python312\python.exe" (
        set "PY_CMD=C:\Users\bloom\AppData\Local\Programs\Python\Python312\python.exe"
    ) else (
        echo [ERROR] Python 3.10+ not found in PATH. Please install Python first.
        pause
        exit /b 1
    )
)

echo [1/3] Checking Python dependencies...
"%PY_CMD%" -c "import fastapi, uvicorn, PIL, httpx, pydantic" >nul 2>&1
if errorlevel 1 (
    echo [INFO] Installing missing dependencies from requirements.txt...
    "%PY_CMD%" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Failed to install dependencies.
        pause
        exit /b 1
    )
)

echo [2/3] Initializing SQLite database and synthetic non-PII frames...
"%PY_CMD%" -m backend.seed_data

echo [3/3] Starting FastAPI server on http://127.0.0.1:8010 ...
start "" cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:8010"
"%PY_CMD%" -m uvicorn backend.main:app --host 127.0.0.1 --port 8010

endlocal
