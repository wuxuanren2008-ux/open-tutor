@echo off
chcp 65001 >nul
title Build OpenTutor Desktop
cd /d "%~dp0"

where pyinstaller >nul 2>nul
if errorlevel 1 goto:nopy

python make_icon.py
if errorlevel 1 goto:fail

rem 必须用 OpenTutor.spec 打包：它明确声明了 datas/hiddenimports/windowed 等配置。
rem 直接用命令行 --add-data 打包出的 exe 在本机出现无法启动的问题，勿改回命令行方式。
pyinstaller --noconfirm --clean OpenTutor.spec
if errorlevel 1 goto:fail

echo.
echo Built: dist\OpenTutor.exe
goto:done

:nopy
echo [error] PyInstaller not found. Run: pip install pyinstaller
goto:fail

:fail
echo [error] build failed
pause
exit /b 1

:done
pause
