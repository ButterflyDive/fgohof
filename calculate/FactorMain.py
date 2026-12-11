# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
L2Alpha 因子编排层 — 多数据源按需加载 + 统一聚合。

设计要点：
- 不按 tick/transaction/mix 硬编码分三大分支
- 每个因子通过 data_sources 声明需要什么数据源，按需加载、缓存复用
- 聚合逻辑统一在上层执行（resample + reindex），因子只返回原始序列
- mergeDf 使用 pd.concat（O(N)，而非逐次 merge 的 O(N²)）
- SH/SZ 差异下沉到数据层，此处不写 if/else
"""

import os
from datetime import datetime
from typing import Any, Callable, Optional, List, Dict, Tuple

import pandas as pd

from util.logger import get_logger

logger = get_logger("FactorMain")
import ray
from chinese_calendar import is_workday
from timebudget import timebudget

import util.TimeUtil as tu
from calculate.FactorCalculate import FactorCalculate
from data.base import BaseDataSource
from data.PickleDataSource import PickleDataSource
from util.config import L2AlphaConfig


class FactorMain:

    def __init__(self) -> None:
        conf = L2AlphaConfig()
        self.factorPath: str = conf.factor_path
        self.tickPath: str = conf.tick_path
        self.transactionPath: str = conf.transaction_path
        self.orderPath: str = conf.order_path
        self.cancelPath: str = conf.cancel_path
        self.L2Path: str = conf.l2_path

        self.tickFactorNames: List[str] = conf.get_factor_names("tick")
        self.tradeFactorNames: List[str] = conf.get_factor_names("trade")
        self.mixFactorNames: List[str] = conf.get_factor_names("mix")
        self.factorNames: List[str] = self.tickFactorNames + self.tradeFactorNames + self.mixFactorNames

        # 数据源可替换：换成自己的实现即可接入其他数据供应商
        self.dataSource: BaseDataSource = PickleDataSource(conf)

    # ------------------------------------------------------------------
    # 单只股票计算（Ray remote）
    # ------------------------------------------------------------------

    @ray.remote
    def calculate(self, securityId: str, day: str, factor_names: Optional[List[str]] = None) -> Dict[str, pd.DataFrame]:
        """
        统一计算入口：按需加载数据源，逐个因子计算，上层统一聚合。

        参数:
            securityId: 股票代码，如 "600519.SH"
            day: 日期，如 "20260101"
            factor_names: 要计算的因子名列表，None 则用全部
        返回:
            {factorName: minute_level DataFrame}
        """
        logger.info('start calculate day %s for %s', day, securityId)

        if factor_names is None:
            factor_names = self.factorNames

        data_cache: Dict[str, Optional[pd.DataFrame]] = {}
        factorName2Res: Dict[str, pd.DataFrame] = {}

        for factorName in factor_names:
            try:
                # 1. 查询因子声明的数据源
                sources = FactorCalculate.get_data_sources(factorName)

                # 2. 按需加载 + 缓存复用
                data: Dict[str, pd.DataFrame] = {}
                all_available = True
                for src in sources:
                    if src not in data_cache:
                        data_cache[src] = self.dataSource.get_data(src, securityId, day)
                    df = data_cache[src]
                    if df is None or (hasattr(df, 'empty') and df.empty):
                        all_available = False
                        break
                    data[src] = df

                if not all_available:
                    continue

                # 3. 因子计算
                raw = FactorCalculate(factorName, data).calculate()
                if raw is None:
                    continue

                # 4. 上层统一聚合
                agg = FactorCalculate.get_agg_method(factorName)
                if callable(agg):
                    res = raw.resample("1min", closed="left", label="left").apply(agg)
                else:
                    res = raw.resample("1min", closed="left", label="left").agg(agg)
                res = res.reindex(index=tu.getTradeTime(day), fill_value=0)
                factorName2Res[factorName] = res

            except Exception:
                logger.error("Error calculating factor %s for %s", factorName, securityId, exc_info=True)
                continue

        return factorName2Res

    # ------------------------------------------------------------------
    # 批量运行入口
    # ------------------------------------------------------------------

    @timebudget
    def runRealTime(self, securityType: str, day: str, securityIdList: List[str]) -> None:
        """
        旧接口兼容：按 securityType 筛选因子后调用统一计算。

        securityType: "tick" | "transaction" | "mix"
        """
        if not self.isWorkdays(day):
            return

        if securityType == "tick":
            factorNames = self.tickFactorNames
        elif securityType == "transaction":
            factorNames = self.tradeFactorNames
        elif securityType == "mix":
            factorNames = self.mixFactorNames
        else:
            factorNames = self.factorNames

        if not factorNames:
            return

        self._run_batch(day, securityIdList, factorNames, securityType)

    def _run_batch(self, day: str, securityIdList: List[str], factorNames: List[str], securityType: str = "mix") -> None:
        """批量计算核心逻辑。"""
        # 创建因子输出目录
        for factorName in factorNames:
            preFactorPath = os.path.join(self.factorPath, factorName)
            if not os.path.exists(preFactorPath):
                logger.info('创建因子储存文件夹 %s', preFactorPath)
                os.makedirs(preFactorPath, exist_ok=True)

        # 检查数据存在性，提交计算任务
        idList = []
        for securityId in securityIdList:
            if self._check_data_exists(securityId, day, securityType, factorNames):
                idList.append(self.calculate.remote(self, securityId, day, factorNames))

        if not idList:
            return

        resList = ray.get(idList)

        # 按因子合并（并行）
        mergeIdList = []
        for factorName in factorNames:
            mergeIdList.append(self.mergeDf.remote(self, resList, factorName, day))
        while len(mergeIdList):
            readyIdList, mergeIdList = ray.wait(mergeIdList)
            ray.get(readyIdList)

    def _check_data_exists(self, securityId: str, day: str, securityType: str, factorNames: List[str]) -> bool:
        """检查该股票所需的数据文件是否存在。"""
        needed_sources: set[str] = set()
        for fn in factorNames:
            needed_sources.update(FactorCalculate.get_data_sources(fn))

        for src in needed_sources:
            if src == "cancel" and securityId.endswith("SH"):
                paths_to_check = [self.orderPath]
            elif src == "order_merged":
                if securityId.endswith("SH"):
                    paths_to_check = [self.orderPath, self.transactionPath]
                else:
                    paths_to_check = [self.orderPath]
            else:
                path_key = f"{src}Path"
                base_path = getattr(self, path_key, None)
                if base_path is None:
                    continue
                paths_to_check = [base_path]

            for base_path in paths_to_check:
                filepath = os.path.join(base_path, securityId, f"{day}.pkl")
                if not os.path.exists(filepath):
                    return False
        return True

    # ------------------------------------------------------------------
    # 跨股票合并（Ray remote）
    # ------------------------------------------------------------------

    @ray.remote
    def mergeDf(self, factor2DfMapList: List[Dict[str, pd.DataFrame]], factorName: str, day: str) -> None:
        """
        用 pd.concat 合并所有股票的因子结果（O(N) 替代逐次 merge O(N²)）。
        """
        dfs = []
        for m in factor2DfMapList:
            if m is not None and factorName in m:
                df = m[factorName]
                if df is not None and not df.empty:
                    dfs.append(df)

        if not dfs:
            return

        try:
            firstDf = pd.concat(dfs, axis=1).sort_index(axis=1)
        except TypeError:
            logger.error("TypeError merging %s", factorName, exc_info=True)
            return

        os.makedirs(os.path.join(self.factorPath, factorName), exist_ok=True)
        firstDf.to_pickle(os.path.join(self.factorPath, factorName, f"{day}.pkl"))

    # ------------------------------------------------------------------
    # 工具方法
    # ------------------------------------------------------------------

    def isWorkdays(self, dayStr: str) -> bool:
        d = datetime.strptime(dayStr, '%Y%m%d').date()
        isWorkDay = is_workday(d)
        weekday = d.weekday()
        isWeekEnd = weekday == 5 or weekday == 6
        return isWorkDay and not isWeekEnd


if __name__ == '__main__':
    factorMain = FactorMain()
    logger.info("FactorMain initialized, factorNames: %s", factorMain.factorNames)
