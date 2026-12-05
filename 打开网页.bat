@echo off
chcp 65001 >nul
cd /d "%~dp0"
start "" "%~dp0index.html"
echo 已在默认浏览器打开恋爱日记。
pause