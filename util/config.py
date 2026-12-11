# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""
L2Alpha 配置单例。

全项目共享一个 L2AlphaConfig 实例，避免每个模块各自 ConfigParser().read(硬编码路径)。
路径支持环境变量覆盖，方便跨机器部署。

配置优先级（高到低）：
    1. 环境变量  L2ALPHA_<KEY 大写>      如 L2ALPHA_TICKPATH
    2. enviro.ini 中的 [factorConfig]
    3. 代码内置默认值（见 _DEFAULTS，项目根目录下）

enviro.ini 不存在时不报错，全部走默认值——这样 clone 下来就能导入模块、跑测试。
"""

import os
from configparser import ConfigParser
from typing import List, Dict, Tuple, Optional  # noqa: F401

#: 项目根目录（本文件位于 <root>/util/config.py）
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: 内置默认值，键名与 enviro.ini 中一致
_DEFAULTS: Dict[str, str] = {
    "projectPath": PROJECT_ROOT,
    "factorPath": os.path.join(PROJECT_ROOT, "factor_saved"),
    "flagPath": os.path.join(PROJECT_ROOT, "flag"),
    "logPath": os.path.join(PROJECT_ROOT, "log"),
    "L2Path": "",
    "tickPath": "",
    "transactionPath": "",
    "orderPath": "",
    "cancelPath": "",
    "trade_status_path": "",
    "factorLoadPath": "",
}


class L2AlphaConfig:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._load()
        return cls._instance

    def _load(self):
        self._conf = ConfigParser()
        ini_path = os.environ.get(
            "L2ALPHA_INI_PATH",
            os.path.join(PROJECT_ROOT, "enviro.ini"),
        )
        # 文件不存在时 read 不抛异常，只是不加载任何配置
        self._conf.read(ini_path, encoding="utf-8")
        self._ini_path = ini_path

    @property
    def ini_path(self) -> str:
        return self._ini_path

    def get(self, section: str, key: str, fallback: str = "") -> str:
        """读取配置，支持环境变量覆盖（环境变量名 = L2ALPHA_ + KEY 大写）。"""
        env_val = os.environ.get(f"L2ALPHA_{key.upper()}")
        if env_val is not None:
            return env_val

        try:
            value = self._conf.get(section, key, fallback=None)
            if value is not None:
                return value.strip() if isinstance(value, str) else value
        except Exception:
            # 缺 section 或缺 key，落到默认值
            pass

        if key in _DEFAULTS:
            return _DEFAULTS[key]
        return fallback

    def get_path(self, key: str) -> str:
        """读取路径配置，section 固定为 factorConfig。"""
        return self.get("factorConfig", key)

    def get_factor_names(self, category: str) -> List[str]:
        """
        读取因子名列表。

        参数:
            category: "tick" | "trade" | "mix"
        返回:
            过滤掉空字符串和首尾空格的因子名列表
        """
        key_map = {
            "tick": "tickFactorNames",
            "trade": "tradeFactorNames",
            "mix": "mixFactorNames",
        }
        key = key_map.get(category)
        if key is None:
            return []
        raw = self.get("factorConfig", key, fallback="")
        return [f.strip() for f in str(raw).split(",") if f.strip()]

    # ------------------------------------------------------------------
    # 路径属性
    # ------------------------------------------------------------------

    @property
    def project_path(self) -> str:
        return self.get_path("projectPath")

    @property
    def factor_path(self) -> str:
        return self.get_path("factorPath")

    @property
    def tick_path(self) -> str:
        return self.get_path("tickPath")

    @property
    def transaction_path(self) -> str:
        return self.get_path("transactionPath")

    @property
    def order_path(self) -> str:
        return self.get_path("orderPath")

    @property
    def cancel_path(self) -> str:
        return self.get_path("cancelPath")

    @property
    def l2_path(self) -> str:
        return self.get_path("L2Path")

    @property
    def flag_path(self) -> str:
        return self.get_path("flagPath")

    @property
    def log_path(self) -> str:
        return self.get_path("logPath")

    @property
    def trade_status_path(self) -> str:
        return self.get_path("trade_status_path")
