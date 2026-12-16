@echo off
cd /d "%~dp0..\.."
pip install pyinstaller PyQt5 pypinyin pynput pillow
pyinstaller --noconfirm --windowed --name "WorkspaceManagerPro" ^
  --icon "assets\app_icon.png" ^
  --add-data "assets\app_icon.png;assets" ^
  main.py
echo 打包完成，输出目录: dist\WorkspaceManagerPro\
pause
