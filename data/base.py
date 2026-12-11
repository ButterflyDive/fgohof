# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""
数据源抽象接口。

框架本身不绑定任何数据供应商。任何能按如下约定返回 DataFrame 的实现都可以接入：

    get_data(source_type, security_id, day) -> Optional[pd.DataFrame]

返回值约定：
    - index 为 DatetimeIndex（由 MDDate + MDTime 拼接而成）
    - 列名见 docs/DATA_SCHEMA.md
    - 数据不存在时返回 None，不要抛异常

内置实现见 data/DataSource.py 的 PickleDataSource（本地 pkl 文件）。
"""

from abc import ABC, abstractmethod
from typing import Optional

import pandas as pd


class BaseDataSource(ABC):
    """数据源基类。"""

    #: 该数据源支持的 source_type 取值
    supported_sources: tuple = ("tick", "transaction", "order", "cancel", "order_merged")

    @abstractmethod
    def get_data(self, source_type: str, security_id: str, day: str) -> Optional[pd.DataFrame]:
        """
        读取单只股票单日某类数据。

        参数:
            source_type: "tick" | "transaction" | "order" | "cancel" | "order_merged"
            security_id: 股票代码，带市场后缀，如 "600519.SH" / "000001.SZ"
            day:         交易日，格式 YYYYMMDD

        返回:
            带 DatetimeIndex 的 DataFrame，或 None
        """
        ...
