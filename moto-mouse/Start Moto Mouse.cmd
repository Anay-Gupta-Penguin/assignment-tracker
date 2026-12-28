@echo off
title Moto Mouse
cd /d "%~dp0"

rem How fast the pointer moves on the phone. Try 0.5 for slower or 2 for faster.
set SPEED=1

rem Builds MotoMouse.exe from MotoMouse.cs with the compiler that comes with Windows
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
"%CSC%" /nologo /optimize /out:MotoMouse.exe MotoMouse.cs
if errorlevel 1 (
  echo.
  echo It couldn't be built. If Moto Mouse is already open in another window, use that one.
  pause
  exit /b 1
)
MotoMouse.exe speed=%SPEED%
echo.
echo Moto Mouse stopped.
pause
