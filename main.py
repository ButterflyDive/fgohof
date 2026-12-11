# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
﻿"""
生产入口：按日期区间批量计算因子，支持 flag 断点续跑。

用法:
    python main.py --start 20260101 --end 20260131
"""

import argparse
import os
import sys
from datetime import datetime

import pandas as pd
import ray

from util.config import L2AlphaConfig
from util.logger import get_logger
import util.TimeUtil as tu

logger = get_logger("main")

conf = L2AlphaConfig()
logger.info("project_path: %s", conf.project_path)

# Ray 需要能 import 项目内的模块
if conf.project_path and conf.project_path not in sys.path:
    sys.path.append(conf.project_path)

runtime_env = {"working_dir": conf.project_path, "excludes": ["log/", "*.log"]}

from calculate.FactorMain import FactorMain  # noqa: E402


# ----------------------------------------------------------------------
# 股票池
# ----------------------------------------------------------------------

def find_stocks_by_trade_status(path: str, day: str):
    """
    从交易状态表筛选当日有交易的股票。

    path 为内部维护的宽表（行=日期，列=股票），值等于 "交易" 视为可交易。
    没有这张表也能跑，框架会自动回退到目录扫描。
    """
    df = pd.read_pickle(path)
    iso_day = datetime.strptime(day, "%Y%m%d").strftime("%Y-%m-%d")
    row = df.loc[iso_day]
    return row[row == "交易"].index.tolist()


def find_stocks_by_files(day: str, *base_paths: str):
    """扫描数据目录：哪些股票在 day 这天有数据文件。"""
    found = set()
    file_name = f"{day}.pkl"
    for base in base_paths:
        if not base or not os.path.isdir(base):
            continue
        for name in os.listdir(base):
            stock_dir = os.path.join(base, name)
            if os.path.isdir(stock_dir) and os.path.exists(os.path.join(stock_dir, file_name)):
                found.add(name)
    return sorted(found)


def get_security_ids(day: str):
    """按优先级取当日股票池：交易状态表 → 数据目录扫描。"""
    trade_status = conf.trade_status_path
    if trade_status and os.path.exists(trade_status):
        try:
            return find_stocks_by_trade_status(trade_status, day)
        except Exception:
            logger.warning("trade_status 读取失败，回退到目录扫描", exc_info=True)

    return find_stocks_by_files(day, conf.transaction_path, conf.tick_path)


# ----------------------------------------------------------------------
# 单日计算
# ----------------------------------------------------------------------

def run(day: str) -> None:
    start_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    logger.info("---------------%s 开始计算 %s---------------", start_time, day)

    security_ids = get_security_ids(day)
    if not security_ids:
        logger.warning("%s 没有可用股票，跳过", day)
        return

    factor_main = FactorMain()
    factor_main.runRealTime("tick", day, security_ids)
    factor_main.runRealTime("transaction", day, security_ids)
    factor_main.runRealTime("mix", day, security_ids)

    end_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    logger.info("---------------%s 结束计算 %s---------------", end_time, day)


def main() -> None:
    parser = argparse.ArgumentParser(description="批量计算 L2 分钟级因子")
    parser.add_argument("--start", type=str, required=True, help="开始日期，如 20260101")
    parser.add_argument("--end", type=str, required=True, help="结束日期，如 20260131")
    args = parser.parse_args()

    all_days = tu.getDayList(args.start, args.end)
    valid_days = [d for d in all_days if tu.isWorkdays(datetime.strptime(d, "%Y%m%d"))]
    valid_days.sort(reverse=True)

    day_list = []
    for day in valid_days:
        flag_dir = os.path.join(conf.flag_path, day)
        if os.path.exists(flag_dir):
            logger.info("%s 已经计算过（flag 已存在），跳过", day)
        else:
            day_list.append(day)

    logger.info("找到 %d 个交易日需要计算", len(day_list))
    if not day_list:
        logger.info("没有需要计算的日期，程序退出")
        return

    logger.info("执行顺序：从 %s 倒退到 %s", day_list[0], day_list[-1])

    cpu_count = os.cpu_count() or 2
    ray.init(num_cpus=max(1, cpu_count - 1), runtime_env=runtime_env, ignore_reinit_error=True)

    try:
        for idx, day in enumerate(day_list, 1):
            logger.info("=" * 80)
            logger.info("进度: %d/%d - 正在计算 %s", idx, len(day_list), day)
            logger.info("=" * 80)
            try:
                run(day)
                flag_dir = os.path.join(conf.flag_path, day)
                os.makedirs(flag_dir, exist_ok=True)
                logger.info("%s 计算完成", day)
            except Exception as exc:
                logger.error("%s 计算失败: %s", day, str(exc), exc_info=True)
                continue
    finally:
        ray.shutdown()

    logger.info("=" * 80)
    logger.info("全部完成，共计算 %d 个交易日", len(day_list))
    logger.info("因子保存路径: %s", conf.factor_path)


if __name__ == "__main__":
    main()
