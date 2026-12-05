@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo 正在创建虚拟环境...
  python -m venv .venv
  if errorlevel 1 (
    echo 创建失败：请先安装 Python 并确保 python 在 PATH 中
    pause
    exit /b 1
  )
)

".venv\Scripts\python.exe" "%~dp0sync_from_mi_notes.py" %*
set ERR=%ERRORLEVEL%
echo.
if %ERR% neq 0 (
  echo 同步失败，退出码 %ERR%
) else (
  echo 完成。可双击「打开网页.bat」预览。
)
pause
exit /b %ERR%
