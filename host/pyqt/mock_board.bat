@echo off
rem Start the fake board so the GUI can be exercised without hardware.
setlocal
set "ANACONDA=D:\ProgramData\Anaconda3"
cd /d "%~dp0"
set "PATH=%ANACONDA%;%ANACONDA%\Library\bin;%ANACONDA%\Library\mingw-w64\bin;%PATH%"
"%ANACONDA%\python.exe" -m daq_host.mock_daq --host 127.0.0.1 --port 5001 %*
pause
