#!/usr/bin/env python3
"""Universal JSON-driven Life K-Line (人生K线) 9:16 vertical video renderer.

Requires: Python 3.8+, Pillow, NumPy, FFmpeg (SciPy optional; falls back to pure NumPy).
"""

import argparse
import base64


def resolve_audio_path(audio_path):
    """Return (usable_audio_path, temp_path_to_cleanup). Supports raw audio or Base64 .txt/.b64."""
    if not audio_path or not os.path.isfile(audio_path):
        return None, None
    if audio_path.lower().endswith((".txt", ".b64")):
        with open(audio_path, "r", encoding="utf-8") as f:
            raw_bytes = base64.b64decode("".join(f.read().split()))
        tf = tempfile.NamedTemporaryFile(suffix=".aac", delete=False)
        tf.write(raw_bytes)
        tf.close()
        return tf.name, tf.name
    return audio_path, None

import json
import math
import os
import shutil
import subprocess
import tempfile
import wave
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

try:
    from scipy.signal import butter, filtfilt
    HAS_SCIPY = True
except ImportError:
    HAS_SCIPY = False

W, H = 720, 1280          # logical layout space: every drawing coordinate lives here
SCALE = 1.0               # output supersample factor (1.5 -> 1080x1920)
WP, HP = W, H             # physical pixel size of the rendered frames


def set_scale(scale):
    """Render the same 720x1280 layout at scale x resolution (1.5 -> 1080x1920)."""
    global SCALE, WP, HP
    SCALE = max(1.0, float(scale))
    WP, HP = int(round(W * SCALE)), int(round(H * SCALE))


class ScaledDraw:
    """ImageDraw proxy: accepts logical 720x1280 coordinates, draws at SCALE."""

    def __init__(self, image, mode="RGBA", scale=1.0):
        self._d = ImageDraw.Draw(image) if mode is None else ImageDraw.Draw(image, mode)
        self.s = scale

    def _pt(self, xy):
        s = self.s
        if isinstance(xy, (list, tuple)):
            if xy and isinstance(xy[0], (list, tuple)):
                return [(p[0] * s, p[1] * s) for p in xy]
            return [v * s for v in xy]
        return xy

    def _w(self, kw):
        if kw.get("width"):
            kw["width"] = max(1, int(round(kw["width"] * self.s)))
        return kw

    def text(self, xy, text, **kw):
        return self._d.text(self._pt(xy), text, **kw)

    def textbbox(self, xy, *a, **kw):
        b = self._d.textbbox(self._pt(xy), *a, **kw)
        return tuple(v / self.s for v in b) if self.s != 1.0 else b

    def line(self, xy, **kw):
        return self._d.line(self._pt(xy), **self._w(kw))

    def ellipse(self, xy, **kw):
        return self._d.ellipse(self._pt(xy), **self._w(kw))

    def rectangle(self, xy, **kw):
        return self._d.rectangle(self._pt(xy), **self._w(kw))

    def rounded_rectangle(self, xy, radius=0, **kw):
        return self._d.rounded_rectangle(self._pt(xy), radius * self.s, **self._w(kw))


def fmt_yr(y):
    y = int(y)
    return f"前{abs(y)}" if y < 0 else str(y)

def years_span(y_start, y_end):
    # Account for no year 0 between BCE (<0) and CE (>0)
    if y_start < 0 and y_end > 0:
        return y_end - y_start - 1
    return y_end - y_start

FPS = 30
DURATION = 116.10

BG_PALETTE = {
    "neutral": np.array([247.0, 242.0, 237.0], dtype=np.float32),
    "warm":    np.array([249.0, 242.0, 238.0], dtype=np.float32),
    "mint":    np.array([241.0, 246.0, 240.0], dtype=np.float32),
    "gold":    np.array([246.0, 240.0, 228.0], dtype=np.float32),
}

COLORS = {
    "ink":          (26, 24, 22),
    "ink_sub":      (118, 110, 100),
    "ink_light":    (172, 164, 152),
    "rule":         (228, 222, 212),
    "gold":         (196, 140, 44),
    "gold_bright":  (232, 178, 62),
    "red":          (206, 56, 42),
    "red_soft":     (222, 126, 116),
    "green":        (34, 146, 98),
    "green_soft":   (108, 178, 146),
}

# ---- Per-config theme state (populated by apply_theme from cfg["theme"]) ----
THEME = {"label": "人生 K 线", "bg_image": None, "bg_mask": None}


def _rgb(v):
    return tuple(int(round(float(x))) for x in v)


def apply_theme(cfg, base_dir="."):
    """Recolor the palette and load optional background art declared in cfg["theme"].

    Supported keys:
      colors   - overrides for any COLORS entry (ink, ink_sub, ink_light, rule,
                 gold, gold_bright, red, red_soft, green, green_soft)
      bg       - overrides for any BG_PALETTE mood (neutral, warm, mint, gold)
      label    - top-left brand text (default "人生 K 线")
      bg_image - path (absolute, or relative to the config file) to 9:16 art
      bg_alpha - strength of the art layer, default 0.34
    """
    th = cfg.get("theme") or {}
    for key, val in (th.get("colors") or {}).items():
        if key in COLORS:
            COLORS[key] = _rgb(val)
    for key, val in (th.get("bg") or {}).items():
        if key in BG_PALETTE:
            BG_PALETTE[key] = np.array([float(x) for x in val], dtype=np.float32)
    THEME["label"] = th.get("label", "人生 K 线")
    THEME["bg_image"] = None
    THEME["bg_mask"] = None

    path = th.get("bg_image")
    if not path:
        return
    p = path if os.path.isabs(path) else os.path.join(base_dir, path)
    if not os.path.isfile(p):
        print(f"[theme] background art not found, skipping: {p}")
        return
    alpha = float(th.get("bg_alpha", 0.34))
    art = np.asarray(Image.open(p).convert("RGB").resize((WP, HP), Image.Resampling.LANCZOS),
                     dtype=np.float32)
    # Keep the chart band legible: full art strength top/bottom, washed out behind candles.
    yy = np.linspace(0.0, 1.0, HP, dtype=np.float32)[:, None]
    edge = np.clip(np.abs(yy - 0.55) / 0.26, 0.0, 1.0)
    prof = 0.38 + 0.62 * edge
    # Protect the volume band and timeline slider from busy art.
    prof = prof * (1.0 - 0.34 * np.clip((yy - 0.70) / 0.10, 0.0, 1.0))
    prof = prof * (1.0 - 0.22 * np.clip((yy - 0.90) / 0.08, 0.0, 1.0))
    THEME["bg_image"] = art
    THEME["bg_mask"] = (alpha * prof)[:, :, None].astype(np.float32)


def find_font(candidates, fc_query=None):
    for p in candidates:
        if p and os.path.isfile(p):
            return p
    if fc_query and shutil.which("fc-list"):
        try:
            out = subprocess.check_output(
                ["fc-list", f":lang=zh:{fc_query}", "file"],
                text=True, stderr=subprocess.DEVNULL
            )
            for line in out.splitlines():
                fp = line.split(":")[0].strip()
                if fp and os.path.isfile(fp):
                    return fp
        except Exception:
            pass
    if shutil.which("fc-list"):
        try:
            out = subprocess.check_output(
                ["fc-list", ":lang=zh", "file"],
                text=True, stderr=subprocess.DEVNULL
            )
            for line in out.splitlines():
                fp = line.split(":")[0].strip()
                if fp and os.path.isfile(fp):
                    return fp
        except Exception:
            pass
    raise FileNotFoundError(
        "No Chinese (CJK) font found on this system. Install Noto CJK fonts "
        "or pass --font-serif and --font-sans explicitly."
    )


def load_fonts(serif_bold=None, serif_reg=None, sans_bold=None, scale=1.0):
    sb = find_font([
        serif_bold,
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc",
        "/usr/share/fonts/noto-cjk/NotoSerifCJK-Bold.ttc",
        "/System/Library/Fonts/Songti.ttc",
        "/System/Library/Fonts/Supplemental/Songti.ttc",
        "C:/Windows/Fonts/simsun.ttc",
        "C:/Windows/Fonts/stsong.ttf",
    ], fc_query="style=Bold")
    sr = find_font([
        serif_reg,
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
        "/usr/share/fonts/noto-cjk/NotoSerifCJK-Regular.ttc",
        "/System/Library/Fonts/Songti.ttc",
        "/System/Library/Fonts/Supplemental/Songti.ttc",
        "C:/Windows/Fonts/simsun.ttc",
        sb,
    ], fc_query="style=Regular")
    nsb = find_font([
        sans_bold,
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "C:/Windows/Fonts/msyhbd.ttc",
        "C:/Windows/Fonts/msyh.ttc",
        sb,
    ], fc_query="style=Bold")
    return {
        "top_l":     ImageFont.truetype(sb, int(round(21 * scale))),
        "top_r":     ImageFont.truetype(sr, int(round(16 * scale))),
        "head":      ImageFont.truetype(sb, int(round(50 * scale))),
        "name":      ImageFont.truetype(sb, int(round(38 * scale))),
        "title_sub": ImageFont.truetype(sr, int(round(18 * scale))),
        "price":     ImageFont.truetype(sr, int(round(62 * scale))),
        "pill":      ImageFont.truetype(nsb, int(round(17 * scale))),
        "sub":       ImageFont.truetype(sr, int(round(15 * scale))),
        "year_r":    ImageFont.truetype(sr, int(round(20 * scale))),
        "note_r":    ImageFont.truetype(sr, int(round(15 * scale))),
        "axis":      ImageFont.truetype(sr, int(round(14 * scale))),
        "pin":       ImageFont.truetype(sr, int(round(16 * scale))),
        "peak_pin":  ImageFont.truetype(sr, int(round(16 * scale))),
        "price_tag": ImageFont.truetype(nsb, int(round(16 * scale))),
        "stamp":     ImageFont.truetype(sb, int(round(34 * scale))),
        "quote_src": ImageFont.truetype(sr, int(round(19 * scale))),
        "end_name":  ImageFont.truetype(sb, int(round(82 * scale))),
        "end_years": ImageFont.truetype(sr, int(round(28 * scale))),
        "end_meta":  ImageFont.truetype(sr, int(round(14 * scale))),
        "cover_name":  ImageFont.truetype(sb, int(round(112 * scale))),
        "cover_hook":  ImageFont.truetype(sb, int(round(50 * scale))),
        "cover_tag":   ImageFont.truetype(sr, int(round(17 * scale))),
        "cover_meta":  ImageFont.truetype(sr, int(round(15 * scale))),
        "cover_kick":  ImageFont.truetype(sr, int(round(18 * scale))),
        "cover_sign":  ImageFont.truetype(sb, int(round(26 * scale))),
        "cover_sub":   ImageFont.truetype(sr, int(round(24 * scale))),
    }


def extract_onsets(audio_path):
    if not audio_path or not os.path.isfile(audio_path):
        return None, 200
    tmp_wav = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp_wav.close()
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", audio_path, "-ac", "1", "-ar", "22050", tmp_wav.name],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        with wave.open(tmp_wav.name, "rb") as wf:
            sr = wf.getframerate()
            raw = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    finally:
        if os.path.exists(tmp_wav.name):
            os.remove(tmp_wav.name)

    env_sr = 200
    hop = max(1, sr // env_sr)
    n_env = len(raw) // hop
    if HAS_SCIPY:
        b_low, a_low = butter(2, [35 / (sr / 2), 180 / (sr / 2)], btype="band")
        low_sig = filtfilt(b_low, a_low, raw)
        b_mid, a_mid = butter(2, [220 / (sr / 2), 3600 / (sr / 2)], btype="band")
        mid_sig = filtfilt(b_mid, a_mid, raw)
        e_low = np.array([np.sqrt(np.mean(low_sig[i*hop:(i+1)*hop]**2)) for i in range(n_env)], dtype=np.float32)
        e_mid = np.array([np.sqrt(np.mean(mid_sig[i*hop:(i+1)*hop]**2)) for i in range(n_env)], dtype=np.float32)
        onset = np.maximum(0.0, np.diff(e_low, prepend=e_low[0])) * 1.6 + np.maximum(0.0, np.diff(e_mid, prepend=e_mid[0])) * 0.8
    else:
        rms = np.array([np.sqrt(np.mean(raw[i*hop:(i+1)*hop]**2)) for i in range(n_env)], dtype=np.float32)
        onset = np.maximum(0.0, np.diff(rms, prepend=rms[0])) * 2.0
    return onset, env_sr


def snap_to_onset(t_val, onset, env_sr, win=0.065):
    if onset is None:
        return t_val
    c = int(round(t_val * env_sr))
    w = int(win * env_sr)
    i0, i1 = max(0, c - w), min(len(onset), c + w + 1)
    if i1 > i0 and np.max(onset[i0:i1]) > 0:
        return (i0 + int(np.argmax(onset[i0:i1]))) / env_sr
    return t_val


def ease_out_expo(x):
    x = max(0.0, min(1.0, x))
    return 1.0 if x >= 1.0 else 1.0 - (2.0 ** (-10.0 * x))


def ease_out_cubic(x):
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def ease_in_out_cubic(x):
    x = max(0.0, min(1.0, x))
    return 4*x*x*x if x < 0.5 else 1 - ((-2*x + 2)**3) / 2


def ease_out_back(x):
    x = max(0.0, min(1.0, x))
    c1 = 1.70158
    c3 = c1 + 1
    return 1 + c3 * ((x - 1) ** 3) + c1 * ((x - 1) ** 2)


def draw_soft_radial_glow(buf, cx, cy, radius, color, strength=0.35, scale=1.0):
    cx, cy, radius = cx * scale, cy * scale, radius * scale
    BH, BW = buf.shape[0], buf.shape[1]
    x0, x1 = max(0, int(cx - radius)), min(BW, int(cx + radius + 1))
    y0, y1 = max(0, int(cy - radius)), min(BH, int(cy + radius + 1))
    if x1 <= x0 or y1 <= y0:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    d2 = ((xx - cx) ** 2 + (yy - cy) ** 2) / (radius * radius)
    g = np.exp(-d2 * 4.2) * strength
    col = np.array(color, dtype=np.float32)[None, None, :]
    buf[y0:y1, x0:x1] = buf[y0:y1, x0:x1] * (1.0 - g[:, :, None]) + col * g[:, :, None]


def draw_blurred_headline(pil_img, lines, alpha, blur_r, font, scale=1.0):
    if alpha <= 0.02:
        return
    layer = Image.new("RGBA", (int(round(W * scale)), int(round(210 * scale))), (0, 0, 0, 0))
    d = ScaledDraw(layer, None, scale)
    a_int = int(255 * max(0.0, min(1.0, alpha)))
    yc = 18
    for line_segs in lines:
        xc = 48
        for seg_txt, col_key in line_segs:
            seg_col = COLORS.get(col_key, COLORS["ink"])
            d.text((xc, yc), seg_txt, font=font, fill=(*seg_col, a_int))
            sb = d.textbbox((0, 0), seg_txt, font=font)
            xc += (sb[2] - sb[0])
        yc += 68
    if blur_r > 0.3:
        layer = layer.filter(ImageFilter.GaussianBlur(radius=blur_r * scale))
    pil_img.alpha_composite(layer, (0, int(round(142 * scale))))



def make_cover_layer(cfg, fonts, closes, W, H):
    """封面层：整层不透明（自带背景合成），下半为纸面，承载标题 / 钩子 / 标签。"""
    cover = cfg.get("cover") or {}
    meta = cfg["meta"]
    paper = BG_PALETTE["neutral"]
    yy = np.arange(HP, dtype=np.float32) / SCALE

    base = np.ones((HP, WP, 3), dtype=np.float32) * np.array(paper, dtype=np.float32)[None, None, :]
    if THEME["bg_image"] is not None:
        m = np.clip(THEME["bg_mask"] * 1.62 + 0.05, 0.0, 1.0)
        base = base * (1.0 - m) + THEME["bg_image"] * m

    # 顶部纸带（压住品牌行）
    band = np.where(yy < 92.0, 0.88, np.clip(0.88 * (1.0 - (yy - 92.0) / 26.0), 0.0, 0.88))
    # 下半纸面
    panel = np.clip((yy - 596.0) / 30.0, 0.0, 1.0) * 0.99
    a_over = np.maximum(band, panel)[:, None, None]
    base = base * (1.0 - a_over) + np.array(paper, dtype=np.float32)[None, None, :] * a_over

    arr = np.zeros((HP, WP, 4), dtype=np.uint8)
    arr[..., :3] = np.clip(base, 0, 255).astype(np.uint8)
    arr[..., 3] = 255
    layer = Image.fromarray(arr, mode="RGBA")
    d = ScaledDraw(layer, "RGBA", SCALE)
    M = 56

    # 顶栏品牌
    lab = THEME["label"]
    d.text((48, 46), lab, font=fonts["top_l"], fill=(*COLORS["ink"], 240))
    lb = d.textbbox((0, 0), lab, font=fonts["top_l"])
    d.ellipse([48 + (lb[2] - lb[0]) + 9, 55, 48 + (lb[2] - lb[0]) + 15, 61], fill=(*COLORS["red"], 240))
    rb = d.textbbox((0, 0), meta["code_tag"], font=fonts["top_r"])
    d.text((W - 48 - (rb[2] - rb[0]), 49), meta["code_tag"], font=fonts["top_r"], fill=(*COLORS["ink_light"], 240))

    # 人生曲线剪影（画面区）
    x0, x1, y0, y1 = 66, W - 66, 168, 508
    n = len(closes)
    lo, hi = min(closes), max(closes)
    span = max(1.0, hi - lo)
    pts = [(x0 + (k / (n - 1)) * (x1 - x0), y1 - ((c - lo) / span) * (y1 - y0)) for k, c in enumerate(closes)]
    d.line(pts, fill=(*COLORS["ink"], 168), width=2)
    ex, ey = pts[-1]
    d.ellipse([ex - 22, ey - 22, ex + 22, ey + 22], fill=(246, 206, 102, 90))
    d.ellipse([ex - 6, ey - 6, ex + 6, ey + 6], fill=(255, 250, 232, 255), outline=(*COLORS["gold_bright"], 255), width=2)
    eb = d.textbbox((0, 0), fmt_yr(int(meta["death_year"])), font=fonts["axis"])
    d.text((ex - (eb[2] - eb[0]) / 2, ey + 16), fmt_yr(int(meta["death_year"])), font=fonts["axis"], fill=(*COLORS["ink_sub"], 220))
    d.text((pts[0][0] - 4, pts[0][1] + 14), fmt_yr(int(meta["birth_year"])), font=fonts["axis"], fill=(*COLORS["ink_sub"], 200))

    # 纸面：生卒 / 姓名 / 号 / 钩子 / 标签 / 提示
    d.text((M, 636), f"{fmt_yr(int(meta['birth_year']))} — {fmt_yr(int(meta['death_year']))}",
           font=fonts["cover_meta"], fill=(*COLORS["ink_sub"], 240))
    d.text((M, 676), meta["name_spaced"], font=fonts["cover_name"], fill=(*COLORS["ink"], 255))
    d.text((M + 4, 838), meta["subtitle"], font=fonts["cover_sub"], fill=(*COLORS["ink_sub"], 235))
    d.line([(M, 892), (W - M, 892)], fill=(*COLORS["ink"], 48), width=1)

    for i, runs in enumerate(cover.get("hook", [])):
        x = M
        for txt, col in runs:
            d.text((x, 930 + i * 78), txt, font=fonts["cover_hook"], fill=(*COLORS[col], 255))
            tb = d.textbbox((0, 0), txt, font=fonts["cover_hook"])
            x += tb[2] - tb[0]

    tx, ty = M, 1104
    for tag in cover.get("tags", []):
        tb = d.textbbox((0, 0), tag, font=fonts["cover_tag"])
        w = (tb[2] - tb[0]) + 30
        if tx + w > W - M:
            break
        d.rounded_rectangle([tx, ty, tx + w, ty + 40], radius=20, outline=(*COLORS["ink"], 62), width=1)
        d.text((tx + 15, ty + 8), tag, font=fonts["cover_tag"], fill=(*COLORS["ink_sub"], 245))
        tx += w + 10

    kick = cover.get("kicker", "116 秒 · 看完他的一生")
    d.text((M, 1192), kick, font=fonts["cover_kick"], fill=(*COLORS["ink"], 235))
    kb = d.textbbox((0, 0), kick, font=fonts["cover_kick"])
    d.text((M + (kb[2] - kb[0]) + 14, 1190), "→", font=fonts["cover_kick"], fill=(*COLORS["red"], 235))
    return layer


def draw_stamp_with_ring(img_pil, draw, text, style, cx, cy, angle, dt_since, total_dur, fonts):
    prog = dt_since / max(0.01, total_dur)
    if prog <= 0.0 or prog > 1.0:
        return
    if dt_since < 1.1:
        ru = ease_out_cubic(dt_since / 1.1)
        ring_r = 45 + 115 * ru
        ring_a = int(130 * (1.0 - ru))
        ring_col = (44, 152, 106, ring_a) if style == "green" else (208, 62, 48, ring_a) if "red" in style else (182, 146, 78, ring_a)
        draw.ellipse([cx - ring_r, cy - ring_r, cx + ring_r, cy + ring_r], outline=ring_col, width=2)

    p_scale = ease_out_back(min(1.0, dt_since / 0.28))
    scale = 1.48 - 0.48 * p_scale
    fade_out = 1.0 if prog < 0.85 else max(0.0, (1.0 - prog) / 0.15)
    alpha = int(242 * min(1.0, dt_since / 0.14) * fade_out)
    if alpha <= 2:
        return

    styles = {
        "red_gold": ((202, 54, 42, int(alpha * 0.93)), (242, 202, 112, alpha), (255, 249, 232, alpha)),
        "red":      ((206, 62, 48, int(alpha * 0.92)), (248, 224, 218, int(alpha * 0.88)), (255, 252, 250, alpha)),
        "green":    ((38, 146, 98, int(alpha * 0.92)), (206, 240, 224, int(alpha * 0.88)), (252, 255, 253, alpha)),
        "gold":     ((180, 146, 82, int(alpha * 0.92)), (242, 232, 202, int(alpha * 0.88)), (255, 253, 246, alpha)),
        "ink":      ((36, 34, 32, int(alpha * 0.93)), (212, 206, 198, int(alpha * 0.88)), (252, 250, 248, alpha)),
    }
    bg, border, fg = styles.get(style, styles["ink"])

    bw, bh = 166, 68
    ss = float(SCALE)
    card = Image.new("RGBA", (int(round(bw * ss)), int(round(bh * ss))), (0, 0, 0, 0))
    d = ScaledDraw(card, None, ss)
    d.rounded_rectangle([2, 2, bw - 3, bh - 3], radius=8, fill=bg, outline=border, width=2)
    d.rounded_rectangle([7, 7, bw - 8, bh - 8], radius=5, outline=border, width=1)
    bbox = d.textbbox((0, 0), text, font=fonts["stamp"])
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    d.text(((bw - tw) // 2 - bbox[0], (bh - th) // 2 - bbox[1] - 2), text, font=fonts["stamp"], fill=fg)

    nw, nh = max(10, int(card.width * scale)), max(10, int(card.height * scale))
    card = card.resize((nw, nh), Image.Resampling.BICUBIC)
    card = card.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
    img_pil.alpha_composite(card, (int(cx * ss - card.width // 2), int(cy * ss - card.height // 2)))


def build_dataset(cfg, onset, env_sr):
    rng = np.random.default_rng(int(cfg["meta"].get("seed", 1368)))
    beat_times, candles, pin_idx = [], [], {}
    peak_k = 0
    peak_label = cfg["meta"].get("peak_segment_label", "")
    pin_labels = {p[0] for p in cfg["posthumous"]["pins"]}

    prev_c = float(cfg["segments"][0][5])
    for seg in cfg["segments"]:
        t0, t1, n_c, y0, y1, v0, v1, jit, end_lbl = seg
        ts = np.linspace(t0, t1, n_c, endpoint=(n_c == 1)) if n_c == 1 else np.linspace(t0, t1, n_c + 1)[:-1]
        for j in range(n_c):
            u = (j + 1) / n_c
            bt = snap_to_onset(float(ts[j]), onset, env_sr)
            if beat_times and bt <= beat_times[-1] + 0.09:
                bt = beat_times[-1] + 0.11
            yr = int(round(y0 + (y1 - y0) * u))
            tgt = v0 + (v1 - v0) * u
            c = float(v1) if j == n_c - 1 else max(2.0, min(99.5, tgt + float(rng.uniform(-jit, jit))))
            o = prev_c
            if v1 == 0.0 and j == n_c - 1:
                c, h, l, vol = 0.0, max(o, 0.0), 0.0, 98
            else:
                if abs(c - o) < 0.9 and jit > 0:
                    c = max(2.0, min(99.5, o + (1.5 if (len(candles) % 2 == 0) else -1.4)))
                h = min(100.0, max(o, c) + float(rng.uniform(0.7, 2.5)))
                l = max(0.0, min(o, c) - float(rng.uniform(0.7, 2.5)))
                vol = int(min(100, max(18, 20 + abs(c - o) * 3.8 + rng.uniform(0, 12))))

            lbl = end_lbl if (j == n_c - 1) else None
            k_idx = len(candles)
            if lbl and lbl == peak_label:
                peak_k = k_idx
            if lbl and lbl in pin_labels:
                pin_idx[lbl] = k_idx

            beat_times.append(bt)
            candles.append((yr, o, h, l, c, vol, lbl))
            prev_c = c
    return np.array(beat_times, dtype=np.float32), candles, peak_k, pin_idx


def render(cfg, audio_path, out_path, preview_dir=None, crf=24, font_serif=None, font_sans=None):
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    if preview_dir:
        os.makedirs(preview_dir, exist_ok=True)

    meta = cfg["meta"]
    apply_theme(cfg, cfg.get("_base_dir", "."))
    chapters = cfg["chapters"]
    stamps = cfg["stamps"]
    post = cfg["posthumous"]
    birth_yr = int(meta["birth_year"])
    death_yr = int(meta["death_year"])
    legacy_yr = int(meta.get("legacy_year", 2026))
    duration = float(meta.get("duration", DURATION))
    total_frames = int(duration * FPS)

    real_audio, tmp_audio = resolve_audio_path(audio_path)
    onset, env_sr = extract_onsets(real_audio)
    bt_arr, candles, peak_k, pin_idx = build_dataset(cfg, onset, env_sr)
    num_c = len(candles)
    closes = [c[4] for c in candles]
    ma = [sum(closes[max(0, i - 5):i + 1]) / (i - max(0, i - 5) + 1) for i in range(num_c)]
    fonts = load_fonts(serif_bold=font_serif, serif_reg=font_serif, sans_bold=font_sans, scale=SCALE)

    cover = cfg.get("cover")
    cover_cache = {"layer": None}

    preview_secs = [0.9, 8.0, 36.8, 48.8, 67.0, 103.0, 113.5]
    preview_frames = {int(s * FPS): s for s in preview_secs}

    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{WP}x{HP}", "-pix_fmt", "rgb24", "-r", str(FPS), "-i", "-",
    ]
    if real_audio and os.path.isfile(real_audio):
        cmd += ["-i", real_audio, "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
                "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-c:a", "copy", "-shortest", out_path]
    else:
        cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
                "-pix_fmt", "yuv420p", "-movflags", "+faststart", out_path]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    CH_L, CH_R, CH_T, CH_B = 58, 608, 568, 868
    VOL_T, VOL_B = 948, 1044
    cur_bg = BG_PALETTE["neutral"].copy()
    cur_ymin, cur_ymax, cur_slots = 0.0, max(24.0, float(cfg["segments"][0][5]) + 14.0), 10.0

    def get_state(t_sec):
        if t_sec < 94.0:
            for t0, t1, lines, note, mood in chapters:
                if t0 <= t_sec < t1:
                    a = min(1.0, (t_sec - t0) / 0.45, (t1 - t_sec) / 0.35)
                    return {"mode": "kline", "lines": lines, "note": note, "mood": mood,
                            "text_alpha": a, "blur_r": (1.0 - ease_out_cubic(a)) * 7.5}
        if t_sec < 99.5:
            a = min(1.0, (t_sec - 94.0) / 0.5, (99.5 - t_sec) / 0.4)
            return {"mode": "post_stop", "u": (t_sec - 94.0) / 5.5, "lines": post["stop_lines"],
                    "note": "", "mood": "gold", "text_alpha": a, "blur_r": (1.0 - ease_out_cubic(a)) * 6.5}
        if t_sec < 105.0:
            a = min(1.0, (t_sec - 99.5) / 0.5, (105.0 - t_sec) / 0.4)
            return {"mode": "post_legacy", "u": (t_sec - 99.5) / 5.5, "lines": post["legacy_lines"],
                    "note": "", "mood": "gold", "text_alpha": a, "blur_r": (1.0 - ease_out_cubic(a)) * 6.5}
        if t_sec < 110.0:
            a = min(1.0, (t_sec - 105.0) / 0.55, (110.0 - t_sec) / 0.5)
            return {"mode": "post_quote", "u": (t_sec - 105.0) / 5.0, "lines": post["quote_lines"],
                    "note": post["quote_src"], "mood": "gold", "text_alpha": a, "blur_r": (1.0 - ease_out_cubic(a)) * 7.0}
        return {"mode": "end_card", "u": (t_sec - 110.0) / max(0.1, duration - 110.0), "lines": [],
                "note": "", "mood": "gold", "text_alpha": min(1.0, (t_sec - 110.0) / 0.7), "blur_r": 0.0}

    for f_idx in range(total_frames):
        t_sec = f_idx / FPS
        st = get_state(t_sec)
        mode, mood = st["mode"], st["mood"]
        tgt_bg = BG_PALETTE.get(mood, BG_PALETTE["neutral"])
        cur_bg = cur_bg * 0.90 + tgt_bg * 0.10
        cov_a = 0.0
        if cover and t_sec < float(cover.get("dur", 2.45)):
            fa = min(1.0, t_sec / 0.20)
            fo = min(1.0, max(0.0, (float(cover.get("dur", 2.45)) - t_sec) / 0.40))
            cov_a = min(fa, fo)
        frame = np.ones((HP, WP, 3), dtype=np.float32) * cur_bg[None, None, :]
        if THEME["bg_image"] is not None:
            m = THEME["bg_mask"]
            if cov_a > 0.01:
                m = np.clip(m * (1.0 + 0.60 * cov_a) + 0.06 * cov_a, 0.0, 1.0)
            frame = frame * (1.0 - m) + THEME["bg_image"] * m
        if mode == "end_card":
            # Feather a paper veil behind the closing typography so the art never
            # fights the name / years / credits.
            vy = np.arange(HP, dtype=np.float32) / SCALE
            veil = (np.clip((vy - 470.0) / 60.0, 0.0, 1.0)
                    * np.clip((800.0 - vy) / 60.0, 0.0, 1.0))[:, None, None] * 0.72
            frame = frame * (1.0 - veil) + cur_bg[None, None, :] * veil

        if mood in ("warm", "gold") or mode == "end_card":
            rad_str = 0.22 if mode != "end_card" else 0.58 * ease_out_cubic(min(1.0, st["u"] / 0.35))
            draw_soft_radial_glow(frame, W * 0.5, 520 if mode == "end_card" else 120,
                                  280 if mode == "end_card" else 420, (255, 236, 182), strength=rad_str,
                                  scale=SCALE)

        cur_k = int(np.searchsorted(bt_arr, t_sec, side="right")) - 1
        if cur_k < 0:
            cur_k, snap_p = 0, 0.0
        else:
            cur_k = min(num_c - 1, cur_k)
            dt_beat = t_sec - bt_arr[cur_k]
            next_gap = (bt_arr[cur_k + 1] - bt_arr[cur_k]) if cur_k < num_c - 1 else 0.40
            snap_p = ease_out_expo(min(1.0, dt_beat / max(0.08, min(0.16, next_gap * 0.55))))

        c_cur = candles[cur_k]
        disp_val = c_cur[1] + (c_cur[4] - c_cur[1]) * snap_p
        prev_close = candles[max(0, cur_k - 1)][4] if cur_k > 0 else float(cfg["segments"][0][5])
        pct = ((disp_val - prev_close) / max(1.0, prev_close)) * 100.0

        if mode == "kline":
            vis_highs = [candles[k][2] for k in range(cur_k + 1)]
            vis_lows = [candles[k][3] for k in range(cur_k + 1)]
            cur_ymax = cur_ymax * 0.86 + max(24.0, min(106.0, max(vis_highs) + 8.0)) * 0.14
            tgt_ymin = 0.0 if cur_k > num_c - 6 else max(0.0, min(vis_lows) - 5.0)
            cur_ymin = cur_ymin * 0.86 + tgt_ymin * 0.14
            cur_slots = cur_slots * 0.85 + max(10.0, cur_k + 4.0) * 0.15
            step_x = (CH_R - CH_L) / cur_slots
            last_cx = CH_L + (cur_k + 0.5) * step_x
            last_cy = CH_B - ((disp_val - cur_ymin) / max(1.0, cur_ymax - cur_ymin)) * (CH_B - CH_T)
            draw_soft_radial_glow(frame, last_cx, last_cy, 44, (230, 82, 68) if pct >= 0 else (56, 172, 120), strength=0.34, scale=SCALE)

        pil_img = Image.fromarray(np.clip(frame, 0, 255).astype(np.uint8), mode="RGB").convert("RGBA")
        draw = ScaledDraw(pil_img, "RGBA", SCALE)

        top_label = THEME["label"]
        draw.text((48, 46), top_label, font=fonts["top_l"], fill=(*COLORS["ink"], 235))
        lb = draw.textbbox((0, 0), top_label, font=fonts["top_l"])
        dot_x = 48 + (lb[2] - lb[0]) + 9
        draw.ellipse([dot_x, 55, dot_x + 6, 61], fill=(*COLORS["red"], 235))
        rb = draw.textbbox((0, 0), meta["code_tag"], font=fonts["top_r"])
        draw.text((W - 48 - (rb[2] - rb[0]), 49), meta["code_tag"], font=fonts["top_r"], fill=(*COLORS["ink_light"], 235))
        draw.line([(48, 86), (W - 48, 86)], fill=(*COLORS["rule"], 220), width=1)

        if mode == "end_card":
            u = st["u"]
            a_name = int(255 * ease_out_cubic(min(1.0, u / 0.32)))
            a_sub = int(255 * ease_out_cubic(min(1.0, max(0.0, (u - 0.28) / 0.35))))
            nb = draw.textbbox((0, 0), meta["end_name"], font=fonts["end_name"])
            draw.text(((W - (nb[2] - nb[0])) // 2, 545), meta["end_name"], font=fonts["end_name"], fill=(*COLORS["ink"], a_name))
            yr_txt = f"{fmt_yr(birth_yr)} — {fmt_yr(death_yr)}"
            yb = draw.textbbox((0, 0), yr_txt, font=fonts["end_years"])
            draw.text(((W - (yb[2] - yb[0])) // 2, 655), yr_txt, font=fonts["end_years"], fill=(*COLORS["ink_sub"], a_sub))
            m1, m2 = meta["source_credit"], meta.get("disclaimer", "帝业与史评均为叙事示意 · 年龄按虚岁")
            m1b, m2b = draw.textbbox((0, 0), m1, font=fonts["end_meta"]), draw.textbbox((0, 0), m2, font=fonts["end_meta"])
            draw.text(((W - (m1b[2] - m1b[0])) // 2, 725), m1, font=fonts["end_meta"], fill=(*COLORS["ink_light"], a_sub))
            draw.text(((W - (m2b[2] - m2b[0])) // 2, 750), m2, font=fonts["end_meta"], fill=(*COLORS["ink_light"], int(a_sub * 0.8)))
        else:
            draw_blurred_headline(pil_img, st["lines"], st["text_alpha"], st["blur_r"], fonts["head"], scale=SCALE)
            if mode == "post_quote":
                qb = draw.textbbox((0, 0), st["note"], font=fonts["quote_src"])
                draw.text((W - 56 - (qb[2] - qb[0]), 294), st["note"], font=fonts["quote_src"], fill=(*COLORS["ink_sub"], int(255 * st["text_alpha"])))

            if mode == "kline":
                disp_yr = c_cur[0]
                yr_label = f"{fmt_yr(disp_yr)}年 · {disp_yr - birth_yr + 1}虚岁"
                metric_sub, show_price = meta.get("metric_label", "帝业指数 · 示意"), True
            elif mode == "post_stop":
                disp_val, pct = 0.0, -100.0
                yr_label = f"{fmt_yr(death_yr)}年 · {death_yr - birth_yr + 1}虚岁"
                metric_sub, show_price = meta.get("metric_label", "帝业指数 · 示意"), True
            else:
                u_leg = ease_in_out_cubic(min(1.0, max(0.0, (t_sec - 99.8) / 3.2))) if mode == "post_legacy" else 1.0
                cur_leg_yr = int(death_yr + (legacy_yr - death_yr) * u_leg)
                if cur_leg_yr == 0: cur_leg_yr = 1
                yr_label = f"{fmt_yr(cur_leg_yr)}年 · 身后{years_span(death_yr, cur_leg_yr)}年"
                metric_sub, show_price = meta.get("legacy_metric_label", "后世影响"), False

            draw.text((48, 362), meta["name_spaced"], font=fonts["name"], fill=(*COLORS["ink"], 248))
            draw.text((196, 378), meta["subtitle"], font=fonts["title_sub"], fill=(*COLORS["ink_light"], 230))
            yb = draw.textbbox((0, 0), yr_label, font=fonts["year_r"])
            draw.text((W - 48 - (yb[2] - yb[0]), 374), yr_label, font=fonts["year_r"], fill=(*COLORS["ink"], 220))
            if mode != "post_quote" and st["note"]:
                nb = draw.textbbox((0, 0), st["note"], font=fonts["note_r"])
                draw.text((W - 48 - (nb[2] - nb[0]), 468), st["note"], font=fonts["note_r"], fill=(*COLORS["ink_light"], int(220 * st["text_alpha"])))

            if show_price:
                val_str = f"{disp_val:.1f}" if disp_val > 0.05 else "0.00"
                draw.text((48, 412), val_str, font=fonts["price"], fill=(*COLORS["ink"], 255))
                vb = draw.textbbox((0, 0), val_str, font=fonts["price"])
                px_pill = 48 + (vb[2] - vb[0]) + 16
                if cur_k > 0 or mode == "post_stop":
                    is_up = pct >= 0
                    p_bg = (242, 214, 208, 225) if is_up else (208, 236, 222, 225)
                    p_fg = (*COLORS["red"], 255) if is_up else (*COLORS["green"], 255)
                    p_txt = f"{'▲ +' if is_up else '▼ '}{pct:.1f}%"
                    pb = draw.textbbox((0, 0), p_txt, font=fonts["pill"])
                    pw = (pb[2] - pb[0]) + 22
                    draw.rounded_rectangle([px_pill, 434, px_pill + pw, 464], radius=14, fill=p_bg)
                    draw.text((px_pill + 11, 437), p_txt, font=fonts["pill"], fill=p_fg)

            draw.text((48, 492), metric_sub, font=fonts["sub"], fill=(*COLORS["ink_light"], 225))

            if mode == "kline":
                span = cur_ymax - cur_ymin
                g_step = 10 if span <= 40 else 20
                gval = int(math.ceil(cur_ymin / g_step)) * g_step
                while gval <= cur_ymax:
                    gy = int(CH_B - ((gval - cur_ymin) / max(1.0, span)) * (CH_B - CH_T))
                    draw.line([(CH_L, gy), (CH_R, gy)], fill=(*COLORS["rule"], 150), width=1)
                    draw.text((28, gy - 8), str(gval), font=fonts["axis"], fill=(*COLORS["ink_light"], 205))
                    gval += g_step

                val_to_y = lambda v: int(CH_B - ((v - cur_ymin) / max(1.0, cur_ymax - cur_ymin)) * (CH_B - CH_T))
                candle_w = max(2.8, min(18.0, step_x * 0.56))
                if cur_k >= 2:
                    draw.line([(CH_L + (k + 0.5) * step_x, val_to_y(ma[k])) for k in range(cur_k + 1)], fill=(*COLORS["gold"], 145), width=2)

                drawn_labels = []
                for k in range(cur_k + 1):
                    yr, o, h, l, c, vol, lbl = candles[k]
                    cx = CH_L + (k + 0.5) * step_x
                    if k == cur_k:
                        c_eff = o + (c - o) * snap_p
                        h_eff = max(o, c_eff) + (h - max(o, c)) * snap_p
                        l_eff = min(o, c_eff) - (min(o, c) - l) * snap_p
                        vol_eff = vol * snap_p
                    else:
                        c_eff, h_eff, l_eff, vol_eff = c, h, l, vol
                    is_bull = c_eff >= o
                    col = COLORS["red"] if is_bull else COLORS["green"]
                    yo, yh, yl, yc = val_to_y(o), val_to_y(h_eff), val_to_y(l_eff), val_to_y(c_eff)
                    draw.line([(cx, yh), (cx, yl)], fill=(*col, 230), width=max(1, int(min(2, candle_w * 0.35))))
                    top_b, bot_b = min(yo, yc), max(yo, yc)
                    draw.rectangle([cx - candle_w / 2, top_b, cx + candle_w / 2, max(top_b + 2, bot_b)], fill=(*col, 240))
                    if vol_eff > 0.5:
                        vh = min(VOL_B - VOL_T, int((vol_eff / 100.0) * (VOL_B - VOL_T)))
                        draw.rectangle([cx - candle_w / 2, VOL_B - vh, cx + candle_w / 2, VOL_B],
                                       fill=(*COLORS["red_soft"], 195) if is_bull else (*COLORS["green_soft"], 185))
                    if k == peak_k and cur_k >= peak_k:
                        draw.ellipse([cx - 6, yh - 6, cx + 6, yh + 6], outline=(*COLORS["gold"], 235), width=2)
                        pk_txt = meta.get("peak_label", "帝业高点 99.8")
                        pkb = draw.textbbox((0, 0), pk_txt, font=fonts["peak_pin"])
                        draw.text((cx - (pkb[2] - pkb[0]) - 10, yh - 22), pk_txt, font=fonts["peak_pin"], fill=(*COLORS["gold"], 240))
                        drawn_labels.append((cx, yh - 22))
                    elif lbl and (k < cur_k or snap_p > 0.45):
                        if not drawn_labels or abs(cx - drawn_labels[-1][0]) > 56:
                            ly = max(CH_T - 8, min(CH_B + 14, (yh - 26) if (is_bull or k == 0) else (yl + 10)))
                            lb = draw.textbbox((0, 0), lbl, font=fonts["pin"])
                            lx = max(CH_L, min(CH_R - (lb[2] - lb[0]), int(cx - (lb[2] - lb[0]) / 2)))
                            draw.text((lx, ly), lbl, font=fonts["pin"], fill=(*COLORS["ink_sub"], 235))
                            drawn_labels.append((cx, ly))

                for dx_seg in range(int(last_cx) + 10, CH_R + 14, 10):
                    draw.line([(dx_seg, int(last_cy)), (min(CH_R + 14, dx_seg + 4), int(last_cy))], fill=(*COLORS["ink_light"], 180), width=1)
                pcol = COLORS["red"] if pct >= 0 else COLORS["green"]
                tag_str = f"{disp_val:.1f}" if disp_val > 0.05 else "0.00"
                draw.rounded_rectangle([CH_R + 16, int(last_cy) - 14, W - 36, int(last_cy) + 14], radius=5, fill=(*pcol, 245))
                tb = draw.textbbox((0, 0), tag_str, font=fonts["price_tag"])
                draw.text((CH_R + 16 + ((W - 36 - (CH_R + 16)) - (tb[2] - tb[0])) // 2, int(last_cy) - 10), tag_str, font=fonts["price_tag"], fill=(255, 252, 248, 255))
                draw.text((48, VOL_T - 30), meta.get("volume_label", "事件波动"), font=fonts["sub"], fill=(*COLORS["ink_light"], 215))
                draw.line([(CH_L, VOL_B), (CH_R, VOL_B)], fill=(*COLORS["rule"], 200), width=1)
            else:
                u_shift = 0.0 if mode == "post_stop" else ease_in_out_cubic(min(1.0, st["u"] / 0.25)) if mode == "post_legacy" else 1.0
                life_end_x = int(CH_R - (CH_R - (CH_L + 265)) * u_shift)
                val_to_y_post = lambda v: int(CH_B - (max(0.0, min(105.0, v)) / 105.0) * (CH_B - CH_T))
                life_pts = [(CH_L + (k / (num_c - 1)) * (life_end_x - CH_L), val_to_y_post(candles[k][4])) for k in range(num_c)]
                line_a = 225 if mode != "post_quote" else 85
                draw.line(life_pts, fill=(*COLORS["ink"], line_a), width=2)
                x_end, y_end = life_pts[-1]
                for gy in range(CH_T + 14, CH_B, 10):
                    draw.line([(x_end, gy), (x_end, gy + 5)], fill=(*COLORS["ink_light"], 155 if mode != "post_quote" else 80), width=1)
                draw.text((x_end - 22, CH_T - 12), fmt_yr(death_yr), font=fonts["axis"], fill=(*COLORS["ink_sub"], 225 if mode != "post_quote" else 100))
                draw.ellipse([x_end - 4, y_end - 4, x_end + 4, y_end + 4], fill=(*COLORS["ink"], line_a))

                for lbl_match, ch_txt, y_off, t_pop in post["pins"]:
                    if t_sec < t_pop:
                        continue
                    idx_p = pin_idx.get(lbl_match, num_c // 2)
                    px, py = life_pts[min(num_c - 1, idx_p)]
                    bx, by = int(px) - 13, int(py) + y_off
                    ba = 235 if mode != "post_quote" else 90
                    draw.rounded_rectangle([bx, by, bx + 26, by + 26], radius=4, fill=(*COLORS["red"], ba))
                    draw.text((bx + 5, by + 2), ch_txt, font=fonts["pin"], fill=(255, 250, 240, ba))

                if mode in ("post_legacy", "post_quote"):
                    u_grow = u_leg
                    n_seg = max(2, int(60 * u_grow))
                    arc_pts = [(x_end + ((s / 60.0) if s < n_seg else u_grow) * (CH_R - x_end),
                                y_end - (((s / 60.0) if s < n_seg else u_grow) ** 1.95) * (y_end - (CH_T + 14)))
                               for s in range(n_seg + 1)]
                    arc_a = 245 if mode != "post_quote" else 185
                    draw.line(arc_pts, fill=(*COLORS["gold"], arc_a), width=3)
                    ex, ey = arc_pts[-1]
                    draw.ellipse([ex - 18, ey - 18, ex + 18, ey + 18], fill=(246, 206, 102, 70))
                    draw.ellipse([ex - 5, ey - 5, ex + 5, ey + 5], fill=(255, 248, 224, 255), outline=(*COLORS["gold_bright"], 255), width=2)
                    draw.text((ex - 22, ey - 32), fmt_yr(cur_leg_yr), font=fonts["pin"], fill=(*COLORS["gold"], arc_a))
                    if u_grow > 0.42:
                        mp = arc_pts[len(arc_pts) // 2]
                        draw.text((mp[0] + 12, mp[1] + 6), meta.get("legacy_note", "影响延续"), font=fonts["sub"], fill=(*COLORS["gold"], 205))

            for st_t0, st_t1, st_txt, st_style, scx, scy, sang in stamps:
                if st_t0 <= t_sec <= st_t1:
                    draw_stamp_with_ring(pil_img, draw, st_txt, st_style, scx, scy, sang, t_sec - st_t0, st_t1 - st_t0, fonts)

            SL_L, SL_R, SL_Y = 48, W - 48, 1146
            draw.text((SL_L, SL_Y - 34), "生平年轴", font=fonts["sub"], fill=(*COLORS["ink_sub"], 215))
            arb = draw.textbbox((0, 0), "年龄按虚岁", font=fonts["sub"])
            draw.text((SL_R - (arb[2] - arb[0]), SL_Y - 34), "年龄按虚岁", font=fonts["sub"], fill=(*COLORS["ink_sub"], 215))
            draw.line([(SL_L, SL_Y), (SL_R, SL_Y)], fill=(*COLORS["rule"], 235), width=3)
            cur_yr_reached = candles[cur_k][0]
            prog_life = min(1.0, (cur_yr_reached - birth_yr) / max(1, death_yr - birth_yr)) if mode == "kline" else 1.0
            kx = int(SL_L + prog_life * (SL_R - SL_L))
            draw.line([(SL_L, SL_Y), (kx, SL_Y)], fill=(*COLORS["gold_bright"], 245), width=3)
            draw.ellipse([kx - 13, SL_Y - 13, kx + 13, SL_Y + 13], fill=(238, 184, 60, 60))
            draw.ellipse([kx - 6, SL_Y - 6, kx + 6, SL_Y + 6], fill=(255, 252, 242, 255), outline=(*COLORS["gold_bright"], 255), width=3)
            for ty_yr in meta["slider_ticks"]:
                if cur_yr_reached >= ty_yr or ty_yr == birth_yr or mode != "kline":
                    tx = int(SL_L + ((ty_yr - birth_yr) / max(1, death_yr - birth_yr)) * (SL_R - SL_L))
                    draw.text((tx - 18, SL_Y + 16), fmt_yr(ty_yr), font=fonts["axis"], fill=(*COLORS["ink_light"], 215))

        if cov_a > 0.01:
            if cover_cache["layer"] is None:
                cover_cache["layer"] = make_cover_layer(cfg, fonts, closes, W, H)
            lay = np.array(cover_cache["layer"], dtype=np.float32)
            a = (lay[..., 3:4] / 255.0) * cov_a
            base = np.array(pil_img.convert("RGB"), dtype=np.float32)
            comp = base * (1.0 - a) + lay[..., :3] * a
            pil_img = Image.fromarray(np.clip(comp, 0, 255).astype(np.uint8), mode="RGB")

        out_rgb = np.array(pil_img.convert("RGB"))
        if preview_dir and f_idx in preview_frames:
            Image.fromarray(out_rgb).save(os.path.join(preview_dir, f"f_{preview_frames[f_idx]:05.1f}s.png"))
        proc.stdin.write(out_rgb.tobytes())

    proc.stdin.close()
    ret = proc.wait()
    if tmp_audio and os.path.exists(tmp_audio):
        os.remove(tmp_audio)
    if ret != 0:
        raise RuntimeError("FFmpeg encoding failed.")
    print("Rendered successfully:", os.path.abspath(out_path))


def main():
    p = argparse.ArgumentParser(description="Render a beat-synced 9:16 Life K-Line MP4 video.")
    p.add_argument("--config", required=True, help="Path to character JSON config")
    p.add_argument("--audio", default="", help="Path to BGM audio file (e.g. assets/bgm.aac)")
    p.add_argument("--out", required=True, help="Output MP4 file path")
    p.add_argument("--previews", default="", help="Optional directory to save 6 QA preview PNGs")
    p.add_argument("--crf", type=int, default=24, help="H.264 CRF quality (default: 24)")
    p.add_argument("--font-serif", default="", help="Optional explicit serif CJK font path")
    p.add_argument("--font-sans", default="", help="Optional explicit sans CJK font path")
    p.add_argument("--bg-image", default="", help="Override theme background art (9:16 image)")
    p.add_argument("--bg-alpha", type=float, default=-1.0, help="Override theme background strength")
    p.add_argument("--scale", type=float, default=1.0,
                   help="Resolution factor over the 720x1280 layout (1.5 = 1080x1920)")
    args = p.parse_args()
    with open(args.config, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    cfg["_base_dir"] = os.path.dirname(os.path.abspath(args.config))
    set_scale(args.scale)
    theme = cfg.setdefault("theme", {})
    if args.bg_image:
        theme["bg_image"] = args.bg_image
    if args.bg_alpha >= 0:
        theme["bg_alpha"] = args.bg_alpha
    render(cfg, args.audio, args.out, args.previews or None, args.crf,
           args.font_serif or None, args.font_sans or None)


if __name__ == "__main__":
    main()
