@echo off
chcp 65001 >nul
cd /d "%~dp0"

set PORT=8765
set PY=.venv\Scripts\python.exe
if not exist "%PY%" set PY=python

echo 正在启动本地预览服务（照片墙解密需要 http://127.0.0.1 ）...
start "love-diary-server" /MIN cmd /c "%PY% -m http.server %PORT% --bind 127.0.0.1"
timeout /t 1 /nobreak >nul
start "" "http://127.0.0.1:%PORT%/"
echo 已在浏览器打开 http://127.0.0.1:%PORT%/
echo 关闭标题为 love-diary-server 的窗口即可停止服务。
pause
