# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
﻿"""
框架测试 — 验证框架自身行为，不需要真实行情数据。

运行:
    python -m pytest tests/ -v

覆盖：
1. 因子自动发现与注册
2. 声明式属性（agg_method / data_sources）
3. 惰性工厂行为
4. FactorBase 抽象基类约束
5. 数据源接口与实现
6. 配置缺失时的兜底
"""

import os
import sys

import numpy as np
import pandas as pd
import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from calculate.FactorCalculate import FactorCalculate, discover_factors
from factors.FactorBase import FactorBase

EXAMPLE_FACTORS = [
    "MidPrice",
    "MicroPrice",
    "MicroPriceMinusMid",
    "OrderFlowImbalance",
    "TradeVolume",
    "TradeAmount",
]


def make_mock_tick(security_id="600519.SH", n_ticks=100):
    """构造 mock tick 快照。"""
    times = pd.date_range("2026-01-05 09:30:00", periods=n_ticks, freq="500ms")
    return pd.DataFrame(
        {
            "NESCSecurityID": [security_id] * n_ticks,
            "BuyPriceQueue": [[100.0 + i * 0.01] for i in range(n_ticks)],
            "SellPriceQueue": [[100.5 + i * 0.01] for i in range(n_ticks)],
            "BuyOrderQtyQueue": [[1000 + i] for i in range(n_ticks)],
            "SellOrderQtyQueue": [[2000 + i] for i in range(n_ticks)],
            "MDDate": [20260105] * n_ticks,
            "MDTime": [93000000 + i for i in range(n_ticks)],
        },
        index=times,
    )


def make_mock_transaction(security_id="600519.SH", n_trades=50):
    """构造 mock 逐笔成交。"""
    times = pd.date_range("2026-01-05 09:30:00", periods=n_trades, freq="1s")
    return pd.DataFrame(
        {
            "NESCSecurityID": [security_id] * n_trades,
            "TradePrice": [100.0 + i * 0.01 for i in range(n_trades)],
            "TradeQty": [100 * (i % 5 + 1) for i in range(n_trades)],
            "TradeType": [0] * n_trades,
            "TradeBSFlag": [1 if i % 2 == 0 else 2 for i in range(n_trades)],
            "MDDate": [20260105] * n_trades,
            "MDTime": [93000000 + i * 1000 for i in range(n_trades)],
        },
        index=times,
    )


# ======================================================================
# 1. 自动发现与注册
# ======================================================================

class TestDiscovery:

    def test_registry_not_empty(self):
        assert len(FactorBase._registry) > 0

    @pytest.mark.parametrize("name", EXAMPLE_FACTORS)
    def test_example_factor_registered(self, name):
        assert FactorCalculate.is_registered(name), f"{name} 未注册"

    def test_discover_is_idempotent(self):
        before = len(FactorBase._registry)
        discover_factors(force=True)
        assert len(FactorBase._registry) == before

    def test_registered_names_sorted(self):
        names = FactorCalculate.registered_names()
        assert names == sorted(names)
        assert set(EXAMPLE_FACTORS).issubset(set(names))


# ======================================================================
# 2. 声明式属性
# ======================================================================

class TestDeclarativeProps:

    @pytest.mark.parametrize("name", EXAMPLE_FACTORS)
    def test_agg_method_valid(self, name):
        agg = FactorCalculate.get_agg_method(name)
        assert agg in ("sum", "mean", "count", "last") or callable(agg)

    @pytest.mark.parametrize("name", EXAMPLE_FACTORS)
    def test_data_sources_nonempty(self, name):
        sources = FactorCalculate.get_data_sources(name)
        assert isinstance(sources, list) and sources

    def test_quote_factor_uses_mean(self):
        assert FactorCalculate.get_agg_method("MicroPrice") == "mean"

    def test_flow_factor_uses_sum(self):
        assert FactorCalculate.get_agg_method("OrderFlowImbalance") == "sum"

    def test_quote_factor_needs_tick(self):
        assert FactorCalculate.get_data_sources("MidPrice") == ["tick"]

    def test_trade_factor_needs_transaction(self):
        assert FactorCalculate.get_data_sources("TradeVolume") == ["transaction"]


# ======================================================================
# 3. 惰性工厂
# ======================================================================

class TestLazyFactory:

    def test_classmap_stores_classes(self):
        for name, cls in FactorCalculate._classMap.items():
            assert isinstance(cls, type), f"{name} 对应的不是类"

    def test_unknown_factor_returns_none(self):
        assert FactorCalculate("NoSuchFactor", {}).calculate() is None

    def test_empty_name_returns_none(self):
        assert FactorCalculate("", {}).calculate() is None

    def test_calculate_returns_dataframe(self):
        tick = make_mock_tick()
        result = FactorCalculate("MicroPrice", {"tick": tick}).calculate()
        assert isinstance(result, pd.DataFrame)
        assert len(result) == len(tick)


# ======================================================================
# 4. FactorBase 约束
# ======================================================================

class TestFactorBase:

    def test_cannot_instantiate_without_implementing(self):
        class Dummy(FactorBase):
            pass

        with pytest.raises(TypeError):
            Dummy("dummy", {})

    def test_default_agg_method(self):
        assert FactorBase.agg_method == "sum"

    def test_default_data_sources(self):
        assert FactorBase.data_sources == ["transaction"]

    def test_register_binds_class(self):
        @FactorBase.register(["__TestFactor__"])
        class _T(FactorBase):
            def calculate_raw(self):
                return None

        assert FactorCalculate._classMap.get("__TestFactor__") is _T
        # 清理，避免影响其他测试
        FactorBase._registry.pop("__TestFactor__", None)


# ======================================================================
# 5. 数据源
# ======================================================================

class TestDataSource:

    def test_pickle_source_is_base_subclass(self):
        from data.base import BaseDataSource
        from data.PickleDataSource import PickleDataSource

        assert issubclass(PickleDataSource, BaseDataSource)

    def test_missing_file_returns_none(self, monkeypatch):
        from data.PickleDataSource import PickleDataSource

        # 指向一个必然不存在的目录，验证"无数据返回 None"而不是抛异常
        monkeypatch.setenv("L2ALPHA_TICKPATH", os.path.join(os.sep, "__l2alpha_no_such_dir__"))
        source = PickleDataSource()
        assert source.get_data("tick", "600519.SH", "20260105") is None

    def test_unknown_source_type_returns_none(self):
        from data.PickleDataSource import PickleDataSource

        assert PickleDataSource().get_data("trades", "600519.SH", "20260105") is None


# ======================================================================
# 6. 配置兜底
# ======================================================================

class TestConfig:

    def test_paths_have_defaults(self):
        from util.config import L2AlphaConfig

        conf = L2AlphaConfig()
        assert conf.project_path
        assert conf.factor_path
        assert conf.log_path

    def test_env_overrides_ini(self, monkeypatch):
        from util.config import L2AlphaConfig

        monkeypatch.setenv("L2ALPHA_FACTORPATH", "/tmp/factors")
        assert L2AlphaConfig().factor_path == "/tmp/factors"

    def test_factor_names_split(self):
        from util.config import L2AlphaConfig

        names = L2AlphaConfig().get_factor_names("mix")
        assert isinstance(names, list)

    def test_unknown_category_returns_empty(self):
        from util.config import L2AlphaConfig

        assert L2AlphaConfig().get_factor_names("nonexistent") == []


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
