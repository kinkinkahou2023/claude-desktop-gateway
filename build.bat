@echo off
REM 打包 cdg.exe（单文件，免 Python 环境）
REM 用法：build.bat
setlocal
cd /d "%~dp0"

echo === 清理旧产物 ===
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo === 打包 ===
python -m PyInstaller build.spec --clean --noconfirm
if errorlevel 1 goto :fail

echo === 验证 ===
dist\cdg.exe --version
if errorlevel 1 goto :fail

echo.
echo 完成: dist\cdg.exe
for %%F in (dist\cdg.exe) do echo 大小: %%~zF 字节
exit /b 0

:fail
echo.
echo 打包失败
exit /b 1
