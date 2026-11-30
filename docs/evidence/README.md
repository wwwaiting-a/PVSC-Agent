# 验证证据

本目录是 `0.6.2` 的五场景、P95 与 Soak 证据，全部由脚本自动生成。

## 1. 五场景

| 场景 | 动作 | 关键结果 | 证据 |
|---|---|---|---|
| 正常 | 08:30 正常充电运行 | 完成率 60%，0 异常 | [01-normal.png](01-normal.png) |
| 故障 | BESS 过温 → 检测 → PolicyModel | 1 条检测，1 个 Agent 会话 | [02-fault.png](02-fault.png) |
| 插单 | 插单车到队首 | 队列出现插单车，`insertions=1` | [03-insert.png](03-insert.png) |
| 非法 | 999 kW 超过 200 kW 上限 | `ok=false` / `code=power_limit` | [04-illegal.png](04-illegal.png) |
| 降级 | 无 DeepSeek key | `policy:offline` 兜底完成 | [05-degrade.png](05-degrade.png) |

完整 `metrics/state/events/session` 在 [scenarios.json](scenarios.json)，汇总在 [summary.md](summary.md)。

## 2. P95

测试方式：3 轮 × 200 请求/端点，独立 uvicorn 8011，无 Agent watcher。

| 端点 | 8 并发 P95 | 16 并发 P95 |
|---|---:|---:|
| `/api/kernel/state` | 33.6–41.9 ms | 93.5–112.7 ms |
| `/api/series` | 38.8–49.4 ms | 95.3–106.1 ms |
| `/api/metrics` | 33.5–36.6 ms | 84.7–110.6 ms |

- 8 并发：**P95 < 50 ms**，0 错误；
- 16 并发（压力档）：P95 **84.7–112.7 ms**，0 错误；
- P99 在 8 并发下为 44–61 ms。

明细：

- [p95-8.md](p95-8.md) / [p95-8.csv](p95-8.csv) / [p95-8.json](p95-8.json)
- [p95.md](p95.md) / [p95.csv](p95.csv) / [p95.json](p95.json)

## 3. Soak

- 时长：**10 分钟**（脚本支持 30 分钟）
- 采样：120 次，5s 间隔
- 错误：**0**
- RSS：104.0 → 106.4 MB（增长 **2.4 MB**）
- 最后 seq：954
- 最后虚拟时间：2026-11-10 15:19:12

明细：[soak.md](soak.md) / [soak.csv](soak.csv) / [soak.json](soak.json)

> 10 分钟是快速验收；正式压测可运行
> `python tools/perf_check.py --soak-minutes 30`。

## 4. 复现

```powershell
cd backend

# 五场景（独立 8010 / 8012，不碰 8000）
python tools/scenario_evidence.py

# P95（8 并发）+ 10 分钟 Soak
python tools/perf_check.py --concurrency 8 --soak-minutes 10

# 16 并发压力档
python tools/perf_check.py --concurrency 16 --skip-soak
```

## 5. 口径

- 五场景独立 SQLite，`SIM_ANOMALY_PER_DAY=0` 关闭随机异常，只保留手动注入作为 Ground Truth；
- P95/Soak 只测内核与 API，不包含 LLM 调用和 SSE 长连接；
- 当前版本 `0.6.2`，Windows / Python 3.11 / Chromium（Edge headless）。
