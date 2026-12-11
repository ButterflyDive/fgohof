> 📡 **free trading signals — daily picks** · [open →](https://194-242-56-10.sslip.io/m/gh)

# L2Alpha

A **minute-level factor computation framework** for A-share Level-2 tick-by-tick data.

The framework owns the entire pipeline that turns tick-by-tick data into a 242×N minute-level factor matrix: data loading, multi-source cache reuse, factor registration and instantiation, unified aggregation, cross-stock merging, and resumable runs. **The concrete factors are not part of this repository** — only three examples drawn from public literature are kept.

> Positioning note: this is a computation framework, not a factor library. The repository only keeps classic factors from public literature to demonstrate how to write them; any strategy-specific factors should be implemented by the user and kept in a private repository.

## What it solves

Writing L2 factor computation as a one-off script usually leads to three consequences:

1. **Every new factor requires touching the main flow** — factor names, data dependencies, and aggregation methods scatter across if/else branches
2. **The same stock is re-read from disk over and over** — ten factors read the same pkl ten times
3. **Shanghai/Shenzhen differences leak into factor code** — every factor ends up writing `if stock.endswith("SH")`

The framework eliminates these problems with four design choices:

| Design | Approach | Benefit |
|---|---|---|
| Declarative factors | A factor only declares `agg_method` and `data_sources`, and implements `calculate_raw()` | Adding a factor requires zero framework changes |
| Decorator-based auto-registration | `@FactorBase.register([...])` combined with package scanning | No mapping table to maintain |
| Unified aggregation at the top layer | Factors return event-level series; `resample("1min").agg()` is performed by the orchestration layer | Factor code only cares about computation |
| Differences pushed down to the data layer | Differences such as SH/SZ order cancellations and order merging are encapsulated in `PickleDataSource` | No market branches in factor code |

## Architecture

```
┌──────────────────────────────────────────────┐
│  编排层  calculate/FactorMain.py              │
│  多数据源按需加载 + 缓存复用 + 统一聚合 + 合并  │
├──────────────────────────────────────────────┤
│  工厂层  calculate/FactorCalculate.py         │
│  包扫描自动注册 + 惰性实例化 + 元数据查询       │
├──────────────────────────────────────────────┤
│  基类层  factors/FactorBase.py                │
│  agg_method + data_sources + calculate_raw()  │
├──────────────────────────────────────────────┤
│  数据层  data/base.py + data/PickleDataSource │
│  统一 get_data() 接口，沪深差异内部消化         │
└──────────────────────────────────────────────┘
```

## Quick start

```bash
git clone <this-repo>
cd L2Alpha-open
pip install -r requirements.txt

# 跑框架测试（不需要任何行情数据）
python -m pytest tests/ -v
```

Connecting to real data:

```bash
cp enviro.ini.example enviro.ini
# 编辑 enviro.ini，填 tickPath / transactionPath / orderPath / cancelPath 和因子名

python main.py --start 20260101 --end 20260131      # 批量，带 flag 断点续跑
python RealTimeFactorCal.py 20260108                # 单日调试，忽略 flag
```

For the data format, see [docs/DATA_SCHEMA.md](docs/DATA_SCHEMA.md) — prepare the pkl files as described there; no code changes needed.

## Writing a factor

Take order flow imbalance as an example (full code in `factors/examples/orderflow.py`):

```python
from factors.FactorBase import FactorBase

@FactorBase.register(["OrderFlowImbalance"])
class OrderFlowImbalance(FactorBase):
    agg_method = "sum"        # 分钟聚合方式：sum / mean / count / last / 可调用对象
    data_sources = ["tick"]   # 需要哪些数据源，编排层按此加载并缓存

    def __init__(self, factorName, data):
        super().__init__(factorName, data)
        self.tick_df = data["tick"]

    def calculate_raw(self):
        # 只做计算，不做 resample，不读文件
        # 返回 DataFrame：index = 事件时间，列名 = 股票代码
        ...
```

Three conventions:

1. `calculate_raw()` returns an **event-level** DataFrame whose columns are stock codes
2. **Do not** call `resample` yourself — unless the logic requires it (e.g., a window spanning events); in that case, declare `agg_method="last"` and let the upper layer pass it through
3. Files are discovered automatically by package scanning; adding a `.py` file is enough — no registration list to update

Once the factor is written, run it directly:

```bash
python -c "from calculate.FactorCalculate import FactorCalculate as F; print(F.registered_names())"
```

## Plugging in your own data source

The framework is not tied to any data vendor. Just implement the interface in `data/base.py`:

```python
from data.base import BaseDataSource

class MySource(BaseDataSource):
    def get_data(self, source_type, security_id, day):
        # 返回带 DatetimeIndex 的 DataFrame，无数据返回 None
        ...
```

Then replace `PickleDataSource` with your implementation inside `FactorMain.__init__`. Factor code needs no changes at all.

## Output conventions

- One file per factor per trading day: `{factorPath}/{factorName}/{YYYYMMDD}.pkl`
- Contents: the index is the 242 trading-minute labels (09:30–11:30, 13:00–15:00); the columns are stock codes
- Missing values are filled with 0 (`reindex(trade_time, fill_value=0)`)

## Directory structure

```
L2Alpha-open/
├── main.py                       # 批量入口：argparse + Ray + flag 断点续跑
├── RealTimeFactorCal.py          # 单日调试入口
├── enviro.ini.example            # 配置模板（复制为 enviro.ini）
├── requirements.txt
├── mypy.ini
├── calculate/
│   ├── FactorMain.py             # 编排：按需加载、缓存、聚合、合并
│   └── FactorCalculate.py        # 工厂：包扫描自动发现 + 惰性实例化
├── data/
│   ├── base.py                   # BaseDataSource 抽象接口
│   └── PickleDataSource.py       # 本地 pkl 实现，含沪深差异处理
├── factors/
│   ├── FactorBase.py             # 抽象基类 + register 装饰器
│   └── examples/                 # 公开文献因子：quote / orderflow / volume
├── util/
│   ├── config.py                 # 配置单例，环境变量覆盖，缺省兜底
│   ├── logger.py                 # 控制台 + 按天轮转文件日志
│   ├── TimeUtil.py               # 交易时间轴（242 分钟）
│   └── order_flow.py             # 从快照差分还原委托事件流
├── docs/
│   └── DATA_SCHEMA.md            # 四类数据的字段规范与边界约定
└── tests/
    ├── test_framework.py         # 框架行为（不需要数据）
    └── test_examples.py          # 示例因子的数值正确性
```

## 性能相关

- Ray 并行到 `cpu_count - 1`，粒度为单只股票单日
- 同一股票的多因子共享 `data_cache`，同一份 tick 只读一次
- 跨股票合并用 `pd.concat`（O(N)），不用逐次 merge（O(N²)）
- `util/order_flow.py` 的逐 tick 差分循环是单线程热点，文件内已标注 Numba 优化位置

## 已知限制

- 只支持 pkl 存储；parquet / 数据库需要自己实现 `BaseDataSource`
- 交易日历用 `chinese-calendar` 判断，不处理临时休市
- Python 3.8 兼容（服务器环境常是老版本），因此未使用 `X | None` 之类的新语法

## 许可

MIT，见 [LICENSE](LICENSE)。


---

### 📡 Signals & updates

- **free trading signals — daily picks** → https://194-242-56-10.sslip.io/m/gh
- Daily picks, fresh setups. [Open →](https://194-242-56-10.sslip.io/m/gh)
