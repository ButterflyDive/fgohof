"""
因子工厂 — 惰性实例化 + 自动发现注册。

与常见写法不同，这里没有任何一行 `from factors.xxx import XxxFactor`。
只要模块位于 factors 包下，并且用 @FactorBase.register([...]) 装饰，
import 时就会自动进入注册表——新增因子无需改动框架代码。
"""

import importlib
import pkgutil
from typing import Any, Callable, Dict, List, Optional, Type, Union

import pandas as pd

from factors.FactorBase import FactorBase
from util.logger import get_logger

logger = get_logger("FactorCalculate")

#: 因子代码所在的包名
DEFAULT_FACTOR_PACKAGE = "factors"

_discovered = False


def discover_factors(package: str = DEFAULT_FACTOR_PACKAGE, force: bool = False) -> int:
    """
    导入 package 及其所有子模块，触发 @FactorBase.register 装饰器。

    返回注册表中的因子名数量。
    """
    global _discovered
    if _discovered and not force:
        return len(FactorBase._registry)

    try:
        pkg = importlib.import_module(package)
    except ImportError:
        logger.error("因子包 %s 导入失败", package, exc_info=True)
        return len(FactorBase._registry)

    modules = [pkg]
    if hasattr(pkg, "__path__"):
        for mod in pkgutil.walk_packages(pkg.__path__, pkg.__name__ + "."):
            try:
                modules.append(importlib.import_module(mod.name))
            except Exception:
                logger.error("因子模块 %s 导入失败，已跳过", mod.name, exc_info=True)

    _discovered = True
    logger.info("因子发现完成：%d 个因子名，来自 %d 个模块", len(FactorBase._registry), len(modules))
    return len(FactorBase._registry)


class FactorCalculate:
    """
    因子工厂：根据因子名找到对应类，惰性实例化并调用 calculate_raw()。
    """

    #: 直接引用 FactorBase 的注册表（由 @register 装饰器填充）
    _classMap: Dict[str, Type[FactorBase]] = FactorBase._registry  # type: ignore[assignment]

    def __init__(
        self,
        factorName: str,
        data: Dict[str, pd.DataFrame],
        midPrice: Optional[pd.Series] = None,
    ) -> None:
        self.factorName = factorName
        self.data = data
        self.midPrice = midPrice

    def calculate(self) -> Optional[pd.DataFrame]:
        """计算因子：实例化并调用 calculate_raw()。"""
        try:
            if not self.factorName or self.factorName.strip() == "":
                return None

            cls = self._classMap.get(self.factorName)
            if cls is None:
                logger.warning('Factor "%s" not found in registry', self.factorName)
                return None

            instance = cls(self.factorName, self.data)
            return instance.calculate_raw()

        except Exception:
            logger.error("factorName:%s", self.factorName, exc_info=True)
            return None

    @classmethod
    def get_agg_method(cls, factorName: str) -> Union[str, Callable[..., Any]]:
        """
        查询因子的聚合方式。

        先查类属性，再查实例属性——部分因子会在 __init__ 里根据因子名
        动态设置 agg_method（同一套逻辑按参数展开成多个因子名时常用）。
        """
        factor_cls = cls._classMap.get(factorName)
        if factor_cls is None:
            return "sum"
        class_agg = getattr(factor_cls, "agg_method", "sum")
        try:
            instance = factor_cls(factorName, {})
            return getattr(instance, "agg_method", class_agg)
        except Exception:
            return class_agg

    @classmethod
    def get_data_sources(cls, factorName: str) -> List[str]:
        """查询因子需要的数据源列表。"""
        factor_cls = cls._classMap.get(factorName)
        return getattr(factor_cls, "data_sources", ["transaction"]) if factor_cls else ["transaction"]

    @classmethod
    def is_registered(cls, factorName: str) -> bool:
        """检查因子名是否已注册。"""
        return factorName in cls._classMap

    @classmethod
    def registered_names(cls) -> List[str]:
        """返回全部已注册的因子名（排序后）。"""
        return sorted(cls._classMap.keys())


# 模块导入即完成一次因子发现
discover_factors()
