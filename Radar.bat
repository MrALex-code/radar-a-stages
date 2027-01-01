@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv
if errorlevel 1 goto failed
.venv\Scripts\python.exe -m pip install -r requirements-ui.txt
if errorlevel 1 goto failed
.venv\Scripts\python.exe -m streamlit run dashboard.py --server.address localhost --browser.gatherUsageStats false
exit /b
:failed
echo Verifiez Python 3.12 et votre connexion Internet.
pause
