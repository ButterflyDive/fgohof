"""
L2Alpha 数据访问层 — 本地 pkl 文件实现。

支持 tick / transaction / order / cancel 四种数据源类型，
SH/SZ 市场差异（尤其是撤单数据）在内部统一处理，上层无需感知。
"""

import os
from typing import Optional, List, Dict, Tuple

import numpy as np
import pandas as pd

from data.base import BaseDataSource
from util.config import L2AlphaConfig


class PickleDataSource(BaseDataSource):
    """统一数据读取接口。"""

    # 各数据源对应的配置 key
    _PATH_KEYS = {
        "tick": "tickPath",
        "transaction": "transactionPath",
        "order": "orderPath",
        "cancel": "cancelPath",
    }

    # 需要做 9:30-15:00 时间过滤的数据源
    _TIME_FILTER_SOURCES = {"transaction", "order", "cancel", "order_merged"}

    def __init__(self, conf: Optional[L2AlphaConfig] = None):
        self.conf = conf or L2AlphaConfig()

    # ------------------------------------------------------------------
    # 公共接口
    # ------------------------------------------------------------------

    def get_data(self, source_type: str, security_id: str, day: str):
        """
        泛化数据读取接口。

        参数:
            source_type: "tick" | "transaction" | "order" | "cancel"
            security_id:  如 "600519.SH"
            day:         如 "20260101"

        返回:
            带 DatetimeIndex 的 DataFrame，数据不存在返回 None。
            SH 股票的 cancel 从 order 数据中过滤 OrderType=5 构造。
        """
        source_type = source_type.lower()

        # SH 撤单：上交所无单独 cancel 文件，从 order 中过滤 OrderType=5
        if source_type == "cancel" and security_id.endswith("SH"):
            return self._get_sh_cancel(security_id, day)

        # 合并后的订单数据：SH 需 order+transaction 合并补全 trade-only 订单，SZ 直接用 order
        if source_type == "order_merged":
            return self._get_order_merged(security_id, day)

        path_key = self._PATH_KEYS.get(source_type)
        if path_key is None:
            return None

        base_path = self.conf.get_path(path_key)
        filepath = os.path.join(base_path, security_id, f"{day}.pkl")

        time_filter = source_type in self._TIME_FILTER_SOURCES
        df = self._read_pkl_and_index(filepath, time_filter=time_filter)
        if df is None:
            return None

        # tick 专属：队列列清洗
        if source_type == "tick":
            df = self._clean_tick_queues(df)

        return df

    # 兼容旧接口名
    def getStockData(self, filePrePath, security_id, day):
        """旧接口：读取 tick 数据（保留兼容）。"""
        filepath = os.path.join(filePrePath, security_id, f"{day}.pkl")
        df = self._read_pkl_and_index(filepath, time_filter=False)
        if df is None:
            return None
        return self._clean_tick_queues(df)

    def getTradeData(self, filePrePath, security_id, day):
        """旧接口：读取 transaction/order/cancel 数据（保留兼容）。"""
        filepath = os.path.join(filePrePath, security_id, f"{day}.pkl")
        return self._read_pkl_and_index(filepath, time_filter=True)

    # ------------------------------------------------------------------
    # 内部方法
    # ------------------------------------------------------------------

    def _read_pkl_and_index(self, filepath: str, time_filter: bool = False):
        """
        公共读取 + 时间索引构造。

        - read_pickle
        - 可选 9:30-15:00 过滤
        - MDDate + MDTime 拼接 → pd.to_datetime 向量化解析
        - set_index + sort_index
        """
        if not os.path.exists(filepath):
            return None

        try:
            df = pd.read_pickle(filepath)
        except Exception:
            return None

        if df is None or df.empty:
            return None

        # 时间过滤（transaction/order/cancel）
        if time_filter and "MDTime" in df.columns:
            df = df[(df["MDTime"] >= 93000000) & (df["MDTime"] <= 150000000)]
            if df.empty:
                return None

        # 向量化时间解析（替代逐行 datetime.strptime）
        try:
            date_str = df["MDDate"].astype(str)
            time_str = df["MDTime"].astype(str).str.zfill(9)
            df["MDDateTime"] = pd.to_datetime(
                date_str + time_str,
                format="%Y%m%d%H%M%S%f",
                errors="coerce",
            )
            df = df.dropna(subset=["MDDateTime"])
            df = df.set_index("MDDateTime").sort_index()
        except (KeyError, Exception):
            return None

        return df

    def _clean_tick_queues(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        tick 数据专属清洗：
        - 队列列 NaN → 0
        - 转 numpy array
        - 转 int
        """
        queue_cols = ["BuyPriceQueue", "BuyOrderQtyQueue", "SellPriceQueue", "SellOrderQtyQueue"]
        existing = [c for c in queue_cols if c in df.columns]
        if not existing:
            return df

        for col in existing:
            df[col] = df[col].apply(
                lambda y: np.nan_to_num(np.asarray(y, dtype=np.float64), nan=0).astype(np.int64)
                if y is not None else np.array([], dtype=np.int64)
            )
        return df

    def _get_sh_cancel(self, security_id: str, day: str):
        """
        上交所撤单数据：从 order 文件中过滤 OrderType=5。

        上交所不提供单独的逐笔撤单文件，撤单记录包含在逐笔委托中，
        通过 OrderType=5（撤单）标识。
        """
        order_path = self.conf.get_path("orderPath")
        filepath = os.path.join(order_path, security_id, f"{day}.pkl")
        df = self._read_pkl_and_index(filepath, time_filter=True)
        if df is None or df.empty:
            return None

        if "OrderType" not in df.columns:
            return None

        # OrderType=5 表示撤单（兼容字符串和数字）
        cancel_df = df[df["OrderType"].astype(str) == "5"].copy()
        if cancel_df.empty:
            return None
        return cancel_df

    def _get_order_merged(self, security_id: str, day: str):
        """
        合并后的订单数据。

        上交所特性：order 文件只包含报单记录，部分成交单（trade-only）
        不在 order 中，需要用 transaction 补全，否则会漏计委托量。
        深交所无此问题，直接返回 order。

        合并逻辑（SH）：
        1. transaction 过滤 TradeType=0，按 TradeBuyNo/TradeSellNo 聚合
        2. order 过滤 OrderType=4（新增委托），按买卖方向分别 outer merge
        3. OrderQty = OrderQty + TradeQty（补全 trade-only 订单）
        4. 时间优先用委托时间，缺失则用成交时间
        5. concat 买卖两个方向，返回统一表

        返回的列包含：OrderNO, OrderBSFlag, OrderType, OrderQty, OrderPrice,
                      MDDate, MDTime, applseqnum, TradePrice 等。
        """
        order = self.get_data("order", security_id, day)
        if order is None or order.empty:
            return None

        # SZ：直接返回 order
        if security_id.endswith("SZ"):
            return order

        # SH：需要合并 transaction
        transaction = self.get_data("transaction", security_id, day)
        if transaction is None or transaction.empty:
            return order

        order = order.copy()
        transaction = transaction.copy()

        # 只保留新增委托（OrderType=4）
        if "OrderType" in order.columns:
            order = order[order["OrderType"] == 4]
        if order.empty:
            return None

        # 只保留正常成交
        if "TradeType" in transaction.columns:
            transaction = transaction[transaction["TradeType"] == 0]
        if transaction.empty:
            return order

        aggregation = {
            "TradePrice": "max",
            "TradeQty": "sum",
            "MDTime": "first",
            "MDDate": "first",
        }
        # 只保留 transaction 中存在的列
        aggregation = {k: v for k, v in aggregation.items() if k in transaction.columns}

        merged_parts = []

        # 买入方向：OrderNO ↔ TradeBuyNo
        if "OrderBSFlag" in order.columns:
            order_b = order[order["OrderBSFlag"] == 1].copy()
            trade_b = transaction[transaction["TradeBSFlag"] == 1].copy() if "TradeBSFlag" in transaction.columns else transaction.copy()
            if not trade_b.empty and "TradeBuyNo" in trade_b.columns:
                trade_b_agg = trade_b.groupby("TradeBuyNo").agg(aggregation).reset_index()
                merged_b = pd.merge(order_b, trade_b_agg, left_on="OrderNO", right_on="TradeBuyNo", how="outer")
                # trade-only 订单（只在成交中出现）的 OrderBSFlag 为 NaN，显式填充为买入方向
                merged_b["OrderBSFlag"] = merged_b["OrderBSFlag"].fillna(1)
                merged_parts.append(merged_b)

            # 卖出方向：OrderNO ↔ TradeSellNo
            order_s = order[order["OrderBSFlag"] == 2].copy()
            trade_s = transaction[transaction["TradeBSFlag"] == 2].copy() if "TradeBSFlag" in transaction.columns else transaction.copy()
            if not trade_s.empty and "TradeSellNo" in trade_s.columns:
                trade_s_agg = trade_s.groupby("TradeSellNo").agg(aggregation).reset_index()
                merged_s = pd.merge(order_s, trade_s_agg, left_on="OrderNO", right_on="TradeSellNo", how="outer")
                # trade-only 订单的 OrderBSFlag 为 NaN，显式填充为卖出方向
                merged_s["OrderBSFlag"] = merged_s["OrderBSFlag"].fillna(2)
                merged_parts.append(merged_s)

        if not merged_parts:
            return order

        df = pd.concat(merged_parts, ignore_index=True)

        # 补全数量：OrderQty = OrderQty + TradeQty（trade-only 订单的 OrderQty 为 NaN）
        if "OrderQty" in df.columns:
            df["OrderQty"] = df["OrderQty"].fillna(0)
        if "TradeQty" in df.columns:
            df["TradeQty"] = df["TradeQty"].fillna(0)
            if "OrderQty" in df.columns:
                df["OrderQty"] = df["OrderQty"] + df["TradeQty"]

        # 统一时间列：优先委托时间（MDDate_x/MDTime_x），缺失用成交时间（MDDate_y/MDTime_y）
        # 注意：outer merge 后 MDTime 会从 int 变成 float64（NaN 导致），需先转 int 再转 str，否则会带 ".0"
        df["_date"] = None
        df["_time"] = None
        if "MDDate_x" in df.columns and "MDTime_x" in df.columns:
            mask = df["MDDate_x"].notna() & df["MDTime_x"].notna()
            df.loc[mask, "_date"] = df.loc[mask, "MDDate_x"].astype(str).str.zfill(8)
            df.loc[mask, "_time"] = df.loc[mask, "MDTime_x"].fillna(0).astype(int).astype(str).str.zfill(9)
        if "MDDate_y" in df.columns and "MDTime_y" in df.columns:
            mask = df["_date"].isna() & df["MDDate_y"].notna() & df["MDTime_y"].notna()
            df.loc[mask, "_date"] = df.loc[mask, "MDDate_y"].astype(str).str.zfill(8)
            df.loc[mask, "_time"] = df.loc[mask, "MDTime_y"].fillna(0).astype(int).astype(str).str.zfill(9)
        # 兜底：原始 MDDate/MDTime（没有 merge 后缀的情况）
        if "MDDate" in df.columns and "MDTime" in df.columns:
            mask = df["_date"].isna() & df["MDDate"].notna() & df["MDTime"].notna()
            df.loc[mask, "_date"] = df.loc[mask, "MDDate"].astype(str).str.zfill(8)
            df.loc[mask, "_time"] = df.loc[mask, "MDTime"].fillna(0).astype(int).astype(str).str.zfill(9)

        df = df.dropna(subset=["_date", "_time"])
        if df.empty:
            return None

        df["MDDateTime"] = pd.to_datetime(
            df["_date"] + df["_time"],
            format="%Y%m%d%H%M%S%f",
            errors="coerce",
        )
        df = df.dropna(subset=["MDDateTime"])
        if df.empty:
            return None

        df = df.set_index("MDDateTime").sort_index()
        df = df.drop(columns=["_date", "_time"], errors="ignore")

        # 统一列名：把 MDDate_x/MDTime_x 等 merge 后缀列还原为 MDDate/MDTime
        rename_map = {}
        for col in df.columns:
            if col.endswith("_x"):
                base = col[:-2]
                if base not in df.columns:
                    rename_map[col] = base
        if rename_map:
            df = df.rename(columns=rename_map)

        return df
