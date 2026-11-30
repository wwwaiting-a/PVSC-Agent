"""把 6 张 3D 车辆渲染图拼成一页总览。"""

from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "docs" / "vehicles-3d"
OUT = SRC / "00-overview.png"
FONT = r"C:\Windows\Fonts\msyh.ttc"
BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
TEXT, MUTED, BG, PANEL, LINE, ACCENT = "#e8edf2", "#8d98a6", "#0e1116", "#161b22", "#29313b", "#7fb4ff"

VEHICLES = [
    ("01-mini-ev.png", "五菱宏光 MINIEV", "微型两厢 · 17.3 kWh · 20 kW", "14%"),
    ("02-byd-dolphin.png", "比亚迪海豚", "小型两厢 · 44.9 kWh · 60 kW", "24%"),
    ("03-tesla-m3.png", "特斯拉 Model 3", "中型轿车 · 60.0 kWh · 170 kW", "22%"),
    ("04-byd-han.png", "比亚迪汉 EV", "中大型轿车 · 85.4 kWh · 120 kW", "18%"),
    ("05-nio-et5.png", "蔚来 ET5", "中型轿车 · 75.0 kWh · 140 kW", "14%"),
    ("06-li-mega.png", "理想 MEGA", "大型 MPV · 102.7 kWh · 250 kW", "8%"),
]


def font(size: int, bold: bool = False):
    return ImageFont.truetype(BOLD if bold else FONT, size)


def main() -> None:
    W, H = 1600, 980
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for gx in range(0, W, 40):
        d.line((gx, 0, gx, H), fill="#141a21")
    for gy in range(0, H, 40):
        d.line((0, gy, W, gy), fill="#141a21")

    d.text((48, 38), "车辆建模总览 / VEHICLE FAMILY", font=font(34, True), fill=TEXT)
    d.text((48, 84), "3D 场景侧视渲染 · 6 类车辆 · 到达权重合计 100%", font=font(16), fill=MUTED)
    d.line((48, 122, W - 48, 122), fill=LINE)

    card_w, card_h = 480, 380
    for i, (name, label, sub, weight) in enumerate(VEHICLES):
        col, row = i % 3, i // 3
        x = 48 + col * 512
        y = 148 + row * 400
        d.rounded_rectangle((x, y, x + card_w, y + card_h), radius=8, fill=PANEL, outline=LINE)
        thumb = Image.open(SRC / name).convert("RGB")
        thumb.thumbnail((card_w - 24, 270))
        img.paste(thumb, (x + (card_w - thumb.width) // 2, y + 12))
        d.text((x + 18, y + 286), label, font=font(17, True), fill=TEXT)
        d.text((x + 18, y + 314), sub, font=font(11), fill=MUTED)
        d.text((x + card_w - 18, y + 292), f"权重 {weight}", font=font(11, True),
               fill=ACCENT, anchor="ra")

    d.text((48, H - 42), "PVSC-Agent · 图片由 Three.js 程序化渲染；参数仅用于场景建模，不代表官方车辆数据。",
           font=font(11), fill=MUTED)
    img.save(OUT, quality=95)
    print(OUT)


if __name__ == "__main__":
    main()
