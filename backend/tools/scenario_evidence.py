"""五场景证据：正常、故障、插单、非法、降级。

- 启动独立 uvicorn（8010 / 8012），不影响正在运行的 8000；
- Playwright 截图；
- 保存 metrics/state/events；
- 生成 docs/evidence/summary.md。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
OUT = ROOT / "docs" / "evidence"
OUT.mkdir(parents=True, exist_ok=True)
PORT = 8010
BASE = f"http://127.0.0.1:{PORT}"


def launch_browser(p):
    """Prefer Edge locally; fall back to Playwright Chromium in CI/Linux."""
    args = ["--enable-unsafe-swiftshader", "--hide-scrollbars"]
    try:
        return p.chromium.launch(channel="msedge", headless=True, args=args)
    except Exception:
        return p.chromium.launch(headless=True, args=args)


def wait_health(base: str, timeout: float = 40.0) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            r = httpx.get(base + "/api/health", timeout=1.0)
            if r.status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def start_server(port: int, name: str, *, no_key: bool = False) -> subprocess.Popen:
    db = BACKEND / "data" / f"evidence-{name}.db"
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(db) + suffix)
        if p.exists():
            p.unlink()
    log = (OUT / f"server-{name}.log").open("w", encoding="utf-8")
    env = os.environ.copy()
    env.update({
        "KERNEL_DB": str(db),
        "KERNEL_RESET": "1",
        "AGENT_AUTO_RUN": "1",
        "AGENT_AUTO_APPROVE": "1",
        "AGENT_AUTO_ENGINE": "policy",
        "SIM_HORIZON_DAYS": "7",
        "SIM_ANOMALY_PER_DAY": "0",
    })
    if no_key:
        env["DEEPSEEK_API_KEY"] = ""
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app",
         "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=BACKEND, env=env, stdout=log, stderr=subprocess.STDOUT,
    )
    proc._log = log  # type: ignore[attr-defined]
    return proc


def stop(proc: subprocess.Popen) -> None:
    try:
        proc.terminate()
        proc.wait(timeout=10)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
    log = getattr(proc, "_log", None)
    if log:
        log.close()


def metrics(base: str) -> dict:
    try:
        return httpx.get(base + "/api/metrics", timeout=10).json()
    except Exception:
        return {}


def state(base: str) -> dict:
    try:
        return httpx.get(base + "/api/kernel/state", timeout=10).json()
    except Exception:
        return {}


def sessions(base: str) -> list:
    try:
        return httpx.get(base + "/api/agent/sessions?limit=10", timeout=10).json()
    except Exception:
        return []


def events(base: str, limit: int = 1000) -> list:
    try:
        return httpx.get(f"{base}/api/kernel/events?since=0&limit={limit}", timeout=10).json()
    except Exception:
        return []


def set_speed(base: str, speed: int) -> None:
    httpx.post(base + "/api/kernel/speed", json={"speed": speed}, timeout=10)


def pause(base: str, paused: bool) -> None:
    httpx.post(base + "/api/kernel/pause", json={"paused": paused}, timeout=10)


def shot(page, name: str) -> str:
    page.screenshot(path=str(OUT / name), full_page=True)
    return name


def capture(page, name: str, title: str, action: str, **extra) -> dict:
    return {
        "title": title,
        "action": action,
        "screenshot": shot(page, name),
        "metrics": metrics(BASE),
        "state": state(BASE),
        "sessions": sessions(BASE),
        "events": events(BASE),
        **extra,
    }


def run() -> None:
    records: dict[str, dict] = {}
    browser = None
    page = None
    proc = start_server(PORT, "normal")
    try:
        if not wait_health(BASE):
            raise RuntimeError("evidence server failed to start")
        with sync_playwright() as p:
            browser = launch_browser(p)

            # 1) normal：推进到 08:30 左右
            set_speed(BASE, 900)
            time.sleep(12)
            set_speed(BASE, 60)
            page = browser.new_page(viewport={"width": 1600, "height": 1000})
            page.goto(BASE, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(2500)
            records["normal"] = capture(
                page, "01-normal.png", "正常场景", "08:30 左右正常充电运行",
            )
            page.close()

            # 2) fault：BESS 过温
            httpx.post(BASE + "/api/scenario/anomaly",
                       json={"kind": "bess.over_temp", "duration_s": 900}, timeout=10)
            time.sleep(4)
            page = browser.new_page(viewport={"width": 1600, "height": 1000})
            page.goto(BASE, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(2000)
            page.locator(".agent-toggle").click()
            page.wait_for_timeout(1200)
            records["fault"] = capture(
                page, "02-fault.png", "故障场景",
                "注入 BESS 过温 → DetectionService → PolicyModel",
            )
            page.close()

            # 3) insert：插单后暂停，保留队首
            set_speed(BASE, 900)
            time.sleep(3)
            ins = httpx.post(BASE + "/api/kernel/queue/insert", timeout=10).json()
            pause(BASE, True)
            time.sleep(0.5)
            page = browser.new_page(viewport={"width": 1600, "height": 1000})
            page.goto(BASE, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(1800)
            page.locator(".queue-toggle").click()
            page.wait_for_timeout(500)
            records["insert"] = capture(
                page, "03-insert.png", "插单场景",
                f"插单车 {ins.get('vehicle', {}).get('plate', '')} → 队首优先",
                insert_response=ins,
            )
            page.close()
            pause(BASE, False)

            # 4) illegal：999 kW 超过 200 kW 上限
            illegal = httpx.post(
                BASE + "/api/commands",
                json={"action": "set_bess_power", "target": "BESS-01",
                      "params": {"kw": 999, "duration_s": 600},
                      "actor": "operator", "reason": "illegal evidence"},
                timeout=10,
            ).json()
            page = browser.new_page(viewport={"width": 1600, "height": 1000})
            page.goto(BASE, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(1800)
            records["illegal"] = capture(
                page, "04-illegal.png", "非法场景",
                "下发 999 kW（超过 200 kW 上限）",
                command_response=illegal,
            )
            page.close()
            browser.close()
            browser = None
    finally:
        if page is not None:
            try:
                page.close()
            except Exception:
                pass
        if browser is not None:
            browser.close()
        stop(proc)

    # 5) degrade：无 DeepSeek key，验证 PolicyModel 兜底
    proc2 = start_server(8012, "degrade", no_key=True)
    try:
        if not wait_health("http://127.0.0.1:8012"):
            raise RuntimeError("degrade server failed to start")
        set_speed("http://127.0.0.1:8012", 300)
        httpx.post("http://127.0.0.1:8012/api/scenario/anomaly",
                   json={"kind": "charger.fault", "duration_s": 600}, timeout=10)
        time.sleep(4)
        with sync_playwright() as p:
            browser = launch_browser(p)
            page = browser.new_page(viewport={"width": 1600, "height": 1000})
            page.goto("http://127.0.0.1:8012", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(2000)
            page.locator(".agent-toggle").click()
            page.wait_for_timeout(1200)
            records["degrade"] = {
                "title": "降级场景",
                "action": "无 DeepSeek key → 自动退回 PolicyModel",
                "screenshot": shot(page, "05-degrade.png"),
                "metrics": metrics("http://127.0.0.1:8012"),
                "state": state("http://127.0.0.1:8012"),
                "sessions": sessions("http://127.0.0.1:8012"),
                "events": events("http://127.0.0.1:8012"),
            }
            browser.close()
    finally:
        stop(proc2)

    (OUT / "scenarios.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    order = ["normal", "fault", "insert", "illegal", "degrade"]
    lines = [
        "# 五场景证据",
        "",
        f"- 生成时间：{time.strftime('%Y-%m-%d %H:%M:%S')}",
        "- 说明：所有场景使用独立 SQLite，随机异常关闭（SIM_ANOMALY_PER_DAY=0），"
        "只保留手动注入作为 Ground Truth；Agent 自动异常走 PolicyModel。",
        "",
        "| 场景 | 动作 | 关键结果 | 证据 |",
        "|---|---|---|---|",
    ]
    for key in order:
        r = records[key]
        s = r.get("state") or {}
        m = r.get("metrics") or {}
        if key == "fault":
            extra = f"检测 {len(s.get('detections') or [])} 个，会话 {len(r.get('sessions') or [])} 个"
        elif key == "insert":
            extra = f"插单车 {r.get('insert_response', {}).get('vehicle', {}).get('plate', '')}，metrics insertions={m.get('insertions')}"
        elif key == "illegal":
            extra = f"命令 ok={r.get('command_response', {}).get('ok')}，code={r.get('command_response', {}).get('code')}"
        elif key == "degrade":
            extra = f"模型 {r.get('sessions', [{}])[0].get('model') if r.get('sessions') else 'policy:offline'}"
        else:
            extra = f"完成率 {m.get('completion_rate')}，利用率 {m.get('utilization')}"
        lines.append(f"| {r['title']} | {r['action']} | {extra} | ![{key}]({r['screenshot']}) |")

    lines += [
        "",
        "## 指标快照",
        "",
        "| 场景 | 完成率 | 利用率 | 平均等待 | 平均延期 | 最大排队 | 插单 | 异常 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for key in order:
        m = records[key].get("metrics") or {}
        lines.append(
            f"| {records[key]['title']} | {m.get('completion_rate', 0)*100:.1f}% "
            f"| {m.get('utilization', 0)*100:.1f}% | {m.get('avg_wait_s', 0)}s "
            f"| {m.get('avg_delay_s', 0)}s | {m.get('max_queue', 0)} "
            f"| {m.get('insertions', 0)} | {m.get('anomalies_raised', 0)} |"
        )
    lines += [
        "",
        "## 文件",
        "",
        "- `scenarios.json`：完整 metrics/state/events/session",
        "- `01-normal.png`：正常高峰",
        "- `02-fault.png`：BESS 过温 + Agent 会话",
        "- `03-insert.png`：插单 + 排队",
        "- `04-illegal.png`：非法命令被拒绝",
        "- `05-degrade.png`：无 key → PolicyModel",
    ]
    (OUT / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("evidence written to", OUT)


if __name__ == "__main__":
    run()
