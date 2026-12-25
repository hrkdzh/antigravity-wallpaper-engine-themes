#!/usr/bin/env python3
"""Sync local Steam Wallpaper Engine workshop items into Antigravity UI themes.

Default mode extracts full-resolution static HD/4K images (including unpacking
`scene.pkg` -> `.tex` PNG/JPG/RGBA textures) and generates full-screen
ultra-transparent glassmorphism Antigravity themes with user-tunable opacity.
"""

from __future__ import annotations

import argparse
import colorsys
import io
import json
import os
import re
import string
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image

try:
    import imageio_ffmpeg
except ImportError:
    imageio_ffmpeg = None

MAX_BYTES = int(3.8 * 1024 * 1024)  # Safely under Antigravity's 4 MiB limit
MAX_THEMES_PER_PLUGIN = 32
VIDEO_EXTS = {".mp4", ".webm", ".mkv", ".mov", ".avi", ".m4v"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}

RESERVED_LABELS = {
    "default",
    "catppuccin",
    "everforest",
    "gruvbox material",
    "default light",
    "legacy light",
    "one light",
    "solarized light",
    "default dark",
    "legacy dark",
    "dracula",
    "monokai",
    "nord",
    "one dark pro",
    "solarized dark",
    "tokyo night",
    "vesper",
}

PLUGIN_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = PLUGIN_DIR / "assets"
THEMES_DIR = PLUGIN_DIR / "themes"
GLASS_SETTINGS_PATH = PLUGIN_DIR / "glass_settings.json"
THEMES_INDEX_PATH = PLUGIN_DIR / "themes_index.json"

DEFAULT_GLASS_SETTINGS: dict[str, Any] = {
    "style": "glass",
    "palette": "sakura",    # "sakura" (all UI chrome in Sakura Pink) or "auto" (match wallpaper hue)
    "surfaces": "both",     # "both" | "home" | "chat"
    "active_id": "",        # Currently active wallpaper ID selected from the tuner
    "follow_active": True,  # Apply selected wallpaper to ALL WE themes so switching works regardless of which WE preset is active
    "column_alpha": 0.16,   # Chat reading-column glass veil (0.0 = completely clear)
    "card_alpha": 0.22,     # User prompt bubbles & composer input box glass opacity
    "sidebar_alpha": 0.18,  # Left workspace sidebar opacity
    "border_alpha": 0.26,   # Glass highlight rim opacity
    "home_opacity": 1.0,    # Home wallpaper opacity
    "chat_opacity": 1.0,    # Full-screen chat wallpaper opacity
}


def load_glass_settings() -> dict[str, Any]:
    cfg = dict(DEFAULT_GLASS_SETTINGS)
    if GLASS_SETTINGS_PATH.is_file():
        try:
            loaded = json.loads(GLASS_SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                cfg.update(loaded)
        except Exception:
            pass
    return cfg


def save_glass_settings(cfg: dict[str, Any]) -> None:
    GLASS_SETTINGS_PATH.write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def load_themes_index() -> dict[str, Any]:
    if THEMES_INDEX_PATH.is_file():
        try:
            data = json.loads(THEMES_INDEX_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def save_themes_index(index: dict[str, Any]) -> None:
    THEMES_INDEX_PATH.write_text(
        json.dumps(index, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def get_ffmpeg_exe() -> str | None:
    if imageio_ffmpeg is not None:
        try:
            exe = imageio_ffmpeg.get_ffmpeg_exe()
            if exe and os.path.isfile(exe):
                return exe
        except Exception:
            pass
    for name in ("ffmpeg.exe", "ffmpeg"):
        for directory in os.environ.get("PATH", "").split(os.pathsep):
            candidate = os.path.join(directory, name)
            if os.path.isfile(candidate):
                return candidate
    return None


def find_workshop_dir() -> Path | None:
    candidates_sub = [
        r"Program Files (x86)\Steam\steamapps\workshop\content\431960",
        r"Program Files\Steam\steamapps\workshop\content\431960",
        r"Steam\steamapps\workshop\content\431960",
        r"SteamLibrary\steamapps\workshop\content\431960",
        r"Games\Steam\steamapps\workshop\content\431960",
        r"Games\SteamLibrary\steamapps\workshop\content\431960",
    ]
    for letter in string.ascii_uppercase:
        root = Path(f"{letter}:\\")
        if not root.exists():
            continue
        for sub in candidates_sub:
            p = root / sub
            if p.is_dir():
                return p
    return None


def scan_workshop(workshop_dir: Path) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for entry in sorted(workshop_dir.iterdir()):
        if not entry.is_dir():
            continue
        pj = entry / "project.json"
        if not pj.is_file():
            continue
        try:
            data = json.loads(pj.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        wtype = str(data.get("type", "unknown")).lower()
        title = str(data.get("title", entry.name)).strip() or entry.name
        preview_rel = str(data.get("preview", "")).strip()
        file_rel = str(data.get("file", "")).strip()
        preview_path = entry / preview_rel if preview_rel else None
        if preview_path and not preview_path.is_file():
            preview_path = None
        file_path = entry / file_rel if file_rel else None
        if file_path and not file_path.is_file():
            file_path = None
        pkg_path = entry / "scene.pkg"
        if not pkg_path.is_file():
            pkg_path = None

        items.append(
            {
                "id": entry.name,
                "dir": entry,
                "type": wtype,
                "title": title,
                "preview": preview_path,
                "file": file_path,
                "pkg": pkg_path,
            }
        )
    return items


# ---------------------------------------------------------------------------
# Wallpaper Engine scene.pkg / .tex HD image extraction
# ---------------------------------------------------------------------------

def lz4_block_decompress(src: bytes, uncompressed_size: int) -> bytes:
    """Pure-Python LZ4 raw block decompressor."""
    out = bytearray()
    i = 0
    n = len(src)
    while i < n and len(out) < uncompressed_size:
        token = src[i]
        i += 1
        lit_len = token >> 4
        if lit_len == 15:
            while i < n:
                b = src[i]
                i += 1
                lit_len += b
                if b != 255:
                    break
        out.extend(src[i : i + lit_len])
        i += lit_len
        if i >= n or len(out) >= uncompressed_size:
            break
        offset = src[i] | (src[i + 1] << 8)
        i += 2
        if offset == 0:
            break
        match_len = (token & 0x0F) + 4
        if (token & 0x0F) == 15:
            while i < n:
                b = src[i]
                i += 1
                match_len += b
                if b != 255:
                    break
        start = len(out) - offset
        if offset >= match_len:
            out.extend(out[start : start + match_len])
        else:
            for k in range(match_len):
                out.append(out[start + k])
    return bytes(out[:uncompressed_size])


def decode_tex_to_image(raw: bytes) -> Image.Image | None:
    """Decode Wallpaper Engine .tex (TEXV0005/TEXI/TEXB0001..0004) to a PIL Image."""
    if len(raw) < 64 or not raw.startswith(b"TEXV"):
        return None
    texi_off = raw.find(b"TEXI", 8, 24)
    if texi_off < 0:
        return None
    hdr_off = texi_off + 9
    fmt, _flags, _tex_w, _tex_h, img_w, img_h, _unk = struct.unpack_from("<IIIIIII", raw, hdr_off)
    texb_off = hdr_off + 28
    if raw[texb_off : texb_off + 4] != b"TEXB":
        return None
    try:
        ver_num = int(raw[texb_off + 4 : texb_off + 8].decode("ascii"))
    except ValueError:
        return None

    pos = texb_off + 9
    _img_count = struct.unpack_from("<I", raw, pos)[0]
    pos += 4

    fif = -1
    if ver_num >= 3:
        fif = struct.unpack_from("<i", raw, pos)[0]
        pos += 4
    is_mp4 = 0
    if ver_num >= 4:
        is_mp4 = struct.unpack_from("<i", raw, pos)[0]
        pos += 4

    if is_mp4:
        return None

    _mip_count = struct.unpack_from("<I", raw, pos)[0]
    pos += 4
    mw, mh = struct.unpack_from("<II", raw, pos)
    pos += 8

    lz4_flag = 0
    decomp_sz = 0
    if ver_num >= 2:
        lz4_flag, decomp_sz = struct.unpack_from("<II", raw, pos)
        pos += 8

    comp_sz = struct.unpack_from("<I", raw, pos)[0]
    pos += 4
    payload = raw[pos : pos + comp_sz]

    if lz4_flag:
        if decomp_sz > 280 * 1024 * 1024:
            return None
        try:
            payload = lz4_block_decompress(payload, decomp_sz)
        except Exception:
            return None

    if fif >= 0 or payload.startswith((b"\x89PNG", b"\xff\xd8\xff", b"RIFF", b"BM", b"GIF8")):
        try:
            im = Image.open(io.BytesIO(payload))
            im.load()
            if 0 < img_w <= im.width and 0 < img_h <= im.height and (img_w != im.width or img_h != im.height):
                im = im.crop((0, 0, img_w, img_h))
            return im.convert("RGB")
        except Exception:
            return None

    # Raw uncompressed RGBA8888 (fmt == 0)
    if fmt == 0 and mw > 0 and mh > 0 and len(payload) >= mw * mh * 4:
        try:
            im = Image.frombytes("RGBA", (mw, mh), payload[: mw * mh * 4])
            if 0 < img_w <= mw and 0 < img_h <= mh and (img_w != mw or img_h != mh):
                im = im.crop((0, 0, img_w, img_h))
            return im.convert("RGB")
        except Exception:
            return None

    # DXT / BCn GPU block-compressed textures (fmt 4=DXT5/BC3, 6=DXT3/BC2, 7=DXT1/BC1)
    bcn_map = {4: 3, 6: 2, 7: 1}
    if fmt in bcn_map and mw > 0 and mh > 0:
        try:
            im = Image.frombytes("RGBA", (mw, mh), payload, "bcn", bcn_map[fmt])
            if 0 < img_w <= mw and 0 < img_h <= mh and (img_w != mw or img_h != mh):
                im = im.crop((0, 0, img_w, img_h))
            return im.convert("RGB")
        except Exception:
            return None

    return None


def extract_hd_from_scene_pkg(pkg_path: Path) -> tuple[Image.Image | None, str]:
    """Extract the highest-resolution main wallpaper image from a scene.pkg file."""
    try:
        data = pkg_path.read_bytes()
    except Exception:
        return None, ""

    if len(data) < 16:
        return None, ""

    off = 0
    vlen = struct.unpack_from("<I", data, off)[0]
    off += 4
    if vlen > 64 or off + vlen + 4 > len(data):
        return None, ""
    ver = data[off : off + vlen].decode("utf-8", "replace")
    if not ver.startswith("PKGV"):
        return None, ""
    off += vlen

    count = struct.unpack_from("<I", data, off)[0]
    off += 4
    entries: list[tuple[str, int, int]] = []
    for _ in range(count):
        nlen = struct.unpack_from("<I", data, off)[0]
        off += 4
        name = data[off : off + nlen].decode("utf-8", "replace")
        off += nlen
        eoff, esz = struct.unpack_from("<II", data, off)
        off += 8
        entries.append((name, eoff, esz))
    base = off

    # Rank candidate textures: prefer background textures & widescreen dimensions over puppet atlases
    candidates: list[tuple[int, int, str, int, int]] = []
    for name, eoff, esz in entries:
        low = name.lower()
        if not low.endswith(".tex"):
            continue
        if any(skip in low for skip in ("/masks/", "mask_", "particle/", "effects/", "noise", "lut")):
            continue
        bonus = 0
        if any(bg_kw in low for bg_kw in ("background", "背景", "/bg", "bg.")):
            bonus += 2
        if any(char_kw in low for char_kw in ("人物", "puppet", "char", "sprite")):
            bonus -= 2
        candidates.append((bonus, esz, name, eoff, esz))

    candidates.sort(reverse=True)
    fallback_im: tuple[Image.Image, str] | None = None
    for _bonus, _prio, name, eoff, esz in candidates[:8]:
        raw = data[base + eoff : base + eoff + esz]
        im = decode_tex_to_image(raw)
        if im is not None and im.width >= 640 and im.height >= 360:
            desc = f"scene.pkg:{name} ({im.width}x{im.height})"
            if im.width >= im.height:
                return im, desc
            if fallback_im is None:
                fallback_im = (im, desc)

    if fallback_im is not None:
        return fallback_im
    return None, ""


# ---------------------------------------------------------------------------
# Image & video compression
# ---------------------------------------------------------------------------

def save_hd_webp(img: Image.Image, dst: Path, max_dim: int = 3840) -> tuple[int, int]:
    """Save a crisp HD static WebP guaranteed <= MAX_BYTES (preserving 4K when possible)."""
    img = img.convert("RGB")
    w, h = img.size
    scale = min(1.0, max_dim / max(w, h))
    if scale < 1.0:
        img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)

    for cur_scale in (1.0, 0.85, 0.7, 0.55):
        cur = img
        if cur_scale < 1.0:
            cur = img.resize(
                (max(1, int(img.width * cur_scale)), max(1, int(img.height * cur_scale))),
                Image.Resampling.LANCZOS,
            )
        for quality in (92, 86, 80, 72, 62, 50):
            cur.save(dst, format="WEBP", quality=quality, method=5)
            if dst.stat().st_size <= MAX_BYTES:
                return cur.size
    return img.size


def compress_static_image(src: Path, dst: Path, max_dim: int = 3840) -> tuple[int, int]:
    with Image.open(src) as img:
        return save_hd_webp(img, dst, max_dim=max_dim)


def run_ffmpeg(ffmpeg_exe: str, args: list[str]) -> bool:
    proc = subprocess.run(
        [ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "error", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return proc.returncode == 0


def convert_video_to_webp(
    ffmpeg_exe: str,
    src: Path,
    dst: Path,
    animated: bool,
    duration: float,
    fps: int,
    max_width: int,
) -> tuple[bool, str]:
    if not animated:
        tmp_png = dst.with_suffix(".tmp.png")
        try:
            ok = run_ffmpeg(
                ffmpeg_exe,
                ["-ss", "1.5", "-i", str(src), "-frames:v", "1", str(tmp_png)],
            )
            if not ok or not tmp_png.is_file():
                ok = run_ffmpeg(
                    ffmpeg_exe,
                    ["-i", str(src), "-frames:v", "1", str(tmp_png)],
                )
            if ok and tmp_png.is_file():
                w, h = compress_static_image(tmp_png, dst)
                return (dst.is_file() and dst.stat().st_size <= MAX_BYTES), f"video->hd_webp ({w}x{h})"
            return False, ""
        finally:
            if tmp_png.exists():
                tmp_png.unlink(missing_ok=True)

    attempts = [
        (max_width, fps, 75, duration),
        (min(max_width, 960), min(fps, 12), 68, min(duration, 4.0)),
        (min(max_width, 800), min(fps, 10), 60, min(duration, 3.5)),
        (min(max_width, 640), min(fps, 8), 52, min(duration, 3.0)),
        (min(max_width, 540), min(fps, 8), 45, min(duration, 2.5)),
    ]
    for w, cur_fps, q, dur in attempts:
        vf = f"fps={cur_fps},scale='min({w},iw)':-2:flags=lanczos"
        ok = run_ffmpeg(
            ffmpeg_exe,
            [
                "-t",
                f"{dur:.2f}",
                "-i",
                str(src),
                "-vf",
                vf,
                "-c:v",
                "libwebp",
                "-lossless",
                "0",
                "-compression_level",
                "4",
                "-q:v",
                str(q),
                "-loop",
                "0",
                "-an",
                str(dst),
            ],
        )
        if ok and dst.is_file() and 0 < dst.stat().st_size <= MAX_BYTES:
            return True, f"video->animated_webp ({w}w)"
    return False, ""


# ---------------------------------------------------------------------------
# Color extraction & Glassmorphism WCAG-AA theme builder
# ---------------------------------------------------------------------------

def rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(
        max(0, min(255, int(rgb[0]))),
        max(0, min(255, int(rgb[1]))),
        max(0, min(255, int(rgb[2]))),
    )


def rgba_to_hex(rgb: tuple[int, int, int], alpha: float) -> str:
    a = max(0, min(255, round(alpha * 255)))
    return f"{rgb_to_hex(rgb)}{a:02x}"


def rel_luminance(rgb: tuple[int, int, int]) -> float:
    def ch(c: int) -> float:
        v = c / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    return 0.2126 * ch(rgb[0]) + 0.7152 * ch(rgb[1]) + 0.0722 * ch(rgb[2])


def contrast_ratio(c1: tuple[int, int, int], c2: tuple[int, int, int]) -> float:
    l1, l2 = rel_luminance(c1), rel_luminance(c2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def extract_accent_hue(img_path: Path) -> tuple[float, float, float]:
    """Return dominant (hue, saturation, avg_brightness) from an image."""
    with Image.open(img_path) as img:
        img.seek(0)
        small = img.convert("RGB").resize((72, 72), Image.Resampling.BILINEAR)
        pixels = list(small.get_flattened_data() if hasattr(small, "get_flattened_data") else small.getdata())

    bins: dict[int, float] = {}
    sat_sum: dict[int, float] = {}
    weight_sum: dict[int, float] = {}
    lum_total = 0.0
    for r, g, b in pixels:
        lum_total += (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        if v < 0.15 or s < 0.18:
            continue
        bucket = int(h * 24) % 24
        w = (s ** 1.5) * (0.4 + 0.6 * v)
        bins[bucket] = bins.get(bucket, 0.0) + w
        sat_sum[bucket] = sat_sum.get(bucket, 0.0) + s * w
        weight_sum[bucket] = weight_sum.get(bucket, 0.0) + w

    avg_lum = lum_total / max(1, len(pixels))
    if not bins:
        return (0.60, 0.45, avg_lum)
    best = max(bins, key=bins.get)  # type: ignore[arg-type]
    hue = (best + 0.5) / 24.0
    sat = max(0.35, min(0.82, sat_sum[best] / max(1e-6, weight_sum[best])))
    return (hue, sat, avg_lum)


def hls_rgb(h: float, l: float, s: float) -> tuple[int, int, int]:
    r, g, b = colorsys.hls_to_rgb(h % 1.0, max(0.0, min(1.0, l)), max(0.0, min(1.0, s)))
    return (round(r * 255), round(g * 255), round(b * 255))


def tune_for_contrast(
    hue: float,
    sat: float,
    start_l: float,
    bg_rgb: tuple[int, int, int],
    target_ratio: float,
    go_lighter: bool,
) -> tuple[int, int, int]:
    l = start_l
    step = 0.025 if go_lighter else -0.025
    best = hls_rgb(hue, l, sat)
    for _ in range(36):
        rgb = hls_rgb(hue, l, sat)
        best = rgb
        if contrast_ratio(rgb, bg_rgb) >= target_ratio:
            return rgb
        l = max(0.05, min(0.96, l + step))
    return best


def ensure_glass_column_svg(
    item_id: str,
    mode: str,
    hue: float,
    sat: float,
    column_alpha: float,
    border_alpha: float,
    palette: str = "sakura",
) -> str | None:
    """Write a stretch-safe translucent glass SVG for wallpapers.chatColumn."""
    if column_alpha <= 0.005 and border_alpha <= 0.005:
        return None

    if palette == "sakura":
        if mode == "light":
            base = (255, 226, 238)
            edge_rgb = (255, 168, 204)
            edge_a = max(0.0, min(0.90, border_alpha * 1.45))
            fname = f"we-{item_id}-glass-light.svg"
        else:
            base = (56, 24, 39)
            edge_rgb = (255, 184, 214)
            edge_a = max(0.0, min(0.88, border_alpha * 1.15))
            fname = f"we-{item_id}-glass-dark.svg"
        top_a = max(0.0, min(0.90, column_alpha))
        bot_a = max(0.0, min(0.92, column_alpha + 0.05 if column_alpha > 0 else 0.0))
    elif mode == "light":
        base = hls_rgb(hue, 0.99, min(sat * 0.10, 0.06))
        top_a = max(0.0, min(0.90, column_alpha))
        bot_a = max(0.0, min(0.92, column_alpha + 0.05 if column_alpha > 0 else 0.0))
        edge_rgb = (255, 255, 255)
        edge_a = max(0.0, min(0.90, border_alpha * 1.4))
        fname = f"we-{item_id}-glass-light.svg"
    else:
        base = hls_rgb(hue, 0.06, min(sat * 0.24, 0.16))
        top_a = max(0.0, min(0.90, column_alpha))
        bot_a = max(0.0, min(0.92, column_alpha + 0.05 if column_alpha > 0 else 0.0))
        edge_rgb = (255, 255, 255)
        edge_a = max(0.0, min(0.85, border_alpha))
        fname = f"we-{item_id}-glass-dark.svg"

    r, g, b = base
    er, eg, eb = edge_rgb
    svg = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" preserveAspectRatio="none">\n'
        "  <defs>\n"
        '    <linearGradient id="glassBg" x1="0" y1="0" x2="0" y2="1">\n'
        f'      <stop offset="0%" stop-color="rgb({r},{g},{b})" stop-opacity="{top_a:.2f}"/>\n'
        f'      <stop offset="100%" stop-color="rgb({r},{g},{b})" stop-opacity="{bot_a:.2f}"/>\n'
        "    </linearGradient>\n"
        "  </defs>\n"
        '  <rect x="0" y="0" width="100" height="100" fill="url(#glassBg)"/>\n'
        f'  <rect x="0" y="0" width="0.14" height="100" fill="rgb({er},{eg},{eb})" fill-opacity="{edge_a:.2f}"/>\n'
        f'  <rect x="99.86" y="0" width="0.14" height="100" fill="rgb({er},{eg},{eb})" fill-opacity="{edge_a:.2f}"/>\n'
        "</svg>\n"
    )
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    (ASSETS_DIR / fname).write_text(svg, encoding="utf-8")
    return f"assets/{fname}"


def build_theme_json(
    theme_id: str,
    label: str,
    mode: str,
    asset_rel: str,
    hue: float,
    sat: float,
    surfaces: str,
    cfg: dict[str, Any],
    column_svg_rel: str | None = None,
) -> dict[str, Any]:
    style = str(cfg.get("style", "glass"))
    palette = str(cfg.get("palette", "sakura"))
    card_alpha = max(0.0, min(1.0, float(cfg.get("card_alpha", 0.22))))
    sidebar_alpha = max(0.0, min(1.0, float(cfg.get("sidebar_alpha", 0.18))))
    border_alpha = max(0.0, min(1.0, float(cfg.get("border_alpha", 0.26))))
    home_opacity = max(0.05, min(1.0, float(cfg.get("home_opacity", 1.0))))
    chat_opacity = max(0.05, min(1.0, float(cfg.get("chat_opacity", 1.0))))

    if palette == "sakura":
        if mode == "light":
            bg = (255, 238, 244)            # #ffeef4 soft sakura petal pink
            fg = (59, 22, 39)               # #3b1627 crisp plum-berry text
            sidebar_base = (255, 214, 230)  # #ffd6e6 sakura sidebar
            card_base = (255, 228, 239)     # #ffe4ef sakura glass card
            primary = (214, 69, 125)        # #d6457d vibrant sakura rose
            primary_fg = (255, 255, 255)
            code_fg = (168, 36, 94)         # #a8245e deep cherry
            link = (200, 55, 113)           # #c83771 sakura link
            comment = (156, 98, 122)        # #9c627a muted rose comment
            rim = (255, 158, 196)           # #ff9ec4 sakura glass rim
            glow_hex = rgba_to_hex((255, 128, 181), 0.28)
        else:
            bg = (36, 20, 28)               # #24141c dark sakura plum
            fg = (255, 240, 246)            # #fff0f6 sakura white
            sidebar_base = (56, 27, 41)     # #381b29 dark sakura glass sidebar
            card_base = (66, 32, 48)        # #422030 dark sakura glass card
            primary = (255, 148, 190)       # #ff94be glowing sakura pink
            primary_fg = (36, 16, 26)
            code_fg = (255, 184, 212)       # #ffb8d4 pastel sakura
            link = (255, 170, 208)          # #ffaad0 soft sakura link
            comment = (201, 138, 165)       # #c98aa5 dusty rose comment
            rim = (255, 184, 214)           # #ffb8d4 sakura glass rim
            glow_hex = rgba_to_hex((255, 133, 184), 0.30)

        if style == "glass":
            sidebar_hex = rgba_to_hex(sidebar_base, sidebar_alpha)
            card_hex = rgba_to_hex(card_base, card_alpha)
            sidebar_strong = rgba_to_hex(sidebar_base, min(0.92, sidebar_alpha + 0.28))
            card_strong = rgba_to_hex(card_base, min(0.90, card_alpha + 0.28))
            border_hex = rgba_to_hex(rim, min(0.88, border_alpha * 1.05))
            card_border_hex = rgba_to_hex(rim, min(0.95, border_alpha * 1.45))
            border_strong = rgba_to_hex(rim, min(0.92, border_alpha + 0.16))
            card_border_strong = rgba_to_hex(rim, min(0.98, border_alpha * 1.75))
        else:
            sidebar_hex = rgb_to_hex(sidebar_base)
            card_hex = rgb_to_hex(card_base)
            sidebar_strong = sidebar_hex
            card_strong = card_hex
            border_hex = rgba_to_hex(rim, 0.35)
            card_border_hex = rgba_to_hex(rim, 0.45)
            border_strong = border_hex
            card_border_strong = card_border_hex
    elif mode == "light":
        bg = hls_rgb(hue, 0.96, min(sat * 0.25, 0.18))
        fg = hls_rgb(hue, 0.10, min(sat * 0.25, 0.18))
        sidebar_base = (255, 255, 255)
        card_base = (255, 255, 255)
        primary = tune_for_contrast(hue, min(0.78, sat + 0.08), 0.42, bg, 4.6, go_lighter=False)
        primary_fg = (255, 255, 255) if contrast_ratio((255, 255, 255), primary) >= 4.5 else (18, 18, 22)
        code_fg = tune_for_contrast((hue + 0.08) % 1.0, min(0.72, sat), 0.34, bg, 4.6, go_lighter=False)
        link = tune_for_contrast((hue + 0.03) % 1.0, min(0.76, sat + 0.1), 0.38, bg, 4.6, go_lighter=False)
        comment = tune_for_contrast(hue, 0.18, 0.42, bg, 3.2, go_lighter=False)

        if style == "glass":
            sidebar_hex = rgba_to_hex(sidebar_base, sidebar_alpha)
            card_hex = rgba_to_hex(card_base, card_alpha)
            sidebar_strong = rgba_to_hex(sidebar_base, min(0.92, sidebar_alpha + 0.28))
            card_strong = rgba_to_hex(card_base, min(0.90, card_alpha + 0.28))
            border_hex = rgba_to_hex((255, 255, 255), min(0.90, border_alpha * 1.4))
            card_border_hex = rgba_to_hex((255, 255, 255), min(0.95, border_alpha * 1.8))
            border_strong = rgba_to_hex(hls_rgb(hue, 0.20, 0.18), min(0.55, border_alpha + 0.12))
            card_border_strong = rgba_to_hex((255, 255, 255), min(0.98, border_alpha * 2.0))
        else:
            sidebar_hex = rgb_to_hex(hls_rgb(hue, 0.94, min(sat * 0.22, 0.16)))
            card_hex = rgb_to_hex(card_base)
            sidebar_strong = sidebar_hex
            card_strong = card_hex
            border_hex = rgba_to_hex(hls_rgb(hue, 0.20, 0.18), 0.14)
            card_border_hex = rgba_to_hex(hls_rgb(hue, 0.20, 0.18), 0.18)
            border_strong = border_hex
            card_border_strong = card_border_hex
        glow_hex = rgba_to_hex(hls_rgb(hue, 0.58, min(0.82, sat)), 0.16)
    else:
        bg = hls_rgb(hue, 0.07, min(sat * 0.34, 0.22))
        fg = hls_rgb(hue, 0.96, min(sat * 0.10, 0.08))
        sidebar_base = hls_rgb(hue, 0.06, min(sat * 0.30, 0.20))
        card_base = hls_rgb(hue, 0.10, min(sat * 0.26, 0.18))
        primary = tune_for_contrast(hue, min(0.80, sat + 0.08), 0.65, bg, 4.7, go_lighter=True)
        primary_fg = (14, 15, 20) if contrast_ratio((14, 15, 20), primary) >= 4.5 else (252, 252, 255)
        code_fg = tune_for_contrast((hue + 0.09) % 1.0, min(0.74, sat), 0.75, bg, 4.7, go_lighter=True)
        link = tune_for_contrast((hue + 0.03) % 1.0, min(0.80, sat + 0.1), 0.72, bg, 4.7, go_lighter=True)
        comment = tune_for_contrast(hue, 0.18, 0.64, bg, 3.4, go_lighter=True)

        if style == "glass":
            sidebar_hex = rgba_to_hex(sidebar_base, sidebar_alpha)
            card_hex = rgba_to_hex(card_base, card_alpha)
            sidebar_strong = rgba_to_hex(sidebar_base, min(0.92, sidebar_alpha + 0.28))
            card_strong = rgba_to_hex(card_base, min(0.90, card_alpha + 0.28))
            border_hex = rgba_to_hex((255, 255, 255), min(0.80, border_alpha * 0.75))
            card_border_hex = rgba_to_hex((255, 255, 255), min(0.88, border_alpha * 1.15))
            border_strong = rgba_to_hex((255, 255, 255), min(0.88, border_alpha + 0.12))
            card_border_strong = rgba_to_hex((255, 255, 255), min(0.95, border_alpha * 1.45))
        else:
            sidebar_hex = rgb_to_hex(sidebar_base)
            card_hex = rgb_to_hex(card_base)
            sidebar_strong = sidebar_hex
            card_strong = card_hex
            border_hex = rgba_to_hex(hls_rgb(hue, 0.80, 0.20), 0.12)
            card_border_hex = rgba_to_hex(hls_rgb(hue, 0.80, 0.22), 0.16)
            border_strong = border_hex
            card_border_strong = card_border_hex
        glow_hex = rgba_to_hex(hls_rgb(hue, 0.56, min(0.86, sat + 0.1)), 0.20)

    wallpapers: dict[str, Any] = {}
    if surfaces in ("home", "both"):
        wallpapers["home"] = {
            "src": asset_rel,
            "rendering": "auto",
            "opacity": round(home_opacity, 2),
        }
    if surfaces in ("chat", "both"):
        wallpapers["chat"] = {
            "src": asset_rel,
            "rendering": "auto",
            "opacity": round(chat_opacity, 2),
        }
        if style == "glass" and column_svg_rel:
            wallpapers["chatColumn"] = {
                "src": column_svg_rel,
                "rendering": "auto",
                "opacity": 1,
            }

    return {
        "id": theme_id,
        "label": label,
        "mode": mode,
        "seeds": {
            "background": rgb_to_hex(bg),
            "foreground": rgb_to_hex(fg),
            "primary": rgb_to_hex(primary),
            "primaryForeground": rgb_to_hex(primary_fg),
            "codeForeground": rgb_to_hex(code_fg),
            "sidebar": sidebar_hex,
            "card": card_hex,
            "homeGlow": glow_hex,
            "border": border_hex,
            "cardBorder": card_border_hex,
            "sidebarStrong": sidebar_strong,
            "cardStrong": card_strong,
            "borderStrong": border_strong,
            "cardBorderStrong": card_border_strong,
            "link": rgb_to_hex(link),
        },
        "syntax": {
            "comment": rgb_to_hex(comment),
            "keyword": rgb_to_hex(primary),
            "function": rgb_to_hex(link),
            "string": rgb_to_hex(code_fg),
        },
        "wallpapers": wallpapers,
    }


def render_theme_entry(
    item_id: str,
    meta: dict[str, Any],
    cfg: dict[str, Any],
    id_prefix: str | None = None,
    label_override: str | None = None,
) -> None:
    """Write theme JSON(s) and glass column SVG(s) for a single indexed wallpaper."""
    THEMES_DIR.mkdir(parents=True, exist_ok=True)
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    hue = float(meta["hue"])
    sat = float(meta["sat"])
    label = label_override or str(meta["label"])
    asset_rel = str(meta["asset_rel"])
    surfaces = str(cfg.get("surfaces") or meta.get("surfaces") or "both")
    modes = list(meta.get("modes", ["dark", "light"]))
    style = str(cfg.get("style", "glass"))
    palette = str(cfg.get("palette", "sakura"))
    column_alpha = float(cfg.get("column_alpha", 0.16))
    border_alpha = float(cfg.get("border_alpha", 0.26))
    svg_key = id_prefix or item_id

    for m in modes:
        base_id = id_prefix or f"we-{item_id}"
        tid = base_id if m == "dark" else f"{base_id}-light"
        col_svg = (
            ensure_glass_column_svg(svg_key, m, hue, sat, column_alpha, border_alpha, palette=palette)
            if style == "glass"
            else None
        )
        theme_obj = build_theme_json(
            theme_id=tid,
            label=label,
            mode=m,
            asset_rel=asset_rel,
            hue=hue,
            sat=sat,
            surfaces=surfaces,
            cfg=cfg,
            column_svg_rel=col_svg,
        )
        (THEMES_DIR / f"{tid}.json").write_text(
            json.dumps(theme_obj, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )


def render_active_theme(cfg: dict[str, Any], index: dict[str, Any] | None = None) -> str:
    """Render the dedicated live-switchable `WE · 实时壁纸（调节器切换）` preset."""
    idx = index if index is not None else load_themes_index()
    if not idx:
        return ""
    active_id = str(cfg.get("active_id", "")).strip()
    if active_id not in idx:
        active_id = next(iter(idx.keys()))
        cfg["active_id"] = active_id
    meta = idx[active_id]
    asset_path = PLUGIN_DIR / str(meta.get("asset_rel", ""))
    if not asset_path.is_file():
        return ""
    render_theme_entry(
        active_id,
        meta,
        cfg,
        id_prefix="we-active",
        label_override="WE · 实时壁纸（调节器切换）",
    )
    return active_id


def rerender_all_themes(cfg: dict[str, Any]) -> int:
    """Re-apply glass opacity (and active wallpaper when follow_active is on) to every theme."""
    index = load_themes_index()
    if not index:
        return 0
    active_id = str(cfg.get("active_id", "")).strip()
    if active_id not in index:
        active_id = next(iter(index.keys()))
        cfg["active_id"] = active_id
    follow_active = bool(cfg.get("follow_active", True))
    active_meta = index.get(active_id)

    count = 0
    for item_id, meta in index.items():
        render_meta = meta
        if follow_active and active_meta is not None:
            # Keep each preset's id/label, but point its wallpaper & palette seed to the currently selected active wallpaper
            render_meta = dict(meta)
            render_meta["asset_rel"] = active_meta["asset_rel"]
            render_meta["hue"] = active_meta["hue"]
            render_meta["sat"] = active_meta["sat"]
        asset_path = PLUGIN_DIR / str(render_meta.get("asset_rel", ""))
        if not asset_path.is_file():
            continue
        render_theme_entry(item_id, render_meta, cfg)
        count += 1
    if count > 0:
        render_active_theme(cfg, index)
    return count


def sync_single_workshop_item(
    item: dict[str, Any],
    cfg: dict[str, Any],
    mode: str = "both",
    max_dim: int = 3840,
    animated: bool = False,
    duration: float = 4.0,
    fps: int = 12,
    max_width: int = 1024,
) -> tuple[bool, dict[str, Any] | None, str]:
    """Extract, compress, and register one Steam Workshop item into the plugin."""
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    THEMES_DIR.mkdir(parents=True, exist_ok=True)

    item_id = item["id"]
    asset_name = f"we-{item_id}.webp"
    asset_path = ASSETS_DIR / asset_name
    asset_rel = f"assets/{asset_name}"

    ok = False
    src_desc = "none"
    file_path: Path | None = item.get("file")
    preview_path: Path | None = item.get("preview")
    pkg_path: Path | None = item.get("pkg")
    ffmpeg_exe = get_ffmpeg_exe()

    if not animated and pkg_path is not None:
        hd_img, desc = extract_hd_from_scene_pkg(pkg_path)
        if hd_img is not None:
            w, h = save_hd_webp(hd_img, asset_path, max_dim=max_dim)
            ok = asset_path.is_file() and asset_path.stat().st_size <= MAX_BYTES
            src_desc = f"{desc} -> {w}x{h}"

    if not ok and item["type"] == "video" and file_path and file_path.suffix.lower() in VIDEO_EXTS and ffmpeg_exe:
        ok, src_desc = convert_video_to_webp(
            ffmpeg_exe,
            file_path,
            asset_path,
            animated=animated,
            duration=duration,
            fps=fps,
            max_width=max_width,
        )

    if not ok and file_path and file_path.suffix.lower() in IMAGE_EXTS:
        w, h = compress_static_image(file_path, asset_path, max_dim=max_dim)
        ok = asset_path.is_file() and asset_path.stat().st_size <= MAX_BYTES
        src_desc = f"image -> {w}x{h}"

    if not ok and preview_path:
        w, h = compress_static_image(preview_path, asset_path, max_dim=max_dim)
        ok = asset_path.is_file() and asset_path.stat().st_size <= MAX_BYTES
        src_desc = f"preview -> {w}x{h}"

    if not ok or not asset_path.is_file():
        return False, None, "could not extract/compress media"

    with Image.open(asset_path) as im_check:
        img_w, img_h = im_check.size

    hue, sat, avg_lum = extract_accent_hue(asset_path)
    label = sanitize_label(item["title"], item_id)
    modes = ["dark", "light"] if mode == "both" else [mode]
    meta = {
        "id": item_id,
        "label": label,
        "hue": round(hue, 5),
        "sat": round(sat, 5),
        "width": img_w,
        "height": img_h,
        "asset_rel": asset_rel,
        "surfaces": str(cfg.get("surfaces", "both")),
        "modes": modes,
    }

    index = load_themes_index()
    index[item_id] = meta
    render_theme_entry(item_id, meta, cfg)
    save_themes_index(index)
    return True, meta, f"lum={avg_lum:.2f} | {src_desc}"


def remove_synced_wallpaper(item_id: str, cfg: dict[str, Any]) -> bool:
    """Remove a synced wallpaper from themes/assets/index."""
    index = load_themes_index()
    if item_id not in index:
        return False
    index.pop(item_id, None)
    for p in (
        THEMES_DIR / f"we-{item_id}.json",
        THEMES_DIR / f"we-{item_id}-light.json",
        ASSETS_DIR / f"we-{item_id}.webp",
        ASSETS_DIR / f"we-{item_id}-glass-dark.svg",
        ASSETS_DIR / f"we-{item_id}-glass-light.svg",
    ):
        p.unlink(missing_ok=True)
    save_themes_index(index)
    if str(cfg.get("active_id", "")) == item_id:
        cfg["active_id"] = next(iter(index.keys()), "")
        save_glass_settings(cfg)
    if index:
        render_active_theme(cfg, index)
    return True


def sanitize_label(title: str, item_id: str) -> str:
    clean = re.sub(r"\s+", " ", title).strip()
    if len(clean) > 36:
        clean = clean[:35].rstrip() + "…"
    label = f"WE · {clean}"
    if label.lower() in RESERVED_LABELS:
        label = f"WE · {clean} ({item_id})"
    return label


def main() -> int:
    saved_cfg = load_glass_settings()

    parser = argparse.ArgumentParser(description="Sync Steam Wallpaper Engine items into Antigravity HD glass themes.")
    parser.add_argument("--workshop-dir", type=Path, default=None, help="Path to steamapps/workshop/content/431960")
    parser.add_argument("--list", action="store_true", help="List available Workshop items without syncing")
    parser.add_argument("--ids", type=str, default="", help="Comma-separated Workshop IDs to sync")
    parser.add_argument("--search", type=str, default="", help="Filter items by title substring")
    parser.add_argument("--type", choices=["all", "video", "scene", "web"], default="all", help="Filter by workshop type")
    parser.add_argument("--limit", type=int, default=6, help="Max items to sync when --ids is not set (up to 32)")
    parser.add_argument("--animated", action="store_true", help="Export animated WebP instead of HD static WebP")
    parser.add_argument("--duration", type=float, default=4.0, help="Animated WebP loop duration in seconds for videos")
    parser.add_argument("--fps", type=int, default=12, help="Target FPS for animated WebP")
    parser.add_argument("--max-width", type=int, default=1024, help="Max width for animated WebP")
    parser.add_argument("--max-dim", type=int, default=3840, help="Max dimension for HD static WebP (default 3840 / 4K)")
    parser.add_argument("--mode", choices=["dark", "light", "both"], default="both", help="Theme mode (default both)")
    parser.add_argument("--style", choices=["glass", "solid"], default=saved_cfg["style"], help="UI surface style")
    parser.add_argument("--palette", choices=["sakura", "auto"], default=saved_cfg.get("palette", "sakura"), help="UI chrome palette")
    parser.add_argument("--column-alpha", type=float, default=None, help="Chat reading-column glass opacity (0-0.9)")
    parser.add_argument("--card-alpha", type=float, default=None, help="Composer & bubble glass opacity (0-0.9)")
    parser.add_argument("--sidebar-alpha", type=float, default=None, help="Left workspace sidebar opacity (0-0.9)")
    parser.add_argument("--border-alpha", type=float, default=None, help="Glass rim highlight opacity (0-0.8)")
    parser.add_argument("--surfaces", choices=["home", "chat", "both"], default="both", help="Where to show wallpaper")
    parser.add_argument("--home-opacity", type=float, default=None, help="Home wallpaper opacity (0.05-1.0]")
    parser.add_argument("--chat-opacity", type=float, default=None, help="Chat wallpaper opacity (0.05-1.0]")
    parser.add_argument("--clean", action="store_true", help="Remove existing we-* themes/assets before syncing")
    args = parser.parse_args()

    cfg = dict(saved_cfg)
    cfg["style"] = args.style
    cfg["palette"] = args.palette
    if args.column_alpha is not None:
        cfg["column_alpha"] = args.column_alpha
    if args.card_alpha is not None:
        cfg["card_alpha"] = args.card_alpha
    if args.sidebar_alpha is not None:
        cfg["sidebar_alpha"] = args.sidebar_alpha
    if args.border_alpha is not None:
        cfg["border_alpha"] = args.border_alpha
    if args.home_opacity is not None:
        cfg["home_opacity"] = args.home_opacity
    if args.chat_opacity is not None:
        cfg["chat_opacity"] = args.chat_opacity

    workshop_dir = args.workshop_dir or find_workshop_dir()
    if not workshop_dir or not workshop_dir.is_dir():
        print("ERROR: Could not locate Steam Wallpaper Engine workshop directory (431960).", file=sys.stderr)
        print("Pass --workshop-dir <path> explicitly.", file=sys.stderr)
        return 1

    items = scan_workshop(workshop_dir)
    if args.type != "all":
        items = [it for it in items if it["type"] == args.type]
    if args.search:
        q = args.search.lower()
        items = [it for it in items if q in it["title"].lower() or q in it["id"]]

    if args.list:
        print(f"Workshop: {workshop_dir} ({len(items)} matched)")
        for it in items:
            prev_name = it["preview"].name if it["preview"] else "-"
            pkg_mark = "scene.pkg" if it["pkg"] else (it["file"].name if it["file"] else "-")
            print(f"{it['id']} | {it['type']:6s} | prev={prev_name:12s} | src={pkg_mark:24s} | {it['title']}")
        return 0

    if args.ids:
        wanted = [x.strip() for x in args.ids.split(",") if x.strip()]
        by_id = {it["id"]: it for it in items}
        selected = [by_id[i] for i in wanted if i in by_id]
        missing = [i for i in wanted if i not in by_id]
        if missing:
            print(f"WARN: Workshop IDs not found: {', '.join(missing)}", file=sys.stderr)
    else:
        max_slots = MAX_THEMES_PER_PLUGIN // (2 if args.mode == "both" else 1)
        selected = items[: min(args.limit, max_slots)]

    if not selected:
        print("No matching Workshop items to sync.")
        return 0

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    THEMES_DIR.mkdir(parents=True, exist_ok=True)

    index = {} if args.clean else load_themes_index()
    if args.clean:
        for p in THEMES_DIR.glob("we-*.json"):
            p.unlink(missing_ok=True)
        for p in ASSETS_DIR.glob("we-*.webp"):
            p.unlink(missing_ok=True)
        for p in ASSETS_DIR.glob("we-*.svg"):
            p.unlink(missing_ok=True)

    save_glass_settings(cfg)

    ffmpeg_exe = get_ffmpeg_exe()
    animated = bool(args.animated)

    synced = 0
    for it in selected:
        item_id = it["id"]
        asset_name = f"we-{item_id}.webp"
        asset_path = ASSETS_DIR / asset_name
        asset_rel = f"assets/{asset_name}"

        ok = False
        src_desc = "none"

        file_path: Path | None = it["file"]
        preview_path: Path | None = it["preview"]
        pkg_path: Path | None = it["pkg"]

        if not animated and pkg_path is not None:
            hd_img, desc = extract_hd_from_scene_pkg(pkg_path)
            if hd_img is not None:
                w, h = save_hd_webp(hd_img, asset_path, max_dim=args.max_dim)
                ok = asset_path.is_file() and asset_path.stat().st_size <= MAX_BYTES
                src_desc = f"{desc} -> {w}x{h}"

        if not ok and it["type"] == "video" and file_path and file_path.suffix.lower() in VIDEO_EXTS and ffmpeg_exe:
            ok, src_desc = convert_video_to_webp(
                ffmpeg_exe,
                file_path,
                asset_path,
                animated=animated,
                duration=args.duration,
                fps=args.fps,
                max_width=args.max_width,
            )

        if not ok and file_path and file_path.suffix.lower() in IMAGE_EXTS:
            w, h = compress_static_image(file_path, asset_path, max_dim=args.max_dim)
            ok = asset_path.is_file() and asset_path.stat().st_size <= MAX_BYTES
            src_desc = f"image -> {w}x{h}"

        if not ok and preview_path:
            w, h = compress_static_image(preview_path, asset_path, max_dim=args.max_dim)
            ok = asset_path.is_file() and asset_path.stat().st_size <= MAX_BYTES
            src_desc = f"preview -> {w}x{h}"

        if not ok or not asset_path.is_file():
            print(f"SKIP {item_id} ({it['title']}): could not extract/compress media")
            continue

        hue, sat, avg_lum = extract_accent_hue(asset_path)
        label = sanitize_label(it["title"], item_id)
        modes = ["dark", "light"] if args.mode == "both" else [args.mode]

        meta = {
            "id": item_id,
            "label": label,
            "hue": round(hue, 5),
            "sat": round(sat, 5),
            "asset_rel": asset_rel,
            "surfaces": args.surfaces,
            "modes": modes,
        }
        index[item_id] = meta
        render_theme_entry(item_id, meta, cfg)

        size_kb = asset_path.stat().st_size / 1024.0
        print(f"OK   {item_id} | {size_kb:7.1f} KiB | lum={avg_lum:.2f} | {src_desc} | {label}")
        synced += 1

    save_themes_index(index)
    print(f"\nSynced {synced} wallpaper(s) into {PLUGIN_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
