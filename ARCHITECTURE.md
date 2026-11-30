# 架构：Agent 中心的数字孪生

> 版本 0.3 ｜ 2026-11-23
> 这份文档只回答一件事：**新仓库的模块边界怎么划。** 不写课程要求，不写旧项目历史。

## 实现状态

| 模块 | 状态 |
|---|---|
| kernel | ✅ 0.2 已实现（时钟/状态/事件/到达/会话/储能/异常） |
| models | 🟡 只有日前 LP（Q1 站级版）；Q2–Q4 待接 |
| commands | ✅ 0.3 已实现（校验/回读/幂等/补偿） |
| tools | ✅ 0.3 已实现（10 个工具） |
| harness | ✅ 0.4（策略自动 + 手动 LLM） |
| surfaces | ✅ 旧前端 + Agent Console |

## 1. 一句话

**Agent 是中心，网页是它的一个视图；仿真内核是它操作的世界，LP 是它手里的工具。**

不是"网页加一个聊天框"，而是：会话（session）是主对象，3D/看板/CLI 都是会话的投影。

## 2. 分层

```
┌──────────────────────── L4 交互面 ────────────────────────┐
│  Agent Console（主入口）   3D/看板（视图）   CLI / 报告导出 │
└──────────────▲──────────────────────────▲─────────────────┘
               │ 会话·工具卡·审批·trace     │ 只读订阅
┌──────────────┴──────────────────────────┴─────────────────┐
│ L3 Harness：Session · Context · ModelAdapter · Permission  │
│             Trace · Loop（observe→plan→propose→verify）    │
└──────────────▲──────────────────────────▲─────────────────┘
               │ 工具调用（JSON Schema）     │ 结果 / 事件
┌──────────────┴──────────────────────────┴─────────────────┐
│ L2 Tools：read_state / read_series / list_events / metrics │
│           solve_plan(q1..q4) / run_scenario / inject_fault  │
│           set_dispatch / set_charger_limit / focus_device   │
└──────────────▲──────────────────────────▲─────────────────┘
               │ 命令（前置校验·回读·幂等） │ 快照 / 事件
┌──────────────┴──────────────────────────┴─────────────────┐
│ L1 Kernel：虚拟时钟 · 状态中枢 · 命令执行器 · 事件日志      │
└──────────────▲──────────────────────────▲─────────────────┘
               │                           │
┌──────────────┴───────────────────────────┴────────────────┐
│ L0 World：物理仿真（光伏/储能/充电/负荷）+ 优化模型 Q1–Q4 │
└───────────────────────────────────────────────────────────┘
```

## 3. 双环路（硬约束）

| 环路 | 周期 | 谁在跑 | 允许 LLM？ |
|---|---|---|---|
| 快环 | 200 ms 实时 tick | 物理模型、状态机、功率平衡、事件落库 | **不允许** |
| 慢环 | 事件触发 / 决策点 / 用户提问 | Harness：观察、诊断、求解、提案、授权、执行 | 允许（自动异常默认用 PolicyModel） |

原因：LLM 的秒级延迟和不确定性不能污染 200 ms 的仿真。Agent 只在"该做决定"的时候进来。

### 3.1 7 日时间窗

`SIM_START = 2026-11-10 05:30`，默认 `horizon_days=7`：

- 到 `2026-11-17 05:30` 自动暂停，写 `kernel.horizon_reached`；
- runner / watcher 停止，不再自动处置或调用模型；
- 手动 API（run/commands/scenario）返回 409；
- 重启后 `KERNEL_RESET=1`，从第 1 天重新开始。

决策点示例：
- 每 15 虚拟分钟（日前计划/滚动修正的边界）
- 告警产生/恢复
- 用户提问或点击"分析"
- 场景注入（故障/插单）

## 4. 模块边界

| 模块 | 目录（计划） | 职责 | 不做什么 |
|---|---|---|---|
| kernel | `backend/app/kernel/` | 虚拟时钟、状态中枢、事件日志、命令执行器 | 不调 LLM、不做优化 |
| models | `backend/app/models/` | Q1 日前 LP、Q2 两阶段随机、Q3 滚动、Q4 实时电价 | 不碰 UI、不直接改状态 |
| commands | `backend/app/commands/` | 命令 schema、前置校验、回读、补偿、幂等 | 不做业务推理 |
| tools | `backend/app/tools/` | 把 kernel/models 包装成带 schema 的工具 | 不绕过 commands 写状态 |
| harness | `backend/app/harness/` | 会话、上下文、模型适配、权限门、trace、主循环 | 不做物理计算 |
| api | `backend/app/api/` | REST + SSE；给 UI/CLI 用 | 不含业务逻辑 |
| surfaces | `frontend/`、`cli/` | 3D/看板/会话/审批/报告 | 不持有真值 |

依赖方向只能自上而下：**surfaces → api → harness → tools → commands → kernel/models**。

## 5. 工具清单（MVP 已实现 10 个）

| 工具 | 类型 | 权限 | 说明 |
|---|---|---|---|
| `read_state` | 读 | 自动 | 站级/设备级摘要 |
| `read_series` | 读 | 自动 | 时序抽样，不返回全量 |
| `list_events` | 读 | 自动 | 按 seq/type 增量读取 |
| `get_metrics` | 读 | 自动 | 从事件日志重算指标 |
| `read_anomalies` | 读 | 自动 | active + 最近 raised |
| `solve_plan` | 推演 | 自动 | Q1 日前 LP（Q2–Q4 待接） |
| `set_bess_power` | 写 | **需授权** | 储能短期功率覆盖 |
| `clear_bess_override` | 写 | **需授权** | 清除覆盖，回自动调度 |
| `set_charger_limit` | 写 | **需授权** | 改单桩功率上限 |
| `notify_maintenance` | 外部 | **需授权** | 钉钉/webhook/模拟告警 |

> 写工具必须经过 `commands` 执行器：前置校验 → dry-run → 执行 → 回读 → 一致才提交；不一致补偿回滚。
> 规划中：`run_scenario`、`focus_device`、`acknowledge_anomaly`。

## 6. 事件类型（新增）

```
session.*   现有充电会话生命周期
clock.*     时钟/暂停
bess.override_cleared
command.requested / command.validated / command.applied /
command.verified / command.rejected / command.compensated
agent.session.started / agent.step / agent.tool_call /
agent.proposal / agent.approved / agent.rejected /
agent.final / agent.error
notification.sent
```

`agent.*` 和 `command.*` 是课程要的"工具调用日志"和"授权证据"。

## 7. Harness 主循环

```
1. 触发      事件 / 定时 / 用户输入
2. 观察      read_state + read_series + list_events（摘要 + 句柄）
3. 诊断      规则/指标异常检测；必要时 run_scenario 对比
4. 求解      solve_plan（Q1–Q4 之一或多次）
5. 提案      proposal：动作、理由、预期指标、风险、回滚方案
6. 授权      人工 approve/reject；写工具没有授权不允许执行
7. 执行      command executor：校验 → 应用 → 回读
8. 记录      trace：prompt hash、工具、参数、结果、延迟、token、审批人
9. 收尾      更新会话摘要；必要时 focus_device 让用户看到结果
```

## 8. 模型适配与离线兜底

```python
class ModelAdapter(Protocol):
    def chat(self, messages, tools, *, temperature=0.0, timeout=30) -> ToolCall | Text: ...
```

- 首选：任何 OpenAI 兼容端点（DeepSeek / OpenAI / Ollama），要求支持 function calling；不支持则用 JSON 输出 + 解析。
- 兜底：`PolicyModel`，同一个接口，按确定性规则选择工具。**没有 API key 也能跑通完整纵切。**
- 默认分工：自动异常 → `PolicyModel`（0 token）；手动巡检/解释 → `DeepSeekAdapter`。
- 演示：录好的 trace 可回放，避免现场依赖网络。
- 约束：temperature 0、JSON Schema 校验、最大步数/超时/循环检测、token 预算。

## 9. Trace 是产品的一部分

每次会话落一份 JSON + 事件流：

```json
{
  "session_id": "as_...",
  "trigger": "alarm.TR_OVERLOAD",
  "steps": [
    {"n": 1, "tool": "read_state", "args": {}, "ms": 12, "summary": "..."},
    {"n": 2, "tool": "solve_plan", "args": {"mode": "q3"}, "ms": 480, "summary": "..."},
    {"n": 3, "tool": "set_dispatch", "args": {"mode": "plan"}, "approval": "user:operator"}
  ],
  "outcome": {"intended": {...}, "observed": {...}, "ok": true}
}
```

UI 的"决策流"面板直接读这份 trace；答辩时它比任何截图都硬。

## 10. 明确不做

- 通用 Agent 框架 / 多 Agent 协作 / RAG / 长期记忆
- LLM 直接改 `Engine` 状态
- LLM 进 200 ms 快环
- 重写 3D 场景
- 为演示写死的"假智能"（所有结论必须能追到工具调用）

## 11. 待定

1. LLM 供应商与 key（决定第 3 步何时能跑）
2. 答辩时间（决定 MVP 范围）
3. 对象尺度：保留充电站 3D，还是换成论文的小区微网
