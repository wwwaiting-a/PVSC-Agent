# PVSC-Agent

**光储充一体化充电站的数字孪生，以 Agent 为中心、以事件为事实。**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![CI](https://github.com/wwwaiting-a/PVSC-Agent/actions/workflows/ci.yml/badge.svg)](https://github.com/wwwaiting-a/PVSC-Agent/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](backend/requirements.txt)
[![React](https://img.shields.io/badge/React-18-61dafb.svg)](frontend/package.json)

> 事件是事实，命令是意图，工具是动作面，Session 是工作单元，Trace 是证据，页面是投影。

- 当前版本：`0.7.1`
- 运行地址：<http://127.0.0.1:8000>
- 详细文档：[ARCHITECTURE.md](ARCHITECTURE.md)、[docs/02-commands-tools-harness.md](docs/02-commands-tools-harness.md)

![站级界面](docs/kernel-live.png)

![Agent 控制台](docs/agent-console.png)

---

## 1. 快速启动

### 1.1 环境要求

| 组件 | 版本 | 用途 |
|---|---|---|
| Python | 3.11+ | 后端、仿真、线性规划 |
| Node.js | 18+（推荐 20 LTS） | 构建前端 |
| npm | 9+ | 安装前端依赖 |
| Git | 任意较新版本 | 克隆仓库 |
| Microsoft Edge | 可选 | 生成日报 PDF |

Windows 下可直接使用一键脚本；Linux/macOS 使用手动命令。系统不依赖 MySQL、Redis、Kafka 等外部服务，SQLite 会随项目自动创建。

### 1.2 克隆仓库

```bash
git clone <你的仓库地址>
cd PVSC-Agent
```

### 1.3 Windows 一键启动

```powershell
copy .env.example .env
notepad .env
.\start.cmd
```

首次启动会自动完成三件事：

1. 检查并安装 `backend/requirements.txt`；
2. 在 `frontend/` 执行 `npm install` 和 `npm run build`；
3. 启动 FastAPI，监听 `http://127.0.0.1:8000`。

首次安装依赖和构建前端可能需要 1–3 分钟，之后启动会快很多。

也可以使用：

```powershell
.\start-web.cmd   # 启动并自动打开浏览器
.\stop-web.cmd    # 停止 8000 端口上的 PVSC-Agent 服务
```

停止脚本会先检查 8000 端口占用者，只停止 Python / `run.py` 服务，避免误杀其他程序。

### 1.4 手动启动

Windows PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r backend\requirements.txt

cd frontend
npm install
npm run build
cd ..

python backend\run.py
```

Linux / macOS：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r backend/requirements.txt

cd frontend
npm install
npm run build
cd ..

python backend/run.py
```

启动后访问：

```text
http://127.0.0.1:8000
```

按 `Ctrl+C` 停止后端。

### 1.5 前后端开发模式

后端：

```powershell
cd backend
python run.py
```

前端另开一个终端：

```powershell
cd frontend
npm run dev
# http://127.0.0.1:5173
```

Vite 会把 `/api` 代理到 `http://127.0.0.1:8000`，前端热更新不影响后端事件流。

### 1.6 `.env` 配置

后端启动时自动加载项目根目录 `.env`（已 gitignore）。可复制 `.env.example`：

```ini
DEEPSEEK_API_KEY=
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-flash

AGENT_AUTO_RUN=1
AGENT_AUTO_APPROVE=1
AGENT_AUTO_ENGINE=policy
SIM_HORIZON_DAYS=7

# 可选：Jev 快速决策层
# JEV_ENABLED=1
# TYPESAFE_API_KEY=
# JEV_BASE_URL=https://api.typesafe.ai/v1
# JEV_MODEL=jev-latest
# JEV_TIMEOUT_S=1.5
# JEV_MIN_CONFIDENCE=0.60

MAINTENANCE_WEBHOOK_URL=
```

关键配置：

| 变量 | 默认 | 说明 |
|---|---|---|
| `DEEPSEEK_API_KEY` | 空 | 为空时自动退回 PolicyModel |
| `DEEPSEEK_MODEL` | `deepseek-flash` | 手动巡检使用的模型 |
| `AGENT_AUTO_RUN` | `1` | 是否启动异常 watcher |
| `AGENT_AUTO_APPROVE` | `1` | 写/外部动作是否自动授权；UI 可切换 |
| `AGENT_AUTO_ENGINE` | `policy` | 自动异常走 PolicyModel（0 token）或 LLM |
| `SIM_HORIZON_DAYS` | `7` | 仿真时间窗（虚拟日） |
| `SIM_ANOMALY_PER_DAY` | `6.0` | 随机异常期望条数/天；验证时设为 0 |
| `JEV_ENABLED` | `0` | 是否启用 Jev 快速决策层 |
| `TYPESAFE_API_KEY` | 空 | TypeSafe 官方 Key；也兼容 `JEV_API_KEY` |
| `JEV_MIN_CONFIDENCE` | `0.60` | 低于该置信度不采用 Jev 策略 |
| `MAINTENANCE_WEBHOOK_URL` | 空 | 通用运维 webhook；为空则模拟工单 |
| `KERNEL_DB` | `backend/data/kernel.db` | SQLite 路径 |
| `KERNEL_RESET` | `1` | 启动时清空事件表；不清运行历史 |

没有 DeepSeek Key 也能运行：自动异常走 PolicyModel，手动巡检退回策略模式。没有 Jev Key 时 Jev 层自动禁用。

### 1.7 7 个虚拟日

- 起点：`2026-11-10 05:30`
- 终点：`2026-11-17 05:30`
- 到点后自动暂停，写 `kernel.horizon_reached`
- runner / watcher 停止；`agent/run`、`commands`、场景注入、插单返回 409
- HTTP 服务保留，可查看最终状态、事件流、trace
- 重启后默认从第 1 天重新开始

60× 约 2h48m；300× 约 34min 走完 7 天。

### 1.8 运维通知（可选）

设置 `MAINTENANCE_WEBHOOK_URL` 后，`notify_maintenance` 会向该地址发送告警；未配置或调用失败时落回模拟工单，不阻塞主循环。

```ini
MAINTENANCE_WEBHOOK_URL=https://example.com/ops/webhook
```

### 1.9 常见问题

**PowerShell 拦截脚本**

使用 `start.cmd`，它只对当前调用绕过执行策略：

```powershell
.\start.cmd
```

或手动：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1
```

**端口 8000 被占用**

```powershell
.\stop-web.cmd
```

如果占用者不是本项目，停止脚本会拒绝执行；请先检查：

```powershell
Get-NetTCPConnection -LocalPort 8000
```

**页面空白或 404**

说明前端尚未构建：

```powershell
cd frontend
npm install
npm run build
```

**没有模型 Key**

不需要处理。系统会自动使用 PolicyModel，页面仍可运行。

**日报 PDF 返回 503**

日报依赖 Microsoft Edge headless；安装 Edge，或在有 Edge 的 Windows 环境生成。

**数据在哪里**

- `backend/data/kernel.db`：事件表和会话历史
- `backend/data/traces/`：会话轨迹 JSON
- `frontend/dist/`：前端构建产物

这些目录中的运行数据默认不提交 Git；删除后重启即可重建。

---

## 2. 总体架构

```text
┌──────────────────────────────────────────────────────────────┐
│ L5 交互面                                                     │
│ 3D / KPI / 事件流 / 排队 / Agent Console / 历史 / PDF / CLI    │
│ REST + SSE                                                    │
└──────────────────────────────▲───────────────────────────────┘
                               │ state / event / session
┌──────────────────────────────┴───────────────────────────────┐
│ L4 Agent Harness                                              │
│ Session · Context · Model · Permission · Loop · Trace         │
│ Watcher · 自动/人工审批 · 暂停检查点 · 运行历史持久化            │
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
│ Simulator · 到达 · 会话 · 储能 · 异常/故障注入 · 7 日窗口       │
└──────────────────────────────▲───────────────────────────────┘
                               │ physical/business models
┌──────────────────────────────┴───────────────────────────────┐
│ L0 World                                                      │
│ 光伏 / 储能 / 充电桩 / 车辆 / 负荷 / 日前 LP                    │
└──────────────────────────────────────────────────────────────┘

             L1.5 Detection（侧路）
       读 L1 快照 → anomaly.detected → L4
```

依赖方向只能向下：

```text
L5 → L4 → L3 → L2 → L1 → L0
```

Agent 永远不能直接访问 L1/L0；它只能看到 L3 的工具。L1.5 只读 L1 快照并写检测事件，不修改世界。

### 2.1 双环路

| 环路 | 周期 | 谁在跑 | 允许 LLM？ |
|---|---|---|---|
| 快环 | 200ms tick | 物理模型、状态机、功率平衡、事件落库 | **不允许** |
| 慢环 | 事件 / 决策点 / 用户提问 | Harness：观察、诊断、提案、授权、执行 | 允许（自动异常默认 PolicyModel） |

LLM 的秒级延迟和不确定性不能污染 200ms 的仿真。Agent 只在“该做决定”的时候进来。

### 2.2 数据流

```text
Kernel step
  → event_log(append-only)
  → SSE
  → 3D / KPI / 事件流 / Agent Console / 运行历史

异常 / 人工巡检
  → DetectionService / 场景按钮
  → anomaly.detected
  → AgentSession
  → PolicyModel / DeepSeek
  → tool_calls
  → CommandExecutor
  → Kernel state
  → 回读 → verified / compensated
  → notification.sent
  → agent.final
  → trace JSON + SQLite 运行历史
```

---

## 3. 分层定义与实现概述

| 层 | 目录 | 一句话定义 | 不做什么 |
|---|---|---|---|
| **L5 交互面** | `backend/app/main.py`、`frontend/` | 把状态、事件、会话投影成人能看/能点的界面 | 不持有业务事实，不直接改世界 |
| **L4 Agent Harness** | `backend/app/harness/` | 用 Session 管理“观察→决策→授权→执行→复盘”的完整工作单元 | 不写 HTTP、不直接碰状态、不绕过工具 |
| **L3 Tool Plane** | `backend/app/tools/` | Agent 唯一能看到的动作面：schema、白名单、权限、外部适配 | 不直接改状态；写操作必须转给 L2 |
| **L2 Command Plane** | `backend/app/commands/` | 把“意图”变成可校验、可回读、可补偿的事务 | 不理解自然语言，不调用 LLM |
| **L1.5 Detection** | `backend/app/detection.py` | 持续读遥测快照，连续条件成立后写 `anomaly.detected` | 不读注入标签、不调 LLM、不改状态 |
| **L1 Kernel** | `backend/app/kernel/` | 维护虚拟世界：时钟、状态、事件、到达、会话、储能、异常 | 不调用 LLM，不做 UI，不做权限 |
| **L0 World** | `backend/app/config.py`、`backend/app/models/` | 物理/业务模型与参数：光伏、储能、车辆、负荷、LP | 不产生事件，不做决策 |

### L0：World / 物理与业务模型

**目录**：`backend/app/config.py`、`backend/app/models/`

**职责**：

- 站级参数：200 kWp 光伏、2×215 kWh 储能、6×120 kW 直流桩、800 kVA 箱变
- 分时电价、车型库、到达率曲线、光伏温度系数
- 日前 LP：96 段 × 15 min
- 只提供公式、参数、数据；不持有运行状态

**定义：世界的“物理定律和业务规则”。**

### L1：Kernel / 孪生内核

**目录**：`backend/app/kernel/`

**职责**：

- 虚拟时钟 `t_virtual`、倍速、暂停、7 日时间窗
- 非齐次泊松到达 + 需求因子 + 拥挤反馈 + 10 分钟/小时/队列容量护栏
- 充电会话：requested → started → plugged → completed/aborted → ended
- 储能 SOC/功率/温度、光伏、关口功率平衡
- 4 类异常/故障注入：桩故障、储能过温、光伏骤降、关口越限
- SQLite `event_log`：append-only、单调 seq、一个 step 一个事务
- EventBus/SSE：提交成功后才推送
- Runner：墙钟 200ms 一步，按倍速推进

**实现要点**：

- `store.py`：WAL + append-only + `seq`；失败回滚并写 `kernel.error`
- `simulator.py`：每一步按固定顺序推进；`inject_anomaly()` 提供测试夹具
- `arrivals.py`：非齐次泊松 + 护栏，避免高倍速下车流爆炸
- `runner.py`：暂停/7 日结束/异常隔离

**定义：维护“世界现在是什么”，并把它变成不可变事件。**

### L1.5：Detection / 持续检测

**目录**：`backend/app/detection.py`

**职责**：

- 独立协程，每 1 秒读取一次 L1 快照
- 连续 2 个样本异常才确认，连续 3 个样本正常才清除
- 确认后写 `anomaly.detected`，由 L4 的 watcher 唤起 PolicyModel

**检测规则**：

| 类型 | 观测条件 |
|---|---|
| `bess.over_temp` | `t_cell >= 40℃` |
| `charger.fault` | 桩状态为 `fault` |
| `pv.cloud_drop` | 光伏出力因子 `< 0.60` |
| `grid.overload` | 变压器保护告警，或负载率 `>= 0.85` |

**边界**：

- 不读 `anomaly_id`、注入标签或 `sim.anomalies`
- 规则型检测，不是学习型检测
- 注入保留为 Ground Truth 测试夹具；手动注入 BESS/关口时会立即产生可观测信号

**定义：把“遥测模式”变成“异常事件”，但不做决策。**

### L2：Command Plane / 命令层

**目录**：`backend/app/commands/`

**职责**：命令是写世界的唯一合法意图。

| 命令 | 作用 |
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

**实现要点**：

- JSON Schema + 业务校验双层校验
- 幂等键；重复请求不重复执行
- 应用后回读快照；不一致自动补偿
- Agent 发起的命令必须有 `approved_by`
- 每个阶段都写 `command.*` 事件

**定义：把“想做什么”变成“可验证地做了什么”。**

### L3：Tool Plane / 工具层

**目录**：`backend/app/tools/`

**职责**：Agent 只能通过工具行动；工具是白名单 + JSON Schema + 权限声明。

10 个工具：

| 类型 | 工具 |
|---|---|
| 读 | `read_state`、`read_series`、`list_events`、`get_metrics`、`read_anomalies`、`solve_plan` |
| 写 | `set_bess_power`、`set_charger_limit`、`clear_bess_override` |
| 外部 | `notify_maintenance` |

**实现要点**：

- `ToolRegistry` 拒绝不在白名单中的调用
- `ToolSpec` 声明参数 schema 与 `read` / `write` / `external` 权限
- 写工具只构造 `Command`，交给 L2
- `NotificationProvider`：通用 webhook → 模拟工单；写 `notification.sent`
- 外部失败不打断孪生，返回 `status/error` 由 Agent 决策

**定义：Agent 能“看见/操作”的全部世界接口。**

### L4：Agent Harness / 智能体运行时

**目录**：`backend/app/harness/`

**职责**：

- `AgentSession`：一次工作单元，含 trigger、model、steps、pending、usage、final、trace
- `Context`：站级摘要 + 检测异常 + 工具 schema；不塞整库
- `ModelAdapter`：`DeepSeekAdapter` / `PolicyModel`
- `JevClient`（可选）：在有界策略里做快速选择；失败/低置信度自动退回 PolicyModel
- `Permission`：读自动；写/外部进入 `needs_approval`
- `Loop`：model.chat → tool_calls → 授权/执行 → tool result → 最终文本
- `Trace`：每步模型输出、工具参数/结果、耗时、usage、审批、Jev 决策
- `Watcher`：监听 `anomaly.detected`，自动开 PolicyModel 会话
- 暂停检查点：时钟暂停时，会话在安全点进入 `paused`，不调用工具/不发通知
- Session 持久化：状态变化写入 SQLite `agent_sessions`

**模型分工**：

```text
自动异常 → Jev（可选，快速有界策略）→ PolicyModel（0 token，硬约束/兜底）
手动巡检 → DeepSeek（按需，可解释/可总结）
LLM 失败 / Jev 超时 → PolicyModel 兜底
```

**Jev 快速决策层（可选）**：`JevClient` 只回答 `notify_only / derate_bess / shave_peak / monitor` 这类有界策略，不生成文本，也不直接写命令。置信度不足、超时、返回未知策略或 `needs_human=true` 时，自动退回 PolicyModel；写操作仍经过 L2 的校验、授权、回读和补偿。启用方式见 `.env.example` 的 `JEV_*`。Jev 会把压缩后的站级状态发送到外部 API，真实项目需要脱敏或改用本地模型。

**定义：让 Agent 有记忆、有预算、有权限、有证据地完成一次任务。**

### L5：Surface / 交互面

**目录**：`backend/app/main.py`、`frontend/`、`render/`、`docs/`

**职责**：

- 3D 场景：光伏车棚、储能、6 个充电桩、车辆、功率曲线
- KPI + 事件流 + 排队 + 告警
- Agent Console：Session、工具卡、审批卡、trace、Token 面板、自动/人工切换
- 运行历史页：从 SQLite 读取历史会话、步骤、trace、token
- 场景按钮：储能过温 / 桩故障 / 关口越限（Ground Truth 注入）
- 设备点击：`DC-0x` / `BESS-01` / `PV-01` / `TR-01` → 3D 相机聚焦
- 排队“插单”：队首优先 + 事件/指标
- 日报 PDF：`GET /api/report/daily.pdf`
- REST / SSE / CLI

**实现要点**：

- `main.py`：API、SSE、静态托管、指标/日报/历史接口
- `TwinScene.ts` / `props.ts`：3D 场景与程序化车辆
- `AgentConsole.tsx`：会话、审批、Token、场景按钮
- `HistoryPanel.tsx`：SQLite 运行历史
- `metrics.py` / `report.py` / `usage.py`：指标重算、PDF、Token 汇总

**定义：人和系统之间的投影层，不持有事实。**

### 横切关注点

| 关注点 | 实现 |
|---|---|
| 事件溯源 | `event_log` + 单调 seq + SSE 续传 |
| 审计 | `agent.*` / `command.*` / `notification.sent` + trace JSON |
| 权限 | 工具权限 + 命令层 `approved_by` 二次校验 |
| 成本 | 自动 PolicyModel 0 token；Token 面板 |
| 可复现 | 全局 seed、计数器 ID、同一 seed 事件流一致 |
| 降级 | 无 key / 无网络 / 无 webhook → PolicyModel / 模拟 |

---

## 4. 核心机制

### 4.1 事件是事实

- `event_log(seq, t_virtual, t_wall, type, subject, payload, mode)` 只追加
- 一个 `step()` = 一个 SQLite 事务
- 提交成功后才 `bus.publish`，页面不会先看到“未提交的世界”
- 单步失败：回滚 → 写 `kernel.error` → 抛出；runner 继续
- SSE 支持 `Last-Event-ID` 续传

### 4.2 命令是意图

```text
Agent → Tool → Command → CommandExecutor → Kernel
```

执行器负责校验、幂等、应用、回读、补偿和事件。这样“模型说它做了”变成“系统证明它做了”。

### 4.3 工具是动作面

- 白名单：不在 `ToolRegistry` 里的工具不能调用
- JSON Schema：参数类型/范围在模型之外再校验一次
- 权限：`read` / `write` / `external`
- 外部通知：webhook、失败模拟、`notification.sent`

### 4.4 Session 是工作单元

```text
trigger / actor / model / steps / pending / usage / final / trace
```

所有工具调用、审批、命令、通知都挂在 Session 上。Session 是可审计、可授权、可回放的，不是“聊天记录”。

运行历史写入 SQLite `agent_sessions`：

- 会话元数据、状态、token、trace 路径
- 完整步骤 JSON
- `KERNEL_RESET` 清事件日志，但不清运行历史

### 4.5 检测与注入

```text
手动场景按钮 / 随机故障
  → L1 物理状态变化 + anomaly.raised（Ground Truth）
  → L1.5 DetectionService 只读快照
  → anomaly.detected
  → L4 watcher
  → PolicyModel
```

手动按钮仍保留：

- 储能过温：注入时温度传感器立即到 42℃
- 桩故障：桩状态立即为 fault
- 关口越限：写 `grid_alarm` 可观测保护信号

### 4.6 暂停与 7 日窗口

暂停：

- runner 停止 step
- watcher 不再读取/新建会话
- 进行中的会话在安全点进入 `paused`，不调用工具/不发通知
- 写 `agent.paused` / `agent.resumed`
- 暂停期间新请求返回 409；继续后恢复

7 日窗口：

- 到 `2026-11-17 05:30` 自动暂停
- 写 `kernel.horizon_reached`
- runner / watcher 停止
- 重启后从第 1 天重新开始

### 4.7 通知

```text
notify_maintenance
  → NotificationProvider
      → 通用 webhook（可选）
      → 通用 MAINTENANCE_WEBHOOK_URL
      → 模拟工单
  → notification.sent
```

### 4.8 指标与日报

`GET /api/metrics?day=` 从事件日志重算：

- 完成率、完成/开始/中止/active
- 平均等待、平均充电、平均延期
- 设备利用率、最大排队、当前排队
- 插单次数、插单车平均等待
- 异常 raised / active
- EV 电量、光伏电量、电费、峰值需量、储能 SOC

`GET /api/report/daily.pdf` 用 Edge headless 生成单页 A4 日报。

### 4.9 Jev / OpenRouter 决策层（可选）

Jev（TypeSafe System One）是一个**有界决策模型**，不是聊天模型。它只回答：

- 在给定候选策略中选哪一个（`choice`）
- 异常严重程度（`score`）
- 是否需要人工介入（`noul`）

它不生成自由文本，也不直接写命令。系统把异常类型、站级摘要和候选策略压缩后发给 Jev，再把返回的策略映射成工具提案；真正的写操作仍然经过命令层校验、授权、回读和补偿。

```text
anomaly.detected
  → JEV_ENABLED=1 且 key 可用？
      → Jev：strategy / severity / needs_human
      → 校验选项、置信度、人工标记
      → 映射为工具提案
  → 关闭 / 无 key / 超时 / HTTP 错误 / 未知策略 / 低置信度
      → PolicyModel（0 token）
```

`needs_human=true` 时只生成通知，不自动执行写操作。Jev 的超时、低置信度、未知策略和 `needs_human` 都会退回 PolicyModel，不会中断主循环。

```ini
# TypeSafe 官方 Jev
JEV_ENABLED=1
TYPESAFE_API_KEY=...
JEV_BASE_URL=https://api.typesafe.ai/v1
JEV_MODEL=jev-latest
JEV_TIMEOUT_S=1.5
JEV_MIN_CONFIDENCE=0.60

# 或：OpenRouter 上的兼容决策模型
# JEV_ENABLED=1
# OPENROUTER_API_KEY=sk-or-v1-...
# JEV_BASE_URL=https://openrouter.ai/api/v1
# JEV_MODEL=antdigital/lingdt-decision-fast-1.0:free
# JEV_TIMEOUT_S=3.0
# JEV_MIN_CONFIDENCE=0.60
```

### OpenRouter Key 获取

1. 注册或登录 <https://openrouter.ai/>
2. 打开 <https://openrouter.ai/keys>
3. 点击 **Create Key**
4. 复制 `sk-or-v1-...`
5. 写入项目根目录 `.env`：

```ini
JEV_ENABLED=1
OPENROUTER_API_KEY=sk-or-v1-...
JEV_BASE_URL=https://openrouter.ai/api/v1
JEV_MODEL=antdigital/lingdt-decision-fast-1.0:free
JEV_TIMEOUT_S=3.0
JEV_MIN_CONFIDENCE=0.60
```

`OPENROUTER_API_KEY` 不会提交到 Git。免费模型仍需 OpenRouter 账号和 Key；免费额度、限流和可用性由平台决定。

当前模型页面：<https://openrouter.ai/antdigital/lingdt-decision-fast-1.0:free>  
它属于 Decisions API，返回 `choice / score / noul`，与 Jev 同协议；项目不需要改代码，只改配置。

注意：免费模型不是生产 SLA。页面显示的近期 uptime 和 P50 延迟会波动；超时、限流或服务不可用时，项目会回退 PolicyModel。

验证方式：

```powershell
cd backend
python tools/jev_check.py

# 检查当前配置的决策 provider（不打印 Key）
python tools/decision_check.py

# 真实发一次合成决策请求
python tools/decision_check.py --live
```

```text
GET /api/agent/config
```

会返回 `jev.enabled` 与 `jev.available`。只有真实配置了 Key 并成功调用，`available` 才为 `true`；没有 Key 时整层自动禁用，系统继续使用 PolicyModel。

注意：Jev 会把压缩后的站级状态发送到外部 API。真实项目需要先脱敏，或改用本地部署的决策模型。

---

## 5. 接口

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

## 6. 自检

```powershell
cd backend

# 7 天事件流、到达、异常、可复现、压力
python tools/kernel_check.py

# 命令、工具、权限、异常处置、trace、LLM 兜底
python tools/agent_check.py

# Jev 策略选择、缓存、低置信度与 needs_human 兜底
python tools/jev_check.py

# 当前决策 provider / 真实连通性
python tools/decision_check.py

# 检测服务：遥测 -> anomaly.detected
python tools/detection_check.py
```

当前 `kernel_check` / `agent_check` / `detection_check` 均 ALL PASS。

### 6.1 验证脚本

```powershell
cd backend

# 五场景：正常 / 故障 / 插单 / 非法 / 降级
python tools/scenario_evidence.py

# P95 + Soak；soak 默认 10 分钟，可改 30
python tools/perf_check.py --soak-minutes 10
```

验证脚本保留在 `backend/tools/`；生成的截图、JSON 和课程报告不随仓库提交，已归档到仓库外。

### 6.2 P95 压测

测试口径：

- 每个端点 `3` 轮 × `200` 请求，共 `600` 请求/端点
- 并发 `8` 与 `16`
- 独立 Uvicorn 实例（端口 `8011`），关闭 Agent watcher
- 环境：Windows / Python 3.11 / 单机 Uvicorn
- 只测内核 API，不包含 LLM 调用和 SSE 长连接
- 端点：`/api/kernel/state`、`/api/series`、`/api/metrics`

| 端点 | 8 并发 P95 | 16 并发 P95 |
|---|---:|---:|
| `/api/kernel/state` | 33.6–41.9 ms | 93.5–112.7 ms |
| `/api/series` | 38.8–49.4 ms | 95.3–106.1 ms |
| `/api/metrics` | 33.5–36.6 ms | 84.7–110.6 ms |

- 8 并发：P95 全部低于 **50 ms**，错误 `0`
- 8 并发：P99 为 `44.4–60.5 ms`
- 16 并发压力档：P95 为 **84.7–112.7 ms**，错误 `0`

### 6.3 Soak

- 时长：**10 分钟**
- 采样：**120 次**，5 秒间隔
- 错误：**0**
- RSS：**104.0 → 106.4 MB**，增长 **2.4 MB**
- 最后事件序号：`954`
- 最后虚拟时间：`2026-11-10 15:19:12`

复现命令：

```powershell
cd backend

# 8 并发 + 10 分钟 Soak
python tools/perf_check.py --concurrency 8 --soak-minutes 10

# 16 并发压力档
python tools/perf_check.py --concurrency 16 --skip-soak
```

这些结果是**单机课程规模压测**，用于验证内核 API 的延迟和短时稳定性，不代表生产容量。长稳测试可把 `--soak-minutes` 改为 `30`。

### 6.4 结果解释

- 8 并发下三个核心接口 P95 均低于 50 ms，说明快照、曲线和指标重算在课程规模内不会成为瓶颈。
- 16 并发压力档的 P95 升到 85–113 ms，主要来自单进程 Uvicorn、SQLite 读取和指标重算，不是网络带宽。
- 10 分钟 Soak 的 RSS 增长 2.4 MB，事件序号持续推进，未出现错误采样；这只能说明短时无泄漏迹象，不能替代 30 分钟或更长测试。
- 压测不包含 LLM 调用和 SSE 长连接，因此不能把这里的数字外推为 Agent 端到端延迟。

### 6.5 CI 回归门禁

仓库包含三套 GitHub Actions：

| Workflow | 触发 | 内容 |
|---|---|---|
| `ci.yml` | push / PR | 后端自检 + 前端 `tsc + vite build` + 8 并发 P95 门禁 |
| `soak.yml` | 每月 1 日 / 手动 | 10 分钟 Soak + P95 / 错误率 / RSS 增长门禁 |
| `scenario.yml` | 每周定时 / 手动 | Playwright 五场景截图，上传 evidence artifact |

`ci.yml` 会运行：

```text
kernel_check.py
agent_check.py
detection_check.py
jev_check.py
npm run build
perf_check.py --concurrency 8 --skip-soak
perf_gate.py --max-p95-ms 300
```

性能门禁由 `backend/tools/perf_gate.py` 读取 `docs/evidence/p95-8.json`：

- 任一接口 P95 超过 `300 ms`：失败
- 请求错误数大于 `0`：失败
- 每月 Soak 额外检查：错误数必须为 `0`，RSS 增长不超过 `50 MB`

`300 ms` 是 GitHub 共享 runner 的粗粒度阈值，比本地实测的 `< 50 ms` 宽，用于拦截明显退化；本地基准仍应保持在 50 ms 以内。

本地预跑：

```powershell
python backend/tools/perf_check.py --concurrency 8 --skip-soak
python backend/tools/perf_gate.py --json docs/evidence/p95-8.json --max-p95-ms 300
```

`scenario.yml` 单独运行，因为需要构建前端并安装 Playwright Chromium，放到每次 push 会明显拖慢 CI。

---

## 7. 目录

```text
PVSC-Agent/
├─ README.md
├─ LICENSE                       MIT
├─ ARCHITECTURE.md
├─ CHANGELOG.md
├─ .github/workflows/            CI / monthly soak / scenario evidence
├─ start.cmd / start.ps1
├─ start-web.cmd / stop-web.cmd
├─ .env.example
├─ backend/
│  ├─ app/
│  │  ├─ config.py              站级参数、内核/Agent 参数
│  │  ├─ env.py                 .env 加载
│  │  ├─ main.py                API / SSE / 静态托管
│  │  ├─ detection.py           持续检测服务
│  │  ├─ metrics.py             指标重算
│  │  ├─ report.py              日报 HTML/PDF
│  │  ├─ usage.py               Token 汇总
│  │  ├─ kernel/
│  │  │  ├─ events.py           事件类型与 Event
│  │  │  ├─ store.py            SQLite append-only + agent_sessions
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
│  ├─ tools/                    kernel_check / agent_check / detection_check / notify_check / perf_check / perf_gate / decision_check
│  ├─ data/                     .gitkeep；运行时生成 kernel.db、traces（gitignore）
│  └─ requirements.txt
├─ frontend/                     3D / KPI / 事件流 / Agent Console / 历史
├─ render/                       车辆 3D 渲染源码（actual.ts / actual.html）
└─ docs/                         命令/工具/Harness 文档与首页截图
```

---

## 8. 当前边界

1. **检测是规则型**，不是学习型；注入保留为 Ground Truth 测试夹具。
2. **没有认证/角色**：命令层会挡非法参数，但没有 operator/viewer/agent 账号体系。
3. **性能验证是课程规模**：8 并发 P95 低于 50ms，16 并发压力档约 85–113ms；10 分钟 Soak 失败采样为 0，30 分钟长稳脚本已提供。
4. **规划覆盖日前计划**：当前只有站级日前 LP；两阶段随机、滚动修正和实时电价尚未接入。
5. **没有真实遥测**：目前是仿真内核；真实 OCPP/Modbus/MQTT 未接。
6. **通知是可选适配**：未配置 webhook 时回退模拟工单，不影响主流程。
7. **PDF 依赖 Edge**：没有 Edge 时日报接口返回 503。
8. **Session 历史持久化**：事件日志仍按 `KERNEL_RESET` 默认清空，运行历史不删除。

---

## 9. 一句话总结

> **这是一个以 Agent 为决策中心、以事件为事实、以命令为动作、以 trace 为证据的数字孪生系统；3D 和网页只是它的观察面。**

---

## 10. 安全与密钥

- 代码仓库不包含任何真实 API Key、Webhook 或数据库密码。
- `DEEPSEEK_API_KEY`、`TYPESAFE_API_KEY`、`OPENROUTER_API_KEY`、`MAINTENANCE_WEBHOOK_URL` 只从环境变量读取。
- 本地复制 `.env.example` 为 `.env` 后填写；`.env` 已在 `.gitignore` 中，不会进入提交。
- 如果 Key 曾经出现在截图、日志或提交历史里，应立即在对应平台轮换，而不是只删除文件。
- SQLite 不使用数据库密码；运行数据位于 `backend/data/`，默认不提交。

---

## 11. License

本项目使用 **MIT License** 开源，详见 [LICENSE](LICENSE)。

```text
MIT License
Copyright (c) 2026 wwwaiting
```

你可以自由使用、修改、分发和商用，但需要保留版权声明和许可证文本。
