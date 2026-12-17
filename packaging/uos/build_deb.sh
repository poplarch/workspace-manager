#!/usr/bin/env bash
set -e

PKG_NAME="workspace-manager-pro"
ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
VERSION="${1:-$(PYTHONPATH="$ROOT_DIR" python3 -c 'import core; print(core.APP_VERSION)' 2>/dev/null || echo 1.0.0)}"
BUILD_DIR="$ROOT_DIR/dist/deb_build"
FROZEN_DIR="$ROOT_DIR/dist/workspace-manager-pro"

rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR/DEBIAN"
mkdir -p "$BUILD_DIR/opt/$PKG_NAME"
mkdir -p "$BUILD_DIR/usr/bin"
mkdir -p "$BUILD_DIR/usr/share/applications"
mkdir -p "$BUILD_DIR/usr/share/icons/hicolor/128x128/apps"

if [ -d "$FROZEN_DIR" ] && [ -x "$FROZEN_DIR/$PKG_NAME" ]; then
    # Self-contained offline PyInstaller bundle (no Python/PyQt5 apt deps needed)
    cp -a "$FROZEN_DIR/." "$BUILD_DIR/opt/$PKG_NAME/"
    ARCH_RAW="$(dpkg --print-architecture 2>/dev/null || uname -m)"
    case "$ARCH_RAW" in
        x86_64|amd64) DEB_ARCH="amd64" ;;
        aarch64|arm64) DEB_ARCH="arm64" ;;
        *) DEB_ARCH="$ARCH_RAW" ;;
    esac
    DEPENDS_LINE="Depends: libc6 (>= 2.28)"
    RECOMMENDS_LINE=""
    EXEC_CMD="export QT_IM_MODULE=\"\${QT_IM_MODULE:-fcitx}\"\nexec /opt/$PKG_NAME/$PKG_NAME \"\$@\""
else
    # Lightweight source package fallback
    mkdir -p "$BUILD_DIR/opt/$PKG_NAME/assets"
    mkdir -p "$BUILD_DIR/opt/$PKG_NAME/ui"
    cp "$ROOT_DIR/main.py" "$ROOT_DIR/core.py" "$ROOT_DIR/platform_bridge.py" "$ROOT_DIR/styles.py" "$ROOT_DIR/hotkey_manager.py" "$ROOT_DIR/icons.py" "$BUILD_DIR/opt/$PKG_NAME/"
    cp "$ROOT_DIR"/ui/*.py "$BUILD_DIR/opt/$PKG_NAME/ui/"
    if [ -f "$ROOT_DIR/assets/app_icon.png" ]; then
        cp "$ROOT_DIR/assets/app_icon.png" "$BUILD_DIR/opt/$PKG_NAME/assets/"
    fi
    DEB_ARCH="all"
    DEPENDS_LINE="Depends: python3 (>= 3.7), python3-pyqt5"
    RECOMMENDS_LINE="Recommends: python3-pypinyin, python3-pynput"
    EXEC_CMD="exec python3 /opt/$PKG_NAME/main.py \"\$@\""
fi

if [ -f "$ROOT_DIR/assets/app_icon.png" ]; then
    cp "$ROOT_DIR/assets/app_icon.png" "$BUILD_DIR/usr/share/icons/hicolor/128x128/apps/$PKG_NAME.png"
fi

{
    echo "#!/usr/bin/env bash"
    printf '%b\n' "$EXEC_CMD"
} > "$BUILD_DIR/usr/bin/$PKG_NAME"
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

{
    echo "Package: $PKG_NAME"
    echo "Version: $VERSION"
    echo "Section: utils"
    echo "Priority: optional"
    echo "Architecture: $DEB_ARCH"
    echo "$DEPENDS_LINE"
    [ -n "$RECOMMENDS_LINE" ] && echo "$RECOMMENDS_LINE"
    echo "Maintainer: 杨帆"
    echo "Description: 工作区管理器 Pro - 跨平台工作区与会话恢复工具"
} > "$BUILD_DIR/DEBIAN/control"

OUT_DEB="$ROOT_DIR/dist/${PKG_NAME}_${VERSION}_${DEB_ARCH}.deb"
mkdir -p "$ROOT_DIR/dist"
dpkg-deb -Zxz --build "$BUILD_DIR" "$OUT_DEB"
echo "已生成统信 UOS v20 离线安装包: $OUT_DEB"
