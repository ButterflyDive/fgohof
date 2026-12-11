"""
示例因子测试 — 验证计算逻辑与上层聚合约定的正确性。

重点是数值本身可复核，而不是"跑通就行"：
- MicroPrice / MidPrice 按公开公式手算对照
- OFI 用两个快照构造已知答案
- 分钟聚合后的行数必须是 242（A 股 4 小时交易 = 242 个分钟标签）
"""

import os
import sys

import numpy as np
import pandas as pd
import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from calculate.FactorCalculate import FactorCalculate
import util.TimeUtil as tu


def two_tick_frame():
    """
    两个 tick 快照，用于手算 OFI。

    t0: bid 100.0 x 1000, ask 100.5 x 2000
    t1: bid 100.1 x 1500, ask 100.6 x 1800
    """
    times = pd.to_datetime(["2026-01-05 09:30:00", "2026-01-05 09:30:03"])
    return pd.DataFrame(
        {
            "NESCSecurityID": ["600519.SH", "600519.SH"],
            "BuyPriceQueue": [[100.0], [100.1]],
            "SellPriceQueue": [[100.5], [100.6]],
            "BuyOrderQtyQueue": [[1000.0], [1500.0]],
            "SellOrderQtyQueue": [[2000.0], [1800.0]],
            "MDDate": [20260105, 20260105],
            "MDTime": [93000000, 93003000],
        },
        index=times,
    )


class TestQuoteFactors:

    def test_mid_price(self):
        tick = two_tick_frame()
        out = FactorCalculate("MidPrice", {"tick": tick}).calculate()
        # (100.0 + 100.5) / 2 = 100.25
        assert out.iloc[0, 0] == pytest.approx(100.25)

    def test_micro_price(self):
        tick = two_tick_frame()
        out = FactorCalculate("MicroPrice", {"tick": tick}).calculate()
        # (ask*bid_qty + bid*ask_qty) / (bid_qty + ask_qty)
        expected = (100.5 * 1000 + 100.0 * 2000) / 3000
        assert out.iloc[0, 0] == pytest.approx(expected)

    def test_diff_equals_micro_minus_mid(self):
        tick = two_tick_frame()
        mid = FactorCalculate("MidPrice", {"tick": tick}).calculate()
        micro = FactorCalculate("MicroPrice", {"tick": tick}).calculate()
        diff = FactorCalculate("MicroPriceMinusMid", {"tick": tick}).calculate()
        assert diff.iloc[0, 0] == pytest.approx(micro.iloc[0, 0] - mid.iloc[0, 0])

    def test_column_is_security_id(self):
        tick = two_tick_frame()
        out = FactorCalculate("MidPrice", {"tick": tick}).calculate()
        assert out.columns[0] == "600519.SH"

    def test_missing_column_returns_none(self):
        tick = two_tick_frame().drop(columns=["SellOrderQtyQueue"])
        assert FactorCalculate("MicroPrice", {"tick": tick}).calculate() is None

    def test_empty_input_returns_none(self):
        assert FactorCalculate("MicroPrice", {"tick": pd.DataFrame()}).calculate() is None


class TestOrderFlowImbalance:

    def test_known_value(self):
        """
        第 2 个快照（前值：bid 100.0 x 1000，ask 100.5 x 2000）：

          买盘项 = 1{100.1 >= 100.0} * 1500 - 1{100.1 <= 100.0} * 1000 = +1500
          卖盘项 = 1{100.6 <= 100.5} * 1800 - 1{100.6 >= 100.5} * 2000 = -2000
          OFI   = 买盘项 - 卖盘项 = 1500 + 2000 = 3500

        读法：买一价上移且挂单变厚；卖一价上移且挂单变薄（卖方撤退），
        两项都指向买方压力，因此为正 3500。
        """
        tick = two_tick_frame()
        out = FactorCalculate("OrderFlowImbalance", {"tick": tick}).calculate()
        assert out.iloc[0, 0] == pytest.approx(0.0)   # 首个快照无前值
        assert out.iloc[1, 0] == pytest.approx(3500.0)


class TestTradeFlow:

    def _frame(self):
        times = pd.to_datetime(
            ["2026-01-05 09:30:00", "2026-01-05 09:30:01", "2026-01-05 09:30:02"]
        )
        return pd.DataFrame(
            {
                "NESCSecurityID": ["000001.SZ"] * 3,
                "TradePrice": [10.0, 10.01, 10.02],
                "TradeQty": [100, 200, 300],
                "TradeType": [0, 1, 0],  # 第 2 笔是撤单，应被剔除
                "MDDate": [20260105] * 3,
                "MDTime": [93000000, 93001000, 93002000],
            },
            index=times,
        )

    def test_volume_excludes_cancel(self):
        out = FactorCalculate("TradeVolume", {"transaction": self._frame()}).calculate()
        assert out.iloc[:, 0].sum() == pytest.approx(400.0)  # 100 + 300

    def test_amount(self):
        out = FactorCalculate("TradeAmount", {"transaction": self._frame()}).calculate()
        assert out.iloc[:, 0].sum() == pytest.approx(10.0 * 100 + 10.02 * 300)


class TestOrderFlowReconstruction:
    """util/order_flow.py：从快照差分还原委托事件流。"""

    def test_reconstruct_returns_event_frame(self):
        from util.order_flow import reconstruct_order_flow

        events = reconstruct_order_flow(two_tick_frame())
        assert events is not None
        assert set(events.columns) == {"price", "qty", "side", "mid_price"}
        assert len(events) > 0
        assert set(events["side"].unique()).issubset({"B", "S", "C"})

    def test_missing_column_returns_none(self):
        from util.order_flow import reconstruct_order_flow

        tick = two_tick_frame().drop(columns=["BuyPriceQueue"])
        assert reconstruct_order_flow(tick) is None

    def test_single_tick_has_no_events(self):
        from util.order_flow import reconstruct_order_flow

        events = reconstruct_order_flow(two_tick_frame().iloc[:1])
        assert events is not None
        assert len(events) == 0


class TestMinuteAggregation:
    """复现 FactorMain 的聚合链路：resample 1min + reindex 到 242 个交易分钟。"""

    def _aggregate(self, raw, factor_name):
        agg = FactorCalculate.get_agg_method(factor_name)
        res = raw.resample("1min", closed="left", label="left").agg(agg)
        return res.reindex(index=tu.getTradeTime("20260105"), fill_value=0)

    def test_minutes_are_242(self):
        assert len(tu.getTradeTime("20260105")) == 242

    def test_volume_aggregates_into_first_minute(self):
        frame = TestTradeFlow()._frame()
        raw = FactorCalculate("TradeVolume", {"transaction": frame}).calculate()
        res = self._aggregate(raw, "TradeVolume")
        assert len(res) == 242
        assert res.iloc[0, 0] == pytest.approx(400.0)
        assert res.iloc[1, 0] == pytest.approx(0.0)

    def test_mean_used_for_quote_factor(self):
        """两个快照都落在 09:30 这一分钟，均值应为 (100.25 + 100.35) / 2。"""
        tick = two_tick_frame()
        raw = FactorCalculate("MidPrice", {"tick": tick}).calculate()
        res = self._aggregate(raw, "MidPrice")
        assert res.iloc[0, 0] == pytest.approx(100.3)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
