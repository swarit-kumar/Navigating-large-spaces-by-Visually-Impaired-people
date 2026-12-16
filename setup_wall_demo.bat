@echo off
setlocal
cd /d "%~dp0"
echo Installing project requirements...
python -m pip install -r requirements.txt
if errorlevel 1 goto :error

echo.
echo Downloading SegFormer-B0 ADE20K model for offline demo use...
python scripts\download_wall_model.py
if errorlevel 1 goto :error

echo.
echo Setup complete. You can now run run_app.bat
pause
exit /b 0

:error
echo.
echo Setup failed. Check the error shown above.
pause
exit /b 1
