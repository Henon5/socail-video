"""Overlay builders: logo, caption, bottom ticker (ASS). All escaping centralized."""
from __future__ import annotations

from pathlib import Path


def escape_drawtext(s: str) -> str:
    s = s.replace("\\", "\\\\")
    for ch in (":", "'", "%", ",", "[", "]", ";"):
        s = s.replace(ch, "\\" + ch)
    return s


def escape_path_for_filter(p: str | Path) -> str:
    """Absolute path for fontfile=/subtitles=. Escape ':' (Windows C\\:) and '."""
    s = str(Path(p).resolve()).replace("\\", "/")
    s = s.replace(":", "\\:")
    return s.replace("'", "'\\\\\\''")  # unescaped twice: filtergraph, then option


def _ass_ts(ms: int) -> str:
    h = ms // 3600000; ms %= 3600000
    m = ms // 60000;   ms %= 60000
    s = ms // 1000;    ms %= 1000
    return f"{h}:{m:02d}:{s:02d}.{ms // 10:02d}"


def _ass_color(name: str, alpha: str = "00") -> str:
    table = {"white": "FFFFFF", "black": "000000", "yellow": "FFFF00"}
    rgb = table.get(name.lower(), "FFFFFF")
    return f"&H{alpha}{rgb[4:6]}{rgb[2:4]}{rgb[0:2]}"


def build_ass_ticker(
    text: str,
    out_path: Path,
    duration_sec: float,
    *,
    font_size: int = 32,
    color: str = "white",
    box_color: str = "black@0.7",
    scroll_px_per_sec: int = 120,
    video_width: int = 1080,
    video_height: int = 1920,
) -> Path:
    """Scrolling bottom ticker as an ASS subtitle file.

    ASS `\\move` places the text's alignment anchor. With Alignment=2
    (bottom-center), y must be near the bottom of the frame or the
    ticker renders off-screen. PlayResX/Y must match the video or
    coordinates get scaled unpredictably.
    """
    safe_text = text.replace("{", "\\{").replace("}", "\\}")

    primary = _ass_color(color)
    outline = _ass_color("black", "80")
    box_name = box_color.split("@")[0] if "@" in box_color else box_color
    bg = _ass_color(box_name, "40")

    text_w_px = max(200, len(text) * font_size * 0.6)
    start_x = video_width
    end_x = -int(text_w_px)
    scroll_ms = max(2000, int(((start_x - end_x) / max(1, scroll_px_per_sec)) * 1000))
    end_ms = min(int(duration_sec * 1000), scroll_ms)

    bottom_y = video_height - 80  # 80px above the bottom edge

    ass = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {video_width}
PlayResY: {video_height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Ticker,Inter,{font_size},{primary},&H000000FF,{outline},{bg},0,0,0,0,100,100,0,0,3,2,0,2,0,0,120,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,{_ass_ts(end_ms)},Ticker,,0,0,0,,{{\\move({start_x},{bottom_y},{end_x},{bottom_y},0,{scroll_ms})}}{safe_text}
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(ass, encoding="utf-8")
    return out_path
