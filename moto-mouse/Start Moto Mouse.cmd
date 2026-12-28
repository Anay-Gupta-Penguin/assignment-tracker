@echo off
title Moto Mouse
cd /d "%~dp0"

rem Builds MotoMouse.exe from MotoMouse.cs with the compiler that comes with Windows, then starts it.
rem After this, MotoMouse.exe can be opened by itself.
set CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe
if not exist "%CSC%" set CSC=%WINDIR%\Microsoft.NET\Framework\v4.0.30319\csc.exe
if not exist MotoMouse.cs (
  echo Unzip the whole folder first, then open this from the unzipped folder.
  pause
  exit /b 1
)
if not exist "%CSC%" (
  echo Windows' own compiler is missing. Send a picture of this window to Claude.
  pause
  exit /b 1
)
rem Closes the one that's running, so it can be replaced
taskkill /f /im MotoMouse.exe >nul 2>nul
ping -n 2 127.0.0.1 >nul
"%CSC%" /nologo /optimize /target:winexe /r:System.Windows.Forms.dll /r:System.Drawing.dll /out:MotoMouse.exe MotoMouse.cs
if errorlevel 1 (
  echo.
  echo It couldn't be built. Send a picture of this window to Claude.
  pause
  exit /b 1
)
start "" MotoMouse.exe
