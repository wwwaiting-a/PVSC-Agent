# 命令、工具与 MVP Harness

> 版本：0.3.0-harness ｜ 日期：2026-11-23
> 代码：`backend/app/commands/`、`backend/app/tools/`、`backend/app/harness/`
> 自检：`backend/tools/agent_check.py`

![Harness 实时事件](harness-live.png)

## 0. 这次补上了什么

0.2 的内核只能"自己跑"，外部只能看快照。0.3 把它接成了可操作的闭环：

```
用户/异常
   ↓
Agent Harness（Session / Model / Permission / Trace）
   ↓ 只通过工具
Tool Registry（11 个工具，白名单 + schema）
   ↓ 写工具
CommandExecutor（校验 / 幂等 / 应用 / 回读 / 补偿）
   ↓
Kernel（BESS override / 充电桩限功率 / 事件日志）
```

原则：

1. **Agent 不直接改世界**，只能调工具；
2. **写操作必须经过命令执行器**，有前置校验、回读和补偿；
3. **写/外部动作必须授权**，授权人和时间进 trace/事件；
4. **没有 LLM 也能跑**：`PolicyModel` 兜底，行为确定、可复现。

---

## 1. 命令层

### 1.1 支持的动作

| action | target | 参数 | 作用 |
|---|---|---|---|
| `set_bess_power` | `BESS-01` | `kw`（-200~200）、`duration_s`（60~3600） | 短期功率覆盖：正放电、负充电 |
| `clear_bess_override` | `BESS-01` | — | 清除覆盖，回到自动调度 |
| `set_charger_limit` | `DC-01`~`DC-06` | `kw`（0~120） | 限制单桩功率上限 |

`set_bess_power` 会写 `Bess.override_kw / override_until / override_by / override_reason`。
内核每个 tick 检查：

- 未到期：按覆盖值执行，仍受 SOC 边界、PCS 功率、降额系数约束；
- 到期：自动清除并写 `bess.override_cleared` 事件。

### 1.2 生命周期

```
command.requested → command.validated → command.applied → command.verified
                                         ↘ command.rejected
                                         ↘ command.compensated
```

成功命令固定产生 4 条事件；拒绝只有 requested + rejected；回读不一致会回滚并写 compensated。

### 1.3 校验

- action 必须在白名单；
- actor 必须是 `operator / agent / system`；
- `agent` 的写命令必须有 `approved_by`；
- BESS 目标必须是 `BESS-01`；|kw| ≤ 200；duration 60–3600；
- SOC 接近上限禁止充电、接近下限禁止放电；
- 桩必须存在，`0 ≤ kw ≤ rated_kw`；
- 幂等键相同但参数不同 → `idempotency_conflict`。

### 1.4 回读与补偿

下发后立即回读快照，比较 `override.kw` 或 `charger.limit_kw`：

- 在 0.01 容差内 → verified；
- 不一致 → 恢复到旧值 → compensated，`ok=False`。

回读不一致不是"相信命令成功"，而是以世界状态为准。

### 1.5 幂等

`idempotency_key` 相同且参数指纹一致 → 返回上次结果 `cached=True`，不重复执行。
指纹由 `model_dump(exclude={"idempotency_key"})` 的 SHA256 生成。
当前缓存是进程内内存；重启后清空（可后续落表）。

### 1.6 示例

```json
POST /api/commands
{
  "action": "set_bess_power",
  "target": "BESS-01",
  "params": {"kw": 50, "duration_s": 300},
  "actor": "operator",
  "reason": "晚高峰顶峰",
  "idempotency_key": "peak_20261110_1"
}
```

返回：

```json
{
  "ok": true,
  "action": "set_bess_power",
  "command_id": "cmd_...",
  "intended": {"kw": 50.0, "duration_s": 300},
  "observed": {"kw": 50.0, "until": "...", "by": "operator", "reason": "..."},
  "delta": {"kw": 0.0},
  "events": [12, 13, 14, 15]
}
```

---

## 2. 工具层

工具是 Agent 的唯一动作入口。注册表做三件事：白名单、必填参数、读写权限二次校验。

| 工具 | 权限 | 说明 |
|---|---|---|
| `read_state` | read | 站级/设备级快照：PV、BESS、EV、关口、排队、异常、桩限功率 |
| `read_series` | read | 最近时序采样（来自 `state.snapshot`） |
| `list_events` | read | 最近事件，可按类型前缀过滤 |
| `get_metrics` | read | 从事件日志重算完成率、平均等待、排队峰值、异常数、电量/电费 |
| `read_anomalies` | read | 当前 active 异常 + 最近 raised |
| `solve_plan` | read | 求解 Q1 日前 96 段 LP，返回费用/峰值/逐小时计划 |
| `set_bess_power` | write | 走 `CommandExecutor`，需授权 |
| `set_charger_limit` | write | 走 `CommandExecutor`，需授权 |
| `clear_bess_override` | write | 走 `CommandExecutor`，需授权 |
| `notify_maintenance` | external | 钉钉群机器人 / 通用 webhook / 模拟工单 |
| `place_call` | external | Twilio 语音 / 阿里云语音通知 / 通用 webhook / 模拟通话 |

### 2.1 读工具

`read_state` 只返回决策需要的摘要，不返回整份快照； `read_series` 默认 30 个点；
`list_events` 默认最近 20 条； `get_metrics` 从事件日志重算，不读前端写死的数字。

`solve_plan` 默认用当前日期和当前 SOC 求解 Q1 日前计划，返回：

```json
{
  "mode": "q1_day_ahead",
  "day": "2026-11-10",
  "summary": {"total_cost_yuan": 4153.06, "peak_kw": 320.1, "...": "..."},
  "solver": {"status": 0, "message": "Optimal"},
  "hourly": [{"clock": "00:00", "bess_kw": 0, "soc": 0.42}, "..."]
}
```

### 2.2 写工具

写工具不直接改 `Simulator`，而是构造 `Command` 交给 `CommandExecutor`。
工具参数和命令参数双层校验；回读通过才返回 `ok=True`。

### 2.3 外部工具

`notify_maintenance` / `place_call` 由 `NotificationProvider` 执行，优先级：

```
消息：钉钉群机器人 → MAINTENANCE_WEBHOOK_URL → 模拟
电话：Twilio → 阿里云语音通知 → PHONE_WEBHOOK_URL → 模拟
```

| 环境变量 | 作用 |
|---|---|
| `DINGTALK_WEBHOOK` | 钉钉群机器人 Webhook |
| `DINGTALK_SECRET` | 钉钉加签密钥（可选） |
| `VOICE_PROVIDER` | `twilio`（默认）或 `aliyun` |
| `TWILIO_ACCOUNT_SID` / `TWILIO_AUTH_TOKEN` | Twilio 账号 |
| `TWILIO_FROM_NUMBER` | Twilio 主叫号码（试用号） |
| `TWILIO_LANGUAGE` / `TWILIO_VOICE` | 默认 `zh-CN` / `Polly.Zhiyu` |
| `OPS_PHONE` | 默认被叫号码（E.164，如 +86138...） |
| `NOTIFY_TIMEOUT_S` | 超时，默认 5 s |

#### Twilio 试用号

- 使用 Calls API + **内联 TwiML**：`<Say language="zh-CN" voice="Polly.Zhiyu">` 直接播报 AI 写的告警，**不需要公网 webhook**；
- Trial 账号**只能呼叫控制台里验证过的号码**，`From` 必须是 Twilio 号码；
- 需要在 Twilio 控制台开启对应国家/地区的 Voice Geographic Permissions；
- 失败会返回 `status=failed` 和 `error`，不会静默成功；
- 语音中继不稳定时，可以设 `TWILIO_VOICE=` 留空，退回默认 TTS。

#### 阿里云语音通知（备选）

- `SingleCallByTts`，需要 AccessKey、`TtsCode` 模板、`CalledShowNumber` 主叫号；
- 模板里用 `${content}` 接收 AI 生成的告警文本（变量名可用 `ALIYUN_TTS_CONTENT_KEY` 改）；
- 国内号码需要企业实名与模板审核。

#### 模拟兜底

未配置任何通道时返回 `simulated=True` 和模拟工单号/通话号，并写 `notification.sent` 事件。
**不会在没有配置的情况下真的打电话**；这保证断网/没账号时答辩仍然完整。

联调命令：

```powershell
cd backend
python tools/notify_check.py --dingtalk
python tools/notify_check.py --call --to +86138...
```

---

## 3. MVP Harness

### 3.1 结构

| 文件 | 职责 |
|---|---|
| `harness/session.py` | `AgentSession`、trace 落盘 |
| `harness/context.py` | 系统提示、状态摘要、触发消息 |
| `harness/model.py` | `DeepSeekAdapter`、`PolicyModel`、`ToolCall` |
| `harness/permission.py` | 读自动、写/外部需授权 |
| `harness/loop.py` | 主循环、工具执行、审批、trace |
| `harness/watcher.py` | 监听 `anomaly.raised` 自动开会话 |
| `harness/cli.py` | 命令行跑一次会话 |

### 3.2 流程

```
1. 创建 session（manual / anomaly / periodic）
2. 装配 context：系统提示 + 当前状态摘要 + 触发消息
3. model.chat(messages, tools)
4. 有 tool_calls：
     读工具 → 直接执行
     写/外部 → 未授权：返回 needs_approval + proposal
              已授权：执行 → 结果回填 messages
5. 再次 model.chat ... 直到文本最终答复或达到 max_steps
6. 写 trace；发 agent.final / agent.error
```

### 3.3 模型适配

`DeepSeekAdapter` 使用 OpenAI 兼容的 `/chat/completions` + `tools`（function calling）：

| 环境变量 | 默认 | 说明 |
|---|---|---|
| `DEEPSEEK_API_KEY` | 空 | 没有 key 就自动用 PolicyModel |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | OpenAI 兼容端点 |
| `DEEPSEEK_MODEL` | `deepseek-flash` | 4.1 Flash 的实际 model id |
| `AGENT_AUTO_RUN` | `1` | 异常出现时自动触发会话 |
| `AGENT_AUTO_APPROVE` | `1` | 演示用自动授权；生产建议 `0` |
| `AGENT_MAX_STEPS` | 配置 6 | 会话最大模型轮数 |

后端启动时自动读取项目根目录的 `.env`（shell 里显式设置的值优先）；`.env.example` 是模板，
`.env` 已在 `.gitignore` 中。

调用失败、超时、无 key，都会退回 `PolicyModel`，并写 `agent.error` 事件。

### 3.4 PolicyModel（离线兜底）

按当前状态顺序选择动作，一次只返回一个：

| 场景 | 动作序列 |
|---|---|
| `bess.over_temp`（critical） | `notify_maintenance` → `place_call` → `set_bess_power 0` |
| `charger.fault` | `notify_maintenance` |
| `grid.overload` | `set_bess_power 80`（SOC 低则 0）→ `notify_maintenance` |
| 无异常 | `read_state` |
| 已有工具结果 | 生成最终文本 |

好处：没有 key、没有网络也能演示完整的"观察 → 提案 → 授权 → 执行 → 回读"。

### 3.5 权限与授权

- 读工具自动执行；
- 写/外部工具：`auto_approve=False` 时停在 `needs_approval`；
- `POST /api/agent/approve` 逐条批准，每次只执行一个动作；
- 授权人写入 `approved_by`，trace 和事件都保留；
- Agent 发起的命令在 `CommandExecutor` 里还会二次校验 `approved_by`。

### 3.6 Trace

每次会话落一份 JSON：`backend/data/traces/{session_id}.json`

包含：

- session 元数据、触发方式、模型名；
- 每轮模型输出、工具调用、参数、结果摘要、耗时、usage；
- 审批记录、pending proposal；
- final 文本、错误；
- 逐步 steps（model/tool/trace）。

对应事件：

```
agent.session.started / agent.step / agent.tool_call
agent.proposal / agent.approved / agent.rejected
agent.final / agent.error
```

### 3.7 异常 watcher

`AnomalyWatcher` 每 2 秒查 `store.since(last_seq)`：

- 遇到新的 `anomaly.raised` → 去重 → `harness.run(trigger="anomaly")`；
- 默认 `auto_approve=True`，无人值守也能处置；
- 设 `AGENT_AUTO_APPROVE=0` 后，会话会停在 `needs_approval`，等人工批准；
- 会话失败不会影响内核，只记 `agent.error`。

### 3.8 Agent Console（前端）

顶栏 `Agent` 按钮打开右侧抽屉，实时显示模型与 AUTO/MANUAL 状态。

| 区域 | 功能 |
|---|---|
| 顶栏按钮 | 模型（`deepseek-flash` / `policy:offline`）+ AUTO/MANUAL |
| 巡检 | 输入指令 → `POST /api/agent/run` |
| 场景 | 储能过温 / 桩故障 / 关口越限 → `POST /api/scenario/anomaly` |
| 会话列表 | 最近 20 条，状态点、触发方式、时间、最终摘要 |
| 详情 | 状态、模型、会话 ID、final/error |
| 步骤时间线 | 模型轮次 + 工具卡（参数/结果/耗时） |
| 审批卡 | `needs_approval` 时显示"批准/拒绝"→ `POST /api/agent/approve` |
| trace | 折叠 JSON + trace 文件路径 |
| 设备定位 | 工具卡里的 `DC-0x` / `BESS-01` / `PV-01` / `TR-01` 可点，3D 相机聚焦并高亮 |

![Agent 审批](agent-approval.png)

![Agent 完成与 3D 聚焦](agent-console.png)

实现：`frontend/src/components/AgentConsole.tsx`，3D 聚焦在 `TwinScene.focusDevice()`。

---

## 4. API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/agent/config` | 模型、key 可用性、auto 配置、工具列表 |
| GET | `/api/agent/tools` | 11 个工具的描述与 JSON Schema |
| POST | `/api/agent/run` | 手动触发会话 |
| POST | `/api/agent/approve` | 批准/拒绝 pending 动作 |
| GET | `/api/agent/sessions` | 最近会话摘要 |
| GET | `/api/agent/sessions/{id}` | 完整会话/trace |
| POST | `/api/commands` | 运维直接下发命令（operator） |
| POST | `/api/scenario/anomaly` | 注入一条异常，用于演示/验证 |

### 4.1 手动巡检

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/agent/run `
  -H "Content-Type: application/json" `
  -d "{\"prompt\":\"请检查当前运行状态并给出建议\",\"auto_approve\":true}"
```

### 4.2 注入异常并自动处置

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/scenario/anomaly `
  -H "Content-Type: application/json" `
  -d "{\"kind\":\"bess.over_temp\",\"duration_s\":600}"
```

watcher 会在 2 秒内开启会话；事件流里可以看到：

```
anomaly.raised
agent.session.started
agent.tool_call (notify_maintenance)
notification.sent (ticket)
agent.tool_call (place_call)
notification.sent (call)
agent.tool_call (set_bess_power)
command.requested/validated/applied/verified
agent.final
```

### 4.3 人工授权

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/agent/run `
  -H "Content-Type: application/json" `
  -d "{\"trigger\":\"anomaly\",\"anomaly_id\":\"anom_00001\",\"auto_approve\":false}"

curl.exe -X POST http://127.0.0.1:8000/api/agent/approve `
  -H "Content-Type: application/json" `
  -d "{\"session_id\":\"as_...\",\"approve\":true,\"approved_by\":\"tester\"}"
```

储能过温场景需要连续批准 `notify_maintenance`、`place_call`、`set_bess_power` 三个动作。

### 4.4 CLI

```powershell
cd backend
python -m app.harness.cli --prompt "请检查当前运行状态" --auto-approve
```

---

## 5. 验证

`python tools/agent_check.py` 覆盖：

| 组 | 检查 |
|---|---|
| 命令 | 合法/非法、回读、4 条事件、幂等、幂等冲突、超功率、Agent 未授权 |
| 桩命令 | 限功率生效、超额定拒绝、清除覆盖、覆盖到期自动清除 |
| 工具 | 未授权拒绝、已授权放行、维修通知、电话通知、notification.sent 落库 |
| 权限 | 未授权停在 needs_approval、授权后执行、桩限功率生效 |
| 异常 | PolicyModel 发出维修/电话/储能保险动作、trace 落盘 |
| 读取 | get_metrics、read_state、read_series、list_events、solve_plan |
| 兜底 | 无 key 时 DeepSeekAdapter 退回 PolicyModel |

端到端实测（注入 `bess.over_temp`）：

```
session done
tools: notify_maintenance, place_call, set_bess_power
notification.sent ×2
command.verified ×1
bess.override = {kw: 0, by: auto:AGENT_AUTO_APPROVE, reason: over-temp fail-safe}
```

人工授权模式实测：

```
run      -> needs_approval (notify_maintenance)
approve  -> needs_approval (place_call)
approve  -> needs_approval (set_bess_power)
approve  -> done
override -> {kw: 0, by: tester}
```

---

## 6. 当前边界

1. **已联调 `deepseek-flash`**：真实模型能调用 `read_state` / `notify_maintenance` 等工具；复杂异常的 tool 提示词仍需调优。
2. **Twilio Trial 只能呼叫已验证号码**：需要控制台验证 `To`、开启对应地区 Voice 权限；未配置/失败时自动模拟，不会假装成功。阿里云语音需要企业实名与模板审核。
3. **Agent Console 还没有会话筛选、trace 回放、工具卡重跑**。
4. **session 在内存、trace 在文件**：进程重启后会话列表清空，trace 保留。
5. **幂等缓存是内存**：重启后失效。
6. **异常仍是注入式**，不是检测式；没有 ack/close。
7. **没有登录/角色**：本地演示；生产需要 operator/viewer/agent 的认证。
8. **`solve_plan` 只有 Q1**，且用解析负荷/当前 SOC 近似，不是滚动计划。

---

## 7. 下一步

1. Agent Console 细节：会话筛选、trace 回放、工具卡直接重跑；
2. DeepSeek 4.1 flash 联调（key + model id + 失败兜底演练）；
3. 异常检测 `anomaly.detected`（规则/统计）+ ack/close；
4. Q2–Q4：随机规划、滚动修正、实时电价；
5. 五场景脚本 + 指标 API + P95/Soak。
