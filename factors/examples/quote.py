# free signals: https://194-242-56-10.sslip.io/m/gh
"""
示例因子：报价类。

公式来源为公开文献，只用于演示"声明式因子"的写法：
    mid      = (ask_1 + bid_1) / 2
    micro    = (ask_1 * bid_qty_1 + bid_1 * ask_qty_1) / (bid_qty_1 + ask_qty_1)

MicroPrice 的含义：以对手方挂单量作为权重，估计"真实成交会落在哪一侧"。
买盘挂单越厚（bid_qty 大），微观价格越靠近 ask——因为下一笔主动卖单
更容易吃掉买盘，成交更可能发生在低位。这是 A 股 tick 级别最常用的一类信号。

三个因子名共用一套逻辑，按 factorName 分支返回不同结果——
这与"一个类注册多个因子名"的约定一致。
"""

import numpy as np
import pandas as pd

from factors.FactorBase import FactorBase


def _first_or_zero(arr) -> float:
    """取数组第一个元素，空值返回 0。"""
    if arr is None:
        return 0.0
    a = np.asarray(arr)
    return float(a[0]) if a.size > 0 else 0.0


@FactorBase.register(["MidPrice", "MicroPrice", "MicroPriceMinusMid"])
class QuoteFactors(FactorBase):
    """
    中间价 / 微观价格 / 两者之差。

    agg_method = "mean"：报价类因子是状态量，分钟聚合取均值。
    返回 tick 级 Series（列名 = 股票代码），聚合交给上层统一执行。
    """

    agg_method = "mean"
    data_sources = ["tick"]

    REQUIRED_COLS = [
        "BuyPriceQueue",
        "SellPriceQueue",
        "BuyOrderQtyQueue",
        "SellOrderQtyQueue",
        "NESCSecurityID",
    ]

    def __init__(self, factorName, data):
        super().__init__(factorName, data)
        self.tick_df = data.get("tick") if isinstance(data, dict) else data

    def calculate_raw(self):
        df = self.tick_df
        if df is None or df.empty:
            return None
        if not isinstance(df.index, pd.DatetimeIndex):
            return None
        for col in self.REQUIRED_COLS:
            if col not in df.columns:
                return None

        bid_px = df["BuyPriceQueue"].apply(_first_or_zero)
        ask_px = df["SellPriceQueue"].apply(_first_or_zero)
        bid_qty = df["BuyOrderQtyQueue"].apply(_first_or_zero)
        ask_qty = df["SellOrderQtyQueue"].apply(_first_or_zero)

        mid = (ask_px + bid_px) / 2.0

        denom = bid_qty + ask_qty
        valid = denom > 0
        micro = pd.Series(0.0, index=df.index)
        micro[valid] = (
            ask_px[valid] * bid_qty[valid] + bid_px[valid] * ask_qty[valid]
        ) / denom[valid]

        if self.factorName == "MidPrice":
            value = mid.fillna(0.0)
        elif self.factorName == "MicroPrice":
            value = micro.fillna(0.0)
        else:
            value = (micro - mid).fillna(0.0)

        security_id = df["NESCSecurityID"].iloc[0]
        return value.to_frame(name=security_id)
