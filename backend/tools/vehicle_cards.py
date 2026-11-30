"""生成 docs/vehicles 下的车辆建模卡片。

参数来自 app.config.VEHICLES；车身尺寸/续航/座位为公开资料典型值，
仅用于场景建模与文档说明，不是官方 CAD 或官方图片。
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "vehicles"
OUT.mkdir(parents=True, exist_ok=True)

FONT = r"C:\Windows\Fonts\msyh.ttc"
FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
W, H = 1500, 900
BG = "#0e1116"
PANEL = "#161b22"
PANEL_2 = "#11161c"
LINE = "#29313b"
TEXT = "#e8edf2"
MUTED = "#8d98a6"
ACCENT = "#7fb4ff"

VEHICLES = [
    {"code": "MINI-EV", "name": "五菱宏光 MINIEV", "brand": "五菱",
     "capacity_kwh": 17.3, "max_charge_kw": 20.0, "weight": 0.14,
     "color": "#9ec5f0", "body": "微型两厢", "seats": 4,
     "length": 2920, "width": 1493, "height": 1621, "range": "120–170 km"},
    {"code": "BYD-DOLPHIN", "name": "比亚迪海豚", "brand": "比亚迪",
     "capacity_kwh": 44.9, "max_charge_kw": 60.0, "weight": 0.24,
     "color": "#7fd1c1", "body": "小型两厢", "seats": 5,
     "length": 4125, "width": 1770, "height": 1570, "range": "420 km"},
    {"code": "TESLA-M3", "name": "特斯拉 Model 3", "brand": "特斯拉",
     "capacity_kwh": 60.0, "max_charge_kw": 170.0, "weight": 0.22,
     "color": "#e8e8e8", "body": "中型轿车", "seats": 5,
     "length": 4720, "width": 1848, "height": 1442, "range": "606 km"},
    {"code": "BYD-HAN", "name": "比亚迪汉 EV", "brand": "比亚迪",
     "capacity_kwh": 85.4, "max_charge_kw": 120.0, "weight": 0.18,
     "color": "#c0392b", "body": "中大型轿车", "seats": 5,
     "length": 4995, "width": 1910, "height": 1495, "range": "605–715 km"},
    {"code": "NIO-ET5", "name": "蔚来 ET5", "brand": "蔚来",
     "capacity_kwh": 75.0, "max_charge_kw": 140.0, "weight": 0.14,
     "color": "#5b8def", "body": "中型轿车", "seats": 5,
     "length": 4790, "width": 1960, "height": 1499, "range": "560–710 km"},
    {"code": "LI-MEGA", "name": "理想 MEGA", "brand": "理想",
     "capacity_kwh": 102.7, "max_charge_kw": 250.0, "weight": 0.08,
     "color": "#8d8d8d", "body": "大型 MPV", "seats": 7,
     "length": 5350, "width": 1965, "height": 1850, "range": "710 km"},
]


def rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def shade(hex_color: str, factor: float) -> tuple[int, int, int]:
    r, g, b = rgb(hex_color)
    return (
        max(0, min(255, int(r * factor))),
        max(0, min(255, int(g * factor))),
        max(0, min(255, int(b * factor))),
    )


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_BOLD if bold else FONT, size)


def side_view(draw: ImageDraw.ImageDraw, x: float, y: float, length: float,
              height: float, color: str, body: str) -> None:
    """低多边形侧视轮廓；y 是车轮中心线。"""
    light = rgb(color)
    outline = shade(color, 0.55) if color.lower() != "#e8e8e8" else "#b9c0ca"
    roof = height * (0.62 if "MPV" in body else 0.48 if "轿车" in body else 0.58)

    # 阴影
    draw.ellipse((x + 10, y + height * 0.34, x + length - 10, y + height * 0.50),
                 fill="#090b0e")

    # 车身低多边形：MPV 用更方正的舱体，轿车用低矮溜背
    if "MPV" in body:
        body_pts = [
            (x, y - height * 0.30),
            (x + length * 0.03, y - height * 0.60),
            (x + length * 0.08, y - roof),
            (x + length * 0.72, y - roof * 1.02),
            (x + length * 0.88, y - height * 0.75),
            (x + length * 0.96, y - height * 0.52),
            (x + length, y - height * 0.30),
            (x + length, y - height * 0.10),
            (x, y - height * 0.10),
        ]
    else:
        body_pts = [
            (x, y - height * 0.28),
            (x + length * 0.03, y - height * 0.52),
            (x + length * 0.20, y - height * 0.58),
            (x + length * 0.30, y - roof),
            (x + length * 0.66, y - roof * 1.04),
            (x + length * 0.82, y - height * 0.60),
            (x + length * 0.97, y - height * 0.50),
            (x + length, y - height * 0.26),
            (x + length, y - height * 0.10),
            (x, y - height * 0.10),
        ]
    draw.polygon(body_pts, fill=light, outline=outline)
    # 车顶高光
    draw.polygon([
        (x + length * 0.31, y - roof * 0.98),
        (x + length * 0.66, y - roof * 1.01),
        (x + length * 0.63, y - roof * 0.86),
        (x + length * 0.34, y - roof * 0.84),
    ], fill=shade(color, 1.12))

    # 车窗
    win = "#222b36"
    draw.polygon([
        (x + length * 0.33, y - roof * 0.86),
        (x + length * 0.46, y - roof * 0.86),
        (x + length * 0.46, y - height * 0.60),
        (x + length * 0.31, y - height * 0.60),
    ], fill=win)
    draw.polygon([
        (x + length * 0.49, y - roof * 0.87),
        (x + length * 0.64, y - roof * 0.88),
        (x + length * 0.70, y - height * 0.60),
        (x + length * 0.49, y - height * 0.60),
    ], fill=win)
    draw.line((x + length * 0.475, y - roof * 0.86,
               x + length * 0.475, y - height * 0.60), fill=outline, width=2)

    # 前后灯
    draw.rounded_rectangle((x + 2, y - height * 0.38, x + length * 0.045,
                            y - height * 0.29), radius=3, fill="#ffd98a")
    draw.rounded_rectangle((x + length * 0.955, y - height * 0.38, x + length - 2,
                            y - height * 0.28), radius=3, fill="#ff6b6b")

    # 轮子
    for cx in (x + length * 0.20, x + length * 0.80):
        r = height * 0.19
        draw.ellipse((cx - r, y - r, cx + r, y + r), fill="#0a0c0f", outline="#3a424c", width=2)
        draw.ellipse((cx - r * 0.52, y - r * 0.52, cx + r * 0.52, y + r * 0.52),
                     fill="#3b444f", outline="#77818d", width=2)
        draw.ellipse((cx - r * 0.16, y - r * 0.16, cx + r * 0.16, y + r * 0.16),
                     fill="#b9c2cc")

    # 侧裙
    draw.line((x + length * 0.08, y - height * 0.12,
               x + length * 0.92, y - height * 0.12), fill=outline, width=3)


def front_view(draw: ImageDraw.ImageDraw, x: float, y: float, w: float, h: float,
               color: str) -> None:
    outline = shade(color, 0.55) if color.lower() != "#e8e8e8" else "#b9c0ca"
    draw.rounded_rectangle((x, y + h * 0.22, x + w, y + h), radius=int(w * 0.10),
                           fill=rgb(color), outline=outline, width=2)
    draw.rounded_rectangle((x + w * 0.10, y, x + w * 0.90, y + h * 0.52),
                           radius=int(w * 0.09), fill=shade(color, 0.92),
                           outline=outline, width=2)
    draw.rounded_rectangle((x + w * 0.17, y + h * 0.08, x + w * 0.83, y + h * 0.42),
                           radius=int(w * 0.04), fill="#202934")
    draw.rounded_rectangle((x + w * 0.06, y + h * 0.40, x + w * 0.20, y + h * 0.55),
                           radius=4, fill="#ffd98a")
    draw.rounded_rectangle((x + w * 0.80, y + h * 0.40, x + w * 0.94, y + h * 0.55),
                           radius=4, fill="#ffd98a")
    draw.rounded_rectangle((x + w * 0.30, y + h * 0.67, x + w * 0.70, y + h * 0.82),
                           radius=4, fill="#11161c", outline="#4b5561", width=2)


def top_view(draw: ImageDraw.ImageDraw, x: float, y: float, w: float, h: float,
             color: str) -> None:
    outline = shade(color, 0.55) if color.lower() != "#e8e8e8" else "#b9c0ca"
    draw.rounded_rectangle((x, y, x + w, y + h), radius=int(h * 0.22),
                           fill=rgb(color), outline=outline, width=2)
    draw.rounded_rectangle((x + w * 0.22, y + h * 0.06, x + w * 0.78, y + h * 0.40),
                           radius=int(h * 0.12), fill="#202934", outline=outline, width=2)
    draw.rounded_rectangle((x + w * 0.25, y + h * 0.46, x + w * 0.75, y + h * 0.72),
                           radius=int(h * 0.08), fill=shade(color, 0.95),
                           outline=outline, width=2)
    draw.rectangle((x + w * 0.18, y - h * 0.05, x + w * 0.28, y + h * 0.10),
                   fill=outline)
    draw.rectangle((x + w * 0.72, y - h * 0.05, x + w * 0.82, y + h * 0.10),
                   fill=outline)
    draw.line((x + w * 0.50, y + h * 0.08, x + w * 0.50, y + h * 0.38),
              fill="#8b96a3", width=2)


def charge_minutes(v: dict) -> int:
    """按项目 CC-CV 曲线估算 10%→80% 时间。"""
    total = 0.0
    steps = 140
    for i in range(steps):
        soc = 0.10 + (0.80 - 0.10) * (i + 0.5) / steps
        if soc < 0.55:
            f = 1.0
        elif soc < 0.80:
            f = 1.0 - (soc - 0.55) / 0.25 * 0.40
        elif soc < 0.90:
            f = 0.60 - (soc - 0.80) / 0.10 * 0.32
        elif soc < 0.95:
            f = 0.28 - (soc - 0.90) / 0.05 * 0.20
        else:
            f = max(0.02, 0.08 - (soc - 0.95) / 0.05 * 0.06)
        power = max(1.0, v["max_charge_kw"] * f)
        energy = v["capacity_kwh"] * (0.70 / steps)
        total += energy / power * 60.0
    return int(round(total))


def draw_charge_chart(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int],
                      v: dict) -> None:
    x0, y0, x1, y1 = box
    draw.rectangle(box, fill=PANEL_2, outline=LINE)
    draw.text((x0 + 16, y0 + 12), "充电功率曲线", font=font(18, True), fill=TEXT)
    draw.text((x0 + 16, y0 + 38), "SOC 10% → 80% / 项目 CC-CV", font=font(12),
              fill=MUTED)
    px0, py0, px1, py1 = x0 + 46, y0 + 66, x1 - 18, y1 - 36
    draw.line((px0, py1, px1, py1), fill=LINE, width=1)
    draw.line((px0, py0, px0, py1), fill=LINE, width=1)

    max_kw = max(1.0, v["max_charge_kw"])

    def curve(soc: float) -> float:
        if soc < 0.55:
            return 1.0
        if soc < 0.80:
            return 1.0 - (soc - 0.55) / 0.25 * 0.40
        if soc < 0.90:
            return 0.60 - (soc - 0.80) / 0.10 * 0.32
        return max(0.02, 0.28 - (soc - 0.90) / 0.10 * 0.26)

    pts = []
    for i in range(101):
        soc = i / 100.0
        x = px0 + (px1 - px0) * soc
        y = py1 - (py1 - py0) * (curve(soc) * max_kw / max_kw)
        pts.append((x, y))
    draw.line(pts, fill=ACCENT, width=3)
    for soc in (0.10, 0.55, 0.80):
        x = px0 + (px1 - px0) * soc
        draw.line((x, py0, x, py1), fill="#202833", width=1)
        draw.text((x, py1 + 7), f"{int(soc * 100)}%", font=font(10), fill=MUTED,
                  anchor="ma")
    draw.text((px1, py1 + 7), "SOC", font=font(10), fill=MUTED, anchor="ra")
    draw.text((px0 - 6, py0), f"{max_kw:.0f}kW", font=font(10), fill=MUTED,
              anchor="ra")
    draw.text((px0 - 6, py1), "0", font=font(10), fill=MUTED, anchor="ra")


def card(v: dict, index: int) -> Path:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    # 网格背景
    for gx in range(0, W, 40):
        d.line((gx, 0, gx, H), fill="#141a21", width=1)
    for gy in range(0, H, 40):
        d.line((0, gy, W, gy), fill="#141a21", width=1)

    # 顶部标题
    d.text((48, 38), v["name"], font=font(36, True), fill=TEXT)
    d.text((48, 86), f'{v["brand"]}  /  {v["body"]}  /  {v["code"]}',
           font=font(16), fill=MUTED)
    d.text((W - 48, 46), f"VEHICLE MODEL  {index:02d}", font=font(13, True),
           fill=ACCENT, anchor="ra")
    d.text((W - 48, 68), "程序化建模示意 · 非官方图片", font=font(12),
           fill=MUTED, anchor="ra")
    d.line((48, 126, W - 48, 126), fill=LINE, width=1)

    # 左侧侧视图面板
    d.rounded_rectangle((48, 158, 850, 570), radius=8, fill=PANEL, outline=LINE)
    d.text((68, 174), "SIDE VIEW / 侧视", font=font(13, True), fill=MUTED)
    ratio = (v["length"] - 2920) / (5350 - 2920)
    length_px = 430 + ratio * 200
    height_px = 155 + (v["height"] - 1442) / (1850 - 1442) * 32
    side_x = 90 + (650 - length_px) / 2
    side_view(d, side_x, 478, length_px, height_px, v["color"], v["body"])
    # 车长尺寸线
    d.line((side_x, 548, side_x + length_px, 548), fill="#4a5562", width=1)
    d.line((side_x, 540, side_x, 556), fill="#4a5562", width=1)
    d.line((side_x + length_px, 540, side_x + length_px, 556),
           fill="#4a5562", width=1)
    d.text((side_x + length_px / 2, 556), f'车长 {v["length"]} mm',
           font=font(12), fill=MUTED, anchor="ma")

    # 前视 + 顶视
    d.rounded_rectangle((48, 592, 400, 850), radius=8, fill=PANEL, outline=LINE)
    d.text((68, 608), "FRONT / 前视", font=font(12, True), fill=MUTED)
    front_view(d, 110, 650, 220, 155, v["color"])
    d.rounded_rectangle((420, 592, 850, 850), radius=8, fill=PANEL, outline=LINE)
    d.text((440, 608), "TOP / 顶视", font=font(12, True), fill=MUTED)
    top_view(d, 485, 665, 300, 135, v["color"])

    # 右侧参数面板
    d.rounded_rectangle((880, 158, W - 48, 850), radius=8, fill=PANEL, outline=LINE)
    d.text((904, 176), "参数 / PARAMETERS", font=font(14, True), fill=ACCENT)
    rows = [
        ("电池容量", f'{v["capacity_kwh"]} kWh'),
        ("最大充电功率", f'{v["max_charge_kw"]:.0f} kW'),
        ("典型续航", v["range"]),
        ("座位数", f'{v["seats"]} 座'),
        ("车身尺寸", f'{v["length"]} × {v["width"]} × {v["height"]} mm'),
        ("到达权重", f'{v["weight"] * 100:.0f}%'),
        ("车辆颜色", v["color"].upper()),
        ("10–80% 估算", f'{charge_minutes(v)} min'),
    ]
    y = 216
    for label, value in rows:
        d.text((904, y), label, font=font(13), fill=MUTED)
        d.text((1396, y), value, font=font(15, True), fill=TEXT, anchor="ra")
        d.line((904, y + 30, 1396, y + 30), fill="#202730", width=1)
        y += 44

    draw_charge_chart(d, (904, 600, 1396, 816), v)

    # 底部说明
    d.line((48, 866, W - 48, 866), fill=LINE, width=1)
    d.text((48, 875), "参数来自 backend/app/config.py；尺寸/续航/座位为公开资料典型值，仅用于仿真建模与文档说明。",
           font=font(11), fill=MUTED)
    d.text((W - 48, 875), f"PVSC-Agent / vehicles / {v['code']}", font=font(11),
           fill=MUTED, anchor="ra")

    path = OUT / f'{index:02d}-{v["code"].lower()}.png'
    img.save(path, quality=95)
    return path


def overview(paths: list[Path]) -> Path:
    w, h = 1500, 760
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    for gx in range(0, w, 40):
        d.line((gx, 0, gx, h), fill="#141a21", width=1)
    for gy in range(0, h, 40):
        d.line((0, gy, w, gy), fill="#141a21", width=1)
    d.text((48, 38), "车辆建模总览 / VEHICLE FAMILY", font=font(34, True), fill=TEXT)
    d.text((48, 84), "6 类车辆 · 用于到达、排队、充电功率与占位建模", font=font(16),
           fill=MUTED)
    d.line((48, 122, w - 48, 122), fill=LINE, width=1)

    for i, v in enumerate(VEHICLES):
        col, row = i % 3, i // 3
        x = 48 + col * 480
        y = 154 + row * 286
        d.rounded_rectangle((x, y, x + 440, y + 250), radius=8, fill=PANEL,
                            outline=LINE)
        ratio = (v["length"] - 2920) / (5350 - 2920)
        length_px = 330 + ratio * 70
        side_view(d, x + 24 + (400 - length_px) / 2, y + 132, length_px, 80,
                  v["color"], v["body"])
        d.text((x + 22, y + 18), v["name"], font=font(17, True), fill=TEXT)
        d.text((x + 22, y + 44), f'{v["body"]} · {v["seats"]} 座', font=font(12),
               fill=MUTED)
        d.text((x + 418, y + 18), f'{v["capacity_kwh"]} kWh', font=font(12, True),
               fill=ACCENT, anchor="ra")
        d.text((x + 418, y + 38), f'{v["max_charge_kw"]:.0f} kW', font=font(11),
               fill=MUTED, anchor="ra")
        d.text((x + 22, y + 220), f'权重 {v["weight"] * 100:.0f}%  ·  {v["range"]}',
               font=font(11), fill=MUTED)

    d.text((48, h - 44), "PVSC-Agent · 参数仅用于场景建模，不代表官方车辆数据。",
           font=font(11), fill=MUTED)
    p = OUT / "00-overview.png"
    img.save(p, quality=95)
    return p


def compare_chart() -> Path:
    w, h = 1500, 760
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    d.text((48, 38), "充电功率对比 / CHARGING CURVES", font=font(34, True), fill=TEXT)
    d.text((48, 84), "项目 CC-CV 曲线；纵轴为绝对功率 kW，横轴为 SOC", font=font(15),
           fill=MUTED)
    d.line((48, 122, w - 48, 122), fill=LINE, width=1)

    x0, y0, x1, y1 = 110, 190, 1170, 640
    d.rectangle((x0, y0, x1, y1), fill=PANEL_2, outline=LINE)
    for i in range(0, 101, 20):
        x = x0 + (x1 - x0) * i / 100
        d.line((x, y0, x, y1), fill="#202833", width=1)
        d.text((x, y1 + 8), f"{i}%", font=font(11), fill=MUTED, anchor="ma")
    max_kw = 250.0
    for i in range(0, 251, 50):
        y = y1 - (y1 - y0) * i / max_kw
        d.line((x0, y, x1, y), fill="#202833", width=1)
        d.text((x0 - 8, y), f"{i} kW", font=font(10), fill=MUTED, anchor="ra")

    colors = [v["color"] for v in VEHICLES]
    for idx, v in enumerate(VEHICLES):
        pts = []
        for i in range(101):
            soc = i / 100.0
            if soc < 0.55:
                f = 1.0
            elif soc < 0.80:
                f = 1.0 - (soc - 0.55) / 0.25 * 0.40
            elif soc < 0.90:
                f = 0.60 - (soc - 0.80) / 0.10 * 0.32
            elif soc < 0.95:
                f = 0.28 - (soc - 0.90) / 0.05 * 0.20
            else:
                f = max(0.02, 0.08 - (soc - 0.95) / 0.05 * 0.06)
            x = x0 + (x1 - x0) * soc
            y = y1 - (y1 - y0) * (f * v["max_charge_kw"] / max_kw)
            pts.append((x, y))
        d.line(pts, fill=colors[idx], width=3)

    # 图例
    lx, ly = 1215, 200
    d.text((lx, ly), "车型", font=font(14, True), fill=TEXT)
    for i, v in enumerate(VEHICLES):
        yy = ly + 38 + i * 55
        d.line((lx, yy + 8, lx + 24, yy + 8), fill=v["color"], width=4)
        d.text((lx + 34, yy), v["name"], font=font(13), fill=TEXT)
        d.text((lx + 34, yy + 20), f'{v["capacity_kwh"]} kWh / {v["max_charge_kw"]:.0f} kW',
               font=font(10), fill=MUTED)
    d.text((48, h - 44), "所有曲线共享同一充电接受曲线；差异来自额定功率与电池容量。",
           font=font(11), fill=MUTED)

    p = OUT / "00-charging.png"
    img.save(p, quality=95)
    return p


def main() -> None:
    paths = [card(v, i + 1) for i, v in enumerate(VEHICLES)]
    ov = overview(paths)
    cc = compare_chart()
    print("generated:")
    for p in [ov, cc, *paths]:
        print(" ", p)


if __name__ == "__main__":
    main()
