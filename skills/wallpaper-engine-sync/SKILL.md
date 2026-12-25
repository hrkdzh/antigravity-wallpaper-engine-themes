---
name: wallpaper-engine-sync
description: >-
  List, search, extract 4K/HD static images from local Steam Wallpaper Engine
  workshop items (including unpacking scene.pkg textures), and sync them into
  full-screen glassmorphism Antigravity UI themes. Use when the user asks to
  browse their Wallpaper Engine library, switch/import a Wallpaper Engine
  wallpaper into Antigravity, or adjust wallpaper/glass opacity settings.
---

# Wallpaper Engine Theme Sync

This plugin extracts **HD/4K static images** from local Steam Wallpaper Engine
workshop items (`431960`) — directly unpacking original high-res textures from
`scene.pkg` (`.tex` PNG/JPG/RGBA/DXT1/DXT3/DXT5) and crisp keyframes from video
wallpapers — and generates full-screen glassmorphism Antigravity UI themes.

## Features

- **Native Antigravity Side-Pane Tuner (MCP App)**: Open **壁纸调节器** from
  the side pane `+` menu or left sidebar to switch wallpapers in one click,
  browse & import any local Steam Workshop wallpaper, switch between Sakura Pink
  and wallpaper-matched palettes, and live-tune glass transparency sliders.
- **HD/4K Static WebP Extraction**: Unpacks original full-resolution textures
  from `scene.pkg` (`.tex`) and keyframes from video wallpapers, compressed
  cleanly under 3.8 MiB (within Antigravity's 4 MiB limit).
- **Standalone Desktop Tuner & CLI**: Also includes `scripts/sync_workshop.py`
  and `scripts/tune_glass.py` (with Tkinter GUI via `--gui`).

## CLI Usage

```powershell
# List all local Wallpaper Engine workshop items
python "~/.gemini/config/plugins/wallpaper-engine-themes/scripts/sync_workshop.py" --list

# Search by title
python "~/.gemini/config/plugins/wallpaper-engine-themes/scripts/sync_workshop.py" --list --search "keyword"

# Sync specific workshop IDs (HD static WebP + full-screen glass themes)
python "~/.gemini/config/plugins/wallpaper-engine-themes/scripts/sync_workshop.py" --ids <id1>,<id2> --mode both

# Tune glass transparency live via CLI
python "~/.gemini/config/plugins/wallpaper-engine-themes/scripts/tune_glass.py" --palette sakura --column 0.0 --card 0.10 --sidebar 0.85 --wallpaper 1.0
```
