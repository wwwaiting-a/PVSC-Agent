## 0.7.3 — 2026-12-19

### 新增
- 可选的参数级意图一致性保护（`harness/intent.py`）：任务上下文提供结构化原始意图与 `adjustment_policy`（`exact` 或 `allow_safe_clamp`）；在审批/命令执行前比较模型提议的 BESS 功率。默认不传 intent 时行为不变；`allow_safe_clamp` 只接受按设备上限的确定性限幅并记录为授权调整事件 `intent.evaluated`。
- `AgentSession` 保存原始意图与调整策略；`AgentHarness.run(..., intent=..., adjustment_policy=...)` 为该保护的可选入口。
- `tools/intent_check.py` 自检：精确匹配、精确偏差、授权限幅、未授权偏差、无 intent 向后兼容。

### 修复
- 回读失败补偿增加到期检查：若保存的旧 BESS 覆盖在补偿时已经过期，不再把过去的绝对到期时间写回或重新激活该覆盖，而是保持无覆盖的失效状态（E5 F4/F5 验证）。
- commit 新增事件类型 `intent.evaluated`；该事件记录原始要求、模型提议、调整策略、判定与授权调整标志。

# Changelog

## 0.7.2 — 2026-12-18

### 修复
- BESS 命令回读不一致后的补偿改为恢复旧快照：保留原绝对到期时间及
  `override_by` / `override_reason`，不再从当前虚拟时间重新给 300 秒
- `agent_check.py` 增加 BESS 设定/清除回读失败的补偿回归检查

## 0.7.1 — 2026-11-30

对齐 TypeSafe/Jev 官方 API schema。

### 变更
- 请求改为官方 `choice.criteria` / `score.criteria` / `noul`
- 响应解析改为官方 `answers.<question>`
- 支持 `TYPESAFE_API_KEY`（兼容 `JEV_API_KEY`）
- `severity` 使用官方概率加权分（浮点）
- `needs_human` 使用官方 `noul` 概率，≥0.5 视为需要人工

## 0.7.0 — 2026-11-30

新增可选的 Jev 快速决策层。

### 新增
- `harness/jev.py`：`JevClient`，调用 `/systemone`，只接受有界策略选项
- 自动异常处置：Jev 先选 `notify_only / derate_bess / shave_peak / monitor`，PolicyModel 负责参数、硬约束和兜底
- 置信度阈值、超时、未知策略、`needs_human` 均退回或降级为仅通知
- Trace 记录 `decision / strategy / confidence / severity / needs_human / latency_ms / model`
- `/api/agent/config` 返回 `jev` 状态
- `tools/jev_check.py`：离线验证策略选择、缓存、低置信度与人工兜底

## 0.6.2 — 2026-11-24

补齐五场景证据与性能证据。

### 新增
- `tools/scenario_evidence.py`：正常 / 故障 / 插单 / 非法 / 降级五场景自动跑测与截图
- `tools/perf_check.py`：3 轮 × 200 请求 P95/P99 + Soak（RSS、seq、错误）
- `docs/evidence/`：场景截图、metrics/state/events、P95/Soak 结果
- `SIM_ANOMALY_PER_DAY`：验证时关闭随机异常，保证五场景可复现

## 0.6.1 — 2026-11-24

修复手动故障注入后检测延迟/不触发。

### 变更
- BESS 过温注入时传感器温度立即置为 42℃，检测器 2 个采样内确认
- 关口越限注入时写 `grid_alarm` 可观测保护信号，检测器不再依赖实际负载率是否超过 0.85
- 手动场景按钮（储能过温 / 桩故障 / 关口越限）重新验证：检测 → watcher → PolicyModel → 会话

## 0.6.0 — 2026-11-24

持续检测 + Session 持久化 + 运行历史。

### 新增
- `DetectionService`：独立协程每 1s 读遥测快照，连续 2 次异常确认，连续 3 次正常清除
- BESS 温度、充电桩状态、光伏因子、关口负载率四类检测
- `anomaly.detected` 事件；watcher 改为只订阅检测事件，不再直接响应注入标签
- Agent 自动会话由 `det_...` 检测 ID 触发，PolicyModel 仍为 0 token
- `agent_sessions` SQLite 表：会话、步骤、usage、trace 持久化
- `GET /api/history/sessions`、`/api/history/sessions/{id}`
- 顶栏“历史”页：列表、筛选、步骤、trace、token
- 顶栏“检测器”状态：运行中 / N 个异常
- `tools/detection_check.py`

### 变更
- Session 增加 `t_virtual` 字段
- 历史数据不随 `KERNEL_RESET` 删除；事件日志仍按默认重置
- 注入保留为 Ground Truth 测试夹具；检测器只读可观测快照

## 0.5.0 — 2026-11-23

指标、日报、插单、Token 面板与人工审批。

### 新增
- `GET /api/metrics?day=`：从事件日志重算完成率、利用率、等待/延期、插单、异常、电量/电费
- `GET /api/report/daily.pdf`：Edge headless 单页日报
- `POST /api/kernel/queue/insert`：插单车进队首，带 priority 事件与指标
- `GET /api/agent/usage`：Token 总/本次/自动/手动/会话汇总
- Agent Console Token 面板、日报 PDF 按钮、排队插单按钮
- `POST /api/agent/mode`：自动授权 / 人工审批切换
- 插单接入 `session.requested/started` 事件与 `delay_s` 指标

## 0.4.1 — 2026-11-23

暂停真正冻结 Agent。

### 变更
- 时钟暂停后 watcher 不再读取/创建异常会话
- 进行中的 Agent 会话在安全点进入 `paused`，不再调用工具/发通知
- 写 `agent.paused` / `agent.resumed` 事件
- 暂停期间 `/api/agent/run`、`/api/commands`、`/api/scenario/anomaly`、插单返回 409
- 恢复后会话从暂停点继续

## 0.4.0 — 2026-11-23

策略自动 + 7 日仿真时间窗。

### 新增
- `AGENT_AUTO_ENGINE=policy`：自动异常走 PolicyModel，`usage=0`，不消耗 DeepSeek token
- 手动巡检/解释仍走 `DeepSeekAdapter`
- 自动/手动两个 harness 的会话在 `/api/agent/sessions` 合并展示
- 内核 `horizon_days=7`：到点自动暂停，写 `kernel.horizon_reached`
- runner / watcher 到期停止；手动 run/commands/scenario 返回 409
- 顶栏“第 X / 7 天”，结束后显示“7 日仿真已结束”
- 重启后默认 `KERNEL_RESET=1`，从第 1 天重新开始

### 变更
- `AGENT_AUTO_RUN=1` + `AGENT_AUTO_ENGINE=policy` 成为默认演示配置
- Agent Console 显示“自动 策略 / LLM”

## 0.3.4 — 2026-11-23

收敛通知能力，仅保留 webhook 通知与模拟兜底。

### 变更
- 移除未启用的通知通道及相关配置
- 通知失败时回退模拟工单，不阻塞主循环

### 保留
- 通用 `MAINTENANCE_WEBHOOK_URL` 与模拟兜底

## 0.3.3 — 2026-11-23

真实通知通道。

### 新增
- 通用 webhook 通知：告警推送、失败回退
- `notification.sent` 增加 provider/status/error，真实/模拟可区分
- `tools/notify_check.py`：不启动 Web 服务也能联调通知通道

### 变更
- Agent Console 显示通知通道是否已配置

## 0.3.2 — 2026-11-23

接入真实 DeepSeek。

### 新增
- 最小 `.env` 加载器（`app/env.py`），shell 环境变量优先；`.env` 已 gitignore
- 实测 `deepseek-flash`（4.1 Flash）支持 function calling
- Agent 真实模型会话：`read_state` 工具调用、自然语言总结、usage 落 trace
- 模型上下文/输出上限调整（max_tokens 4000）
- Agent Console 轻量 Markdown 渲染（标题/加粗/行内代码/列表）
- 顶栏模型名与 AUTO/MANUAL 实时显示

### 变更
- `AGENT["model"]` 默认改为 `deepseek-flash`
- DeepSeek 请求超时 40s → 60s

## 0.3.1 — 2026-11-23

前端 Agent Console。

### 新增
- 顶栏 Agent 按钮：模型（DeepSeek/Policy）与 AUTO/MANUAL 状态
- 右侧抽屉：会话列表、巡检指令、场景注入（储能过温/桩故障/关口越限）
- 会话详情：步骤时间线、工具卡（参数/结果/耗时）、trace JSON
- 审批卡：`needs_approval` 时批准/拒绝，逐条授权
- 工具卡设备 ID 点击 → 3D 相机聚焦 + 地面高亮圈
- `KERNEL_DB` 环境变量，便于并行启动测试实例

## 0.3.0 — 2026-11-23

命令、工具与 MVP Harness。

### 新增
- `app/commands/`：命令 schema、校验、幂等、回读、补偿、授权
- `app/tools/`：11 个工具（6 读 + 3 写 + 2 外部），白名单 + JSON Schema + 权限
- `app/harness/`：Session、DeepSeekAdapter、PolicyModel、权限门、trace、异常 watcher
- 储能短期功率覆盖（`bess.override_*`，到期自动清除）
- 充电桩限功率（`charger.limit_kw`）
- 维修通知：模拟通道 + 可选 webhook
- 新增 API：`/api/agent/*`、`/api/commands`、`/api/scenario/anomaly`
- 新增自检：`tools/agent_check.py`

### 修复
- Agent 多动作时逐个审批，不再"批准一个带出全部"
- 无 API key 时自动退回 PolicyModel，并写 `agent.error`
- 事件表 reset 时重置 `sqlite_sequence`，seq 从 1 开始
- 命令目标校验：BESS 动作不能指向充电桩

## 0.2.0 — 2026-11-23

孪生内核与事件流。

### 新增
- `app/kernel/`：事件模型、SQLite append-only 存储、SSE 总线、独立随机流
- 车辆到达：非齐次泊松 + 每小时需求因子 + 拥挤反馈 + 单 tick/10 分钟/小时三层护栏
- 充电会话状态机：`requested → started → plugged → completed → ended`，异常时 `aborted`
- 异常引擎：桩故障、储能过温、光伏掉云、需量越限；随机发生、有限时长、改世界状态
- 快照事件 `state.snapshot`（60 s）+ 全量 `snapshot()` 接口
- `tools/kernel_check.py`：7 天完整性/到达/异常/可复现/压力自检
- `app/kernel/demo.py`：离线跑一天并打印事件流摘要
- `/api/kernel/*` 接口 + `/api/stream`、`/api/state`、`/api/series` 兼容前端

### 修复
- 异常 ID 改为计数器生成，保证同种子事件流完全可复现
- 充电完成后再遇桩故障，走正常离场，不再同时记 completed/aborted
- 控制接口改为 async，避免 API 线程与仿真协程抢同一个 SQLite 事务

## 0.1.0 — 2026-11-23

首个可运行版本，完成基础架构、三维界面与日前 LP 接入。

### 新增
- 前端三维场景与界面：`frontend/src/three`、`frontend/src/components`、样式与类型
- 日前 LP 模型：`backend/app/models/lp_plan.py`，与仿真内核解耦
- 站级参数：`backend/app/config.py`（光伏、储能、充电桩、电价、车型）
- `ARCHITECTURE.md`：Agent Harness 目标架构与模块边界
- 最小后端：健康检查、catalog、LP 计划、静态托管
