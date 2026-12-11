# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""
因子基类 — 声明式抽象基类。

所有因子必须继承此类并实现 calculate_raw()。
通过类属性声明聚合方式和所需数据源。
通过 @FactorBase.register([因子名]) 装饰器自动注册到工厂。
"""

from abc import ABC, abstractmethod
from typing import Any, Callable, Optional, Type, Union, List, Dict, Tuple

import pandas as pd


class FactorBase(ABC):
    """
    因子抽象基类。

    类属性（子类覆盖）:
        agg_method: 聚合方式，"sum" | "mean" | "count" | "last" | 自定义函数
        data_sources: 需要的数据源列表，如 ["tick"]、["transaction", "order"]
    """

    agg_method: Union[str, Callable[..., Any]] = "sum"
    data_sources: List[str] = ["transaction"]

    # 因子名 → 类引用，由 @register 装饰器填充
    _registry: Dict[str, Type["FactorBase"]] = {}

    @classmethod
    def register(cls, factor_names: List[str]):
        """装饰器：将因子类注册到全局注册表。

        用法:
            @FactorBase.register(["MicropriceMinusMid", "Microprice"])
            class MicropriceMinusMid(FactorBase):
                ...
        """
        def decorator(factor_cls):
            for name in factor_names:
                cls._registry[name] = factor_cls
            return factor_cls
        return decorator

    def __init__(self, factorName: str, data: Union[dict, pd.DataFrame]):
        self.factorName = factorName
        self.data = data

    @abstractmethod
    def calculate_raw(self) -> Optional[pd.DataFrame]:
        """
        返回 tick/事件级原始序列，不做 resample。
        由上层 FactorMain 统一聚合。
        """
        ...
