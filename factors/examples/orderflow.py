# free signals: https://194-242-56-10.sslip.io/m/gh
"""
示例因子：订单流不平衡（Order Flow Imbalance, OFI）。

公式来自 Cont, Kukanov & Stoikov (2014), "The Price Impact of Order Book Events"：

    e_t = 1{P^b_t >= P^b_{t-1}} · q^b_t  −  1{P^b_t <= P^b_{t-1}} · q^b_{t-1}
        − 1{P^a_t <= P^a_{t-1}} · q^a_t  +  1{P^a_t >= P^a_{t-1}} · q^a_{t-1}

含义：把相邻两个快照之间，买一/卖一在价和量上的变化折算成一个净买压力。
价格上涨（买一上移）计为正，买一下移计为负；卖盘同理反向。四项相加即
"这一瞬间是买方在推还是卖方在砸"。

注意它只用一档数据，不依赖逐笔委托还原，因此对数据要求最低——
只要 tick 快照有 10 档队列就能算。
"""

import numpy as np
import pandas as pd

from factors.FactorBase import FactorBase


def _first_or_zero(arr) -> float:
    if arr is None:
        return 0.0
    a = np.asarray(arr)
    return float(a[0]) if a.size > 0 else 0.0


@FactorBase.register(["OrderFlowImbalance"])
class OrderFlowImbalance(FactorBase):
    """
    agg_method = "sum"：流量类因子，分钟聚合成净流入量。
    """

    agg_method = "sum"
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

        prev_bid_px = bid_px.shift(1)
        prev_ask_px = ask_px.shift(1)
        prev_bid_qty = bid_qty.shift(1)
        prev_ask_qty = ask_qty.shift(1)

        # 买盘：价格上移计入当前量，价格下移计入前值量
        bid_term = (bid_px >= prev_bid_px).astype(float) * bid_qty \
            - (bid_px <= prev_bid_px).astype(float) * prev_bid_qty
        # 卖盘：方向相反
        ask_term = (ask_px <= prev_ask_px).astype(float) * ask_qty \
            - (ask_px >= prev_ask_px).astype(float) * prev_ask_qty

        ofi = (bid_term - ask_term).fillna(0.0)

        security_id = df["NESCSecurityID"].iloc[0]
        return ofi.to_frame(name=security_id)
