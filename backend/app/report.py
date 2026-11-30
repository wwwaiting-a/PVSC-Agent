"""极简日报 PDF：Edge headless 把一页 HTML 打成 PDF。"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from datetime import datetime
from html import escape
from pathlib import Path

EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def _edge_path() -> str | None:
    env = os.getenv("EDGE_PATH", "").strip()
    if env and Path(env).exists():
        return env
    for p in EDGE_CANDIDATES:
        if Path(p).exists():
            return p
    return shutil.which("msedge")


def build_html(sim, metrics: dict, usage: dict) -> str:
    anomalies = sim.anomalies.active
    anomaly_rows = "".join(
        f"<tr><td>{escape(a.subject)}</td><td>{escape(a.kind)}</td>"
        f"<td>{escape(a.severity)}</td><td>{escape(a.detail)}</td></tr>"
        for a in anomalies
    ) or '<tr><td colspan="4" class="muted">无 active 异常</td></tr>'

    recent_rows = "".join(
        f"<tr><td>{escape(x.get('trigger', ''))}</td>"
        f"<td>{escape(str(x.get('model', '')))}</td>"
        f"<td>{x.get('total_tokens', 0)}</td>"
        f"<td>{escape(x.get('status', ''))}</td></tr>"
        for x in usage.get("recent", [])[:6]
    ) or '<tr><td colspan="4" class="muted">暂无会话</td></tr>'

    def rate(v: float) -> str:
        return f"{float(v) * 100:.1f}%"

    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<style>
@page {{ size: A4; margin: 14mm 13mm; }}
* {{ box-sizing: border-box; }}
body {{ font-family: "Microsoft YaHei", "PingFang SC", sans-serif; color:#17171a;
       font-size: 10px; line-height: 1.55; }}
h1 {{ font-size: 20px; margin: 0 0 2px; }}
.sub {{ color:#666; font-size: 10px; margin-bottom: 12px; }}
.rule {{ border-top: 2px solid #17171a; margin: 8px 0 12px; }}
.grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 7px; margin: 10px 0 14px; }}
.card {{ border: 1px solid #ddd; padding: 8px 9px; }}
.card .k {{ color:#666; font-size: 9px; }}
.card .v {{ font-size: 17px; font-weight: 600; margin-top: 2px; }}
h2 {{ font-size: 12px; margin: 14px 0 6px; }}
table {{ width: 100%; border-collapse: collapse; }}
th, td {{ border-bottom: 1px solid #e5e5e5; padding: 5px 4px; text-align: left;
          vertical-align: top; }}
th {{ color:#666; font-weight: 500; font-size: 9px; }}
.muted {{ color:#888; }}
.note {{ margin-top: 14px; color:#666; font-size: 9px; }}
</style></head><body>
<h1>PVSC-Agent 运行日报</h1>
<div class="sub">光储充一体化充电站 · 数字孪生 &nbsp;|&nbsp; 仿真日 {escape(metrics['day'])}
  （第 {metrics['day_index']} / {int(metrics['horizon_days'])} 天） &nbsp;|&nbsp;
  生成于 {datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S')}</div>
<div class="rule"></div>

<div class="grid">
  <div class="card"><div class="k">完成率</div><div class="v">{rate(metrics['completion_rate'])}</div></div>
  <div class="card"><div class="k">设备利用率</div><div class="v">{rate(metrics['utilization'])}</div></div>
  <div class="card"><div class="k">平均等待</div><div class="v">{metrics['avg_wait_s']:.0f}s</div></div>
  <div class="card"><div class="k">平均延期</div><div class="v">{metrics['avg_delay_s']:.0f}s</div></div>
  <div class="card"><div class="k">完成 / 开始</div><div class="v">{metrics['sessions_completed']} / {metrics['sessions_started']}</div></div>
  <div class="card"><div class="k">最大排队</div><div class="v">{metrics['max_queue']}</div></div>
  <div class="card"><div class="k">插单次数</div><div class="v">{metrics['insertions']}</div></div>
  <div class="card"><div class="k">异常 / 未恢复</div><div class="v">{metrics['anomalies_raised']} / {metrics['anomalies_active']}</div></div>
</div>

<h2>能量与成本</h2>
<table><tr><th>EV 电量</th><th>光伏电量</th><th>电费</th><th>峰值需量</th><th>储能 SOC</th></tr>
<tr><td>{metrics['ev_energy_kwh']:.1f} kWh</td><td>{metrics['pv_energy_kwh']:.1f} kWh</td>
<td>{metrics['cost_yuan']:.2f} 元</td><td>{metrics['peak_demand_kw']:.1f} kW</td>
<td>{rate(metrics['bess_soc'])}</td></tr></table>

<h2>Agent 用量</h2>
<table><tr><th>总 token</th><th>今日 token</th><th>自动异常</th><th>手动巡检</th><th>会话数</th></tr>
<tr><td>{usage['total_tokens']}</td><td>{usage['today_tokens']}</td>
<td>{usage['auto_tokens']}</td><td>{usage['manual_tokens']}</td>
<td>{usage['sessions']}</td></tr></table>

<h2>最近会话</h2>
<table><tr><th>触发</th><th>模型</th><th>token</th><th>状态</th></tr>{recent_rows}</table>

<h2>当前异常</h2>
<table><tr><th>设备</th><th>类型</th><th>级别</th><th>详情</th></tr>{anomaly_rows}</table>

<div class="note">指标由 event_log / session 事件重算；自动异常使用 PolicyModel（0 token），
手动巡检才调用 DeepSeek。日报为单页摘要，完整证据见 trace 与事件流。</div>
</body></html>"""


def render_pdf(html: str, out_path: str | Path) -> Path:
    edge = _edge_path()
    if not edge:
        raise RuntimeError("未找到 Microsoft Edge，无法生成 PDF")
    out_path = Path(out_path).resolve()
    with tempfile.TemporaryDirectory(prefix="pvsc-report-") as tmp:
        html_path = Path(tmp) / "report.html"
        html_path.write_text(html, encoding="utf-8")
        profile = Path(tmp) / "edge-profile"
        for headless in ("--headless=new", "--headless"):
            cmd = [
                edge, headless, "--disable-gpu", "--no-pdf-header-footer",
                "--no-first-run", f"--user-data-dir={profile}",
                "--virtual-time-budget=1500",
                f"--print-to-pdf={out_path}",
                html_path.resolve().as_uri(),
            ]
            try:
                subprocess.run(
                    cmd, check=False, timeout=35,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            except Exception:
                continue
            if out_path.exists() and out_path.stat().st_size > 1000:
                return out_path
    raise RuntimeError("Edge 生成 PDF 失败")
