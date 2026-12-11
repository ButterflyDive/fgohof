"""
统一日志封装。

用法:
    from util.logger import get_logger
    logger = get_logger(__name__)
    logger.info("...")
    logger.error("...")

默认输出到控制台 + 文件（log/l2alpha.log），支持按天轮转。
"""

import logging
import os
from logging.handlers import TimedRotatingFileHandler
from typing import Dict

from util.config import L2AlphaConfig

_configured = False
_loggers: Dict[str, logging.Logger] = {}


def _configure():
    """全局配置日志（只执行一次）。"""
    global _configured
    if _configured:
        return

    conf = L2AlphaConfig()
    log_dir = conf.log_path
    os.makedirs(log_dir, exist_ok=True)

    root = logging.getLogger("l2alpha")
    root.setLevel(logging.INFO)

    console = logging.StreamHandler()
    console.setLevel(logging.INFO)
    console.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    ))
    root.addHandler(console)

    file_handler = TimedRotatingFileHandler(
        os.path.join(log_dir, "l2alpha.log"),
        when="midnight",
        interval=1,
        backupCount=7,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    ))
    root.addHandler(file_handler)

    _configured = True


def get_logger(name: str = "l2alpha") -> logging.Logger:
    """获取 logger。"""
    _configure()
    if name not in _loggers:
        _loggers[name] = logging.getLogger(f"l2alpha.{name}")
    return _loggers[name]
