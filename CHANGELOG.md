# Changelog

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
- `/api/kernel/*` 接口 + `/api/stream`、`/api/state`、`/api/series` 兼容旧前端

### 修复
- 异常 ID 改为计数器生成，保证同种子事件流完全可复现
- 充电完成后再遇桩故障，走正常离场，不再同时记 completed/aborted
- 控制接口改为 async，避免 API 线程与仿真协程抢同一个 SQLite 事务

## 0.1.0 — 2026-11-23

新仓库起点，只做"资产继承 + 边界清理"，不引入新功能。

### 继承
- 前端三维场景与界面：`frontend/src/three`、`frontend/src/components`、样式与类型
- 日前 LP 模型：`backend/app/models/lp_plan.py`（已与旧 Engine / Store 解耦）
- 站级参数：`backend/app/config.py`（光伏、储能、充电桩、电价、车型）

### 舍弃
- 旧项目的 `docs/01`–`05`、证据 JSON、截图、课程要求整理
- 旧仿真内核（engine / db / bus / api / SSE）
- 旧工具脚本与测试（后续按新架构重写）
- 旧前端构建产物与依赖目录

### 新增
- `ARCHITECTURE.md`：Agent Harness 目标架构与模块边界
- 最小后端：健康检查、catalog、LP 计划、静态托管
