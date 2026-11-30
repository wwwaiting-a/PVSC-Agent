# PVSC-Agent

**光储充一体化充电站的数字孪生，以 Agent 为中心重构。**

> 不是“网页加一个外挂大模型 API”，  
> 而是“事件是事实、命令是意图、工具是动作面、Session 是工作单元、Trace 是证据、页面是投影”。

- 当前版本：`0.6.0`
- 运行地址：<http://127.0.0.1:8000>
- 旧项目：`../PVSC-Twin`（保留作为素材与历史版本）
- 新仓库只继承**前端界面**和**日前 LP 模型**，其余重新设计
- 深入文档：[ARCHITECTURE.md](ARCHITECTURE.md)、[docs/01-progress.md](docs/01-progress.md)、[docs/02-commands-tools-harness.md](docs/02-commands-tools-harness.md)
- **车辆建模手册**：[docs/vehicles.md](docs/vehicles.md)
- **车辆建模 Word**：[docs/PVSC-Agent-车辆建模.docx](docs/PVSC-Agent-车辆建模.docx)

![实时界面](docs/kernel-live.png)

![Agent 控制台](docs/agent-console.png)

![人工审批](docs/agent-approval.png)

![运行历史](docs/history.png)

---

## 0. 为什么它不是“网页 + 外挂 AI”

| 维度 | 传统网页 + AI 外挂 | 本项目 |
|---|---|---|
| 中心 | 页面 / 聊天框 | **Agent Session** |
| 事实源 | 页面状态、接口返回 | **event_log（append-only）** |
| 动作 | 直接调 API、改状态 | **Tools → Commands → 回读/补偿** |
| 触发 | 人点按钮 | **Watcher / 事件 / 人工巡检** |
| 权限 | 基本没有 | **读自动；写/外部需授权** |
| 证据 | 截图、控制台日志 | **trace + seq + 回读结果** |
| 模型 | 系统依赖 LLM | **PolicyModel 可离线兜底；LLM 可替换** |
| 页面 | 系统本体 | **只读投影 / 观察面** |
| 实时性 | LLM 直接参与业务 | **200ms 快环不经过 LLM** |

一句话：

> **页面可以关掉，Agent 仍然可以由事件驱动；模型可以不可用，系统仍然能按策略运行。**

---

## 1. 快速开始

### 1.1 启动

```powershell
cd "D:\DSH Workspace\PVSC-Agent"
.\start.cmd
# http://127.0.0.1:8000
```

如果 PowerShell 拦截未签名脚本，`start.cmd` 会只对本次调用绕过执行策略。

默认每次启动清空事件表（`KERNEL_RESET=1`）；保留历史：

```powershell
$env:KERNEL_RESET="0"
```

### 1.1.1 启动 / 停止快捷方式

桌面上已生成：

- **PVSC-Agent 启动**：启动服务，等待 `/api/health` 就绪后自动打开浏览器；
- **PVSC-Agent 停止**：只停止 8000 端口上的 PVSC-Agent Python 进程。

项目内等价命令：

```powershell
.\start-web.cmd   # 启动 + 打开浏览器
.\stop-web.cmd    # 停止 8000 端口服务
```

`stop-web.ps1` 会先检查 8000 端口占用者；如果占用者不是 Python/`run.py`，会拒绝停止，避免误杀其他程序。

### 1.2 `.env`

后端启动时自动加载项目根目录 `.env`（已 gitignore）。可直接复制 `.env.example`：

```ini
DEEPSEEK_API_KEY=sk-...
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-flash

AGENT_AUTO_RUN=1
AGENT_AUTO_APPROVE=1
AGENT_AUTO_ENGINE=policy
SIM_HORIZON_DAYS=7

DINGTALK_WEBHOOK=
DINGTALK_SECRET=
```

关键配置：

| 变量 | 默认 | 说明 |
|---|---|---|
| `DEEPSEEK_API_KEY` | 空 | 没有 key 自动退回 PolicyModel |
| `DEEPSEEK_MODEL` | `deepseek-flash` | 4.1 Flash 的实际 model id |
| `AGENT_AUTO_RUN` | `1` | 是否启动异常 watcher |
| `AGENT_AUTO_ENGINE` | `policy` | 自动异常走 PolicyModel（0 token）或 `llm` |
| `AGENT_AUTO_APPROVE` | `1` | 写/外部动作是否自动授权；UI 可切换 |
| `SIM_HORIZON_DAYS` | `7` | 仿真时间窗（虚拟日） |
| `DINGTALK_WEBHOOK` | 空 | 钉钉群机器人；空则模拟 |
| `DINGTALK_SECRET` | 空 | 钉钉加签密钥 |
| `KERNEL_DB` | `backend/data/kernel.db` | SQLite 路径 |
| `KERNEL_RESET` | `1` | 启动时清空事件表 |

### 1.3 7 个虚拟日

- 起点：`2026-11-10 05:30`
- 终点：`2026-11-17 05:30`
- 走满 7 个**虚拟日**后自动暂停，写 `kernel.horizon_reached`
- runner / watcher 停止；`agent/run`、`commands`、场景注入、插单返回 409
- 页面保留最终状态，可查看 trace / 事件流
- 重启后默认从第 1 天重新开始
- 60× 约 2h48m；300× 约 34min 走完 7 天

### 1.4 钉钉真消息

```ini
DINGTALK_WEBHOOK=https://oapi.dingtalk.com/robot/send?access_token=...
DINGTALK_SECRET=SEC...
```

联调：

```powershell
cd backend
python tools/notify_check.py --dingtalk
```

未配置或失败时自动落回模拟工单；不会假装成功。当前只做钉钉通知，**没有电话功能**。

---

## 2. 总体架构

```text
┌──────────────────────────────────────────────────────────────┐
│ L5 交互面                                                     │
│ 3D / KPI / 事件流 / 排队 / Agent Console / CLI / PDF 日报      │
│ REST + SSE                                                    │
└──────────────────────────────▲───────────────────────────────┘
                               │ state / event / session
┌──────────────────────────────┴───────────────────────────────┐
│ L4 Agent Harness                                              │
│ Session · Context · Model · Permission · Loop · Trace         │
│ Watcher · 自动/人工审批 · 暂停检查点                            │
│                                                                │
│ observe → plan → propose → authorize → execute → verify        │
└──────────────────────────────▲───────────────────────────────┘
                               │ tool calls / results
┌──────────────────────────────┴───────────────────────────────┐
│ L3 Tools                                                      │
│ ToolRegistry · ToolSpec · 10 个工具 · NotificationProvider     │
│ 读 / 写 / external；白名单 + JSON Schema                       │
└──────────────────────────────▲───────────────────────────────┘
                               │ commands
┌──────────────────────────────┴───────────────────────────────┐
│ L2 Command Plane                                              │
│ Command schema · Executor · 校验 · 幂等 · 回读 · 补偿          │
└──────────────────────────────▲───────────────────────────────┘
                               │ state changes
┌──────────────────────────────┴───────────────────────────────┐
│ L1 Kernel                                                     │
│ 虚拟时钟 · 状态 · event_log · SSE bus · Runner                 │
│ Simulator · 到达 · 会话 · 储能 · 异常/故障注入                  │
└──────────────────────────────▲───────────────────────────────┘
                               │ physical/business models
┌──────────────────────────────┴───────────────────────────────┐
│ L0 World                                                      │
│ 光伏 / 储能 / 充电桩 / 车辆 / 负荷 / 日前 LP                    │
└──────────────────────────────────────────────────────────────┘
```

依赖方向只能向下：

```text
L5 → API → L4 → L3 → L2 → L1 → L0
```

Agent 永远不能直接访问 L1/L0；它只能看到 L3 的工具。

### 2.1 双环路

| 环路 | 周期 | 谁在跑 | 允许 LLM？ |
|---|---|---|---|
| 快环 | 200ms 实时 tick | 物理模型、状态机、功率平衡、事件落库 | **不允许** |
| 慢环 | 事件 / 决策点 / 用户提问 | Harness：观察、诊断、提案、授权、执行 | 允许（自动异常默认 PolicyModel） |

原因：LLM 的秒级延迟和不确定性不能污染 200ms 的仿真。Agent 只在“该做决定”的时候进来。

### 2.2 数据流

```text
Kernel step
  → event_log(append-only)
  → SSE
  → 3D / KPI / 事件流 / Agent Console

异常 / 人工巡检
  → AgentSession
  → Context + tools schema
  → PolicyModel / DeepSeek
  → tool_calls
  → CommandExecutor
  → Kernel state
  → 回读 → verified / compensated
  → notification.sent
  → agent.final
  → trace JSON
```

---

## 3. 分层定义

| 层 | 目录 | 一句话定义 | 不做什么 |
|---|---|---|---|
| **L5 交互面** | `backend/app/main.py`、`frontend/` | 把状态、事件、会话投影成人能看/能点的界面 | 不持有业务事实，不直接改世界 |
| **L4 Agent Harness** | `backend/app/harness/` | 用 Session 管理“观察→决策→授权→执行→复盘的完整工作单元” | 不写 HTTP、不直接碰状态、不绕过工具 |
| **L3 Tool Plane** | `backend/app/tools/` | Agent 唯一能看到的动作面：schema、白名单、权限、外部适配 | 不直接改状态；写操作必须转给 L2 |
| **L2 Command Plane** | `backend/app/commands/` | 把“意图”变成可校验、可回读、可补偿的事务 | 不理解自然语言，不调用 LLM |
| **L1.5 Detection** | `backend/app/detection.py` | 持续读 L1 遥测快照，连续条件成立后写 `anomaly.detected` | 不读注入标签、不调 LLM、不改状态、不直接开 Agent |
| **L1 Kernel** | `backend/app/kernel/` | 维护虚拟世界：时钟、状态、事件、到达、会话、储能、异常 | 不调用 LLM，不做 UI，不做权限 |
| **L0 World** | `backend/app/config.py`、`backend/app/models/` | 物理/业务模型与参数：光伏、储能、车辆、负荷、LP | 不产生事件，不做决策 |

### L0：World / 物理与业务模型

- 站级参数：200 kWp 光伏、2×215 kWh 储能、6×120 kW 直流桩、800 kVA 箱变
- 分时电价、车型库、到达率曲线、光伏温度系数
- 日前 LP（96 段 × 15 min）
- 只提供公式、参数、数据；不持有运行状态

**定义：世界的“物理定律和业务规则”。**

### L1：Kernel / 孪生内核

- 虚拟时钟 `t_virtual`、倍速、暂停、7 日时间窗
- 非齐次泊松到达、需求因子、拥挤反馈、三层护栏
- 充电会话：requested → started → plugged → completed/aborted → ended
- 储能 SOC/功率/温度、光伏、关口平衡
- 异常/故障注入（仅作为 Ground Truth 测试夹具）
- SQLite `event_log`：append-only、单调 seq、一个 step 一个事务
- EventBus/SSE：提交成功后才推送
- Runner：墙钟 200ms 一步，按倍速推进

**定义：维护“世界现在是什么”，并把它变成不可变事件。**

### L1.5：Detection / 持续检测

`DetectionService` 是独立协程，每 1 秒读一次快照：

- BESS：`t_cell >= 40℃`
- 充电桩：`state == fault`
- 光伏：`factor < 0.60`
- 关口：`load_rate >= 0.85`

连续 2 个样本异常才确认，连续 3 个样本正常才清除；确认后写 `anomaly.detected`，由 L4 的 watcher 唤起 PolicyModel。

它**不读** `anomaly_id`、注入标签或 `sim.anomalies`；注入仍保留，但只用于验证检测效果。检测器是规则型，不是学习型。

**定义：把“遥测模式”变成“异常事件”，但不做决策。**

### L2：Command Plane / 命令层

命令是**写世界的唯一合法意图**：

| 动作 | 作用 |
|---|---|
| `set_bess_power` | 储能短期功率覆盖（正放/负充，60–3600s） |
| `clear_bess_override` | 清除覆盖，回自动调度 |
| `set_charger_limit` | 单桩功率上限 0–120 kW |

生命周期：

```text
requested → validated → applied → verified
                    ↘ rejected
                    ↘ compensated（回读不一致）
```

特性：

- JSON Schema + 业务校验双层校验
- 幂等键；重复请求不重复执行
- 应用后回读快照；不一致自动补偿
- Agent 发起的命令必须有 `approved_by`
- 每个阶段都写 `command.*` 事件

**定义：把“想做什么”变成“可验证地做了什么”。**

### L3：Tool Plane / 工具层

Agent 只能通过工具行动。工具是白名单 + JSON Schema + 权限声明。

10 个工具：

| 类型 | 工具 |
|---|---|
| 读 | `read_state`、`read_series`、`list_events`、`get_metrics`、`read_anomalies`、`solve_plan` |
| 写 | `set_bess_power`、`set_charger_limit`、`clear_bess_override` |
| 外部 | `notify_maintenance` |

权限：

- `read`：自动执行
- `write` / `external`：默认需要授权；`AGENT_AUTO_APPROVE=1` 时可自动批准

外部工具由 `NotificationProvider` 执行：

```text
钉钉群机器人 → 通用 MAINTENANCE_WEBHOOK_URL → 模拟
```

**定义：Agent 能“看见/操作”的全部世界接口。**

### L4：Agent Harness / 智能体运行时

- `AgentSession`：一次工作单元，含 trigger、model、steps、pending、usage、final
- `Context`：站级摘要 + 异常 + 工具 schema；不塞整库
- `ModelAdapter`：`DeepSeekAdapter` / `PolicyModel`
- `Permission`：读自动；写/外部进入 `needs_approval`
- `Loop`：model.chat → tool_calls → 授权/执行 → tool result → 最终文本
- `Trace`：每步模型输出、工具参数/结果、耗时、usage、审批
- `Watcher`：监听 `anomaly.raised`，自动开 PolicyModel 会话
- 暂停检查点：时钟暂停时，会话在安全点进入 `paused`，不调用工具/不发通知

模型分工：

```text
自动异常 → PolicyModel（0 token，固定预案）
手动巡检 → DeepSeek（按需，可解释/可总结）
LLM 失败 → PolicyModel 兜底
```

**定义：让 Agent 有记忆、有预算、有权限、有证据地完成一次任务。**

### L5：Surface / 交互面

- 3D 场景：光伏车棚、储能、6 个充电桩、车辆、功率曲线
- KPI + 事件流 + 排队 + 告警
- Agent Console：Session、工具卡、审批卡、trace、Token 面板、自动/人工切换
- 场景按钮：储能过温 / 桩故障 / 关口越限
- 设备点击：`DC-0x` / `BESS-01` / `PV-01` / `TR-01` → 3D 相机聚焦
- 排队“插单”：队首优先 + 事件/指标
- 日报 PDF：`GET /api/report/daily.pdf`
- REST/SSE/CLI

**定义：人和系统之间的投影层，不持有事实。**

### 横切关注点

| 关注点 | 实现 |
|---|---|
| 事件溯源 | `event_log` + 单调 seq + SSE 续传 |
| 审计 | `agent.*` / `command.*` / `notification.sent` + trace JSON |
| 权限 | 工具权限 + 命令层 `approved_by` 二次校验 |
| 成本 | 自动 PolicyModel 0 token；Token 面板 |
| 可复现 | 全局 seed、计数器 ID、同一 seed 事件流一致 |
| 降级 | 无 key / 无网络 / 无钉钉 → PolicyModel / 模拟 |

---

## 4. 核心机制

### 4.1 事件是事实

- `event_log(seq, t_virtual, t_wall, type, subject, payload, mode)` 只追加
- 一个 `step()` = 一个 SQLite 事务
- 提交成功后才 `bus.publish`，页面不会先看到“未提交的世界”
- 单步失败：回滚 → 写 `kernel.error` → 抛出；runner 继续
- SSE 支持 `Last-Event-ID` 续传

事件类型覆盖：时钟、车辆、会话、设备、命令、Agent、通知、异常、快照、7 日收口。

### 4.2 命令是意图

Agent 不直接改 `BESS.override_kw` 或 `Charger.limit_kw`：

```text
Agent → Tool → Command → CommandExecutor → Kernel
```

执行器负责：

- schema / 业务校验
- 幂等
- 应用
- 回读快照
- 不一致补偿
- 事件

这样“模型说它做了”变成“系统证明它做了”。

### 4.3 工具是动作面

- 白名单：不在 `ToolRegistry` 里的工具不能调用
- JSON Schema：参数类型/范围在模型之外再校验一次
- 权限：`read` / `write` / `external`
- 外部通知：钉钉加签、失败模拟、`notification.sent` 事件

### 4.4 Session 是工作单元

一次 Session 包含：

```text
trigger / actor / model / steps / pending / usage / final / trace
```

所有工具调用、审批、命令、通知都挂在 Session 上。  
Session 是可审计、可授权、可回放的，不是“聊天记录”。

### 4.5 PolicyModel 与 DeepSeek

| 场景 | 模型 | token |
|---|---|---|
| 自动异常 | PolicyModel | **0** |
| 手动巡检/解释 | DeepSeek `deepseek-flash` | 按调用 |
| LLM 超时/无 key | PolicyModel | 0 |

PolicyModel 是确定性的“预案执行器”，DeepSeek 是“解释/诊断器”。  
这样既保留 AI 能力，又不会让后台异常持续烧 token。

### 4.6 暂停与 7 日窗口

暂停：

- runner 停止 step
- watcher 不再读取/新建异常会话
- 进行中的会话在安全点进入 `paused`，不再调用工具/发通知
- 写 `agent.paused` / `agent.resumed`
- 暂停期间新的 Agent/命令/场景/插单请求返回 409
- 继续后从暂停点恢复

7 日窗口：

- 到 `2026-11-17 05:30` 自动暂停
- 写 `kernel.horizon_reached`
- runner / watcher 停止
- 重启后从第 1 天重新开始

### 4.7 通知

```text
notify_maintenance
  → NotificationProvider
      → 钉钉群机器人（真消息，支持加签）
      → 通用 MAINTENANCE_WEBHOOK_URL
      → 模拟工单
  → notification.sent（channel/provider/status/simulated/error）
```

钉钉消息包含：级别、设备、虚拟时间、异常 ID、详情、PVSC-Agent 来源。  
未配置时模拟；失败不静默；**没有电话功能**。

### 4.8 指标与日报

`GET /api/metrics?day=` 从 `event_log` / session 事件重算：

- 完成率、完成/开始/中止/active
- 平均等待、平均充电、平均延期
- 设备利用率（时长口径）
- 最大排队、当前排队
- 插单次数、插单车平均等待
- 异常 raised / active
- EV 电量、光伏电量、电费、峰值需量、储能 SOC

`GET /api/report/daily.pdf` 用 Edge headless 渲染单页 A4：

- KPI 网格
- 能量与成本
- Agent token 用量
- 最近会话
- active 异常

---

## 5. 功能清单

### 5.1 内核

- [x] 虚拟时钟、倍速、暂停、7 日窗口
- [x] 非齐次泊松到达 + 需求因子 + 拥挤反馈
- [x] 10 分钟/小时/队列容量护栏
- [x] 充电会话全生命周期
- [x] 光伏、储能、关口功率平衡
- [x] 4 类异常注入：桩故障、储能过温、光伏骤降、关口越限（Ground Truth 测试夹具）
- [x] DetectionService：持续读遥测，确认后写 `anomaly.detected`
- [x] SQLite 事件流 + SSE + 续传
- [x] 可复现：同 seed 事件流一致

### 5.2 命令 / 工具

- [x] 3 个写命令
- [x] 校验、幂等、回读、补偿
- [x] 10 个工具
- [x] 读写/外部权限
- [x] 钉钉真消息 + 模拟兜底

### 5.3 Agent Harness

- [x] Session / Context / Model / Permission / Loop / Trace
- [x] DeepSeek function calling
- [x] PolicyModel 离线兜底
- [x] 自动异常 PolicyModel（0 token）
- [x] 检测事件驱动，不直接读注入标签
- [x] 手动巡检 DeepSeek
- [x] 人工审批 / 自动授权切换
- [x] 暂停冻结会话
- [x] Token 用量汇总
- [x] Watcher 去重 / 7 日停止
- [x] Session 持久化到 SQLite + 运行历史页

### 5.4 交互面

- [x] 3D 场景 + 设备聚焦
- [x] KPI / 功率曲线 / 事件流 / 排队 / 告警
- [x] Agent Console：会话、工具卡、审批卡、trace
- [x] Token 面板
- [x] 场景按钮：过温 / 桩故障 / 关口越限
- [x] 排队插单按钮
- [x] 日报 PDF 按钮
- [x] 自动/人工审批切换
- [x] 暂停时显示“已暂停”会话状态
- [x] 顶栏“历史”页：从 SQLite 读取 Session、步骤、trace、token
- [x] 顶栏“检测器”状态：运行中 / N 个异常

### 5.5 指标 / 报告

- [x] `/api/metrics`
- [x] `/api/report/daily.pdf`
- [x] 插单埋点（inserted/priority 事件）
- [x] 平均延期（ETA vs 实际）
- [x] 事件/会话/trace 证据

---

## 6. 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 存活、虚拟时间、seq、模型名、7 日终点 |
| GET | `/api/kernel/state` | 全量快照（`/api/state` 兼容） |
| GET | `/api/kernel/events?since=&limit=` | 增量事件 |
| GET | `/api/kernel/stream` | SSE（`/api/stream` 兼容） |
| GET | `/api/series?metrics=...` | 从快照组曲线 |
| POST | `/api/kernel/speed` / `pause` | 倍速 / 暂停（暂停同时冻结 Agent） |
| POST | `/api/kernel/queue/insert` | 插单到队首 |
| GET | `/api/metrics?day=` | 当天指标 |
| GET | `/api/report/daily.pdf` | 当天 PDF 日报 |
| GET | `/api/agent/config` | 模型、key、auto 配置 |
| GET | `/api/agent/tools` | 10 个工具 schema |
| GET | `/api/agent/sessions` | 最近会话（含自动/手动） |
| GET | `/api/agent/sessions/{id}` | 完整会话/trace |
| POST | `/api/agent/run` | 手动触发会话 |
| POST | `/api/agent/approve` | 批准/拒绝 pending 动作 |
| POST | `/api/agent/mode` | 自动授权 / 人工审批 |
| GET | `/api/agent/usage` | Token 总/今日/本次/自动/手动 |
| GET | `/api/history/sessions` | SQLite 运行历史列表 |
| GET | `/api/history/sessions/{id}` | SQLite 历史会话详情 |
| POST | `/api/commands` | 运维直接命令 |
| POST | `/api/scenario/anomaly` | 注入异常（演示/验证） |
| GET | `/api/plan` | 日前 LP |

---

## 7. 自检与证据

```powershell
cd backend

# 7 天事件流、到达、异常、可复现、压力
python tools/kernel_check.py

# 命令、工具、权限、异常处置、trace、LLM 兜底
python tools/agent_check.py

# 检测服务：遥测 -> anomaly.detected
python tools/detection_check.py

# 钉钉联调
python tools/notify_check.py --dingtalk
```

证据：

- [docs/kernel-check.txt](docs/kernel-check.txt)
- [docs/agent-check.txt](docs/agent-check.txt)
- [docs/kernel-live.png](docs/kernel-live.png)
- [docs/agent-console.png](docs/agent-console.png)
- [docs/agent-approval.png](docs/agent-approval.png)

当前自检结果：`kernel_check` / `agent_check` 均 ALL PASS。

---

## 8. 目录

```text
PVSC-Agent/
├─ README.md
├─ ARCHITECTURE.md
├─ CHANGELOG.md
├─ start.cmd / start.ps1
├─ .env.example
├─ backend/
│  ├─ app/
│  │  ├─ config.py              站级参数、内核/Agent 参数
│  │  ├─ env.py                 .env 加载
│  │  ├─ main.py                API / SSE / 静态托管
│  │  ├─ metrics.py             指标重算
│  │  ├─ report.py              日报 HTML/PDF
│  │  ├─ usage.py               Token 汇总
│  │  ├─ detection.py           持续检测服务（L1.5）
│  │  ├─ kernel/
│  │  │  ├─ events.py           事件类型与 Event
│  │  │  ├─ store.py            SQLite append-only
│  │  │  ├─ bus.py              SSE 扇出
│  │  │  ├─ runner.py           200ms 实时运行器
│  │  │  ├─ simulator.py        世界演进
│  │  │  ├─ state.py            Vehicle/Session/Charger/Bess
│  │  │  ├─ arrivals.py         非齐次泊松
│  │  │  ├─ anomalies.py        异常/故障注入
│  │  │  └─ random.py           独立随机流
│  │  ├─ commands/              schema + executor
│  │  ├─ tools/                 registry + builtin + provider
│  │  ├─ harness/               session/model/policy/permission/loop/trace/watcher
│  │  └─ models/lp_plan.py      日前 LP
│  ├─ tools/                    kernel_check / agent_check / notify_check
│  ├─ data/                     kernel.db、traces（gitignore）
│  └─ requirements.txt
├─ frontend/                     3D / KPI / 事件流 / Agent Console / 运行历史
└─ docs/                         进度、命令/工具/Harness、截图、history.png
```

---

## 9. 当前边界

需要诚实说明：

1. **检测是规则型，不是学习型**：`DetectionService` 用阈值 + 持续性判定；注入保留为 Ground Truth 测试夹具，检测器不读注入标签。
2. **Session 已持久化**：`agent_sessions` 表保存会话/步骤/usage；`KERNEL_RESET` 清事件日志但不清运行历史。
3. **没有认证/角色**：命令层会挡非法参数，但没有 operator/viewer/agent 账号体系。
4. **没有 P95/Soak**：指标 API 有业务指标，但还没有 API 延迟压测和长时间稳定性报告。
5. **没有 Q2–Q4**：只有 Q1 日前 LP；随机规划、滚动修正、实时电价未接。
6. **没有真实遥测**：目前是仿真内核；真实 OCPP/Modbus/MQTT 接入未做。
7. **只做钉钉通知**：电话功能已移除，避免“看起来能打但实际没有”。
8. **PDF 依赖 Edge**：机器没有 Edge 时日报接口返回 503。

这些边界不影响当前“Agent 中心 + tools/harness + 事件溯源 + 命令回读”的演示，但不应在报告里过度宣称。

---

## 10. 下一步

1. **检测升级**：模型残差/EWMA/CUSUM、误报/漏报统计；注入只作为验证夹具
2. **五场景脚本 + P95/Soak + 证据包**
3. **认证/角色**：operator / viewer / agent
4. **trace 回放**：按事件时间轴重放历史会话
5. **Q2–Q4**：随机规划、滚动修正、实时电价
6. **真实遥测**：OCPP / Modbus / MQTT

---

## 11. 一句话总结

> **这是一个以 Agent 为决策中心、以事件为事实、以命令为动作、以 trace 为证据的数字孪生系统；3D 和网页只是它的观察面。**
