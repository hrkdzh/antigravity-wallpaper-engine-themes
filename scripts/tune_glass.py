#!/usr/bin/env python3
"""Live transparency & Sakura glassmorphism tuner for Wallpaper Engine Themes.

Supports both CLI flags (instant update) and an interactive Tkinter slider
window (--gui, or default when run with no arguments) that hot-reloads
Antigravity themes in real time.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from sync_workshop import (  # noqa: E402
    DEFAULT_GLASS_SETTINGS,
    load_glass_settings,
    rerender_all_themes,
    save_glass_settings,
)


def apply_and_save(cfg: dict) -> int:
    save_glass_settings(cfg)
    return rerender_all_themes(cfg)


def launch_gui() -> int:
    import tkinter as tk
    from tkinter import ttk

    cfg = load_glass_settings()

    root = tk.Tk()
    root.title("Antigravity 樱花粉玻璃透明度调节器")
    w, h = 475, 515
    sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
    x, y = max(0, (sw - w) // 2), max(0, (sh - h) // 2)
    root.geometry(f"{w}x{h}+{x}+{y}")
    root.resizable(False, False)
    root.configure(bg="#22131b")
    try:
        root.attributes("-topmost", True)
        root.lift()
        root.focus_force()
    except Exception:
        pass

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass
    style.configure("TFrame", background="#22131b")
    style.configure("TLabel", background="#22131b", foreground="#fff0f6", font=("Microsoft YaHei UI", 10))
    style.configure("Sub.TLabel", background="#22131b", foreground="#d9a5bc", font=("Microsoft YaHei UI", 9))
    style.configure("Val.TLabel", background="#22131b", foreground="#ff9ec4", font=("Consolas", 10, "bold"))
    style.configure("TButton", font=("Microsoft YaHei UI", 9), padding=6)
    style.configure("TRadiobutton", background="#22131b", foreground="#fff0f6", font=("Microsoft YaHei UI", 9))

    container = ttk.Frame(root, padding=18)
    container.pack(fill="both", expand=True)

    ttk.Label(
        container,
        text="Wallpaper Engine 樱花粉玻璃透明度调节",
        font=("Microsoft YaHei UI", 12, "bold"),
    ).pack(anchor="w")
    ttk.Label(
        container,
        text="拖动滑块会自动更新插件主题，Antigravity 自动热刷新实时生效",
        style="Sub.TLabel",
    ).pack(anchor="w", pady=(2, 10))

    # Palette selector (Sakura Pink vs Auto)
    palette_var = tk.StringVar(value=str(cfg.get("palette", "sakura")))
    pal_row = ttk.Frame(container)
    pal_row.pack(fill="x", pady=(0, 8))
    ttk.Label(pal_row, text="界面主题配色：").pack(side="left")

    sliders_spec = [
        ("column_alpha", "对话框玻璃遮罩浓度 (0% = 纯透明)", 0, 85),
        ("card_alpha", "输入框 / 气泡玻璃浓度 (card)", 0, 85),
        ("sidebar_alpha", "左侧工作区栏透明度 (sidebar)", 0, 85),
        ("border_alpha", "樱花粉玻璃高光边框 (border)", 0, 70),
        ("chat_opacity", "全屏聊天壁纸显色度 (wallpaper)", 20, 100),
    ]

    vars_map: dict[str, tk.IntVar] = {}
    val_labels: dict[str, ttk.Label] = {}
    status_var = tk.StringVar(value="就绪：拖动任意滑块即可实时生效（窗口已置顶方便边调边看）")
    pending_job: list[str | None] = [None]

    def do_apply() -> None:
        pending_job[0] = None
        new_cfg = dict(cfg)
        for key, _label, _lo, _hi in sliders_spec:
            new_cfg[key] = round(vars_map[key].get() / 100.0, 2)
        new_cfg["style"] = "glass"
        new_cfg["palette"] = palette_var.get()
        n = apply_and_save(new_cfg)
        pal_cn = "樱花粉" if new_cfg["palette"] == "sakura" else "跟随壁纸"
        status_var.set(
            f"已更新 {n} 套主题 [{pal_cn}] 遮罩{vars_map['column_alpha'].get()}% / 气泡{vars_map['card_alpha'].get()}% / 侧栏{vars_map['sidebar_alpha'].get()}%"
        )

    def schedule_apply(*_args) -> None:
        for key, _label, _lo, _hi in sliders_spec:
            val_labels[key].configure(text=f"{vars_map[key].get():3d}%")
        if pending_job[0] is not None:
            root.after_cancel(pending_job[0])
        pending_job[0] = root.after(120, do_apply)

    ttk.Radiobutton(pal_row, text="樱花粉 (Sakura)", variable=palette_var, value="sakura", command=schedule_apply).pack(
        side="left", padx=(6, 12)
    )
    ttk.Radiobutton(pal_row, text="跟随壁纸取色", variable=palette_var, value="auto", command=schedule_apply).pack(
        side="left"
    )

    for key, label_text, lo, hi in sliders_spec:
        row = ttk.Frame(container)
        row.pack(fill="x", pady=5)
        head = ttk.Frame(row)
        head.pack(fill="x")
        ttk.Label(head, text=label_text).pack(side="left")
        init_pct = int(round(float(cfg.get(key, DEFAULT_GLASS_SETTINGS[key])) * 100))
        v = tk.IntVar(value=max(lo, min(hi, init_pct)))
        vars_map[key] = v
        vl = ttk.Label(head, text=f"{v.get():3d}%", style="Val.TLabel")
        vl.pack(side="right")
        val_labels[key] = vl
        sc = tk.Scale(
            row,
            from_=lo,
            to=hi,
            orient="horizontal",
            variable=v,
            showvalue=False,
            bg="#22131b",
            fg="#fff0f6",
            troughcolor="#452334",
            activebackground="#ff9ec4",
            highlightthickness=0,
            bd=0,
            command=schedule_apply,
        )
        sc.pack(fill="x", pady=(2, 0))

    def set_preset(col: int, card: int, side: int, brd: int, wp: int) -> None:
        vars_map["column_alpha"].set(col)
        vars_map["card_alpha"].set(card)
        vars_map["sidebar_alpha"].set(side)
        vars_map["border_alpha"].set(brd)
        vars_map["chat_opacity"].set(wp)
        schedule_apply()

    presets = ttk.Frame(container)
    presets.pack(fill="x", pady=(14, 8))
    ttk.Button(presets, text="无遮罩纯透 (0%)", command=lambda: set_preset(0, 14, 12, 24, 100)).pack(
        side="left", expand=True, fill="x", padx=(0, 4)
    )
    ttk.Button(presets, text="极透樱粉玻璃 (16%)", command=lambda: set_preset(16, 22, 18, 28, 100)).pack(
        side="left", expand=True, fill="x", padx=4
    )
    ttk.Button(presets, text="轻透磨砂 (32%)", command=lambda: set_preset(32, 38, 30, 32, 100)).pack(
        side="left", expand=True, fill="x", padx=(4, 0)
    )

    ttk.Label(container, textvariable=status_var, style="Sub.TLabel").pack(anchor="w", pady=(8, 0))

    root.mainloop()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Adjust Sakura glassmorphism opacity for Wallpaper Engine Themes.")
    parser.add_argument("--gui", action="store_true", help="Open interactive slider GUI window")
    parser.add_argument("--palette", choices=["sakura", "auto"], default=None, help="UI chrome palette")
    parser.add_argument("--column", type=float, default=None, help="Chat reading-column glass opacity (0.0-0.85)")
    parser.add_argument("--card", type=float, default=None, help="Composer & bubble glass opacity (0.0-0.85)")
    parser.add_argument("--sidebar", type=float, default=None, help="Left workspace sidebar opacity (0.0-0.85)")
    parser.add_argument("--border", type=float, default=None, help="Glass rim highlight opacity (0.0-0.70)")
    parser.add_argument("--wallpaper", type=float, default=None, help="Chat wallpaper opacity (0.20-1.0)")
    parser.add_argument("--home", type=float, default=None, help="Home wallpaper opacity (0.20-1.0)")
    parser.add_argument("--show", action="store_true", help="Print current glass settings")
    args = parser.parse_args()

    has_cli_updates = any(
        v is not None
        for v in (args.palette, args.column, args.card, args.sidebar, args.border, args.wallpaper, args.home)
    )

    if args.show:
        print(load_glass_settings())
        return 0

    if args.gui or not has_cli_updates:
        return launch_gui()

    cfg = load_glass_settings()
    if args.palette is not None:
        cfg["palette"] = args.palette
    if args.column is not None:
        cfg["column_alpha"] = max(0.0, min(0.90, args.column))
    if args.card is not None:
        cfg["card_alpha"] = max(0.0, min(0.90, args.card))
    if args.sidebar is not None:
        cfg["sidebar_alpha"] = max(0.0, min(0.90, args.sidebar))
    if args.border is not None:
        cfg["border_alpha"] = max(0.0, min(0.80, args.border))
    if args.wallpaper is not None:
        cfg["chat_opacity"] = max(0.05, min(1.0, args.wallpaper))
    if args.home is not None:
        cfg["home_opacity"] = max(0.05, min(1.0, args.home))

    n = apply_and_save(cfg)
    print(f"Updated {n} wallpaper theme(s) with settings: {cfg}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
