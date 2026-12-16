#!/usr/bin/env bash
set -e

PKG_NAME="workspace-manager-pro"
ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
VERSION="${1:-$(PYTHONPATH="$ROOT_DIR" python3 -c 'import core; print(core.APP_VERSION)' 2>/dev/null || echo 1.0.0)}"
BUILD_DIR="$ROOT_DIR/dist/deb_build"

rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR/DEBIAN"
mkdir -p "$BUILD_DIR/opt/$PKG_NAME/assets"
mkdir -p "$BUILD_DIR/usr/bin"
mkdir -p "$BUILD_DIR/usr/share/applications"
mkdir -p "$BUILD_DIR/usr/share/icons/hicolor/128x128/apps"

cp "$ROOT_DIR/main.py" "$ROOT_DIR/core.py" "$ROOT_DIR/platform_bridge.py" "$ROOT_DIR/styles.py" "$ROOT_DIR/hotkey_manager.py" "$ROOT_DIR/icons.py" "$BUILD_DIR/opt/$PKG_NAME/"
if [ -f "$ROOT_DIR/assets/app_icon.png" ]; then
    cp "$ROOT_DIR/assets/app_icon.png" "$BUILD_DIR/opt/$PKG_NAME/assets/"
    cp "$ROOT_DIR/assets/app_icon.png" "$BUILD_DIR/usr/share/icons/hicolor/128x128/apps/$PKG_NAME.png"
fi

cat > "$BUILD_DIR/usr/bin/$PKG_NAME" <<EOF
#!/usr/bin/env bash
exec python3 /opt/$PKG_NAME/main.py "\$@"
EOF
chmod 755 "$BUILD_DIR/usr/bin/$PKG_NAME"

cat > "$BUILD_DIR/usr/share/applications/$PKG_NAME.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=工作区管理器 Pro
Comment=跨平台工作区与最近文档管理器
Exec=/usr/bin/$PKG_NAME
Icon=$PKG_NAME
Terminal=false
Categories=Utility;Office;
EOF

cat > "$BUILD_DIR/DEBIAN/control" <<EOF
Package: $PKG_NAME
Version: $VERSION
Section: utils
Priority: optional
Architecture: all
Depends: python3 (>= 3.7), python3-pyqt5
Recommends: python3-pypinyin, python3-pynput
Maintainer: 杨帆
Description: 工作区管理器 Pro - 跨平台工作区与会话恢复工具
EOF

mkdir -p "$ROOT_DIR/dist"
dpkg-deb --build "$BUILD_DIR" "$ROOT_DIR/dist/${PKG_NAME}_${VERSION}_all.deb"
echo "已生成统信 UOS v20 通用包: $ROOT_DIR/dist/${PKG_NAME}_${VERSION}_all.deb"
