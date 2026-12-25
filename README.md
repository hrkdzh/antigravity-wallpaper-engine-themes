# Antigravity Wallpaper Engine Themes

[中文](#中文说明) | [English](#english)

---

## 中文说明

一款专为 **Google Antigravity** 打造的本地 **Steam Wallpaper Engine** 壁纸联动与玻璃拟态外观主题插件，内置原生侧边栏 **MCP App（壁纸调节器）**。

### 核心特性

- **原生侧边栏调节器（MCP App）**：直接固定在 Antigravity 对话右侧面板（`+` 菜单 → **壁纸调节器**）或左侧导航栏，无需外部窗口即可实时操作：
  - **一键秒切壁纸**：点击已同步缩略图即可全局热刷新切换当前壁纸；
  - **浏览并导入全部本地创意工坊壁纸**：支持关键词搜索、按场景/视频筛选，点击「导入并切换」自动解包提取 4K 高清图；
  - **玻璃透明度实时滑块**：独立调节对话框玻璃遮罩（`chatColumn`）、输入框/气泡（`card`）、左侧工作区栏（`sidebar`）、玻璃高光边框（`border`）以及主页/聊天壁纸显色度；
  - **双配色模式**：支持 **🌸 樱花粉（Sakura）** 全局配色与 **🎨 跟随壁纸主色自动提取（WCAG AA 对比度校准）**，并自动生成深色/浅色双主题。
- **直接解包 `scene.pkg` 原生 4K 原图**：内置纯 Python `PKGV` / `TEXV` / `LZ4` / `DXT1·DXT3·DXT5` 解码器，跳过模糊方图预览，直接提取创意工坊场景内的原生高清大图，并智能压缩至 `≤ 3.8 MiB` 的高清静态 `.webp`（符合 Antigravity 4 MiB 上限）。
- **视频壁纸高清截帧 / 动态 WebP**：自动调用 `imageio-ffmpeg` 从视频壁纸提取高清静帧（也支持 `--animated` 导出循环动态 WebP）。
- **零外部 MCP 依赖**：后端 `scripts/mcp_server.py` 为纯 Python 标准库实现的 stdio MCP App 服务，开箱即用。

### 环境要求

- Python 3.10+
- 本地已安装 Steam 与 Wallpaper Engine（创意工坊目录 `steamapps/workshop/content/431960`）
- 安装 Python 依赖：

```bash
pip install -r requirements.txt
```

### 安装方式

1. 将本仓库克隆或复制到 Antigravity 全局插件目录：
   - **Windows**: `%USERPROFILE%\.gemini\config\plugins\wallpaper-engine-themes`
   - **macOS / Linux**: `~/.gemini/config/plugins/wallpaper-engine-themes`

   ```bash
   git clone https://github.com/hrkdzh/antigravity-wallpaper-engine-themes.git ~/.gemini/config/plugins/wallpaper-engine-themes
   ```

2. 安装依赖：

   ```bash
   pip install -r ~/.gemini/config/plugins/wallpaper-engine-themes/requirements.txt
   ```

   > 如果 Antigravity 找不到全局 `python`，可以把 `mcp_config.json` 里的 `"command": "python"` 改成你本机 Python 的完整路径。

3. 重启 Antigravity（或在 **Plugins** 中启用 **Wallpaper Engine Themes**）。
4. 先用命令行导入首批壁纸，或者直接打开侧边栏 **「壁纸调节器」** 搜索并点 **「导入并切换」**：

   ```powershell
   # 查看本地所有创意工坊壁纸
   python "$HOME\.gemini\config\plugins\wallpaper-engine-themes\scripts\sync_workshop.py" --list

   # 导入指定 ID（自动生成深浅双模式樱花粉玻璃主题）
   python "$HOME\.gemini\config\plugins\wallpaper-engine-themes\scripts\sync_workshop.py" --ids <ID1>,<ID2> --mode both
   ```

5. 在 Antigravity 的 **Settings > Appearance > Preset** 中选中任意一个 `WE ·` 主题（推荐 **`WE · 实时壁纸（调节器切换）`**），之后在右侧 **「壁纸调节器」** 中点选壁纸或拖动滑块即可实时生效！

### 已知机制边界

- **实时 3D / Live2D 骨骼场景**：部分采用多图层骨骼网格（`.mdl`）实时拼合的创意工坊壁纸无法离线拼出人物图层，脚本会优先提取场景高清背景图。
- **左侧栏壁纸透出**：Antigravity 主题规范仅开放 `home` / `chat` / `chatColumn` 壁纸图层与 `sidebar` 半透明色值，左侧栏能否直接透出壁纸取决于宿主界面布局。

---

## English

A **Google Antigravity** UI theme plugin + native side-pane **MCP App** that syncs your local **Steam Wallpaper Engine** workshop library into full-screen HD/4K glassmorphism themes.

### Highlights

- **Native Side-Pane Tuner (MCP App)**: Open **壁纸调节器** from the side pane `+` menu or left sidebar to:
  - Click any synced thumbnail to hot-swap your live wallpaper immediately;
  - Search and import directly from your local Steam Wallpaper Engine workshop (`431960`);
  - Live-tune glass opacity sliders (`chatColumn`, `card`, `sidebar`, `border`, `home` / `chat` wallpaper opacity);
  - Switch between **Sakura Pink** chrome and **Auto wallpaper-matched WCAG AA** palettes (Dark & Light pairs).
- **Native 4K `scene.pkg` / `.tex` Unpacker**: Pure-Python `PKGV` + `TEXV/TEXB` + `LZ4` + `DXT1/DXT3/DXT5` decoder extracts full-resolution artwork rather than low-res square previews, and compresses to `≤ 3.8 MiB` `.webp`.
- **Zero MCP SDK Dependencies**: Lightweight stdlib Python stdio MCP server (`scripts/mcp_server.py`) + self-contained single-file HTML UI (`ui/tuner.html`).

### Quick Start

```bash
git clone https://github.com/hrkdzh/antigravity-wallpaper-engine-themes.git ~/.gemini/config/plugins/wallpaper-engine-themes
pip install -r ~/.gemini/config/plugins/wallpaper-engine-themes/requirements.txt
```

Enable **Wallpaper Engine Themes** in Antigravity, open **壁纸调节器** from the side pane `+` menu to import your first wallpaper, and apply any `WE ·` preset under **Settings > Appearance > Preset**.

## License

[MIT](./LICENSE) — Note: This repository contains plugin code only and does not distribute any Wallpaper Engine artwork.
