"""P95 + Soak 证据生成。

用法（在 backend/ 下）：
    python tools/perf_check.py --soak-minutes 10
    python tools/perf_check.py --soak-minutes 30

脚本会启动一个独立 uvicorn（8011），不启动 Agent watcher，避免外部通知。
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
OUT = ROOT / "docs" / "evidence"
OUT.mkdir(parents=True, exist_ok=True)
PORT = 8011
BASE = f"http://127.0.0.1:{PORT}"
DB = BACKEND / "data" / "perf.db"

ENDPOINTS = {
    "state": "/api/kernel/state",
    "series": "/api/series?metrics=p_pv,p_ev,p_bess,p_grid&limit=200",
    "metrics": "/api/metrics",
}


def wait_health(timeout: float = 40.0) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            r = httpx.get(BASE + "/api/health", timeout=1.0)
            if r.status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def start_server() -> subprocess.Popen:
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(DB) + suffix)
        if p.exists():
            p.unlink()
    log = (OUT / "perf-server.log").open("w", encoding="utf-8")
    env = os.environ.copy()
    env.update({
        "KERNEL_DB": str(DB),
        "KERNEL_RESET": "1",
        "AGENT_AUTO_RUN": "0",
        "AGENT_AUTO_APPROVE": "1",
        "AGENT_AUTO_ENGINE": "policy",
        "SIM_HORIZON_DAYS": "7",
        "DEEPSEEK_API_KEY": "",
    })
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app",
         "--host", "127.0.0.1", "--port", str(PORT), "--log-level", "warning"],
        cwd=BACKEND, env=env, stdout=log, stderr=subprocess.STDOUT,
    )
    proc._log = log  # type: ignore[attr-defined]
    return proc


def stop_server(proc: subprocess.Popen) -> None:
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


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((p / 100) * (len(ordered) - 1)))))
    return ordered[idx]


async def one_request(client: httpx.AsyncClient, url: str, sem: asyncio.Semaphore) -> tuple[float, int]:
    async with sem:
        t0 = time.perf_counter()
        try:
            r = await client.get(BASE + url, timeout=10)
            return (time.perf_counter() - t0) * 1000.0, r.status_code
        except Exception:
            return (time.perf_counter() - t0) * 1000.0, 0


async def run_p95(rounds: int = 3, requests: int = 200, concurrency: int = 16) -> dict:
    results: dict[str, list[dict]] = {}
    async with httpx.AsyncClient() as client:
        for name, url in ENDPOINTS.items():
            rows = []
            for rnd in range(1, rounds + 1):
                sem = asyncio.Semaphore(concurrency)
                values = await asyncio.gather(*[
                    one_request(client, url, sem) for _ in range(requests)
                ])
                lat = [x[0] for x in values]
                errors = sum(1 for x in values if x[1] != 200)
                row = {
                    "round": rnd,
                    "endpoint": name,
                    "url": url,
                    "requests": requests,
                    "errors": errors,
                    "p50_ms": round(pct(lat, 50), 2),
                    "p95_ms": round(pct(lat, 95), 2),
                    "p99_ms": round(pct(lat, 99), 2),
                    "min_ms": round(min(lat), 2),
                    "max_ms": round(max(lat), 2),
                    "avg_ms": round(statistics.mean(lat), 2),
                }
                rows.append(row)
                print(f"[p95] {name} round {rnd}: p50={row['p50_ms']} p95={row['p95_ms']} p99={row['p99_ms']} errors={errors}")
            results[name] = rows
    all_rows = [r for rs in results.values() for r in rs]
    suffix = "" if concurrency == 16 else f"-{concurrency}"
    with (OUT / f"p95{suffix}.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(all_rows[0]))
        w.writeheader()
        w.writerows(all_rows)
    payload = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "rounds": rounds,
        "requests_per_round": requests,
        "concurrency": concurrency,
        "endpoints": results,
    }
    (OUT / f"p95{suffix}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = ["# P95 压测结果", "",
             f"- 时间：{payload['generated_at']}",
             f"- 轮次：{rounds} × {requests} 请求/端点",
             f"- 并发：{concurrency}", "",
             "| 端点 | 轮次 | P50 | P95 | P99 | 错误 |", "|---|---:|---:|---:|---:|---:|"]
    for r in all_rows:
        lines.append(f"| {r['endpoint']} | {r['round']} | {r['p50_ms']} ms | {r['p95_ms']} ms | {r['p99_ms']} ms | {r['errors']} |")
    (OUT / f"p95{suffix}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return payload


def run_soak(minutes: int, server_pid: int) -> dict:
    import psutil

    proc = psutil.Process(server_pid)
    rows = []
    errors = 0
    t0 = time.time()
    deadline = t0 + minutes * 60

    def fetch(client: httpx.Client, path: str) -> httpx.Response:
        last: Exception | None = None
        for _ in range(3):
            try:
                r = client.get(BASE + path, timeout=20)
                if r.status_code == 200:
                    return r
                last = RuntimeError(f"HTTP {r.status_code}")
            except Exception as exc:
                last = exc
            time.sleep(0.5)
        raise RuntimeError(str(last) if last else "request failed")

    with httpx.Client(timeout=20) as client:
        while time.time() < deadline:
            elapsed = round(time.time() - t0, 1)
            t = time.perf_counter()
            error = ""
            try:
                h = fetch(client, "/api/health")
                state = fetch(client, "/api/kernel/state")
                metrics = fetch(client, "/api/metrics")
                ok = all(r.status_code == 200 for r in (h, state, metrics))
                if not ok:
                    errors += 1
                row = {
                    "elapsed_s": elapsed,
                    "ok": int(ok),
                    "health_ms": round((time.perf_counter() - t) * 1000, 1),
                    "last_seq": h.json().get("last_seq") if h.status_code == 200 else None,
                    "t_virtual": state.json().get("t_virtual") if state.status_code == 200 else None,
                    "rss_mb": round(proc.memory_info().rss / 1024 / 1024, 1),
                    "error": "",
                }
            except Exception as exc:
                errors += 1
                error = str(exc)[:160]
                row = {"elapsed_s": elapsed, "ok": 0, "health_ms": 0,
                       "last_seq": None, "t_virtual": None,
                       "rss_mb": round(proc.memory_info().rss / 1024 / 1024, 1),
                       "error": error}
            rows.append(row)
            print(f"[soak] {elapsed:6.1f}s rss={row['rss_mb']}MB ok={row['ok']} {error}")
            time.sleep(5)
    if rows:
        with (OUT / "soak.csv").open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    summary = {
        "minutes": minutes,
        "samples": len(rows),
        "errors": errors,
        "rss_start_mb": rows[0]["rss_mb"] if rows else 0,
        "rss_end_mb": rows[-1]["rss_mb"] if rows else 0,
        "rss_growth_mb": round((rows[-1]["rss_mb"] - rows[0]["rss_mb"]), 1) if rows else 0,
        "last_seq": rows[-1]["last_seq"] if rows else None,
        "last_t_virtual": rows[-1]["t_virtual"] if rows else None,
    }
    (OUT / "soak.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    md = ["# Soak 结果", "",
          f"- 时长：{minutes} 分钟",
          f"- 采样：{summary['samples']} 次（5s 间隔）",
          f"- 错误：{summary['errors']}",
          f"- RSS：{summary['rss_start_mb']} → {summary['rss_end_mb']} MB（增长 {summary['rss_growth_mb']} MB）",
          f"- 最后 seq：{summary['last_seq']}",
          f"- 最后虚拟时间：{summary['last_t_virtual']}", "",
          "CSV：`soak.csv`"]
    (OUT / "soak.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--soak-minutes", type=int, default=10)
    ap.add_argument("--concurrency", type=int, default=16)
    ap.add_argument("--skip-soak", action="store_true")
    args = ap.parse_args()

    proc = start_server()
    try:
        if not wait_health():
            raise RuntimeError("server failed to start")
        print("[perf] server ready")
        asyncio.run(run_p95(rounds=3, requests=200, concurrency=args.concurrency))
        if not args.skip_soak:
            run_soak(args.soak_minutes, proc.pid)
    finally:
        stop_server(proc)
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(DB) + suffix)
            if p.exists():
                p.unlink()


if __name__ == "__main__":
    main()
