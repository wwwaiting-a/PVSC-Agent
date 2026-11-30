# 五场景证据

- 生成时间：2026-11-24 14:44:13
- 说明：所有场景使用独立 SQLite，随机异常关闭（SIM_ANOMALY_PER_DAY=0），只保留手动注入作为 Ground Truth；Agent 自动异常走 PolicyModel。

| 场景 | 动作 | 关键结果 | 证据 |
|---|---|---|---|
| 正常场景 | 08:30 左右正常充电运行 | 完成率 0.6，利用率 0.1054 | ![normal](01-normal.png) |
| 故障场景 | 注入 BESS 过温 → DetectionService → PolicyModel | 检测 1 个，会话 1 个 | ![fault](02-fault.png) |
| 插单场景 | 插单车 豫H·03221 → 队首优先 | 插单车 豫H·03221，metrics insertions=1 | ![insert](03-insert.png) |
| 非法场景 | 下发 999 kW（超过 200 kW 上限） | 命令 ok=False，code=power_limit | ![illegal](04-illegal.png) |
| 降级场景 | 无 DeepSeek key → 自动退回 PolicyModel | 模型 policy:offline | ![degrade](05-degrade.png) |

## 指标快照

| 场景 | 完成率 | 利用率 | 平均等待 | 平均延期 | 最大排队 | 插单 | 异常 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 正常场景 | 60.0% | 10.5% | 108.0s | 564.8s | 4 | 0 | 0 |
| 故障场景 | 73.3% | 12.1% | 108.0s | 519.8s | 4 | 0 | 1 |
| 插单场景 | 80.0% | 16.7% | 438.6s | 509.2s | 4 | 1 | 1 |
| 非法场景 | 83.3% | 19.8% | 373.0s | 511.1s | 4 | 1 | 1 |
| 降级场景 | 0.0% | 0.0% | 0.0s | 0.0s | 1 | 0 | 1 |

## 文件

- `scenarios.json`：完整 metrics/state/events/session
- `01-normal.png`：正常高峰
- `02-fault.png`：BESS 过温 + Agent 会话
- `03-insert.png`：插单 + 排队
- `04-illegal.png`：非法命令被拒绝
- `05-degrade.png`：无 key → PolicyModel

## 性能证据

- P95（8 / 16 并发）：[p95-8.md](p95-8.md) / [p95.md](p95.md)
- Soak（10 分钟）：[soak.md](soak.md)
- 总索引：[README.md](README.md)
