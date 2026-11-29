---
name: life-kline-video
description: Generate beat-synced 9:16 vertical "Life K-Line" (人生K线) historical biography MP4 videos with bundled BGM, warm parchment styling, onset-snapped K-line motion, BCE/CE year support, and milestone stamps. Use whenever the user asks to create a 人生K线 video, life stock-chart animation, or beat-synced biography chart for any historical or public figure.
---

# life-kline-video

Create beat-synced 9:16 vertical "Life K-Line" (人生K线) biography videos using a deterministic Python rendering engine (`Pillow` + `NumPy` + `FFmpeg`) and bundled soundtrack (`assets/bgm.aac`).

## Bundled Resources

- `scripts/render_kline.py` - Cross-platform JSON-driven 720x1280 30fps renderer with automatic CJK font detection (Linux/macOS/Windows), BCE/CE year formatting (use negative integers like `-259` for 前259年), FFmpeg audio decoding, onset beat snapping, and 6-frame QA preview export.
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
