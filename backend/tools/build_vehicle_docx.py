"""生成车辆建模 Word 文档（3D 渲染图 + 参数 + 说明）。"""

from __future__ import annotations

import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from tools.vehicle_cards import VEHICLES, charge_minutes  # noqa: E402

IMG = ROOT / "docs" / "vehicles-3d"
CHART = ROOT / "docs" / "vehicles" / "00-charging.png"
OUT = ROOT / "docs" / "PVSC-Agent-车辆建模.docx"

FONT = "Microsoft YaHei"


def set_run_font(run, size: int | None = None, bold: bool = False,
                 color: str | None = None) -> None:
    run.font.name = FONT
    run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    if size:
        run.font.size = Pt(size)
    run.bold = bold
    if color:
        run.font.color.rgb = RGBColor.from_string(color)


def shade(cell, hex_color: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), hex_color)
    tcPr.append(shd)


def add_caption(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(text)
    set_run_font(r, 9, color="7A8490")


def add_picture(doc: Document, path: Path, width_cm: float = 16.0) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(2)
    run = p.add_run()
    run.add_picture(str(path), width=Cm(width_cm))


def add_table(doc: Document, rows: list[tuple[str, str]],
              widths=(4.2, 12.0)) -> None:
    table = doc.add_table(rows=0, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    for label, value in rows:
        cells = table.add_row().cells
        p = cells[0].paragraphs[0]
        r = p.add_run(label)
        set_run_font(r, 9, bold=True, color="4A5563")
        shade(cells[0], "F2F4F7")
        p2 = cells[1].paragraphs[0]
        r2 = p2.add_run(value)
        set_run_font(r2, 9.5, color="1A1F26")
        trPr = cells[0]._tc.getparent().get_or_add_trPr()
        cant = OxmlElement("w:cantSplit")
        trPr.append(cant)
    for row in table.rows:
        for i, w in enumerate(widths):
            row.cells[i].width = Cm(w)
    doc.add_paragraph()


def build() -> None:
    doc = Document()
    section = doc.sections[0]
    section.top_margin = Cm(2.0)
    section.bottom_margin = Cm(2.0)
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(2.2)

    normal = doc.styles["Normal"]
    normal.font.name = FONT
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    normal.font.size = Pt(10)

    # 封面
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(30)
    r = p.add_run("PVSC-Agent")
    set_run_font(r, 28, bold=True, color="17202A")

    p = doc.add_paragraph()
    r = p.add_run("光储充一体化充电站 · 车辆建模手册")
    set_run_font(r, 18, bold=True, color="2E4053")

    p = doc.add_paragraph()
    r = p.add_run("6 类车辆 · 3D 场景侧视渲染 · 参数与充电行为")
    set_run_font(r, 11, color="6B7785")

    p = doc.add_paragraph()
    r = p.add_run("版本 0.6.0  ·  2026-11-24")
    set_run_font(r, 9, color="8A96A3")

    doc.add_paragraph()
    add_picture(doc, IMG / "03-tesla-m3.png", 16.2)
    add_caption(doc, "程序化 3D 建模渲染：暗色摄影棚、环形地台、侧前 45° 视角（非官方图片）")

    note = doc.add_paragraph()
    note.paragraph_format.space_before = Pt(6)
    r = note.add_run(
        "说明：车辆模型由 Three.js 在 3D 场景中程序化生成；电池容量、最大充电功率、"
        "到达权重和颜色来自 backend/app/config.py。车身尺寸、续航和座位为公开资料典型值，"
        "仅用于仿真建模与文档说明，以官方数据为准。"
    )
    set_run_font(r, 8.5, color="6B7785")

    doc.add_page_break()

    # 参数口径
    h = doc.add_heading("参数口径", level=1)
    for r in h.runs:
        set_run_font(r, 16, bold=True, color="17202A")

    intro = doc.add_paragraph()
    r = intro.add_run(
        "本文档描述数字孪生中用于到达抽样、排队、派桩和充电功率计算的 6 类车辆。"
        "weight 是车型到达权重，不是整车质量；10–80% 时间为按项目 CC-CV 曲线估算。"
    )
    set_run_font(r, 9.5, color="4A5563")

    rows = []
    for v in VEHICLES:
        rows.append((f'{v["name"]}（{v["code"]}）',
                     f'{v["capacity_kwh"]} kWh / {v["max_charge_kw"]:.0f} kW / 权重 {v["weight"]*100:.0f}%'))
    add_table(doc, rows, widths=(6.2, 10.0))
    add_picture(doc, IMG / "00-overview.png", 15.2)
    add_caption(doc, "6 类车辆 3D 侧视总览（复用系统 buildCar 模型渲染）")
    doc.add_page_break()

    # 6 个车型
    for i, v in enumerate(VEHICLES, 1):
        h = doc.add_heading(f"{i}. {v['name']}", level=1)
        for r in h.runs:
            set_run_font(r, 16, bold=True, color="17202A")

        sub = doc.add_paragraph()
        r = sub.add_run(f'{v["brand"]}  ·  {v["body"]}  ·  {v["code"]}')
        set_run_font(r, 9.5, color="7A8490")

        img = IMG / f'{i:02d}-{v["code"].lower()}.png'
        add_picture(doc, img, 14.6)
        add_caption(doc, f'{v["name"]} · 3D 侧视渲染 · {v["body"]} · {v["color"].upper()}')

        add_table(doc, [
            ("车型代码", v["code"]),
            ("品牌 / 类型", f'{v["brand"]} / {v["body"]}'),
            ("电池容量", f'{v["capacity_kwh"]} kWh'),
            ("最大充电功率", f'{v["max_charge_kw"]:.0f} kW'),
            ("典型续航", v["range"]),
            ("座位数", f'{v["seats"]} 座'),
            ("车身尺寸（示意）", f'{v["length"]} × {v["width"]} × {v["height"]} mm'),
            ("到达权重", f'{v["weight"]*100:.0f}%'),
            ("车身颜色", v["color"].upper()),
            ("10–80% 估算", f'{charge_minutes(v)} min'),
        ], widths=(4.2, 10.2))

        note = doc.add_paragraph()
        text = {
            "MINI-EV": "短途通勤、小电池、慢充代表。单次能量少，但 20 kW 会长时间占用一个桩。",
            "BYD-DOLPHIN": "城市家用主力车型，到达权重最高。60 kW 中功率，是高峰排队的主要来源。",
            "TESLA-M3": "高功率快充代表。170 kW 峰值，10–80% 约 16 分钟，对变压器短时冲击明显。",
            "BYD-HAN": "大电池、中高功率，单次充电能量大，占位时间长。",
            "NIO-ET5": "中高功率、宽体轿车，晚高峰容易与 Model 3 一起推高需量。",
            "LI-MEGA": "大型 MPV、超大电池、最高充电功率，适合作为压力场景车型。",
        }[v["code"]]
        r = note.add_run("建模要点：" + text)
        set_run_font(r, 9.5, color="34495E")
        doc.add_page_break()

    # 充电对比
    h = doc.add_heading("充电功率对比", level=1)
    for r in h.runs:
        set_run_font(r, 16, bold=True, color="17202A")
    add_picture(doc, CHART, 16.2)
    add_caption(doc, "6 类车辆共享项目 CC-CV 曲线；差异来自额定功率与电池容量")

    p = doc.add_paragraph()
    r = p.add_run(
        "所有车辆使用同一条充电接受曲线：0–55% 恒功率，55–80% 线性降到 60%，"
        "80–90% 降到 28%，90–95% 降到 8%，95–100% 涓流。该曲线用于站级调度，"
        "不是具体车型的官方充电曲线。"
    )
    set_run_font(r, 9.5, color="4A5563")

    h = doc.add_heading("建模与使用说明", level=1)
    for r in h.runs:
        set_run_font(r, 16, bold=True, color="17202A")
    p = doc.add_paragraph()
    r = p.add_run(
        "3D 图片由 render/actual.html 在独立 Three.js 场景中渲染，车辆模型直接复用"
        "系统 frontend/src/three/props.ts 的 buildCar；"
        "暗色摄影棚背景、环形地台、网格地面、方向光阴影；"
        "每个车型按系统尺寸和车身类型生成，图片从侧前方 45° 拍摄。"
    )
    set_run_font(r, 9.5, color="4A5563")

    doc.save(OUT)
    print("saved", OUT)


if __name__ == "__main__":
    build()
