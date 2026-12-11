# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
订单流还原工具：从 tick 盘口快照差分还原委托事件。

比较相邻两个 tick 的买卖盘价格/数量变化，还原出 orderBook 数组
（[价格, 数量, 方向]）和 midPrice。本模块把它封装为公共函数，
返回事件级 DataFrame，供因子向量化消费。

事件 DataFrame 列：
- timestamp: 当前 tick 时间（DatetimeIndex）
- price: 委托价格
- qty: 委托数量
- side: 方向（'B'=买入委托, 'S'=卖出委托, 'C'=撤单）
- mid_price: 前一个 tick 的中间价
"""
from typing import Optional, Tuple

import numpy as np
import pandas as pd


def _get_mid_price(ask_price: np.ndarray, bid_price: np.ndarray) -> float:
    """计算中间价。"""
    if ask_price[0] == 0 or bid_price[0] == 0:
        if ask_price[0] != 0:
            return float(ask_price[0])
        if bid_price[0] != 0:
            return float(bid_price[0])
        return 0.0
    return float((ask_price[0] + bid_price[0]) / 2)


def _evaluate_one_pair(
    ask_vol_last: np.ndarray, ask_px_last: np.ndarray,
    bid_vol_last: np.ndarray, bid_px_last: np.ndarray,
    ask_vol_now: np.ndarray, ask_px_now: np.ndarray,
    bid_vol_now: np.ndarray, bid_px_now: np.ndarray,
) -> Tuple[list, float]:
    """
    比较一对相邻 tick 的盘口，还原委托事件。

    返回 (orderBook, midPrice)，orderBook 元素为 [price, qty, side]。
    """
    mid_price = _get_mid_price(ask_px_last, bid_px_last)
    order_book = []

    # ---- 卖盘 ----
    ask_px_now = ask_px_now[ask_px_now != 0]
    ask_px_last = ask_px_last[ask_px_last != 0]
    ask_px_all = np.union1d(ask_px_now, ask_px_last)
    if ask_px_now.shape[0] > 0 and ask_px_last.shape[0] > 0:
        min_px = min(ask_px_now[-1], ask_px_last[-1])
        ask_px_all = ask_px_all[ask_px_all <= min_px]

    if ask_px_all.shape[0] > 0:
        ask_vol_now_arr = np.zeros_like(ask_px_all, dtype=float)
        ask_vol_last_arr = np.zeros_like(ask_px_all, dtype=float)
        for i in range(ask_px_all.shape[0]):
            if np.isin(ask_px_all[i], ask_px_now):
                idx = int(np.argwhere(ask_px_now == ask_px_all[i])[0, 0])
                ask_vol_now_arr[i] = ask_vol_now[idx]
            if np.isin(ask_px_all[i], ask_px_last):
                idx = int(np.argwhere(ask_px_last == ask_px_all[i])[0, 0])
                ask_vol_last_arr[i] = ask_vol_last[idx]
        ask_vol_change = ask_vol_now_arr - ask_vol_last_arr

        start_idx = -1
        if ask_vol_change[0] < 0:
            if np.intersect1d(ask_px_all, ask_px_now).shape[0] == 0:
                order_book.append([ask_px_all[-1], abs(float(ask_vol_change.sum())), "B"])
                start_idx = ask_vol_change.shape[0]
            else:
                start_idx = int(np.argwhere(ask_px_all == ask_px_now[0])[0, 0])
                if ask_vol_change[start_idx] >= 0:
                    start_idx -= 1
                order_book.append([ask_px_all[start_idx],
                                   abs(float(ask_vol_change[:start_idx + 1].sum())), "B"])

        for j in range(start_idx + 1, ask_vol_change.shape[0]):
            if ask_vol_change[j] > 0:
                order_book.append([ask_px_all[j], float(ask_vol_change[j]), "S"])
            elif ask_vol_change[j] < 0:
                order_book.append([ask_px_all[j], float(-ask_vol_change[j]), "C"])

    # ---- 买盘 ----
    bid_px_now = bid_px_now[bid_px_now != 0]
    bid_px_last = bid_px_last[bid_px_last != 0]
    bid_px_all = np.union1d(bid_px_now, bid_px_last)[::-1]
    if bid_px_now.shape[0] > 0 and bid_px_last.shape[0] > 0:
        max_px = max(bid_px_now[-1], bid_px_last[-1])
        bid_px_all = bid_px_all[bid_px_all >= max_px]

    if bid_px_all.shape[0] > 0:
        bid_vol_now_arr = np.zeros_like(bid_px_all, dtype=float)
        bid_vol_last_arr = np.zeros_like(bid_px_all, dtype=float)
        for i in range(bid_px_all.shape[0]):
            if np.isin(bid_px_all[i], bid_px_now):
                idx = int(np.argwhere(bid_px_now == bid_px_all[i])[0, 0])
                bid_vol_now_arr[i] = bid_vol_now[idx]
            if np.isin(bid_px_all[i], bid_px_last):
                idx = int(np.argwhere(bid_px_last == bid_px_all[i])[0, 0])
                bid_vol_last_arr[i] = bid_vol_last[idx]
        bid_vol_change = bid_vol_now_arr - bid_vol_last_arr

        start_idx = -1
        if bid_vol_change[0] < 0:
            if np.intersect1d(bid_px_all, bid_px_now).shape[0] == 0:
                order_book.append([bid_px_all[-1], abs(float(bid_vol_change.sum())), "S"])
                start_idx = bid_vol_change.shape[0]
            else:
                start_idx = int(np.argwhere(bid_px_all == bid_px_now[0])[0, 0])
                if bid_vol_change[start_idx] >= 0:
                    start_idx -= 1
                order_book.append([bid_px_all[start_idx],
                                   abs(float(bid_vol_change[:start_idx + 1].sum())), "S"])

        for j in range(start_idx + 1, bid_vol_change.shape[0]):
            if bid_vol_change[j] > 0:
                order_book.append([bid_px_all[j], float(bid_vol_change[j]), "B"])
            elif bid_vol_change[j] < 0:
                order_book.append([bid_px_all[j], float(-bid_vol_change[j]), "C"])

    return order_book, mid_price


def reconstruct_order_flow(tick_df: pd.DataFrame) -> Optional[pd.DataFrame]:
    """
    从 tick 盘口快照还原委托事件流。

    对每对相邻 tick 调用 _evaluate_one_pair，将还原出的 orderBook 事件
    展开为事件级 DataFrame。

    参数:
        tick_df: tick 数据，需包含 BuyPriceQueue/SellPriceQueue/BuyOrderQtyQueue/SellOrderQtyQueue 列，
                 index 为 DatetimeIndex

    返回:
        事件级 DataFrame，列: price, qty, side, mid_price，index 为当前 tick 时间。
        输入为空或缺少列时返回 None。
    """
    if tick_df is None or tick_df.empty:
        return None

    required = ["SellOrderQtyQueue", "SellPriceQueue", "BuyOrderQtyQueue", "BuyPriceQueue"]
    for col in required:
        if col not in tick_df.columns:
            return None

    if not isinstance(tick_df.index, pd.DatetimeIndex):
        return None

    records = []
    timestamps = tick_df.index.values

    for i in range(1, len(tick_df)):
        row_last = tick_df.iloc[i - 1]
        row_now = tick_df.iloc[i]

        ask_vol_last = np.asarray(row_last["SellOrderQtyQueue"], dtype=float)
        ask_px_last = np.asarray(row_last["SellPriceQueue"], dtype=float)
        bid_vol_last = np.asarray(row_last["BuyOrderQtyQueue"], dtype=float)
        bid_px_last = np.asarray(row_last["BuyPriceQueue"], dtype=float)
        ask_vol_now = np.asarray(row_now["SellOrderQtyQueue"], dtype=float)
        ask_px_now = np.asarray(row_now["SellPriceQueue"], dtype=float)
        bid_vol_now = np.asarray(row_now["BuyOrderQtyQueue"], dtype=float)
        bid_px_now = np.asarray(row_now["BuyPriceQueue"], dtype=float)

        order_book, mid_price = _evaluate_one_pair(
            ask_vol_last, ask_px_last, bid_vol_last, bid_px_last,
            ask_vol_now, ask_px_now, bid_vol_now, bid_px_now)

        ts = timestamps[i]
        for price, qty, side in order_book:
            records.append({"timestamp": ts, "price": float(price),
                            "qty": float(qty), "side": side, "mid_price": mid_price})

    if not records:
        return pd.DataFrame(columns=["price", "qty", "side", "mid_price"])

    result = pd.DataFrame(records)
    result["timestamp"] = pd.to_datetime(result["timestamp"])
    result = result.set_index("timestamp").sort_index()
    return result
