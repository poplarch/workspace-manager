#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/../.."

# 1. Generate macOS .icns icon from assets/app_icon.png
if [ -f "assets/app_icon.png" ]; then
    ICONSET="build/AppIcon.iconset"
    rm -rf "$ICONSET"
    mkdir -p "$ICONSET"
    sips -z 16 16     assets/app_icon.png --out "$ICONSET/icon_16x16.png" >/dev/null
    sips -z 32 32     assets/app_icon.png --out "$ICONSET/icon_16x16@2x.png" >/dev/null
    sips -z 32 32     assets/app_icon.png --out "$ICONSET/icon_32x32.png" >/dev/null
    sips -z 64 64     assets/app_icon.png --out "$ICONSET/icon_32x32@2x.png" >/dev/null
    sips -z 128 128   assets/app_icon.png --out "$ICONSET/icon_128x128.png" >/dev/null
    sips -z 256 256   assets/app_icon.png --out "$ICONSET/icon_128x128@2x.png" >/dev/null
    iconutil -c icns "$ICONSET" -o assets/app_icon.icns
fi

# 2. Install PyInstaller if missing
if ! .venv/bin/python -c "import PyInstaller" 2>/dev/null; then
    .venv/bin/pip install -i https://pypi.tuna.tsinghua.edu.cn/simple pyinstaller
fi

# 3. Build macOS .app bundle
ICON_OPT=""
if [ -f "assets/app_icon.icns" ]; then
    ICON_OPT="--icon assets/app_icon.icns"
fi

.venv/bin/pyinstaller --noconfirm --windowed --name "工作区管理器 Pro" \
  --osx-bundle-identifier "com.yangfan.workspacemanager.pro" \
  $ICON_OPT \
  --add-data "assets/app_icon.png:assets" \
  main.py

echo "打包完成: $(pwd)/dist/工作区管理器 Pro.app"
