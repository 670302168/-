# 跨平台商品数据统一模型

## 设计原则

1. 每一条数据必须保留平台、商品标识、采集/统计时间和来源。
2. 平台原始字段先保存，再映射到统一字段；不丢弃原始值。
3. 销量、访客、点击、订单等指标必须记录统计周期和平台口径。
4. 不同平台的曝光/访客/成交口径不一致，默认分平台、分类目排名，不把原始数值混在一起。
5. 估算利润必须区分采购成本、运费、平台费用、退款损失；成本缺失时不输出利润排名。
6. 每个结论带数据覆盖率、置信度、来源、更新时间和样本周期。

## 当前统一字段（CSV 首行或 XLSX 首个工作表首行即字段名）

| 字段 | 必填 | 类型 | 说明 |
|---|---:|---|---|
| platform | 是 | string | 1688、pdd、taobao、douyin、jd、kuaishou、ozon 等 |
| productId | 是 | string | 平台商品 ID；同款跨平台需另建 canonicalProductId |
| title | 是 | string | 商品标题 |
| observedAt | 是 | ISO 日期时间 | 该条统计数据对应的时间点 |
| category | 否 | string | 平台类目映射后的类目 |
| views | 否 | number | 曝光/浏览，需在 sourceMetricNotes 标明具体口径 |
| clicks | 否 | number | 点击数 |
| orders | 否 | number | 订单数 |
| units | 否 | number | 成交件数 |
| revenue | 否 | number | 成交金额 |
| price | 否 | number | 商品成交均价/当前价格，统一币种后再比较 |
| cost | 否 | number | 单件采购成本 |
| shipping | 否 | number | 单件物流成本 |
| fees | 否 | number | 单件平台/支付等费用 |
| refundRate | 否 | number | 退款率，支持 0-1 或 0-100 |
| competitorCount | 否 | number | 同平台同类目竞争商品数估计 |
| source | 否 | string | API、官方报表、用户 CSV 等 |
| sourceMetricNotes | 否 | string | 平台原始指标定义与转换说明 |
| currency | 否 | string | ISO 货币代码 |
| canonicalProductId | 否 | string | 人工/算法确认后的跨平台同款 ID |

## 示例 CSV（仅字段模板，不含虚构商品数据）

```csv
platform,productId,title,observedAt,category,views,clicks,orders,units,revenue,price,cost,shipping,fees,refundRate,competitorCount,source,sourceMetricNotes,currency,canonicalProductId
```

## 时段分析

支持小时、星期、日期、周、月份分桶。当前按商品统计记录的 observedAt 归桶。若平台报表给的是日汇总，不能据此推断小时级销售高峰；需要平台提供小时级数据才可做小时分析。

## 评分解释

当前候选分由销售速度、转化率、点击率、估算毛利率和竞争数量构成。只在相同平台、类目和时间桶内进行百分位比较。数据覆盖不足时显示“数据不足”或“观察候选”，不能直接下“爆款”结论。


## Excel 导入

分时选品雷达支持 `.xlsx` 文件，读取第一个工作表，第一行作为字段名。支持中文列名别名；如果文件没有平台列，可在导入前选择平台。日期列可以是 Excel 日期单元格或 ISO 日期文本。导入前建议保留商品 ID、商品标题、日期/统计时间和尽可能完整的经营指标。
