@echo off
REM Builds CzechitClock.exe (no console, for show use) and CzechitClockConsole.exe (for --list-ports / --sniff).
REM Needs Python 3.10+ from python.org (tick "Add python.exe to PATH").
cd /d "%~dp0"
python -m pip install --upgrade pip
python -m pip uninstall -y pygame >nul 2>&1
python -m pip install -r requirements.txt pyinstaller || goto :err

python -m PyInstaller --noconfirm --onefile --noconsole --name CzechitClock czechit_clock.py || goto :err
python -m PyInstaller --noconfirm --onefile --console  --name CzechitClockConsole czechit_clock.py || goto :err

python -m PyInstaller --noconfirm --onefile --console  --name RS485Capture rs485_capture.py || goto :err

REM keep an existing dist\config.json (your COM ports and settings); only seed it on first build
if not exist dist\config.json copy config.json dist\config.json >nul
echo.
REM Web control page: allow port 8080 through Windows Firewall (needs admin; asks once)
netsh advfirewall firewall show rule name="Czechit Clock web" >nul 2>&1
if errorlevel 1 (
  choice /m "Allow the web control page (TCP 8080) through Windows Firewall"
  if not errorlevel 2 powershell -NoProfile -Command "Start-Process netsh -Verb RunAs -ArgumentList 'advfirewall firewall add rule name=\"Czechit Clock web\" dir=in action=allow protocol=TCP localport=8080 profile=any'"
)
echo.
echo Done. Your program is in the "dist" folder:
echo   dist\CzechitClock.exe          - the clock (reads dist\config.json)
echo   dist\CzechitClockConsole.exe   - same, plus a console for --list-ports / --sniff COMx
echo   dist\RS485Capture.exe       - raw RJ45 bus capture (--scan to find baud)
pause
exit /b 0

:err
echo BUILD FAILED - see messages above.
pause
exit /b 1
