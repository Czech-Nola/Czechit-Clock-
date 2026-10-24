@echo off
REM Builds the clock as a FOLDER (not a single self-extracting .exe - far fewer antivirus false alarms,
REM and it starts faster):
REM   dist\CzechitClock\CzechitClock.exe          the clock (no console, for show use)
REM   dist\CzechitClock\CzechitClockConsole.exe   same + console, for --list-ports / --sniff / --replay
REM   dist\CzechitClock\RS485Capture.exe          raw RJ45 bus capture
REM   dist\CzechitClock\_internal\                support files shared by all three - keep it next to them
REM Copy the whole dist\CzechitClock folder to the show PC.
REM Needs Python 3.10+ from python.org (tick "Add python.exe to PATH").
setlocal
cd /d "%~dp0"
set OUT=dist\CzechitClock
set KEEP=build\_keep

python -m pip install --upgrade pip
python -m pip uninstall -y pygame >nul 2>&1
python -m pip install -r requirements.txt pyinstaller || goto :err

REM PyInstaller wipes the output folder - park your settings first
if exist "%KEEP%" rmdir /s /q "%KEEP%"
mkdir "%KEEP%"
for %%F in (config.json window_state.json) do if exist "%OUT%\%%F" copy /y "%OUT%\%%F" "%KEEP%\" >nul
REM settings from the old single-file build (dist\config.json) move into the new folder once
if not exist "%KEEP%\config.json" if exist dist\config.json copy /y dist\config.json "%KEEP%\" >nul
if not exist "%KEEP%\window_state.json" if exist dist\window_state.json copy /y dist\window_state.json "%KEEP%\" >nul

python -m PyInstaller --noconfirm --onedir --noconsole --name CzechitClock czechit_clock.py || goto :err
python -m PyInstaller --noconfirm --onedir --console --name CzechitClockConsole --distpath build\_parts --workpath build\_wc czechit_clock.py || goto :err
python -m PyInstaller --noconfirm --onedir --console --name RS485Capture --distpath build\_parts --workpath build\_wr rs485_capture.py || goto :err

REM merge the console and capture programs into the same folder (they share _internal)
xcopy /e /i /y /q build\_parts\CzechitClockConsole "%OUT%" >nul || goto :err
xcopy /e /i /y /q build\_parts\RS485Capture "%OUT%" >nul || goto :err
xcopy /e /i /y /q samples "%OUT%\samples" >nul

REM settings back (or the defaults on a first build)
if exist "%KEEP%\config.json" (copy /y "%KEEP%\config.json" "%OUT%\" >nul) else (copy /y config.json "%OUT%\" >nul)
if exist "%KEEP%\window_state.json" copy /y "%KEEP%\window_state.json" "%OUT%\" >nul

echo.
REM Web control page: allow port 8080 through Windows Firewall (needs admin; asks once)
netsh advfirewall firewall show rule name="Czechit Clock web" >nul 2>&1
if errorlevel 1 (
  choice /m "Allow the web control page (TCP 8080) through Windows Firewall"
  if not errorlevel 2 powershell -NoProfile -Command "Start-Process netsh -Verb RunAs -ArgumentList 'advfirewall firewall add rule name=\"Czechit Clock web\" dir=in action=allow protocol=TCP localport=8080 profile=any'"
)
echo.
echo Done. Your program is in the "%OUT%" folder:
echo   CzechitClock.exe          - the clock (reads config.json in the same folder)
echo   CzechitClockConsole.exe   - same, plus a console for --list-ports / --sniff COMx
echo   RS485Capture.exe          - raw RJ45 bus capture
echo   _internal\                - support files, keep it next to the .exe files
echo Copy the whole folder to the show PC.
pause
exit /b 0

:err
echo BUILD FAILED - see messages above.
pause
exit /b 1
