# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
﻿"""
手动入口：跳过 flag 断点续跑，直接指定日期跑单日或多日。

用法:
    python RealTimeFactorCal.py 20260108,20260109
"""

import os
import sys

import ray

from util.config import L2AlphaConfig
from util.logger import get_logger

logger = get_logger("RealTimeFactorCal")

conf = L2AlphaConfig()
if conf.project_path and conf.project_path not in sys.path:
    sys.path.append(conf.project_path)

runtime_env = {"working_dir": conf.project_path, "excludes": ["log/", "*.log"]}

from calculate.FactorMain import FactorMain  # noqa: E402


def _get_security_ids(day: str):
    """扫描数据目录，取当日有数据的股票。"""
    found = set()
    file_name = f"{day}.pkl"
    for base in (conf.transaction_path, conf.tick_path):
        if not base or not os.path.isdir(base):
            continue
        for name in os.listdir(base):
            stock_dir = os.path.join(base, name)
            if os.path.isdir(stock_dir) and os.path.exists(os.path.join(stock_dir, file_name)):
                found.add(name)
    return sorted(found)


def run_days(day_list) -> None:
    """按给定日期列表计算（因子类型由 enviro.ini 中的 factorNames 决定）。"""
    cpu_count = os.cpu_count() or 2
    ray.init(num_cpus=max(1, cpu_count - 1), runtime_env=runtime_env, ignore_reinit_error=True)

    try:
        factor_main = FactorMain()
        for day in day_list:
            if not factor_main.isWorkdays(day):
                logger.info("%s 非交易日，跳过", day)
                continue
            try:
                security_ids = _get_security_ids(day)
                if not security_ids:
                    logger.warning("%s 没有可用股票，跳过", day)
                    continue
                factor_main.runRealTime("mix", day, security_ids)
            except Exception:
                logger.error("计算 %s 失败", day, exc_info=True)
                continue
    finally:
        ray.shutdown()


def main() -> None:
    if len(sys.argv) < 2:
        logger.info("用法: python RealTimeFactorCal.py <日期列表>")
        logger.info("示例: python RealTimeFactorCal.py 20260108,20260109")
        sys.exit(1)

    day_list = [d.strip() for d in sys.argv[1].split(",") if d.strip()]
    logger.info("计算因子，日期列表: %s ~ %s", day_list[0], day_list[-1])
    run_days(day_list)


if __name__ == "__main__":
    main()
    logger.info("program exit")
