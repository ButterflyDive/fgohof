# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
示例因子：成交类。

最朴素但最常用的两个量：分钟成交量、分钟成交额。
演示"因子只算到事件级、聚合交给上层"的约定——这里不对时间做任何 groupby，
返回逐笔成交的金额序列，由 FactorMain 统一 resample("1min").sum()。
"""

import pandas as pd

from factors.FactorBase import FactorBase


@FactorBase.register(["TradeVolume", "TradeAmount"])
class TradeFlow(FactorBase):
    """
    TradeVolume：成交量（股）
    TradeAmount：成交额（元）
    """

    agg_method = "sum"
    data_sources = ["transaction"]

    REQUIRED_COLS = ["TradeQty", "NESCSecurityID"]

    def __init__(self, factorName, data):
        super().__init__(factorName, data)
        self.trade_df = data.get("transaction") if isinstance(data, dict) else data

    def calculate_raw(self):
        df = self.trade_df
        if df is None or df.empty:
            return None
        if not isinstance(df.index, pd.DatetimeIndex):
            return None
        for col in self.REQUIRED_COLS:
            if col not in df.columns:
                return None

        # 深交所的撤单混在逐笔成交里（TradeType=1），只保留正常成交
        work = df
        if "TradeType" in work.columns:
            work = work[work["TradeType"] == 0]
        if work.empty:
            return None

        qty = pd.to_numeric(work["TradeQty"], errors="coerce").fillna(0.0)

        if self.factorName == "TradeAmount":
            if "TradePrice" not in work.columns:
                return None
            px = pd.to_numeric(work["TradePrice"], errors="coerce").fillna(0.0)
            value = qty * px
        else:
            value = qty

        security_id = work["NESCSecurityID"].iloc[0]
        return value.astype(float).to_frame(name=security_id)
