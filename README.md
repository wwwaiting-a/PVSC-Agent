# PVSC-Agent

光储充一体化电站的数字孪生，**以 Agent 为中心**重构。

- 旧项目：`../PVSC-Twin`（保留不动，作为素材库与历史版本）
- 新仓库：只继承**前端界面**和**LP 模型**，其余文档、证据、仿真内核全部舍弃
- 目标架构：见 [ARCHITECTURE.md](ARCHITECTURE.md)
- 当前成果、内核设计与领域异常定义：见 [docs/01-progress.md](docs/01-progress.md)

![内核实时界面](docs/kernel-live.png)

## 当前状态（0.2.0 · 内核）

| 部分 | 状态 |
|---|---|
| 日前 LP（96 段 × 15 min） | ✅ 已解耦，可独立求解 |
| 孪生内核（时钟/到达/会话/储能/异常） | ✅ 单步一个事务，异常隔离 |
| 事件流（SQLite append-only + SSE） | ✅ REST 增量拉取 + SSE 实时推送 |
| 继承的前端（3D + 看板 + 事件流） | ✅ 已通过兼容接口实时显示 |
| 命令执行器 / 工具层 / Harness | ⬜ 下一步 |
| LLM 接入 | ⬜ 下一步 |

> 0.2 已经能实时跑：3D 场景、KPI、充电桩、排队、事件流、随机异常。
> 但还不是 Agent 中心——命令、工具、审批、trace 还没做。

## 快速开始

一键启动（前端未构建时先构建，然后起后端）：

```powershell
.\start.cmd
```

如果 PowerShell 拦截未签名脚本，`start.cmd` 会只对本次调用绕过执行策略。
也可以手动：`powershell -ExecutionPolicy Bypass -File .\start.ps1`。

打开 <http://127.0.0.1:8000>。

> 内核默认每次启动清空事件表（`KERNEL_RESET=1`）。想保留历史：`$env:KERNEL_RESET="0"`。

## 内核做了什么

### 1. 事件流是事实，状态是投影

- 一张 `event_log` 表，`seq` 自增，只追加不修改
- 一次 `step()` = 一个 SQLite 事务；提交成功后才把事件推给 SSE
- 单步失败：回滚 → 写一条 `kernel.error` → 再抛出，前端不会看到"半提交"的状态
- SSE 支持 `Last-Event-ID` 续传，断线按 `seq` 补齐

事件类型（`app/kernel/events.py` 注册，写错类型会直接拒绝）：

```
session.requested / rejected / started / plugged / completed / ended / aborted
charger.state_changed / bess.state_changed
anomaly.raised / anomaly.cleared
station.derated / state.snapshot / kernel.error
clock.speed / clock.paused
```

### 2. 车辆到达：非齐次泊松 + 需求因子 + 三层护栏

`app/kernel/arrivals.py`：

- 基础到达率按小时给出（早晚高峰），乘一个**每小时的随机需求因子**（0.78–1.22）
- **拥挤反馈**：队列 ≥1 → ×0.8；≥3 → ×0.5；≥6 → ×0.15；全空 → ×1.15
- **硬护栏**：单 tick 上限、任意 10 分钟 ≤8 辆、任意小时 ≤24 辆
- 队列上限 8 辆，再来的车记 `session.rejected`（压力场景会触发）

效果（7 天自检）：单日 101–120 辆，最大排队 6，10 分钟峰值 7，无尖峰。

### 3. 异常是随机事件，也是世界状态

`app/kernel/anomalies.py`，每天期望 6 条，最多同时 2 条：

| 异常 | 影响 | 时长 |
|---|---|---|
| `charger.fault` | 某台桩停用，正在充的会话中止 | 5–20 min |
| `bess.over_temp` | PCS 降额到 25% | 10–30 min |
| `pv.cloud_drop` | 光伏出力 ×0.35 | 5–15 min |
| `grid.overload` | 充电负荷 ×0.70 | 2–10 min |

每条异常都有 `anomaly.raised` / `anomaly.cleared`，并同步改设备状态；
异常 ID 按计数器生成，不依赖 `uuid`，所以**同种子完全可复现**。

### 4. 随机流互相独立

`SeedSequence` 派生 5 条流：`arrivals / vehicle / anomaly / weather / misc`。
换异常策略不会改变车流，A/B 对比才公平。

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 存活、虚拟时间、seq、SSE 客户端数 |
| GET | `/api/kernel/state` | 全量快照（`/api/state` 为兼容别名） |
| GET | `/api/kernel/events?since=&limit=` | 按 seq 增量拉事件 |
| GET | `/api/kernel/stats` | 事件统计、到达护栏、异常计数 |
| GET | `/api/kernel/stream` | SSE：`event` + `state`（`/api/stream` 兼容别名） |
| GET | `/api/series?metrics=p_pv,p_ev,p_bess,p_grid` | 从 `state.snapshot` 组曲线 |
| POST | `/api/kernel/speed` | `{"speed":60}` |
| POST | `/api/kernel/pause` | `{"paused":true}` |
| GET | `/api/plan` | 继承的日前 LP |
| GET | `/api/catalog` | 站级参数、车型、桩位、事件类型 |

旧前端的 `/api/control/speed`、`/api/control/pause`、`/api/control/dispatch` 也保留了兼容路径。

## 自检

```powershell
cd backend
python tools/kernel_check.py
```

会跑 7 天仿真并检查：

- seq 严格递增 / 无重复 / 类型合法 / 无 `kernel.error`
- 单日到达 70–180、10 分钟 ≤8、小时 ≤24、排队 ≤8
- 异常有 raise 有 clear、时长在配置区间、同时 ≤2
- 会话终态可解释、完成会话 SOC 达标
- **同种子事件流完全一致**，换种子不同
- 压力场景（到达 ×6、队列 4）触发拒绝但队列仍受控

离线看一天的事件流：

```powershell
python -m app.kernel.demo --hours 24
```

自检结果另存一份：[docs/kernel-check.txt](docs/kernel-check.txt)。

## 目录

```
PVSC-Agent/
├─ ARCHITECTURE.md            Agent Harness 目标架构
├─ CHANGELOG.md
├─ start.cmd / start.ps1      一键启动
├─ backend/
│  ├─ app/
│  │  ├─ config.py            站级参数、电价、车型、内核参数
│  │  ├─ main.py              最小 API（kernel + LP + 静态托管）
│  │  ├─ kernel/
│  │  │  ├─ events.py         事件类型与 Event
│  │  │  ├─ store.py          SQLite append-only
│  │  │  ├─ bus.py            SSE 扇出
│  │  │  ├─ random.py         独立随机流
│  │  │  ├─ arrivals.py       到达模型与护栏
│  │  │  ├─ anomalies.py      异常引擎
│  │  │  ├─ state.py          状态对象
│  │  │  ├─ simulator.py      仿真主循环
│  │  │  ├─ runner.py         实时运行器
│  │  │  └─ demo.py           CLI
│  │  └─ models/
│  │     └─ lp_plan.py        日前 LP（继承，已解耦）
│  ├─ tools/kernel_check.py   内核自检
│  ├─ data/                   运行产物（gitignore）
│  └─ requirements.txt
├─ frontend/                  继承的 3D 与面板（已接内核）
└─ docs/kernel-live.png       实时界面截图
```

## 下一步

1. `commands`：命令 schema、前置校验、回读、幂等、补偿
2. `tools`：只读工具 + `solve_plan`，把 LP 接进内核
3. `harness`：Session、PolicyModel（无 LLM 也能跑）、权限门、trace
4. 接 LLM：`ModelAdapter`，跑通"观察→提案→授权→执行→回读"
5. 五场景 + 指标 + trace 回放

## 待定

- LLM 用哪家（DeepSeek / OpenAI / 本地 Ollama / 暂无）
- 答辩时间
- 对象保留充电站 3D，还是换成论文的小区微网
