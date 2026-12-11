# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""
因子包。

放在本包及其子包下的任何模块，只要用 @FactorBase.register([...]) 装饰，
启动时都会被自动发现并注册，无需修改框架代码。

- factors/FactorBase.py  抽象基类
- factors/examples/      公开文献中的经典因子，供参考写法
"""

from factors.FactorBase import FactorBase

__all__ = ["FactorBase"]
