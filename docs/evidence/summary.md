# 五场景证据

- 生成时间：2026-11-30 19:16:14
- 说明：所有场景使用独立 SQLite，随机异常关闭（SIM_ANOMALY_PER_DAY=0），只保留手动注入作为 Ground Truth；Agent 自动异常走 PolicyModel。

| 场景 | 动作 | 关键结果 | 证据 |
|---|---|---|---|
| 正常场景 | 08:30 左右正常充电运行 | 完成率 0.6875，利用率 0.1229 | ![normal](01-normal.png) |
| 故障场景 | 注入 BESS 过温 → DetectionService → PolicyModel | 检测 1 个，会话 1 个 | ![fault](02-fault.png) |
| 插单场景 | 插单车 豫H·33024 → 队首优先 | 插单车 豫H·33024，metrics insertions=1 | ![insert](03-insert.png) |
| 非法场景 | 下发 999 kW（超过 200 kW 上限） | 命令 ok=False，code=power_limit | ![illegal](04-illegal.png) |
| 降级场景 | 无 DeepSeek key → 自动退回 PolicyModel | 模型 policy:offline | ![degrade](05-degrade.png) |

## 指标快照

| 场景 | 完成率 | 利用率 | 平均等待 | 平均延期 | 最大排队 | 插单 | 异常 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 正常场景 | 68.8% | 12.3% | 146.2s | 520.9s | 4 | 0 | 0 |
| 故障场景 | 64.7% | 12.1% | 158.8s | 520.9s | 4 | 0 | 1 |
| 插单场景 | 72.7% | 16.8% | 394.4s | 523.5s | 4 | 1 | 1 |
| 非法场景 | 84.6% | 21.9% | 423.7s | 510.0s | 4 | 1 | 1 |
| 降级场景 | 0.0% | 0.0% | 0.0s | 0.0s | 0 | 0 | 1 |

## 文件

- `scenarios.json`：完整 metrics/state/events/session
- `01-normal.png`：正常高峰
- `02-fault.png`：BESS 过温 + Agent 会话
- `03-insert.png`：插单 + 排队
- `04-illegal.png`：非法命令被拒绝
- `05-degrade.png`：无 key → PolicyModel
