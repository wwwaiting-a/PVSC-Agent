# Changelog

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
