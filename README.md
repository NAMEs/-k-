# Life K-Line Video (人生 K 线生成器 / Agent Skill)

> 一行命令或一句话，把任意历史人物的一生变成 **9:16 竖屏、毫秒级卡拍、暖纸极简质感** 的《人生 K 线》短视频。
> Turn any historical figure's biography into a beat-synced, museum-minimalist 9:16 "Life K-Line" MP4 video via pure Python (`Pillow` + `NumPy` + `FFmpeg`) or directly as an AI Agent Skill (Claude Code / Cursor / Codex / Gemini).

<p align="center">
  <img src="previews/lishimin_climax.png" width="230" alt="李世民 登基涨停" />
  <img src="previews/zhuyuanzhang_peak.png" width="230" alt="朱元璋 洪武高点" />
  <img src="previews/qinshihuang_legacy.png" width="230" alt="秦始皇 大一统余韵" />
</p>

## 核心特性 / Features

- **100% 程序化渲染，中文字体零乱码**：摒弃文生视频糊字问题，内置 Linux / macOS / Windows 跨平台中文字体自动探测。
- **真实音频瞬态卡拍（Onset Beat-Sync）**：通过低频重鼓（35–180Hz）与中高频打击乐（220–3600Hz）能量上升沿检测，将 121 根 K 线精准吸附到鼓点，高潮自动变速拉升（缺少 SciPy 时自动降级纯 NumPy 运行）。
- **完整支持公元前 & 公元后年份**：负数年份（如 `-259`）自动格式化为 `前259年`，跨公元折算身后年数自动跳过公元 0 年。
- **JSON 驱动，30 秒换人**：内置 **李世民**、**朱元璋**、**秦始皇** 3 套完整史实剧本，换人物只需改一份 JSON。
- **原生 Agent Skill 结构**：标准 `skills/life-kline-video/SKILL.md` 目录，可直接导入 Claude Code、Cursor、Codex 等 AI 编程代理使用。

## 快速开始 / Quick Start

### 1. 安装依赖

确保本机已安装 Python 3.8+ 和 [FFmpeg](https://ffmpeg.org/)：

```bash
pip install -r requirements.txt
```

### 2. 一行命令渲染视频

渲染 **朱元璋（1328–1398）**：

```bash
python3 skills/life-kline-video/scripts/render_kline.py \
  --config skills/life-kline-video/examples/zhuyuanzhang.json \
  --audio skills/life-kline-video/assets/bgm.aac \
  --out output/朱元璋_人生K线.mp4 \
  --previews output/previews_zyz
```

渲染 **秦始皇（前259–前210）** 或 **李世民（598–649）**：

```bash
python3 skills/life-kline-video/scripts/render_kline.py \
  --config skills/life-kline-video/examples/qinshihuang.json \
  --audio skills/life-kline-video/assets/bgm.aac \
  --out output/秦始皇_人生K线.mp4

python3 skills/life-kline-video/scripts/render_kline.py \
  --config skills/life-kline-video/examples/lishimin.json \
  --audio skills/life-kline-video/assets/bgm.aac \
  --out output/李世民_人生K线.mp4
```

### 3. 作为 AI Agent Skill 使用

将 `skills/life-kline-video` 目录放入你的 Claude Code / Cursor / Codex 技能目录，或直接把本仓库交给 AI，说一句：

> “用 life-kline-video 技能，帮我做一个苏轼的人生 K 线视频。”

AI 会自动核验史实、按 6 个音乐高潮窗口编写 JSON 配置并调用渲染脚本输出高清 MP4。

## 仓库结构 / Project Structure

```text
life-kline-video/
├── README.md
├── LICENSE
├── requirements.txt
├── previews/                           # README 效果预览图
└── skills/
    └── life-kline-video/
        ├── SKILL.md                    # Agent Skill 主指令
        ├── scripts/render_kline.py     # 跨平台通用渲染引擎
        ├── assets/bgm.aac              # 内置 116.1s 配乐
        └── examples/
            ├── lishimin.json           # 李世民（598–649）
            ├── zhuyuanzhang.json       # 朱元璋（1328–1398）
            └── qinshihuang.json        # 秦始皇（前259–前210）
```

## 参数说明 / CLI Options

| 参数 | 说明 | 默认值 |
| :--- | :--- | :--- |
| `--config` | 人物剧本 JSON 路径（必填） | — |
| `--audio` | 配乐路径（支持 `.aac`/`.mp3`/`.wav` 及 Base64 `.txt`） | 无声渲染 |
| `--out` | 输出 MP4 路径（必填） | — |
| `--previews` | 导出 6 张关键高潮帧 PNG 的目录（可选） | 不导出 |
| `--crf` | H.264 画质系数（24 约 4.6MB，18 接近无损） | `24` |
| `--font-serif` / `--font-sans` | 手动指定中文字体路径（默认自动探测） | 自动 |

## License

MIT License — 欢迎 Fork、二次创作与提交更多历史人物 JSON PR！
