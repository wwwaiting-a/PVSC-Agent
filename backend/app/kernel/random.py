"""可复现随机流。

用 numpy 的 SeedSequence 派生多条独立流：
    arrivals  到达过程（泊松 + 小时需求因子）
    vehicle   车型、SOC、车牌
    anomaly   异常发生/类型/时长
    weather   天气扰动（预留给云层噪声）
    misc      其他抖动

分开的理由：某一条流多抽/少抽一个随机数，不会让其它维度整体错位，
所以"换一个异常策略"不会改变车流，A/B 对比才有意义。
"""

from __future__ import annotations

import numpy as np


class RandomStreams:
    def __init__(self, seed: int) -> None:
        children = np.random.SeedSequence(seed).spawn(5)
        self.arrivals = np.random.default_rng(children[0])
        self.vehicle = np.random.default_rng(children[1])
        self.anomaly = np.random.default_rng(children[2])
        self.weather = np.random.default_rng(children[3])
        self.misc = np.random.default_rng(children[4])
        self.seed = seed
