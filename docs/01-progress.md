# PVSC-Agent 当前成果与内核设计

> 版本：0.5.0-report ｜ 日期：2026-11-23
> 仓库：`D:\DSH Workspace\PVSC-Agent`
> 0.3 追加：commands / tools / MVP Harness 已实现，详见 [02-commands-tools-harness.md](02-commands-tools-harness.md)。
> 0.4 追加：自动异常改走 PolicyModel（0 token），手动巡检仍用 DeepSeek；仿真固定 7 个虚拟日，到期自动停止。

## 0. 一页速览

新仓库只继承旧项目的**前端界面**和**日前 LP 模型**，其余文档、证据、旧仿真内核全部舍弃。
0.2 完成**孪生内核**：虚拟时钟、SQLite 事件流、SSE、车辆到达控制、充电会话、储能、随机异常、状态快照，并把旧前端接回实时数据。
0.3 完成**命令层、工具层、MVP Harness**：命令校验/回读/幂等/补偿、10 个工具、DeepSeek 适配器、PolicyModel 兜底、权限门、trace、异常 watcher、钉钉真消息（可模拟兜底）。
0.4 完成**策略自动 + 7 日时间窗**：自动异常走 PolicyModel（0 token），手动巡检走 DeepSeek；7 个虚拟日后暂停并停止 watcher，重启从第 1 天开始。
0.4.1 补齐**指标/日报/插单/Token 面板/人工审批**：暂停时 watcher 与进行中会话一起冻结，恢复后续跑。

| 能力 | 状态 |
|---|---|
| 前端 3D / KPI / 事件流 | ✅ 已接内核实时数据 |
| 日前 LP（96 段 × 15 min） | ✅ 已解耦，可独立求解 |
| 孪生内核（时钟/到达/会话/储能/异常） | ✅ 0.2 完成 |
| 事件流（append-only + SSE） | ✅ 完成 |
| 领域异常（注入 + 生命周期） | ✅ 完成（**注入式，不是检测式**） |
| 命令执行器（校验/回读/幂等/补偿） | ✅ 0.3 完成 |
| 工具层（10 个工具） | ✅ 0.3 完成 |
| Agent Harness（Session/Model/Permission/Trace） | ✅ 0.3 MVP |
| 自动异常策略 / 手动 LLM | ✅ 0.4 完成（PolicyModel / DeepSeek） |
| 7 日仿真时间窗 | ✅ 0.4 完成（到期暂停、停止 watcher） |
| DeepSeek / OpenAI 兼容适配 | ✅ 适配器完成；无 key 时 PolicyModel 兜底 |
| 运维通知 | ✅ 钉钉真消息（可选）+ 模拟兜底 |
| 指标 API / 日报 PDF | ✅ `/api/metrics` + Edge 单页 PDF |
| 排队插单 | ✅ 队首优先 + 事件/指标 |
| Token 用量面板 | ✅ Agent Console 实时汇总 |
| 人工审批 | ✅ 自动/人工切换 + 逐条批准 |
| 暂停语义 | ✅ watcher/会话冻结，恢复后续跑 |
| 异常检测 / 确认 / 关闭 | ⬜ 未做 |
| Agent Console UI | ✅ 0.3 完成（顶栏入口/会话/工具卡/审批/trace） |

![实时界面](kernel-live.png)

---

## 1. 项目现状

### 1.1 从哪里来

旧项目 `../PVSC-Twin` 已经保留不动。新仓库只迁移：

| 继承 | 舍弃 |
|---|---|
| `frontend/src/three`、`components`、样式与类型 | 旧 `docs/01`–`05`、证据 JSON、截图 |
| `backend/app/models/lp_plan.py`（已去 Engine/Store 依赖） | 旧仿真内核（engine / db / bus / api / SSE） |
| `backend/app/config.py`（站级参数、电价、车型） | 旧工具脚本与测试、旧构建产物 |

### 1.2 现在有什么

- **一层可运行的世界**：光伏、储能、6 台直流桩、车辆到达、充电会话、功率平衡。
- **一条可追溯的事件流**：每个 step 一个事务，事件落 SQLite，提交后才推 SSE。
- **一套可复现的随机机制**：到达、车型、异常、天气、杂项五条独立随机流。
- **一套有边界的异常机制**：4 类随机异常，有 subject、severity、duration、影响和恢复。
- **一个能看的界面**：旧 3D/看板通过兼容接口接回实时状态，事件流能被翻译成人话。
- **一份可复算的 LP**：日前计划仍可独立运行，作为后续 `solve_plan` 工具的底座。

### 1.3 还没做什么

- **异常检测**（当前异常是随机注入，不是从遥测里判断出来的）
- 异常确认 / 关闭 / 升级
- 真实 DeepSeek 4.1 flash 联调（需要 API key）
- Q2–Q4 优化模型、滚动重规划
- 指标 API、五场景脚本、P95/Soak

---

## 2. 架构与代码地图

目标架构仍是 Agent 中心，0.3 已经补到 L3：

```
L4 交互面     旧前端（3D/看板/事件流）        ← 已接
L3 Harness    Session/Model/Permission/Trace   ← 0.3 MVP
L2 Tools      10 个工具 + 场景注入             ← 0.3
L1 Kernel     时钟/状态/事件/命令执行器        ← 0.2/0.3
L0 World      光伏/储能/充电/负荷模型          ← 0.2 最小实现
```

详细模块边界见 [`../ARCHITECTURE.md`](../ARCHITECTURE.md)。

| 模块 | 文件 | 职责 |
|---|---|---|
| 事件模型 | `backend/app/kernel/events.py` | 事件类型注册、`Event` |
| 事件存储 | `backend/app/kernel/store.py` | SQLite append-only、seq、WAL、事务 |
| 事件总线 | `backend/app/kernel/bus.py` | SSE 扇出，慢客户端丢最旧帧 |
| 随机流 | `backend/app/kernel/random.py` | SeedSequence 派生 5 条独立流 |
| 到达模型 | `backend/app/kernel/arrivals.py` | 非齐次泊松 + 需求因子 + 护栏 |
| 异常引擎 | `backend/app/kernel/anomalies.py` | 4 类异常、触发、影响、恢复 |
| 状态对象 | `backend/app/kernel/state.py` | Vehicle / Session / Charger / Bess |
| 仿真主循环 | `backend/app/kernel/simulator.py` | 一步一事务，世界演进 |
| 实时运行器 | `backend/app/kernel/runner.py` | 200 ms 一步，按倍速推进 |
| 运行时单例 | `backend/app/kernel/runtime.py` | 给 API 层用 |
| CLI | `backend/app/kernel/demo.py` | 离线跑一天并打印摘要 |
| 自检 | `backend/tools/kernel_check.py` | 完整性/到达/异常/可复现/压力 |
| 命令层 | `backend/app/commands/` | schema、校验、幂等、回读、补偿 |
| 工具层 | `backend/app/tools/` | 白名单、JSON Schema、读写权限、钉钉通知 |
| Harness | `backend/app/harness/` | Session、Model、Policy、Permission、Trace、Watcher |
| 自检 | `backend/tools/agent_check.py` | 命令/工具/权限/异常处置/trace |

---

## 3. 孪生内核

### 3.1 时钟与步进

- 虚拟起点：`2026-11-10T05:30:00+08:00`（`config.SIM_START`）
- 离线步长：`KERNEL["tick_s"] = 30` 秒
- 实时运行：墙钟 200 ms 一步，虚拟步长 = `speed × 0.2` 秒
- 倍速范围：1–900；顶栏提供 1/10/60/300

一次 `step(dt)` 的顺序固定：

```
推进时钟 → 环境(PV/温度) → 异常(raise/clear) → 到达 → 派桩
→ 充电 → 储能 → 功率平衡 → 快照 → 事务提交 → 发布事件
```

### 3.2 事件流

- 表结构：`event_log(seq, t_virtual, t_wall, type, subject, payload, mode)`
- `seq` 自增，是排序、续传、去重的唯一依据
- **一个 step = 一个 SQLite 事务**：事件、订单、快照要么一起成功，要么一起回滚
- 提交成功后才 `bus.publish()`，避免“前端看到了、库里没有”
- 单步失败：回滚 → 写一条 `kernel.error` → 再抛出；runner 记录后继续
- SSE 支持 `Last-Event-ID` 续传；断线按 `seq` 补齐
- `state.snapshot` 每 60 虚拟秒写一条，供曲线与回放使用

事件类型（`events.py` 注册，写错类型直接拒绝）：

```
session.requested / rejected / started / plugged / completed / ended / aborted
charger.state_changed / bess.state_changed
anomaly.raised / anomaly.cleared
station.derated / state.snapshot / kernel.error
clock.speed / clock.paused
```

### 3.3 状态快照

`Simulator.snapshot()` 返回：

- `t_virtual / mode / clock / tariff`
- `pv / bess / ev / station`
- `chargers`（含当前会话、SOC、目标、进度）
- `anomalies`（当前 active 列表）
- `alarms`（给旧 UI 的兼容视图）
- `counters`（当日）与 `totals`（本次运行累计）

### 3.4 随机流

`SeedSequence(seed).spawn(5)` 派生：

| 流 | 用途 |
|---|---|
| `arrivals` | 泊松到达、小时需求因子 |
| `vehicle` | 车型、初始 SOC、目标 SOC、车牌 |
| `anomaly` | 异常是否发生、类型、时长 |
| `weather` | 天气扰动（预留） |
| `misc` | 其他抖动 |

分开的原因：换异常策略不会让车流整体错位，A/B 对比才公平。

---

## 4. 车辆到达控制

### 4.1 模型

`ArrivalModel` 用非齐次泊松：

```
λ(t) = ARRIVAL_RATE[hour] × ARRIVAL_SCALE × hour_factor × congestion_factor
```

- `ARRIVAL_RATE`：24 个小时的期望到达数
- `ARRIVAL_SCALE = 2.6`
- `hour_factor`：每小时抽一个 `N(1.0, 0.10)`，截断到 `[0.78, 1.22]`
- `congestion_factor`：队列 ≥1 → 0.8；≥3 → 0.5；≥6 → 0.15；全空 → 1.15

### 4.2 三层护栏

| 护栏 | 值 | 作用 |
|---|---:|---|
| 单 tick 上限 | `max(1, dt//120+1)` | 防止一步抽出多辆 |
| 任意 10 分钟 | ≤ 8 辆 | 防止短时尖峰 |
| 任意小时 | ≤ 24 辆 | 防止整点爆发 |
| 队列上限 | 8 辆 | 满了记 `session.rejected` |

### 4.3 实际效果（7 天，seed=20261123）

| 指标 | 结果 |
|---|---|
| 单日到达 | 101–120 辆 |
| 7 天到达尝试 | 786 |
| 最大排队 | 6 |
| 任意 10 分钟峰值 | 7 |
| 正常场景拒绝 | 0（反馈先把需求压下来了） |
| 压力场景（到达 ×6、队列 4） | 出现 `session.rejected`，队列仍受控 |

> 正常场景没有拒绝不是“护栏没生效”，而是拥挤反馈提前把到达强度降下来了；
> 压力场景专门验证了队列满时的拒绝路径。

---

## 5. 充电会话与储能

会话状态机：

```
requested → started(arriving) → plugged(charging) → completed(done) → ended
                                      ↘ aborted（桩故障）
```

- 派桩后 `PLUG_DELAY_S = 150 s` 才插枪；期间功率为 0
- 充满后 `done_hold_s = 180 s` 才离场，给倒车出位留时间
- 离场后 `CLEARING_S = 180 s` 车位空置
- 充电功率 = `min(桩额定, 车最大) × CC-CV 曲线(soc)`
- 需量约束：EV 功率会让关口超过箱变时按比例降额，并记 `station.derated`
- 储能：谷充、峰放、光伏富余时吸收；SOC ∈ [0.10, 0.90]，单向效率 0.95
- 功率平衡：`p_grid = p_ev + p_aux − p_pv − p_bess`

---

## 6. 领域异常定义

### 6.1 定义

> **领域异常（domain anomaly）** 是虚拟电站在某一虚拟时间区间内，由设备、环境或电网侧原因造成的、具有明确 `subject`、`severity`、持续时间和可观测影响的非正常状态片段。
>
> 它以 `anomaly.raised` 进入事件流，以 `anomaly.cleared` 离开；在 active 期间通过影响系数或设备状态改变世界，但不直接改写会话电量。
>
> 它**不等同于告警**，也**不等同于异常检测结果**：它是“异常事件”本身，告警是界面投影，检测是未来要补的上游。

### 6.2 与其它事件的区别

| 事件 | 是不是领域异常 | 说明 |
|---|---|---|
| `anomaly.raised` / `anomaly.cleared` | **是** | 异常本体的开始/结束 |
| `charger.state_changed` / `bess.state_changed` | 否 | 异常或恢复带来的**后果** |
| `station.derated` | 否 | 控制动作，可能由需量或异常触发 |
| `session.rejected` | 否 | 排队满的业务边界事件 |
| `kernel.error` | 否 | **内核异常**：代码/事务/单步失败，不是设备异常 |

### 6.3 四类异常

定义在 [`../backend/app/config.py`](../backend/app/config.py) 的 `ANOMALY_SPECS`：

| kind | subject | 权重 | 时长 | 级别 | 影响 |
|---|---|---:|---:|---|---|
| `charger.fault` | 某台 `DC-0x` | 0.40 | 300–1200 s | warning | 桩停用；正在充的会话 `aborted` |
| `bess.over_temp` | `BESS-01` | 0.20 | 600–1800 s | critical | PCS 降额到 25% |
| `pv.cloud_drop` | `PV-01` | 0.25 | 300–900 s | info | 光伏出力 ×0.35 |
| `grid.overload` | `TR-01` | 0.15 | 120–600 s | warning | 充电负荷 ×0.70 |

权重只是相对概率；发生总频率由 `KERNEL["anomaly_per_day"] = 6.0` 控制。

### 6.4 触发机制

`AnomalyEngine.update(now, dt, charger_ids)`：

```
1. 先把 now >= until 的异常标为 cleared
2. 如果 active 数 < anomaly_max_active(2)：
     危险率 hazard = 6 / 86400  (每秒)
     本 tick 发生概率 = 1 − exp(−hazard × dt)
     以该概率抽一次
3. 按权重抽 kind
4. 同一个 subject 不重复；桩故障只从当前无故障的桩里抽
5. 时长在区间内均匀抽整数秒
6. 生成 id = anom_00001（计数器，不是 uuid）
```

30 秒步长下，单 tick 发生概率约 **0.208%**，期望 **6 条/天**；同时最多 2 条。

### 6.5 生命周期

```
t0                         t0 + duration
│                                │
anomaly.raised ─────────────── anomaly.cleared
│                                │
active.append                active.remove
apply effect                 restore effect
snapshot 里可见              snapshot 里消失
```

- `raised` 事件先发，再应用影响；`cleared` 先恢复，再发事件。
- 每个 tick 都会根据 active 集合重算 `pv_factor / bess_factor / ev_factor / faulted_chargers`。
- `charger.fault` 会中止正在充的会话；如果会话已经 `done`，走正常离场，不记 `aborted`（避免 completed/aborted 同时出现）。
- `bess.over_temp` 把 `bess.state` 标成 `derated`；恢复时回到 `standby`，由调度再决定充/放。
- `pv.cloud_drop` / `grid.overload` 只改系数，不单独发设备状态事件。

### 6.6 事件格式

`anomaly.raised`：

```json
{
  "seq": 1842,
  "t_virtual": "2026-11-10T14:12:30+08:00",
  "type": "anomaly.raised",
  "subject": "DC-03",
  "payload": {
    "anomaly_id": "anom_00007",
    "kind": "charger.fault",
    "subject": "DC-03",
    "severity": "warning",
    "detail": "充电桩功率模块/通信异常，桩暂停服务",
    "duration_s": 734,
    "until": "2026-11-10T14:24:44+08:00"
  }
}
```

`anomaly.cleared`：

```json
{
  "seq": 1910,
  "t_virtual": "2026-11-10T14:24:30+08:00",
  "type": "anomaly.cleared",
  "subject": "DC-03",
  "payload": {
    "anomaly_id": "anom_00007",
    "kind": "charger.fault",
    "subject": "DC-03",
    "duration_s": 734
  }
}
```

### 6.7 当前边界（重要）

1. **是注入，不是检测**：异常由随机引擎生成，不是从遥测阈值反推出来的。
2. `bess.over_temp` 不是“温度超过 40℃ 才触发”，而是触发后把 PCS 降额、把状态标成 `derated`。
3. `grid.overload` 不是“实际负荷越限才触发”，只是一段随机时间窗；真正的越限降额走 `station.derated`。
4. 没有 `acknowledged` / `closed` / 升级 / 关联分析；`severity` 目前只影响 UI 颜色。
5. active 异常只在内存里；事件落库，但进程重启后 active 状态不恢复（DB 默认也会重置）。
6. `anomaly_id` 是进程内计数器，重启后从 1 开始。
7. 没有异常检测、异常评分、根因分析、异常与命令/处置的联动。

### 6.8 如何新增一类异常

1. 在 `config.ANOMALY_SPECS` 加一项：`weight / duration / severity / detail`；
2. 在 `anomalies.SUBJECT_OF` 里给它固定 subject（如果是场站级设备）；
3. 在 `AnomalyEngine.effects()` 里加影响系数；
4. 如果是设备级异常，在 `Simulator._apply_anomaly` / `_restore_anomaly` 里加应用/恢复逻辑；
5. 在 `events.EVENT_TYPES` 里补必要的新事件类型；
6. 在 `kernel_check.py` 里补断言（时长、并发、raise/clear 配对）；
7. 在 `frontend/src/eventText.ts` 里补中文文案。

---

## 7. 验证与证据

### 7.1 7 天自检（seed=20261123）

| 检查 | 结果 |
|---|---|
| 事件总数 | 14,281 |
| `seq` 严格递增 / 无重复 | ✅ |
| 事件类型均已注册 | ✅ |
| `kernel.error` | 0 |
| 单日到达 | 101–120 辆 |
| 10 分钟峰值 | 7（上限 8） |
| 最大排队 | 6（上限 8） |
| 到达 786 / 完成 778 / 中止 8 | ✅ |
| 异常 raise | 45（约 6.4 条/天） |
| 同时异常 | ≤ 2 |
| 异常时长 | 全部在配置区间 |
| 异常 raise/clear | 配对；结束时仍在 active 的 ≤2 |
| 同种子事件流 | 逐条 hash 完全一致 |
| 换种子 | 事件流不同 |
| 压力场景（到达 ×6、队列 4） | 出现拒绝；队列仍 ≤4；无内核错误 |

完整输出：[`kernel-check.txt`](kernel-check.txt)。

### 7.2 日前 LP

| 场景 | 总费用 | 峰值 |
|---|---:|---:|
| 默认解析负荷 | 4,153.06 元/日 | 320.1 kW |
| 注入 300 kW 恒定负荷 + 零光伏 | 5,448.51 元/日 | 420.7 kW |

96 段 × 15 min，HiGHS 求解，已与旧 Engine / Store 解耦。

### 7.3 界面

旧前端已通过兼容接口接回内核：

- `/api/stream` → 实时 `event` + `state`
- `/api/state` → 全量快照
- `/api/series` → 从 `state.snapshot` 组曲线
- `/api/control/speed`、`/api/control/pause` → 控制

截图：[`kernel-live.png`](kernel-live.png)（17:51，4 枪充电、事件流 50 条、3D 车辆）。

---

## 8. 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 存活、虚拟时间、seq、SSE 客户端数 |
| GET | `/api/kernel/state` | 全量快照（`/api/state` 兼容） |
| GET | `/api/kernel/events?since=&limit=` | 按 seq 增量拉事件 |
| GET | `/api/kernel/stats` | 事件统计、到达护栏、异常计数 |
| GET | `/api/kernel/stream` | SSE（`/api/stream` 兼容） |
| GET | `/api/series?metrics=...` | 从快照组曲线 |
| POST | `/api/kernel/speed` | `{"speed":60}` |
| POST | `/api/kernel/pause` | `{"paused":true}` |
| GET | `/api/plan` | 继承的日前 LP |
| GET | `/api/catalog` | 站级参数、车型、桩位、事件类型 |

---

## 9. 运行与复现

```powershell
cd "D:\DSH Workspace\PVSC-Agent"
.\start.cmd
# http://127.0.0.1:8000
```

```powershell
cd backend

# 7 天自检
python tools/kernel_check.py

# 离线跑一天，打印事件流摘要
python -m app.kernel.demo --hours 24

# 单独跑 LP
python -m app.models.lp_plan
```

默认每次启动清空事件表（`KERNEL_RESET=1`）；保留历史：

```powershell
$env:KERNEL_RESET="0"
```

---

## 10. 已知限制与下一步

### 当前限制

- 异常是注入式，不是检测式
- 真实 DeepSeek 已联调 `deepseek-flash`；复杂异常的 tool 提示词还需要调优
- 只有 Q1 日前 LP，没有 Q2–Q4、滚动重规划
- 无指标 API、五场景脚本、P95/Soak
- 无异常确认/关闭/升级
- active 异常不跨重启恢复
- 本地演示无认证；写操作已统一走 commands/tools，但 API 层没有登录/角色
- Agent Console 还没有会话筛选、trace 回放、工具卡重跑

### 下一步（按优先级）

1. **Agent Console 细节**：会话筛选、trace 回放、工具卡直接重跑
2. **真实 LLM 联调**：DeepSeek 4.1 flash + 工具调优 + 失败兜底演练
3. **异常检测**：`anomaly.detected` + `source` + 规则/统计检测 + ack/close
4. **Q2–Q4**：两阶段随机、滚动修正、实时电价
5. **五场景 + 指标 API + trace 回放**
6. **认证与角色**：operator / viewer / agent 的权限边界

> 0.3 的命令/工具/Harness 细节见 [02-commands-tools-harness.md](02-commands-tools-harness.md)。

---

## 附录 A：事件类型

```
clock.speed / clock.paused
kernel.error

session.requested / session.rejected
session.started / session.plugged
session.completed / session.ended / session.aborted

charger.state_changed / bess.state_changed / bess.override_cleared
anomaly.raised / anomaly.cleared
station.derated
state.snapshot

command.requested / command.validated / command.applied
command.verified / command.rejected / command.compensated

agent.session.started / agent.step / agent.tool_call
agent.proposal / agent.approved / agent.rejected
agent.final / agent.error

notification.sent
```

## 附录 B：关键参数

| 参数 | 值 |
|---|---:|
| 光伏装机 | 200 kWp |
| 储能 | 2 × 215 kWh，PCS 2 × 100 kW |
| 储能 SOC | 10%–90% |
| 储能效率 | 0.95 单向 |
| 直流桩 | 6 × 120 kW |
| 箱变 | 800 kVA × 0.95 = 760 kW |
| 电价 | 谷 0.31 / 平 0.72 / 峰 1.18 元/kWh |
| 上网电价 | 0.38 元/kWh |
| 到达期望 | 6 条异常/天；10 分钟 ≤8 辆；小时 ≤24 辆 |
| 队列上限 | 8 辆 |
