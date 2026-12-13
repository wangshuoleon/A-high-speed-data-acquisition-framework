@echo off
rem Launch the DAQ host without a console window.
rem Adjust ANACONDA if Python lives somewhere else on this machine.
setlocal
set "ANACONDA=D:\ProgramData\Anaconda3"
cd /d "%~dp0"

if not exist "%ANACONDA%\pythonw.exe" (
    echo [ERROR] pythonw.exe not found under %ANACONDA%
    echo         edit ANACONDA in this file, or run:  python -m daq_host.run
    pause
    exit /b 1
)

rem numpy/matplotlib need the Anaconda DLL directories on PATH when the
rem interpreter is started directly (not through activate.bat)
set "PATH=%ANACONDA%;%ANACONDA%\Library\bin;%ANACONDA%\Library\mingw-w64\bin;%PATH%"

start "" "%ANACONDA%\pythonw.exe" -m daq_host.run
