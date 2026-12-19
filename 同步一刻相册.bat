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

".venv\Scripts\python.exe" -c "import PIL, cryptography, imageio_ffmpeg, pillow_heif" 1>nul 2>nul
if errorlevel 1 (
  echo 正在安装同步依赖...
  ".venv\Scripts\python.exe" -m pip install pillow pillow-heif cryptography imageio-ffmpeg -i https://pypi.tuna.tsinghua.edu.cn/simple
  if errorlevel 1 (
    echo 依赖安装失败
    pause
    exit /b 1
  )
)

".venv\Scripts\python.exe" "%~dp0sync_from_yike.py" %*
set ERR=%ERRORLEVEL%
echo.
if %ERR% neq 0 (
  echo 同步失败，退出码 %ERR%
) else (
  echo 完成。可双击「打开网页.bat」预览。
)
pause
exit /b %ERR%
