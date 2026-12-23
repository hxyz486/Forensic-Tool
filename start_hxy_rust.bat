@echo off
setlocal
set "HXY_RUST_EXE=%~dp0frontend\src-tauri\target\release\hxy-toolbox.exe"

if not exist "%HXY_RUST_EXE%" (
  echo HXY Rust desktop build was not found.
  echo In the frontend directory, run npm ci and npm run desktop:build.
  pause
  exit /b 1
)

start "" "%HXY_RUST_EXE%"
