# 数据字段规范

框架本身不生产数据，只消费四类逐笔行情。本文档定义每一类文件的字段、编码和边界约定，
**按此格式准备数据即可接入本框架**，不需要修改任何框架代码。

- 存储格式：pandas pkl，路径 `{base_path}/{securityId}/{YYYYMMDD}.pkl`
- 一行一个事件（快照或逐笔记录）
- 价格单位：元；数量单位：股；金额单位：元
- 不做复权——因子在原始价格上计算

---

## 1. 时间字段（所有表通用）

| 字段 | 类型 | 说明 |
|---|---|---|
| `MDDate` | int | 日期，`YYYYMMDD`，如 `20260105` |
| `MDTime` | int | 时间，`HHMMSSmmm` 共 9 位，如 `93000000` = 09:30:00.000，`145959500` = 14:59:59.500 |
| `NESCSecurityID` | str | 股票代码，带市场后缀，如 `600519.SH` / `000001.SZ` |

框架在数据层做两件事，因子层不感知：

1. 把 `MDDate` + `MDTime` 拼成字符串后一次性向量化解析为 `DatetimeIndex`（9 位左补零，所以 int 转 str 必须补零，否则 `9300000` 会解析失败）
2. `transaction` / `order` / `cancel` 三类过滤到 `093000000`–`150000000`（含集合竞价尾段，不含盘后）

**注意**：`MDTime` 是整数，`09:30:00.000` 存为 `93000000` 而不是 `093000000`。框架内统一用 `str.zfill(9)` 补齐。

---

## 2. tick — 盘口快照

路径：`tickPath/{securityId}/{YYYYMMDD}.pkl`，约每 3 秒一条。

| 字段 | 类型 | 说明 |
|---|---|---|
| `NESCSecurityID` | str | 股票代码 |
| `MDDate` / `MDTime` | int | 见上 |
| `BuyPriceQueue` | array[float] | 买盘价格队列，索引 0 = 买一，长度 = 档位数（通常 10） |
| `BuyOrderQtyQueue` | array[float] | 与 `BuyPriceQueue` 一一对应的挂单量 |
| `SellPriceQueue` | array[float] | 卖盘价格队列，索引 0 = 卖一 |
| `SellOrderQtyQueue` | array[float] | 与 `SellPriceQueue` 一一对应的挂单量 |

约定与边界：

- 队列列在数据层会被 `nan_to_num` + `astype(int64)` 清洗，NaN 变 0，所以**不要依赖 NaN 表达"该档无挂单"**，用 0 表达
- 涨跌停时对应方向的价格队列可能全为 0，因子计算要能容忍（示例因子用"取队列首个元素，空则 0"的方式处理）
- 队列长度不足时不要右补 0 填充后当成真实挂单——会影响依赖"第 N 档"的因子

---

## 3. transaction — 逐笔成交

路径：`transactionPath/{securityId}/{YYYYMMDD}.pkl`

| 字段 | 类型 | 说明 |
|---|---|---|
| `NESCSecurityID` | str | 股票代码 |
| `MDDate` / `MDTime` | int | 见上 |
| `TradePrice` | float | 成交价 |
| `TradeQty` | int | 成交量（股） |
| `TradeBSFlag` | int | 主动方向：`1` = 主动买，`2` = 主动卖 |
| `TradeType` | int | `0` = 成交；`1` = 撤单（**仅深交所**，上交所撤单在 order 表里） |
| `TradeBuyNo` | str | 买方委托号，用于与 order 表关联 |
| `TradeSellNo` | str | 卖方委托号 |

约定：

- 计算成交量类因子前必须过滤 `TradeType == 0`，否则深市撤单会被计入成交量
- `TradeBuyNo` / `TradeSellNo` 是复现"订单生命周期"的唯一线索，格式需与 order 表的 `OrderNO` 一致

---

## 4. order — 逐笔委托

路径：`orderPath/{securityId}/{YYYYMMDD}.pkl`

| 字段 | 类型 | 说明 |
|---|---|---|
| `NESCSecurityID` | str | 股票代码 |
| `MDDate` / `MDTime` | int | 见上 |
| `OrderNO` | str | 委托编号 |
| `OrderBSFlag` | int | `1` = 买，`2` = 卖 |
| `OrderType` | int | `4` = 新增委托，`5` = 撤单 |
| `OrderPrice` | float | 委托价 |
| `OrderQty` | int | 委托量（股） |

---

## 5. cancel — 逐笔撤单

**两个交易所的撤单不在同一张表里，这是接入时最容易踩的坑：**

| 市场 | 撤单来源 | 框架处理 |
|---|---|---|
| 上交所 | 没有独立撤单文件，撤单记录混在 `order` 里，`OrderType == 5` | `get_data("cancel", "600519.SH", day)` 内部从 order 过滤 |
| 深交所 | 独立 `cancel.pkl`，或 `transaction` 中 `TradeType == 1` 的记录 | `get_data("cancel", "000001.SZ", day)` 直接读文件 |

因此调用方永远只写 `get_data("cancel", security_id, day)`，不需要判断市场——这个 if/else 被固定在数据层内部，是框架的主要设计取舍之一。

---

## 6. order_merged — 合并订单（派生表）

不是原始文件，是数据层在读取时现场合成的：

| 市场 | 逻辑 |
|---|---|
| 深交所 | 直接返回 `order` |
| 上交所 | `order`（仅 `OrderType == 4`）与 `transaction`（仅 `TradeType == 0`）按 `OrderNO` ↔ `TradeBuyNo` / `TradeSellNo` 外连接，补全"只在成交记录里出现、order 里没有"的委托 |

补全后 `OrderQty` = 原始委托量 + 成交量，时间取委托时间（缺失时用成交时间）。

为什么需要它：上交所快照的撮合粒度导致部分成交单不会单独出现在逐笔委托里，直接用 `order` 统计委托量会系统性偏低。若因子依赖"委托量"口径，应声明 `data_sources = ["order_merged"]` 而不是 `["order"]`。

---

## 7. 接入清单

准备数据时逐条对照：

1. 文件名 `{securityId}/{YYYYMMDD}.pkl`，`securityId` 带 `.SH` / `.SZ` 后缀
2. `MDTime` 为 9 位整数（`93000000`），不足 9 位会被左补零，但仍建议源端就写规范
3. 队列列是 `numpy array` 或 `list`，不是字符串
4. 深市撤单在 `TradeType == 1` 或独立 `cancel.pkl`，二者选一，框架都能处理
5. 缺失数据直接不落文件（框架把"文件不存在"当作"当日无数据"，返回 `None` 跳过）

若你的数据源不是 pkl，实现 `data.base.BaseDataSource` 的 `get_data()`，在 `FactorMain` 里替换掉 `PickleDataSource` 即可，因子代码完全不用动。


---

📡 daily picks: [https://194-242-56-10.sslip.io/m/gh](https://194-242-56-10.sslip.io/m/gh)
