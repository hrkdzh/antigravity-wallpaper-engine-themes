#!/usr/bin/env python3
"""Zero-dependency stdio MCP App server for Wallpaper Engine Themes.

Exposes a native Antigravity side-pane (`aux_pane`) and sidebar (`global`)
interactive wallpaper picker + Sakura glassmorphism transparency tuner UI
(`ui://wallpaper-tuner/app.html`).
"""

from __future__ import annotations

import base64
import io
import json
import sys
from pathlib import Path
from typing import Any

from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
PLUGIN_DIR = SCRIPT_DIR.parent
UI_HTML_PATH = PLUGIN_DIR / "ui" / "tuner.html"
LOG_PATH = PLUGIN_DIR / "tuner_mcp.log"
APP_URI = "ui://wallpaper-tuner/app.html"


def log_event(msg: str) -> None:
    try:
        from datetime import datetime
        ts = datetime.now().strftime("%H:%M:%S")
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(f"[{ts}] {msg}\n")
    except Exception:
        pass

sys.path.insert(0, str(SCRIPT_DIR))
from sync_workshop import (  # noqa: E402
    DEFAULT_GLASS_SETTINGS,
    find_workshop_dir,
    load_glass_settings,
    load_themes_index,
    remove_synced_wallpaper,
    render_active_theme,
    rerender_all_themes,
    save_glass_settings,
    scan_workshop,
    sync_single_workshop_item,
)

if hasattr(sys.stdin, "reconfigure"):
    sys.stdin.reconfigure(encoding="utf-8")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")

_THUMB_CACHE: dict[str, tuple[float, str]] = {}


def get_thumb_data_url(asset_path: Path) -> str:
    if not asset_path.is_file():
        return ""
    try:
        mtime = asset_path.stat().st_mtime
        key = str(asset_path)
        cached = _THUMB_CACHE.get(key)
        if cached and cached[0] == mtime:
            return cached[1]
        with Image.open(asset_path) as im:
            im = im.convert("RGB")
            im.thumbnail((224, 126), Image.Resampling.BILINEAR)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=72, optimize=True)
            data_url = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        _THUMB_CACHE[key] = (mtime, data_url)
        return data_url
    except Exception:
        return ""


def get_state_payload(include_thumbs: bool = True) -> dict[str, Any]:
    cfg = load_glass_settings()
    index = load_themes_index()
    active_id = str(cfg.get("active_id", "")).strip()
    if active_id not in index and index:
        active_id = next(iter(index.keys()))
        cfg["active_id"] = active_id
        save_glass_settings(cfg)
        render_active_theme(cfg, index)

    wallpapers = []
    for wid, meta in index.items():
        asset_path = PLUGIN_DIR / str(meta.get("asset_rel", ""))
        w = meta.get("width")
        h = meta.get("height")
        if (not w or not h) and asset_path.is_file():
            try:
                with Image.open(asset_path) as im:
                    w, h = im.size
            except Exception:
                w, h = 0, 0
        entry: dict[str, Any] = {
            "id": wid,
            "label": str(meta.get("label", wid)),
            "modes": list(meta.get("modes", ["dark", "light"])),
            "width": w or 0,
            "height": h or 0,
            "active": wid == active_id,
        }
        if include_thumbs:
            entry["thumb"] = get_thumb_data_url(asset_path)
        wallpapers.append(entry)

    return {
        "settings": cfg,
        "defaults": DEFAULT_GLASS_SETTINGS,
        "active_id": active_id,
        "wallpapers": wallpapers,
        "count": len(wallpapers),
    }


TOOLS_DEF: list[dict[str, Any]] = [
    {
        "name": "open_wallpaper_tuner",
        "title": "壁纸调节器",
        "description": "Open the interactive Wallpaper Engine wallpaper picker and glassmorphism transparency tuner in the side pane.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
        "_meta": {
            "ui": {"resourceUri": APP_URI},
            "com.google.antigravity/ui": {
                "entrypoints": [
                    {
                        "type": "aux_pane",
                        "title": "壁纸调节器",
                        "hideFloatingComposer": True,
                    },
                    {
                        "type": "global",
                        "title": "壁纸调节器",
                    },
                ]
            },
        },
    },
    {
        "name": "update_glass_settings",
        "title": "更新壁纸与玻璃配置",
        "description": "Update Wallpaper Engine theme glassmorphism opacity, wallpaper surfaces, and palette settings and hot-reload all themes.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "palette": {"type": "string", "enum": ["sakura", "auto"]},
                "surfaces": {"type": "string", "enum": ["both", "home", "chat"]},
                "column_alpha": {"type": "number", "minimum": 0.0, "maximum": 0.9},
                "card_alpha": {"type": "number", "minimum": 0.0, "maximum": 0.9},
                "sidebar_alpha": {"type": "number", "minimum": 0.0, "maximum": 0.9},
                "border_alpha": {"type": "number", "minimum": 0.0, "maximum": 0.8},
                "chat_opacity": {"type": "number", "minimum": 0.05, "maximum": 1.0},
                "home_opacity": {"type": "number", "minimum": 0.05, "maximum": 1.0},
            },
            "additionalProperties": False,
        },
        "_meta": {
            "ui": {"visibility": ["app", "model"]},
        },
    },
    {
        "name": "get_tuner_state",
        "title": "读取壁纸与透明度状态",
        "description": "Read current settings and synced wallpapers with thumbnail previews.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
        "_meta": {
            "ui": {"visibility": ["app"]},
        },
    },
    {
        "name": "select_wallpaper",
        "title": "实时切换当前壁纸",
        "description": "Switch the active live wallpaper preset (`WE · 实时壁纸（调节器切换）`) to the selected synced wallpaper ID.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
            },
            "required": ["id"],
            "additionalProperties": False,
        },
        "_meta": {
            "ui": {"visibility": ["app", "model"]},
        },
    },
    {
        "name": "remove_wallpaper",
        "title": "移除已同步壁纸",
        "description": "Remove a synced wallpaper from the plugin.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
            },
            "required": ["id"],
            "additionalProperties": False,
        },
        "_meta": {
            "ui": {"visibility": ["app"]},
        },
    },
    {
        "name": "list_workshop_items",
        "title": "列出本地创意工坊壁纸",
        "description": "Search and list local Steam Wallpaper Engine workshop items.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "search": {"type": "string"},
                "type": {"type": "string", "enum": ["all", "scene", "video", "web"]},
            },
            "additionalProperties": False,
        },
        "_meta": {
            "ui": {"visibility": ["app"]},
        },
    },
    {
        "name": "sync_and_select_wallpaper",
        "title": "从创意工坊导入并切换壁纸",
        "description": "Extract a 4K/HD static WebP from a local Steam Workshop item, add it to the plugin, and set it as the active live wallpaper.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
            },
            "required": ["id"],
            "additionalProperties": False,
        },
        "_meta": {
            "ui": {"visibility": ["app"]},
        },
    },
]


def handle_tool_call(name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
    args = arguments or {}
    log_event(f"tools/call name={name} args={json.dumps(args, ensure_ascii=False)}")

    if name == "open_wallpaper_tuner":
        # Include compact JPEG thumbnails (~50 KiB total, well under 1 MiB) so UI renders immediately
        state = get_state_payload(include_thumbs=True)
        cfg = state["settings"]
        summary = (
            f"壁纸调节器已就绪（共 {state['count']} 套壁纸，当前实时壁纸 ID={state['active_id']}，"
            f"配色={cfg.get('palette')}，遮罩={int(round(cfg.get('column_alpha', 0)*100))}%）。"
        )
        return {
            "content": [{"type": "text", "text": summary}],
            "structuredContent": state,
            "isError": False,
        }

    if name == "get_tuner_state":
        state = get_state_payload(include_thumbs=True)
        return {
            "content": [{"type": "text", "text": f"loaded {state['count']} wallpapers"}],
            "structuredContent": state,
            "isError": False,
        }

    if name == "update_glass_settings":
        cfg = load_glass_settings()
        if "palette" in args and args["palette"] in ("sakura", "auto"):
            cfg["palette"] = args["palette"]
        if "surfaces" in args and args["surfaces"] in ("both", "home", "chat"):
            cfg["surfaces"] = args["surfaces"]
        for key, lo, hi in (
            ("column_alpha", 0.0, 0.90),
            ("card_alpha", 0.0, 0.90),
            ("sidebar_alpha", 0.0, 0.90),
            ("border_alpha", 0.0, 0.80),
            ("chat_opacity", 0.05, 1.0),
            ("home_opacity", 0.05, 1.0),
        ):
            if key in args and args[key] is not None:
                cfg[key] = round(max(lo, min(hi, float(args[key]))), 2)
        cfg["style"] = "glass"
        save_glass_settings(cfg)
        updated = rerender_all_themes(cfg)
        state = get_state_payload(include_thumbs=True)
        state["updated"] = updated
        log_event(f"update_glass_settings ok updated={updated}")
        return {
            "content": [{"type": "text", "text": f"已热更新 {updated} 套壁纸主题。"}],
            "structuredContent": state,
            "isError": False,
        }

    if name == "select_wallpaper":
        wid = str(args.get("id", "")).strip()
        index = load_themes_index()
        if wid not in index:
            return {
                "content": [{"type": "text", "text": f"未找到已同步壁纸 ID: {wid}"}],
                "isError": True,
            }
        cfg = load_glass_settings()
        cfg["active_id"] = wid
        cfg["follow_active"] = True
        save_glass_settings(cfg)
        updated = rerender_all_themes(cfg)
        state = get_state_payload(include_thumbs=True)
        lbl = index[wid].get("label", wid)
        log_event(f"select_wallpaper ok id={wid} label={lbl} updated_themes={updated}")
        return {
            "content": [{"type": "text", "text": f"已将全部 WE 主题实时切换为：{lbl}"}],
            "structuredContent": state,
            "isError": False,
        }

    if name == "remove_wallpaper":
        wid = str(args.get("id", "")).strip()
        cfg = load_glass_settings()
        ok = remove_synced_wallpaper(wid, cfg)
        state = get_state_payload(include_thumbs=True)
        return {
            "content": [{"type": "text", "text": f"已移除壁纸 {wid}" if ok else f"未找到 {wid}"}],
            "structuredContent": state,
            "isError": not ok,
        }

    if name == "list_workshop_items":
        wdir = find_workshop_dir()
        if not wdir:
            return {
                "content": [{"type": "text", "text": "未找到本地 Steam Wallpaper Engine 创意工坊目录"}],
                "structuredContent": {"items": [], "total": 0},
                "isError": True,
            }
        q = str(args.get("search", "")).strip().lower()
        wtype = str(args.get("type", "all")).strip().lower()
        items = scan_workshop(wdir)
        synced_ids = set(load_themes_index().keys())
        result_items = []
        for it in items:
            if wtype != "all" and it["type"] != wtype:
                continue
            if q and q not in it["title"].lower() and q not in it["id"]:
                continue
            result_items.append(
                {
                    "id": it["id"],
                    "title": it["title"],
                    "type": it["type"],
                    "synced": it["id"] in synced_ids,
                }
            )
        return {
            "content": [{"type": "text", "text": f"共找到 {len(result_items)} 个创意工坊壁纸"}],
            "structuredContent": {"items": result_items, "total": len(items)},
            "isError": False,
        }

    if name == "sync_and_select_wallpaper":
        wid = str(args.get("id", "")).strip()
        wdir = find_workshop_dir()
        if not wdir:
            return {
                "content": [{"type": "text", "text": "未找到本地创意工坊目录"}],
                "isError": True,
            }
        items = scan_workshop(wdir)
        target = next((it for it in items if it["id"] == wid), None)
        if not target:
            return {
                "content": [{"type": "text", "text": f"创意工坊中未找到 ID: {wid}"}],
                "isError": True,
            }
        cfg = load_glass_settings()
        ok, meta, info = sync_single_workshop_item(target, cfg, mode="both")
        if not ok or not meta:
            return {
                "content": [{"type": "text", "text": f"提取壁纸失败：{info}"}],
                "isError": True,
            }
        cfg["active_id"] = wid
        cfg["follow_active"] = True
        save_glass_settings(cfg)
        rerender_all_themes(cfg)
        state = get_state_payload(include_thumbs=True)
        return {
            "content": [{"type": "text", "text": f"已导入并切换为：{meta['label']} ({meta['width']}x{meta['height']})"}],
            "structuredContent": state,
            "isError": False,
        }

    return {
        "content": [{"type": "text", "text": f"Unknown tool: {name}"}],
        "isError": True,
    }


def send_message(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def send_error(req_id: Any, code: int, message: str) -> None:
    send_message({"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}})


def handle_request(msg: dict[str, Any]) -> None:
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    if req_id is None:
        return

    if method == "initialize":
        client_ver = params.get("protocolVersion") or "2025-03-26"
        send_message(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": client_ver,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                    },
                    "serverInfo": {
                        "name": "wallpaper-engine-tuner",
                        "version": "2.0.0",
                    },
                },
            }
        )
        return

    if method == "ping":
        send_message({"jsonrpc": "2.0", "id": req_id, "result": {}})
        return

    if method == "tools/list":
        send_message({"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS_DEF}})
        return

    if method == "tools/call":
        tool_name = str(params.get("name", ""))
        tool_args = params.get("arguments") or {}
        try:
            res = handle_tool_call(tool_name, tool_args)
            send_message({"jsonrpc": "2.0", "id": req_id, "result": res})
        except Exception as exc:
            send_message(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Error: {exc}"}],
                        "isError": True,
                    },
                }
            )
        return

    if method == "resources/list":
        send_message(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "resources": [
                        {
                            "uri": APP_URI,
                            "name": "Wallpaper Engine Tuner",
                            "description": "Interactive wallpaper picker & Sakura glassmorphism transparency tuner",
                            "mimeType": "text/html;profile=mcp-app",
                            "_meta": {"ui": {"prefersBorder": False}},
                        }
                    ]
                },
            }
        )
        return

    if method == "resources/read":
        uri = params.get("uri")
        if uri != APP_URI:
            send_error(req_id, -32602, f"Unknown resource URI: {uri}")
            return
        html = UI_HTML_PATH.read_text(encoding="utf-8")
        send_message(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "contents": [
                        {
                            "uri": APP_URI,
                            "mimeType": "text/html;profile=mcp-app",
                            "text": html,
                            "_meta": {"ui": {"prefersBorder": False}},
                        }
                    ]
                },
            }
        )
        return

    send_error(req_id, -32601, f"Method not found: {method}")


def main() -> int:
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(msg, dict):
            handle_request(msg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
