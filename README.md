# PVSC-Agent

光储充一体化电站的数字孪生，**以 Agent 为中心**重构。

- 旧项目：`../PVSC-Twin`（保留不动，作为素材库与历史版本）
- 新仓库：只继承**前端界面**和**LP 模型**，其余文档、证据、仿真内核全部舍弃
- 目标架构：见 [ARCHITECTURE.md](ARCHITECTURE.md)

## 当前状态（0.1.0 · 骨架）

| 部分 | 状态 |
|---|---|
| 日前 LP（96 段 × 15 min） | ✅ 已解耦，可独立求解 |
| 最小后端（health / catalog / plan） | ✅ 可启动 |
| 继承的前端（3D + 看板） | 🟡 构建已通过；还没接新内核，打开会显示"等待孪生数据" |
| 事件流 / 世界模型 / 命令执行器 | ⬜ 未实现 |
| Agent Harness / LLM | ⬜ 未实现 |

> 这个仓库现在的定位是**干净的起点**，不是可演示系统。下一步按 `ARCHITECTURE.md` 搭纵切。

## 继承 / 舍弃

| 继承 | 舍弃 |
|---|---|
| `frontend/src/three`（三维场景） | 旧 `docs/01`–`05`、证据 JSON、截图 |
| `frontend/src/components`（顶栏/KPI/图表/事件流/桩条） | 旧仿真内核（engine / db / bus / api / SSE） |
| `frontend/src/styles.css`、类型、格式化工具 | 旧工具脚本与测试 |
| `backend/app/models/lp_plan.py`（已去 Engine/Store 依赖） | 旧前端构建产物、node_modules |
| `backend/app/config.py`（站级参数、电价、车型） | 课程要求整理、答辩材料 |

## 快速开始

一键启动（前端未构建时会先构建，然后起后端）：

```powershell
.\start.cmd
```

如果 PowerShell 拦截脚本（未签名），用 `start.cmd` 即可；它只对本次调用绕过执行策略。
也可以手动：`powershell -ExecutionPolicy Bypass -File .\start.ps1`。

或分步来。

### 1. 跑一次日前 LP

```powershell
cd backend
python -m app.models.lp_plan
# 输出 summary，并写入 backend/data/plan.json
```

依赖：Python 3.11+、numpy、scipy。首次使用可 `pip install -r requirements.txt`。

### 2. 起最小后端

```powershell
cd backend
python run.py
# http://127.0.0.1:8000/api/health
# http://127.0.0.1:8000/api/plan
# http://127.0.0.1:8000/api/catalog
# http://127.0.0.1:8000/docs
```

### 3. 前端（可选）

```powershell
cd frontend
npm install
npm run dev      # http://127.0.0.1:5173，/api 代理到 8000
# 或 npm run build
```

> **Windows 构建注意**：esbuild 清理临时文件可能报 `Access is denied`。构建前把临时目录指到仓库内：
> `$env:TEMP="$PWD\..\.tmp"; $env:TMP=$env:TEMP`。`start.ps1` 已处理，手动构建时也要设。

> 现在还没有 `/api/state` 和 `/api/stream`，所以界面会停在"等待孪生数据"；这是预期的。

## 目录

```
PVSC-Agent/
├─ ARCHITECTURE.md          Agent Harness 目标架构（先读这个）
├─ CHANGELOG.md
├─ start.cmd                Windows 一键启动（绕过执行策略）
├─ start.ps1                构建 + 启动
├─ backend/
│  ├─ app/
│  │  ├─ config.py          站级参数、电价、车型
│  │  ├─ main.py            最小 API（health/catalog/plan）
│  │  └─ models/
│  │     └─ lp_plan.py      日前 LP（继承，已解耦）
│  ├─ data/                 plan.json 等运行产物（gitignore）
│  ├─ requirements.txt
│  └─ run.py
├─ frontend/                继承的 3D 与面板（待接新内核）
└─ docs/                    暂时空，后续放证据与报告
```

## 下一步（按顺序）

1. **冻结版本**：`git init` + 首个 commit + tag（本仓库已完成）
2. **搭骨架**：`kernel`（虚拟时钟/状态/事件）+ `commands`（校验/回读）
3. **工具层**：先实现 4 个只读工具 + `solve_plan`
4. **Harness 纵切**：没有 LLM 也能跑的 `PolicyModel` 会话
5. **接 LLM**：换成 `ModelAdapter`，跑通"观察→提案→授权→执行→回读"
6. **五场景 + 指标 + trace 回放**

## 待定

- LLM 用哪家（DeepSeek / OpenAI / 本地 Ollama / 暂无）
- 答辩时间
- 对象保留充电站 3D，还是换成论文的小区微网
