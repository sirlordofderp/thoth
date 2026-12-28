@echo off
setlocal
pushd "%~dp0"
if errorlevel 1 exit /b 1
python -B thoth.py %*
if errorlevel 1 (
  echo Thoth could not complete the request. See the diagnostic above.
  pause
  popd
  exit /b 1
)
popd
