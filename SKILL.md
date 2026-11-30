---
name: life-kline-video
description: Generate beat-synced 9:16 vertical "Life K-Line" (人生K线) historical biography MP4 videos with bundled BGM, warm parchment styling, onset-snapped K-line motion, BCE/CE year support, and milestone stamps. Use whenever the user asks to create a 人生K线 video, life stock-chart animation, or beat-synced biography chart for any historical or public figure.
---

# life-kline-video

Create beat-synced 9:16 vertical "Life K-Line" (人生K线) biography videos using a deterministic Python rendering engine (`Pillow` + `NumPy` + `FFmpeg`) and bundled soundtrack (`assets/bgm.aac`).

## Bundled Resources

- `scripts/render_kline.py` - Cross-platform JSON-driven 720x1280 30fps renderer with automatic CJK font detection (Linux/macOS/Windows), BCE/CE year formatting (use negative integers like `-259` for 前259年), FFmpeg audio decoding, onset beat snapping, and 7-frame QA preview export (including a 0.9s cover frame). Supports per-config theming (`cfg["theme"]`), native HiDPI output (`--scale`), a chosen display font (`--font-serif`) and a designed opening cover (`cfg["cover"]`).
- `assets/bgm.aac` - Bundled 116.1s soundtrack with pre-measured climax windows.
- `examples/` - Ready-to-run configs for `lishimin.json`, `zhuyuanzhang.json`, and `qinshihuang.json`.

## Steps

1. Verify historical dates, virtual ages (`虚岁 = year - birth_year + 1`), turning points, quote, and source credit. Use negative integers for BCE years (e.g., `-259` renders as `前259`).
2. Author a JSON config modeled on `examples/zhuyuanzhang.json` or `examples/qinshihuang.json`, mapping key events onto the 6 climax windows:
   - `10.5-13.0s` (15 candles): Early-life fast montage.
   - `16.9-18.8s` (4 candles): Music Drop 1 breakthrough surge.
   - `31.8-37.0s` (7 candles): Hi-Hat Climax 1 + `涨 停` stamp at `36.2s`.
   - `47.6-49.0s` (3 candles): Hi-Hat Climax 2 crisis + `跌 停` stamp at `48.2s` (`mint` mood).
   - `65.6-67.4s` (4 candles): Hi-Hat Climax 3 lifetime peak (`99.8`) + `red_gold` stamp at `66.4s`.
   - `84.4-90.6s` (6 candles): Hi-Hat Climax 4 late-life plunge to `0.0` + `退 市` stamp at `89.8s`, then `99.8-103.0s` golden legacy curve landing on `2026`.
3. Render with:

```bash
python3 skills/life-kline-video/scripts/render_kline.py \
  --config skills/life-kline-video/examples/zhuyuanzhang.json \
  --audio skills/life-kline-video/assets/bgm.aac \
  --out output/zhuyuanzhang.mp4 \
  --previews output/previews \
  --crf 24
```

4. Inspect the 6 preview PNGs (`8.0s`, `36.8s`, `48.8s`, `67.0s`, `103.0s`, `113.5s`) before delivering the final MP4.


## Theme: letting each person look different

The default parchment look is fine for a single video, but a series needs art direction. Add an optional `theme` block:

```json
"theme": {
  "label": "听语K线 · 唐宋八大家",
  "bg_image": "../backgrounds/sushi.png",
  "bg_alpha": 0.46,
  "colors": { "ink": [38, 36, 33], "gold": [176, 138, 52], "red": [168, 62, 48] },
  "bg": { "neutral": [246, 243, 236], "warm": [247, 240, 228] },
  "font_serif": "/usr/share/fonts/truetype/arphic/ukai.ttc"
}
```

- `bg_image` is resolved relative to the **config file**, so a configs/ directory works with `../backgrounds/x.png`. Any 9:16 art works; it is composited through a row-feathered mask so it never fights the chart.
- `bg_alpha` 0.30-0.45 is the usable range: below it the art disappears, above it the candles lose contrast. Busy art needs a lower value.
- `colors` / `bg` accept partial overrides of any palette key; anything omitted keeps the default.
- `label` replaces the top-left brand text (default `人生 K 线`).
- Keep one background and one font per person across a series; the chart geometry stays identical, so only the art direction changes.

## HD output

`--scale N` renders the 720x1280 layout space natively at N x size instead of upscaling:

```bash
python3 scripts/render_kline.py --config configs/sushi.json --audio assets/bgm.aac \
  --out output/sushi_1080p.mp4 --previews output/previews_sushi \
  --crf 18 --scale 1.5 --font-serif /usr/share/fonts/truetype/arphic/ukai.ttc
```

- `--scale 1.5` -> 1080x1920, `--scale 2` -> 1440x2560, `--crf 18` for a publish-ready master.
- Cost, measured on a 2-core / 3GB box for a 116s video: `1.0/32` ~4 min, `1.5/18` ~13 min. Two renders in parallel fit the same wall clock; three or more thrash.

## Cover frame

Social platforms judge a video on frame one. `cfg["cover"]` renders an opening layer:

```json
"cover": {
  "dur": 2.45,
  "kicker": "116 秒 · 看完他的一生",
  "hook": ["一封表，", "把自己贬到{{八千里外}}。"],
  "tags": ["文起八代之衰", "倡古文运动", "韩柳"]
}
```

- Layout: art in the upper ~47% with the life-curve silhouette, its endpoints and a gold terminal dot; a paper panel below with 生卒 years, the name at 112px, the 号, a hairline, the two-line hook, three tag chips and the kicker.
- `hook` is exactly two lines, <= 12 CJK chars each. Write a question or a reversal, not a summary: `"他改了一个国家的账本，" / "最后连{{自己的法}}都没保住。"` beats `"北宋政治家、文学家。"`
- Inline emphasis: `{{text}}` gold, `[[text]]` green, `<<text>>` red.
- The layer is opaque, fades in over 0.2s and cross-dissolves into chapter 1 from `dur - 0.4s`.
- The 0.9s QA frame is the cover itself, so it doubles as the platform thumbnail and can be cropped to 3:4 or 1:1.

## Text QA before rendering

Rendering is expensive; proofread the JSON first. Defects seen in practice:

1. Ages must be virtual ages (`year - birth_year + 1`) and must match the grey year note beside them.
2. Avoid overloaded terms: write `省试第一，殿试甲科` rather than `连中三元`.
3. Keep allusions with their owner (`洛阳纸贵` is 左思, not 苏洵).
4. Prefer a qualitative phrase over a wrong number (`与军民同守` instead of a guessed day count).
5. Use the right dynasty's vantage point (Song scholars compiled the *New Tang History*).
6. Each chapter line <= 12 CJK chars at 50px with 48px margins; measure with `PIL.ImageFont.getlength` when unsure.
7. `slider_ticks`: 4 ticks, >= 6 years apart, or the year labels collide.
8. Stamps are auto-sized boxes: keep them out of the peak-label corner (`cx` around 320, `cy` around 700 is a safe pocket).
