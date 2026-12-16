# 工作区管理器 Pro (Workspace Manager Pro)

> **v1.0.0** · 跨平台文件工作区管理、Everything 风格极速检索与会话恢复工具  
> 原生支持 **MacOS** · **Windows 10/11** · **统信 UOS v20 (Linux)**

**工作区管理器 Pro** 是一款轻量、高效的桌面效率工具。你可以将分散在不同目录的项目文件、文档和文件夹按工作区分类聚合，一键批量启动、全键盘拼音检索、跨工作区拖拽整理，并在多设备或团队内部无缝分享工作区配置。

---

## 核心功能特性

### 1. 工作区管理与高效整理
- **虚拟集合，不改原文件位置**：将任意磁盘文件或文件夹加入工作区，随时一键批量打开（超过 8 个条目自动弹出防误触确认）；首次初始化提供干净的空工作区开箱即用。
- **工作区置顶与稳定排序**：支持置顶常用工作区；整理/拖拽文件期间左侧工作区列表保持位置稳定，避免光标跳动。
- **拖拽重排与跨区整理**：
  - 列表内支持拖拽调整顺序，并显示蓝色插入指示线；
  - 拖拽文件到左侧其他工作区**默认移动**（按住 `Option` / `Ctrl` 切换为**复制**），悬停目标时实时显示 `→ 移动 N 项` 或 `+ 复制 N 项` 徽章；
  - 新添加或移入的文件/文件夹自动置顶显示，重复添加自动滚动并高亮定位。
- **撤销移除与安全移入回收站**：
  - 按 `Delete` 从列表移除记录后，支持 **`⌘Z` / `Ctrl+Z`** 一键撤销并恢复至原顺序位置；
  - 右键支持将磁盘原文件或文件夹安全移入系统「废纸篓 / 回收站」（可还原），并自动识别其他引用了相同条目的工作区，确认后同步联动清理。
- **表头排序预览**：点击列表表头可按类型、文件名、大小、修改时间或路径**预览排序**，不破坏原手工顺序，支持一键「保存此排序」或「恢复原顺序」。
- **断链智能修复与团队分享**：
  - 支持工作区 `.txt` 导出与导入（自动兼容 Windows UTF-8 BOM / UTF-16 / GBK 编码、首尾引号、`file:///` URI 及超长路径）；
  - 点击顶部缺失徽章修复时，从缺失文件原目录逐级向上回退至最近存在的父目录定位，并**仅补全路径不自动打开文件**，同时自动推导同目录其余文件。

### 2. Everything 风格检索与全键盘流
- **全拼 / 拼音首字母过滤**：支持中文原文、全拼（如 `jiaoyima`）与首字母（如 `jym`）即时过滤。
- **零噪音默认规则**：默认只匹配**文件名**，避免被用户名或父目录名称误命中；当输入包含 `/`、`\` 或以 `path:` 开头时显式按路径搜索。
- **多词语法与相关度排序**：支持 `空格`（与）、`|`（或）、`!`（排除），过滤结果按前缀 > 原文 > 拼音相关度自动排序；切换工作区时自动清空过滤条件并重置高亮到第一行。
- **全键盘闭环**：在文件列表**直接打字**即可过滤，`↓` 选中首项、`Enter / Return` 打开、`Esc` 优先清空过滤框（为空时隐藏到托盘）。

### 3. 最近历史与会话恢复
- **三端原生近期文档扫描**：
  - **MacOS**：通过系统 Spotlight (`mdfind`) 扫描近期文档（自动排除构建/隐藏目录）+ 常用目录兜底；
  - **Windows**：读取 WPS 注册表近期文档 + 桌面/文档/下载兜底；
  - **统信 UOS v20**：解析 WPS `Office.conf` 与系统 `recently-used.xbel`。
- **直连工作区与自适应列宽**：支持将最近历史文件直接拖拽或右键添加到任意指定工作区，文件名列支持按内容与可视宽度自动延展显示。
- **分类限流恢复**：定时自动保存会话快照到 `AutoSave.txt`，恢复时按 `Word → Excel → PPT → PDF → 其他` 顺序和数量上限分批打开，防止卡顿。

### 4. 三端原生集成与双主题外观
- **GitHub 浅色 & JetBrains IDEA 深色双主题**：支持 **跟随系统（自动）**（读取 MacOS / Windows / 统信 UOS 系统深浅色）、**按时间段切换深色**（如 `19:00 至次日 07:00`）以及 **手动指定** 浅色/深色。
- **按压录制全局热键**：在「设置」中直接按压按键录制全局唤醒热键（MacOS 默认 `Ctrl+Cmd+W`，基于 Carbon 原生接口且**无需辅助功能权限**；Windows 默认 `Ctrl+Alt+W`，基于 `pynput` + `RegisterHotKey` 冲突探测；UOS 默认 `Ctrl+Alt+W`，支持 X11 热键及 Wayland `--toggle` 参数）。
- **记忆窗口与布局尺寸**：自动记住用户调整后的窗口大小与左侧工作区栏分隔条宽度；MacOS 窗口标题动态显示当前工作区或视图名称，避免与顶部菜单栏重复；设置/帮助/更新日志弹窗自动居中于主窗口。
- **简洁线性图标界面**：顶部导航、双栏设置与右键菜单均采用统一线性图标 + 文字排版，并按操作系统自动区分文件管理器文案（访达 / 文件资源管理器 / 文件管理器）。

---

## 安装方法

### 方式一：直接下载安装包（推荐）

前往本仓库的 [Releases](../../releases) 页面下载对应系统产物：

- **MacOS (Apple Silicon)**：下载 `WorkspaceManagerPro-<版本号>-macOS-arm64.dmg`，双击打开后将 `工作区管理器 Pro.app` 拖入 `Applications` 文件夹即可。
  > 首次打开如遇未签名提示，请在系统设置「隐私与安全性」中点击「仍要打开」，或右键应用图标选择「打开」。
- **Windows 10 / 11 (x64)**：下载 `WorkspaceManagerPro-<版本号>-Windows-x64.zip`，解压后直接双击 `WorkspaceManagerPro.exe` 运行（单文件免安装，升级时直接覆盖即可无缝保留开机自启与快捷方式）。
- **统信 UOS v20 / Debian 系 Linux (x64 离线自包含包)**：下载 `workspace-manager-pro_<版本号>_amd64.deb`，拷贝至离线机器后在终端执行：
  ```bash
  sudo dpkg -i workspace-manager-pro_*.deb
  ```

### 方式二：从源码运行与本地打包

环境要求：Python 3.9+。

```bash
git clone <你的仓库地址>
cd WorkspaceManager
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

#### 本地打包各平台产物
- **MacOS (`.app`)**：
  ```bash
  bash packaging/macos/build_macos.sh
  ```
- **Windows (`.exe`)**：在 Windows 下运行 `packaging/windows/build_windows.bat`。
- **统信 UOS v20 (`.deb`)**：
  ```bash
  bash packaging/uos/build_deb.sh
  ```

#### GitHub Actions 自动化多端构建
仓库已内置 [`.github/workflows/release.yml`](.github/workflows/release.yml)，支持：
- 在 GitHub **Actions** 页面手动点击 **Run workflow** 一键产出 `.dmg` / Windows `.zip` / 离线 `.deb`；
- 推送 `v*` 标签（如 `git tag v1.0.0 && git push origin v1.0.0`）自动触发三端编译并创建 GitHub Release。

---

## 常用快捷键速查

| 功能 | MacOS | Windows / 统信 UOS |
| :--- | :--- | :--- |
| 全局唤醒 / 隐藏窗口 | 自定义（默认 `Ctrl+Cmd+W`） | 自定义（默认 `Ctrl+Alt+W`） |
| 聚焦过滤 / 搜索框 | `⌘F` 或直接在列表打字 | `Ctrl+F` 或直接在列表打字 |
| 添加文件 / 文件夹 | `⌘O`（支持 `⌘A` 全选） | `Ctrl+O` / `Insert` |
| 启动工作区 / 打开文件 | `↩` | `Enter` |
| 在文件管理器中定位 | `⌘↩` | `Ctrl+Enter` |
| 重命名工作区 / 选中文件 | `F2`（Mac 笔记本 `Fn+F2`） | `F2` |
| 上移 / 下移文件顺序（支持多选连续移动） | `⌥↑` / `⌥↓` | `Alt+↑` / `Alt+↓` |
| 复制文件对象 / 文件路径 | `⌘C` / `⌘⇧C` | `Ctrl+C` / `Ctrl+Shift+C` |
| 粘贴文件 / 路径到当前工作区 | `⌘V` | `Ctrl+V` |
| 从列表移除 / 撤销移除 | `⌫` / `Delete`（`⌘Z` 撤销） | `Delete`（`Ctrl+Z` 撤销） |
| 打开设置 / 使用帮助 | `⌘,` / `F1` | `Ctrl+,` / `F1` |

---

## 数据存储与便携模式

- **标准安装模式**（自动遵循各系统规范）：
  - **MacOS**：`~/Library/Application Support/WorkspaceManagerPro/`
  - **Windows**：`%APPDATA%\WorkspaceManagerPro\`
  - **统信 UOS / Linux**：`~/.local/share/WorkspaceManagerPro/`
- **绿色便携模式**：在程序同级目录放置一个空的 `portable.flag` 文件，工作区列表与配置文件将直接保存在程序同级 `Sessions/` 目录中，方便 U 盘或团队内网打包分发。

---

## 开发与测试

```bash
# 运行全部自动化单元测试（共 32 项，支持无界面 offscreen 模式）
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -v
```

版本变更记录请查看 [CHANGELOG.md](CHANGELOG.md)（也可在软件内点击 **帮助 → 查看更新日志**）。
