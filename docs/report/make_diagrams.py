from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent
FONT = r"C:\Windows\Fonts\msyh.ttc"
BOLD = r"C:\Windows\Fonts\msyhbd.ttc"


def f(size, bold=False):
    return ImageFont.truetype(BOLD if bold else FONT, size)


def rounded(d, box, radius, fill, outline, width=2):
    d.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def arrow(d, x1, y1, x2, y2, color="#5b6b7c", width=3):
    d.line((x1, y1, x2, y2), fill=color, width=width)
    import math

    ang = math.atan2(y2 - y1, x2 - x1)
    L = 12
    for a in (ang + 2.6, ang - 2.6):
        d.line((x2, y2, x2 + L * math.cos(a), y2 + L * math.sin(a)), fill=color, width=width)


def architecture():
    W, H = 1700, 1180
    img = Image.new("RGB", (W, H), "#ffffff")
    d = ImageDraw.Draw(img)
    d.text((70, 46), "PVSC-Agent 分层架构", font=f(38, True), fill="#17202a")
    d.text((70, 96), "L5 → L4 → L3 → L2 → L1 → L0；L1.5 为侧路检测，只读取快照并写 anomaly.detected",
           font=f(17), fill="#5b6b7c")

    rows = [
        ("L5", "交互面 Surface", "3D / KPI / 事件流 / Agent Console / 运行历史 / 日报 / REST + SSE", "#dbeafe", "#3b82f6"),
        ("L4", "Agent Harness", "Session / Context / Model / Permission / Loop / Trace / Watcher / 暂停检查点", "#e0e7ff", "#6366f1"),
        ("L3", "Tool Plane", "ToolRegistry / ToolSpec / 10 个工具 / 权限 / NotificationProvider", "#dcfce7", "#16a34a"),
        ("L2", "Command Plane", "JSON Schema / 业务校验 / 幂等 / 应用 / 回读 / 补偿", "#fef3c7", "#d97706"),
        ("L1.5", "Detection（侧路）", "每 1s 读取遥测快照 / 2 次确认 / 3 次清除 / anomaly.detected", "#ffedd5", "#ea580c"),
        ("L1", "Kernel 内核", "虚拟时钟 / 状态 / event_log / SSE Bus / Simulator / 到达 / 会话 / 异常注入", "#cffafe", "#0891b2"),
        ("L0", "World 世界", "站级参数 / 光伏 / 储能 / 充电桩 / 车辆 / 负荷 / 日前 LP", "#f1f5f9", "#64748b"),
    ]
    y = 160
    for code, title, desc, fill, outline in rows:
        rounded(d, (150, y, 1620, y + 112), 12, fill, outline, 2)
        rounded(d, (150, y, 300, y + 112), 12, outline, outline, 2)
        d.text((225, y + 34), code, font=f(30, True), fill="#ffffff", anchor="ma")
        d.text((330, y + 22), title, font=f(25, True), fill="#17202a")
        d.text((330, y + 62), desc, font=f(16), fill="#3d4b5c")
        y += 132

    # 依赖方向箭头
    arrow(d, 92, 1040, 92, 176, "#3b82f6", 4)
    d.text((42, 560), "依\n赖\n方\n向", font=f(15, True), fill="#3b82f6", spacing=8)

    # 侧路说明
    rounded(d, (150, y + 4, 1620, y + 70), 10, "#fff7ed", "#fdba74", 2)
    d.text((175, y + 20), "检测面不修改世界：只读快照，输出检测事件；由 L4 决定是否处置。",
           font=f(16), fill="#9a3412")
    img.save(OUT / "fig-architecture.png")
    print("saved architecture", img.size)


def loops():
    W, H = 1600, 920
    img = Image.new("RGB", (W, H), "#ffffff")
    d = ImageDraw.Draw(img)
    d.text((60, 36), "双环路：200ms 快环与事件驱动慢环", font=f(34, True), fill="#17202a")
    d.text((60, 82), "物理仿真不经过 LLM；Agent 只在决策点进入，通过命令层作用于内核。",
           font=f(16), fill="#5b6b7c")

    # 快环
    rounded(d, (60, 140, 660, 760), 16, "#ecfeff", "#0891b2", 3)
    d.text((90, 160), "快环 / 200ms", font=f(24, True), fill="#0e7490")
    fast = [
        ("物理步进", "光伏 / 储能 / 充电 / 负荷"),
        ("状态更新", "车辆 / 会话 / 功率平衡"),
        ("事件提交", "SQLite 事务 + seq"),
        ("SSE 推送", "页面与订阅者"),
    ]
    y = 215
    for title, sub in fast:
        rounded(d, (100, y, 600, y + 95), 10, "#ffffff", "#67e8f9", 2)
        d.text((120, y + 16), title, font=f(21, True), fill="#0f172a")
        d.text((120, y + 53), sub, font=f(14), fill="#475569")
        y += 118
    arrow(d, 350, 690, 350, 640, "#0891b2", 3)
    d.text((370, 660), "循环", font=f(14), fill="#0891b2")

    # 慢环
    rounded(d, (940, 140, 1540, 760), 16, "#eef2ff", "#6366f1", 3)
    d.text((970, 160), "慢环 / 事件驱动", font=f(24, True), fill="#4338ca")
    slow = [
        ("检测 / 巡检", "anomaly.detected / 人工提问"),
        ("Agent Session", "上下文 / 权限 / 预算"),
        ("Policy / LLM", "诊断 / 提案 / 工具调用"),
        ("Command", "校验 / 应用 / 回读 / 补偿"),
    ]
    y = 215
    for title, sub in slow:
        rounded(d, (980, y, 1500, y + 95), 10, "#ffffff", "#c7d2fe", 2)
        d.text((1000, y + 16), title, font=f(21, True), fill="#1e1b4b")
        d.text((1000, y + 53), sub, font=f(14), fill="#475569")
        y += 118
    arrow(d, 1240, 690, 1240, 640, "#6366f1", 3)
    d.text((1260, 660), "循环", font=f(14), fill="#6366f1")

    # 中间事件总线
    rounded(d, (700, 360, 900, 560), 14, "#fff7ed", "#f59e0b", 3)
    d.text((800, 390), "event_log", font=f(18, True), fill="#92400e", anchor="ma")
    d.text((800, 428), "append-only", font=f(14), fill="#92400e", anchor="ma")
    d.text((800, 458), "SSE / 回放", font=f(14), fill="#92400e", anchor="ma")
    d.text((800, 492), "seq / trace", font=f(14), fill="#92400e", anchor="ma")

    arrow(d, 600, 320, 700, 390, "#f59e0b", 3)
    arrow(d, 900, 390, 980, 320, "#f59e0b", 3)
    d.text((690, 300), "事件", font=f(14, True), fill="#b45309")
    d.text((900, 300), "触发", font=f(14, True), fill="#b45309")

    # 下行命令
    arrow(d, 1240, 760, 1240, 820, "#ef4444", 3)
    d.text((1260, 780), "命令 → 内核", font=f(14, True), fill="#b91c1c")

    img.save(OUT / "fig-loop.png")
    print("saved loops", img.size)


if __name__ == "__main__":
    architecture()
    loops()
