# Power BI 报表页面

以下项目按原报表的页面和图表顺序列出。字段名对应 Power BI 模型中的列或度量值。

## 经营总览

- cardVisual · `ads_business_overview.订单数`
- cardVisual · `ads_business_overview.商品成交额`
- cardVisual · `ads_business_overview.客户支付金额`
- cardVisual · `ads_business_overview.平均订单支付金额`
- cardVisual · `ads_business_overview.取消率`
- cardVisual · `ads_business_overview.平均配送天数`
- cardVisual · `ads_business_overview.平均评价分`
- cardVisual · `ads_business_overview.延迟配送率`
- lineChart · `ads_business_overview.订单数`、`ads_business_overview.month_start_date`

## 区域分析

- barChart · `ads_business_overview.customer_state`、`ads_business_overview.订单数`
- barChart · `ads_business_overview.customer_state`、`ads_business_overview.平均订单支付金额`

## 区域履约

- barChart · `ads_business_overview.customer_state`、`ads_business_overview.延迟配送率`
- barChart · `ads_business_overview.customer_state`、`ads_business_overview.平均配送天数`

## 品类分析

- barChart · `ads_product_diagnosis.品类商品成交额`、`ads_product_diagnosis.product_category_name_en`
- barChart · `ads_product_diagnosis.品类差评率`、`ads_product_diagnosis.product_category_name_en`
- slicer · `ads_product_diagnosis.month_start_date`

## 客户分析

- barChart · `ads_customer_segment.rfm_segment`、`ads_customer_segment.客户数`
- barChart · `ads_customer_segment.rfm_segment`、`ads_customer_segment.客户累计支付金额`

## 商家分析

- barChart · `ads_seller_delivery.seller_id`、`ads_seller_delivery.商家商品成交额`
- barChart · `ads_seller_delivery.seller_id`、`ads_seller_delivery.商家延迟配送率`

## 风险监控

- cardVisual · `ads_business_overview.金额异常订单数`
- cardVisual · `ads_business_overview.时间异常订单数`
- cardVisual · `ads_business_overview.金额异常率`
- cardVisual · `ads_business_overview.时间异常率`
- lineChart · `ads_business_overview.金额异常订单数`、`ads_business_overview.时间异常订单数`、`ads_business_overview.month_start_date`

## AI辅助分析

- pythonVisual · `ads_product_diagnosis.month_start_date.变体.日期层次结构.年`、`ads_product_diagnosis.month_start_date.变体.日期层次结构.季度`、`ads_product_diagnosis.month_start_date.变体.日期层次结构.月份`、`ads_product_diagnosis.month_start_date.变体.日期层次结构.日`、`ads_product_diagnosis.reviewed_order_count`、`ads_product_diagnosis.item_price_amount`、`ads_product_diagnosis.product_category_name_en`、`ads_product_diagnosis.negative_review_order_count`、`ads_product_diagnosis.is_unknown_category`
