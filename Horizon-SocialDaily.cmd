@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
".venv\Scripts\python.exe" -m src.social_daily --open %*
set "rc=%errorlevel%"
popd
if not "%rc%"=="0" pause
exit /b %rc%
