# PVSC-Agent

光储充一体化电站的数字孪生，**以 Agent 为中心**重构。

- 旧项目：`../PVSC-Twin`（保留不动，作为素材库与历史版本）
- 新仓库：只继承**前端界面**和**LP 模型**，其余文档、证据、仿真内核全部舍弃
- 目标架构：[ARCHITECTURE.md](ARCHITECTURE.md)
- 当前成果与内核/异常定义：[docs/01-progress.md](docs/01-progress.md)
- 命令/工具/Harness：[docs/02-commands-tools-harness.md](docs/02-commands-tools-harness.md)

![实时界面](docs/kernel-live.png)

![Harness 实时事件](docs/harness-live.png)

![Agent 控制台](docs/agent-console.png)

## 当前状态（0.5.0 · 指标 / 日报 / 插单 / 审批）

| 部分 | 状态 |
|---|---|
| 孪生内核（时钟/到达/会话/储能/异常） | ✅ 单步一个事务，异常隔离 |
| 事件流（SQLite append-only + SSE） | ✅ REST 增量 + SSE 实时 |
| 继承的前端（3D + 看板 + 事件流） | ✅ 已接实时数据 |
| 命令执行器（校验/回读/幂等/补偿） | ✅ 3 个写动作 |
| 工具层（10 个工具） | ✅ 读写/外部工具，白名单 + schema |
| MVP Harness（Session/Model/Permission/Trace） | ✅ 可跑 |
| 自动异常处置 | ✅ PolicyModel，0 token |
| 手动巡检 / 解释 | ✅ DeepSeek `deepseek-flash` |
| 运维通知 | ✅ 钉钉真消息（可选）+ 模拟兜底 |
| 仿真时间窗 | ✅ 7 个虚拟日，到期自动暂停 |
| 指标 API / 日报 PDF | ✅ `/api/metrics` + Edge 单页 PDF |
| 排队插单 | ✅ 队首优先 + 事件/指标 |
| Token 用量面板 | ✅ Agent Console 实时汇总 |
| 人工审批 | ✅ 自动/人工切换 + 逐条批准 |
| 异常检测 / 确认 / 关闭 | ⬜ 未做 |
| Agent Console UI | ✅ 顶栏入口 + 会话/工具卡/审批/trace |

> 0.4 的闭环：异常 → watcher → **PolicyModel 自动处置**（0 token）→ 钉钉告警 → 储能/桩命令 → 回读 → trace。
> 需要 AI 时再手动点“巡检”，只有这时才调用 DeepSeek。

## 快速开始

```powershell
cd "D:\DSH Workspace\PVSC-Agent"
.\start.cmd
# http://127.0.0.1:8000
```

如果 PowerShell 拦截未签名脚本，`start.cmd` 会只对本次调用绕过执行策略。

> 默认每次启动清空事件表（`KERNEL_RESET=1`）；保留历史：`$env:KERNEL_RESET="0"`。

### 接 DeepSeek 4.1 flash

`.env` 会被后端自动加载（已 gitignore），也可以直接用环境变量：

```powershell
$env:DEEPSEEK_API_KEY="sk-..."
$env:DEEPSEEK_BASE_URL="https://api.deepseek.com"
$env:DEEPSEEK_MODEL="deepseek-flash"   # 4.1 Flash 的实际 model id
$env:AGENT_AUTO_APPROVE="1"            # 0 = 每个写动作都要人工批准
$env:AGENT_AUTO_ENGINE="policy"        # 自动异常用 PolicyModel，0 token
$env:SIM_HORIZON_DAYS="7"              # 7 个虚拟日后自动停止
.\start.cmd
```

也可以复制 `.env.example` 为 `.env` 填好，直接 `.\start.cmd`。
没有 key 也能完整运行：Harness 自动退回确定性 `PolicyModel`。

### 7 个虚拟日

- 内核从 `2026-11-10 05:30` 开始，走满 **7 个虚拟日**（到 `2026-11-17 05:30`）自动暂停；
- 到点后 runner/watcher 停止，`/api/agent/run`、`/api/commands`、场景注入返回 409；
- 页面保留最终状态，可以看 trace 和事件流；
- 重启服务后默认 `KERNEL_RESET=1`，时钟从第 1 天重新开始；
- 倍速只影响真实耗时：60× 约 2h48m，300× 约 34min 走完 7 天。

自动异常默认走 `PolicyModel`，不消耗 DeepSeek token；只有手动“巡检”才调用 LLM。
要恢复“自动也走 LLM”，设 `AGENT_AUTO_ENGINE=llm`（不建议长时间开）。

### 接钉钉真消息

```ini
DINGTALK_WEBHOOK=https://oapi.dingtalk.com/robot/send?access_token=...
DINGTALK_SECRET=
```

- 钉钉群机器人：所有 warning/critical 直接发真消息；
- 未配置或调用失败会自动落回模拟，不会假装成功；
- 只做通知，不提供电话功能。

联调：

```powershell
cd backend
python tools/notify_check.py --dingtalk
```

## 分层

```
L4 交互面     旧前端（3D/看板/事件流）        ← 已接
L3 Harness    Session / Model / Permission / Trace / Watcher  ← 0.3 MVP
L2 Tools      10 个工具 + 场景注入             ← 0.3
L1 Kernel     时钟 / 状态 / 事件 / 命令执行器  ← 0.2/0.3
L0 World      光伏 / 储能 / 充电 / 负荷模型    ← 0.2 最小实现
```

- Agent 不直接改世界，只能调工具；
- 写工具只能走 `CommandExecutor`（校验 → 应用 → 回读 → 补偿）；
- 读工具自动执行；写/外部工具需要授权；
- 所有工具调用、审批、命令、通知都落事件与 trace。

## 内核

### 事件流

- `event_log(seq, t_virtual, t_wall, type, subject, payload, mode)` 只追加
- 一个 `step()` = 一个 SQLite 事务；提交成功后才推 SSE
- 单步失败：回滚 → 写 `kernel.error` → 抛出；runner 继续
- SSE 支持 `Last-Event-ID` 续传

### 车辆到达

非齐次泊松 + 每小时需求因子（0.78–1.22）+ 拥挤反馈 + 三层护栏：

- 任意 10 分钟 ≤8 辆、任意小时 ≤24 辆、单 tick 上限
- 队列上限 8；满了记 `session.rejected`
- 7 天自检：单日 101–120 辆，最大排队 6，10 分钟峰值 7

### 异常

每天期望 6 条、同时最多 2 条：

| 异常 | 影响 | 时长 |
|---|---|---|
| `charger.fault` | 桩停用，正在充的会话中止 | 5–20 min |
| `bess.over_temp` | PCS 降额到 25% | 10–30 min |
| `pv.cloud_drop` | 光伏出力 ×0.35 | 5–15 min |
| `grid.overload` | 充电负荷 ×0.70 | 2–10 min |

异常 ID 用计数器，同种子事件流完全可复现。**当前是注入式，不是检测式**。

## 命令、工具、Harness

### 命令（3 个）

| 动作 | 作用 |
|---|---|
| `set_bess_power` | 储能短期功率覆盖（正放/负充，60–3600 s） |
| `clear_bess_override` | 清除覆盖，回自动调度 |
| `set_charger_limit` | 单桩功率上限 0–120 kW |

生命周期：`requested → validated → applied → verified`，失败走 `rejected` 或 `compensated`。
支持幂等键、回读校验、不一致回滚；Agent 写命令必须有 `approved_by`。

### 工具（10 个）

读：`read_state`、`read_series`、`list_events`、`get_metrics`、`read_anomalies`、`solve_plan`
写：`set_bess_power`、`set_charger_limit`、`clear_bess_override`
外部：`notify_maintenance`

详见 [docs/02-commands-tools-harness.md](docs/02-commands-tools-harness.md)。

### Harness

- 一次会话：`observe → model.chat → tool_calls → 授权/执行 → tool result → 最终文本`
- `DeepSeekAdapter`（OpenAI 兼容 function calling）+ `PolicyModel` 离线兜底
- 自动异常默认用 `PolicyModel`（0 token）；手动巡检用 `DeepSeekAdapter`
- 权限门：读自动；写/外部未授权返回 `needs_approval`
- trace：`backend/data/traces/{session_id}.json`
- watcher：每 2 秒看 `anomaly.raised`，自动开 **PolicyModel** 会话；到 7 日窗口自动停止
- 暂停：时钟、watcher、进行中的 Agent 会话一起冻结；恢复后会话从安全点继续。暂停期间新的 Agent/命令/场景请求返回 409

### Agent Console（顶栏 Agent 按钮）

- 顶栏显示当前模型（`deepseek-flash` / `policy:offline`）和 AUTO/MANUAL
- 顶栏显示“第 X / 7 天”，到期显示“7 日仿真已结束”
- 会话列表 + 巡检指令 + "巡检"按钮
- **Token 用量面板**：总 / 本次 / 自动 / 手动 / 会话数
- **自动/人工审批切换**：点元信息里的 `自动授权` / `人工审批`
- 步骤时间线、工具卡（参数/结果/耗时）、trace JSON
- `needs_approval` 时出现批准/拒绝卡片，逐条授权
- 场景按钮：储能过温 / 桩故障 / 关口越限
- 工具卡里的 `DC-0x` / `BESS-01` / `PV-01` / `TR-01` 可点击，3D 相机聚焦并高亮
- 左侧“排队”面板有 **插单** 按钮；插单车进队首并标“插”

### 指标与日报

- `GET /api/metrics?day=YYYY-MM-DD`：从 event_log 重算完成率、利用率、平均等待/延期、插单、异常、电量/电费
- 顶栏 **日报 PDF**：下载当前仿真日单页报告（Edge headless 渲染）
- 报告包含 KPIs、能量成本、Agent token 用量、最近会话、active 异常

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 存活、虚拟时间、seq、模型名 |
| GET | `/api/kernel/state` | 全量快照（`/api/state` 兼容） |
| GET | `/api/kernel/events?since=&limit=` | 增量事件 |
| GET | `/api/kernel/stream` | SSE（`/api/stream` 兼容） |
| GET | `/api/series?metrics=...` | 从快照组曲线 |
| POST | `/api/kernel/speed` / `pause` | 倍速 / 暂停 |
| GET | `/api/agent/config` | 模型、key 可用性、auto 配置 |
| GET | `/api/agent/usage` | Token 用量汇总（总/本次/自动/手动） |
| POST | `/api/agent/mode` | 切换自动授权 / 人工审批 |
| GET | `/api/agent/tools` | 工具 schema |
| POST | `/api/agent/run` | 手动触发会话 |
| POST | `/api/agent/approve` | 批准/拒绝 pending 动作 |
| GET | `/api/agent/sessions` | 会话摘要 |
| GET | `/api/metrics?day=` | 当天指标 |
| GET | `/api/report/daily.pdf` | 当天 PDF 日报 |
| POST | `/api/kernel/queue/insert` | 插单到队首 |
| POST | `/api/commands` | 运维直接下发命令 |
| POST | `/api/scenario/anomaly` | 注入异常（演示/验证） |
| GET | `/api/plan` | 日前 LP |

## 自检

```powershell
cd backend
python tools/kernel_check.py    # 7 天事件流/到达/异常/可复现/压力
python tools/agent_check.py     # 命令/工具/权限/异常处置/trace/LLM 兜底
python -m app.harness.cli --prompt "请检查当前运行状态" --auto-approve
```

证据：[docs/kernel-check.txt](docs/kernel-check.txt)、[docs/agent-check.txt](docs/agent-check.txt)。

## 目录

```
PVSC-Agent/
├─ ARCHITECTURE.md
├─ CHANGELOG.md
├─ start.cmd / start.ps1
├─ backend/
│  ├─ app/
│  │  ├─ config.py            站级参数、内核/Agent 参数
│  │  ├─ main.py              API（kernel + agent + commands + 静态托管）
│  │  ├─ kernel/             时钟/事件/到达/异常/仿真/SSE
│  │  ├─ commands/           schema、执行器、回读、补偿
│  │  ├─ tools/              注册表、内置工具、钉钉通知
│  │  ├─ harness/            session/model/policy/permission/trace/watcher
│  │  └─ models/lp_plan.py   继承的日前 LP
│  ├─ tools/                 kernel_check.py / agent_check.py
│  ├─ data/                  kernel.db、traces（gitignore）
│  └─ requirements.txt
├─ frontend/                 继承的 3D 与面板
└─ docs/                     01 成果、02 命令/工具/Harness、截图、自检
```

## 下一步

1. Agent Console 细节：会话筛选、trace 回放、工具卡直接重跑
2. 五场景脚本 + P95/Soak + 证据包
3. 异常检测 `anomaly.detected` + ack/close
4. Q2–Q4：随机规划、滚动修正、实时电价
5. 每日 token 预算 / 超预算自动降级

## 待定

- 答辩时间
- 对象保留充电站 3D，还是换成论文的小区微网
- 是否要给手动巡检加一个“解释这次自动处置”的快捷入口
