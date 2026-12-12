@echo off
setlocal
pushd "%~dp0.." || exit /b 1
"apps\desktop\target\release\apex-creator.exe" %*
set "preview_status=%errorlevel%"
if not "%preview_status%"=="0" pause
popd
exit /b %preview_status%
