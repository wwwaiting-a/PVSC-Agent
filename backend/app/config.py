"""电站参数、分时电价、车型库、到达率曲线。

所有"物理量"集中在这里，方便答辩时解释每个数字的出处。
数值口径：200 kWp 车棚 + 2×215 kWh 储能 + 6×120 kW 直流桩 + 800 kVA 箱变。
储能效率与论文一致取 90% 量级（这里按单向 0.95，往返 0.9025 折算）。
"""

from __future__ import annotations

import os

from .env import load_env

# 本地 .env 先加载；shell 环境变量优先（load_env 用 setdefault）
load_env()

TZ = "Asia/Shanghai"
SIM_START = "2026-11-10T05:30:00+08:00"   # 从日出前起跑，预热 2h 后正好 7:30

STATION = {
    "id": "ST-01",
    "name": "光储充一体化充电站 · 01",
    "pv_kwp": 200.0,
    "bess_capacity_kwh": 430.0,     # 2 × 215 kWh
    "bess_power_kw": 200.0,         # 2 × 100 kW PCS
    "bess_soc_min": 0.10,
    "bess_soc_max": 0.90,
    "bess_soc_init": 0.42,
    "bess_eta": 0.95,               # 单向效率，往返 0.9025
    "bess_cell_c": 25.0,            # 电芯初始温度 ℃
    "charger_count": 6,
    "charger_kw": 120.0,
    "transformer_kva": 800.0,
    "power_factor": 0.95,
    "aux_kw": 15.0,                 # 站用电（照明、监控、冷却）
    "bess_valley_target": 0.75,     # 谷段只充到 75%，给中午光伏留消纳空间
}

# 余电上网电价（元/kWh）。不能按零售价结算，否则成本会被"卖电收益"抹平
EXPORT_PRICE = 0.38

# 从"派到某个桩"到"插枪开始充电"的虚拟秒数：进站 + 泊车 + 插枪。
# 前端用它换算车辆驶入动画的时长，两边保持同步。
PLUG_DELAY_S = 150

# 一辆车拔枪离场后，车位空置多久才接下一辆（留给倒车出位）
CLEARING_S = 180

# 派桩节流：必须大于 PLUG_DELAY_S，保证前一辆插上枪之前不会再放车进来，
# 否则同一时刻会有两辆车同时在进站通道上，前端必然叠住
ASSIGN_INTERVAL_S = 180

# 变压器可用有功 = 800 kVA × 0.95
TRANSFORMER_KW = STATION["transformer_kva"] * STATION["power_factor"]  # 760 kW

# 分时电价（元/kWh）：谷 0.31 / 平 0.72 / 峰 1.18
TARIFF = [
    (0, 7, "valley", 0.31),
    (7, 10, "flat", 0.72),
    (10, 15, "peak", 1.18),
    (15, 18, "flat", 0.72),
    (18, 21, "peak", 1.18),
    (21, 23, "flat", 0.72),
    (23, 24, "valley", 0.31),
]

PERIOD_LABEL = {"valley": "谷", "flat": "平", "peak": "峰"}
PERIOD_COLOR = {"valley": "#3b82f6", "flat": "#94a3b8", "peak": "#f97316"}


def tariff_at(hour: int) -> tuple[str, float]:
    """按整点返回 (时段类型, 电价)。"""
    for start, end, period, price in TARIFF:
        if start <= hour < end:
            return period, price
    return "flat", 0.72


# 充电接受曲线：SOC -> 允许功率占额定比例（简化 CC-CV）
# 0~55% 恒功率；之后线性收敛到 95% 以上为涓流
def charge_curve(soc: float) -> float:
    if soc < 0.55:
        return 1.0
    if soc < 0.80:
        return 1.0 - (soc - 0.55) / 0.25 * 0.40      # 1.00 -> 0.60
    if soc < 0.90:
        return 0.60 - (soc - 0.80) / 0.10 * 0.32     # 0.60 -> 0.28
    if soc < 0.95:
        return 0.28 - (soc - 0.90) / 0.05 * 0.20     # 0.28 -> 0.08
    return max(0.02, 0.08 - (soc - 0.95) / 0.05 * 0.06)


# 车型库：容量 / 最大充电功率 / 出现权重
VEHICLES = [
    {"code": "MINI-EV", "name": "五菱宏光 MINIEV", "brand": "五菱", "capacity_kwh": 17.3,
     "max_charge_kw": 20.0, "weight": 0.14, "color": "#9ec5f0"},
    {"code": "BYD-DOLPHIN", "name": "比亚迪海豚", "brand": "比亚迪", "capacity_kwh": 44.9,
     "max_charge_kw": 60.0, "weight": 0.24, "color": "#7fd1c1"},
    {"code": "TESLA-M3", "name": "特斯拉 Model 3", "brand": "特斯拉", "capacity_kwh": 60.0,
     "max_charge_kw": 170.0, "weight": 0.22, "color": "#e8e8e8"},
    {"code": "BYD-HAN", "name": "比亚迪汉 EV", "brand": "比亚迪", "capacity_kwh": 85.4,
     "max_charge_kw": 120.0, "weight": 0.18, "color": "#c0392b"},
    {"code": "NIO-ET5", "name": "蔚来 ET5", "brand": "蔚来", "capacity_kwh": 75.0,
     "max_charge_kw": 140.0, "weight": 0.14, "color": "#5b8def"},
    {"code": "LI-MEGA", "name": "理想 MEGA", "brand": "理想", "capacity_kwh": 102.7,
     "max_charge_kw": 250.0, "weight": 0.08, "color": "#8d8d8d"},
]

# 每小时期望到达车辆数（早高峰 + 午间 + 晚高峰）
ARRIVAL_RATE = [
    0.6, 0.4, 0.3, 0.2, 0.2, 0.5, 1.6, 3.4, 4.2, 3.6,
    3.0, 2.8, 3.2, 3.0, 2.6, 2.4, 2.8, 3.8, 4.6, 3.6,
    2.6, 1.6, 1.0, 0.7,
]

# 整体到达强度系数：调高一点，演示时站里始终有车
ARRIVAL_SCALE = 2.6

# 光伏：装机容量对应的 STC 效率与温度系数
PV_TEMP_COEF = -0.0038       # /℃
PV_NOCT_OFFSET = 22.0        # 组件温度 = 环境温度 + 辐照度 × 该系数

# ---------------------------------------------------------------------------
# 内核（kernel）参数
# ---------------------------------------------------------------------------
SIM_SEED = 20261123          # 全局主种子；各随机流由它派生，互不干扰

KERNEL = {
    "tick_s": 30.0,          # 离线仿真步长（虚拟秒）
    "snapshot_s": 60.0,      # 状态快照事件间隔
    "queue_capacity": 8,     # 排队上限；再来的车直接拒绝（并记事件）
    "max_arrivals_10min": 8, # 任意 10 分钟窗口内的到达上限
    "max_arrivals_hour": 24, # 任意小时内的到达上限
    "anomaly_per_day": float(os.getenv("SIM_ANOMALY_PER_DAY", "6.0")),  # 异常事件的期望条数/天
    "anomaly_max_active": 2, # 同时存在的异常上限
    "horizon_days": float(os.getenv("SIM_HORIZON_DAYS", "7")),  # 仿真时间窗（虚拟日）
    "done_hold_s": 180,      # 充满后占用车位的时长
}

# 各异常的权重、持续时长（秒）、严重级别
ANOMALY_SPECS = {
    "charger.fault": {
        "weight": 0.40, "duration": (300, 1200), "severity": "warning",
        "detail": "充电桩功率模块/通信异常，桩暂停服务",
    },
    "bess.over_temp": {
        "weight": 0.20, "duration": (600, 1800), "severity": "critical",
        "detail": "储能电芯温度超过 40℃，PCS 降额运行",
    },
    "pv.cloud_drop": {
        "weight": 0.25, "duration": (300, 900), "severity": "info",
        "detail": "云层遮挡，光伏出力短时下降",
    },
    "grid.overload": {
        "weight": 0.15, "duration": (120, 600), "severity": "warning",
        "detail": "关口需量逼近箱变容量，充电负荷受限",
    },
}

# ---------------------------------------------------------------------------
# Agent Harness
# ---------------------------------------------------------------------------
AGENT = {
    "max_steps": 6,
    "temperature": 0.0,
    "max_tokens": 4000,
    "model": "deepseek-flash",         # 4.1 Flash 的实际 model id
    "base_url": "https://api.deepseek.com",
    "auto_run": True,                  # 异常出现时自动触发一次会话
    "auto_approve": True,              # 无人值守演示；生产应改为 False
    "trace_dir": "data/traces",
}

# Jev（TypeSafe System One）快速决策层：只做有界策略选择，不生成文本。
# 默认关闭；设置 JEV_ENABLED=1 且配置 JEV_API_KEY 后才启用。
JEV = {
    "enabled": os.getenv("JEV_ENABLED", "0").strip().lower() in ("1", "true", "yes"),
    "base_url": os.getenv("JEV_BASE_URL", "https://api.typesafe.ai/v1"),
    "model": os.getenv("JEV_MODEL", "jev-latest"),
    "timeout_s": float(os.getenv("JEV_TIMEOUT_S", "1.5")),
    "min_confidence": float(os.getenv("JEV_MIN_CONFIDENCE", "0.60")),
}


def vehicle_by_code(code: str) -> dict:
    for v in VEHICLES:
        if v["code"] == code:
            return v
    raise KeyError(code)
