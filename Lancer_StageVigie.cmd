@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
where py >nul 2>nul
if errorlevel 1 goto python
py -3 launch.py %*
goto done
:python
where python >nul 2>nul
if errorlevel 1 goto missing
python launch.py %*
goto done
:missing
echo Python 3.10 minimum requis: https://www.python.org/downloads/
set "result=1"
goto failed
:done
set "result=%errorlevel%"
if "%result%"=="0" exit /b 0
:failed
pause
exit /b %result%
