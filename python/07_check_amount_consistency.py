from pathlib import Path

import pandas as pd


# ============================================================
# 1. 项目路径
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

RAW_DIR = PROJECT_ROOT / "data" / "raw"
OUTPUT_DIR = PROJECT_ROOT / "data" / "profile"
ISSUE_DIR = OUTPUT_DIR / "amount_issues"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
ISSUE_DIR.mkdir(parents=True, exist_ok=True)


# ============================================================
# 2. 读取数据
# ============================================================

orders = pd.read_csv(
    RAW_DIR / "olist_orders_dataset.csv",
    low_memory=False,
)

order_items = pd.read_csv(
    RAW_DIR / "olist_order_items_dataset.csv",
    low_memory=False,
)

payments = pd.read_csv(
    RAW_DIR / "olist_order_payments_dataset.csv",
    low_memory=False,
)


print("=" * 120)
print("Olist 订单金额与支付金额一致性检查")
print("=" * 120)


# ============================================================
# 3. 转换金额字段
# ============================================================

order_items["price"] = pd.to_numeric(
    order_items["price"],
    errors="coerce",
)

order_items["freight_value"] = pd.to_numeric(
    order_items["freight_value"],
    errors="coerce",
)

payments["payment_value"] = pd.to_numeric(
    payments["payment_value"],
    errors="coerce",
)


# ============================================================
# 4. 商品明细按订单汇总
# ============================================================

item_summary = (
    order_items
    .groupby(
        "order_id",
        as_index=False,
    )
    .agg(
        item_row_count=("order_item_id", "size"),
        product_count=("product_id", "nunique"),
        seller_count=("seller_id", "nunique"),
        item_price_sum=("price", "sum"),
        freight_sum=("freight_value", "sum"),
    )
)

item_summary["item_total_amount"] = (
    item_summary["item_price_sum"]
    + item_summary["freight_sum"]
)


# ============================================================
# 5. 支付记录按订单汇总
# ============================================================

payment_summary = (
    payments
    .groupby(
        "order_id",
        as_index=False,
    )
    .agg(
        payment_row_count=("payment_sequential", "size"),
        payment_type_count=("payment_type", "nunique"),
        payment_total_amount=("payment_value", "sum"),
    )
)


# ============================================================
# 6. 以订单表为基准连接汇总结果
# ============================================================

order_amount_check = (
    orders[
        [
            "order_id",
            "order_status",
            "order_purchase_timestamp",
        ]
    ]
    .merge(
        item_summary,
        on="order_id",
        how="left",
        validate="one_to_one",
    )
    .merge(
        payment_summary,
        on="order_id",
        how="left",
        validate="one_to_one",
    )
)


# ============================================================
# 7. 标记是否缺少商品或支付记录
# ============================================================

order_amount_check["has_item_record"] = (
    order_amount_check["item_row_count"].notna()
)

order_amount_check["has_payment_record"] = (
    order_amount_check["payment_row_count"].notna()
)


# 只有商品和支付均存在时，才进行金额对账
comparable_mask = (
    order_amount_check["has_item_record"]
    & order_amount_check["has_payment_record"]
)

order_amount_check["amount_difference"] = pd.NA
order_amount_check["absolute_difference"] = pd.NA

order_amount_check.loc[
    comparable_mask,
    "amount_difference",
] = (
    order_amount_check.loc[
        comparable_mask,
        "payment_total_amount",
    ]
    - order_amount_check.loc[
        comparable_mask,
        "item_total_amount",
    ]
)

order_amount_check.loc[
    comparable_mask,
    "absolute_difference",
] = (
    order_amount_check.loc[
        comparable_mask,
        "amount_difference",
    ]
    .abs()
)


# 浮点数与货币小数误差允许0.01
amount_issue_mask = (
    comparable_mask
    & (
        order_amount_check[
            "absolute_difference"
        ]
        > 0.01
    )
)


# ============================================================
# 8. 基础统计
# ============================================================

total_orders = len(order_amount_check)

orders_with_items = int(
    order_amount_check[
        "has_item_record"
    ].sum()
)

orders_without_items = int(
    (
        ~order_amount_check[
            "has_item_record"
        ]
    ).sum()
)

orders_with_payments = int(
    order_amount_check[
        "has_payment_record"
    ].sum()
)

orders_without_payments = int(
    (
        ~order_amount_check[
            "has_payment_record"
        ]
    ).sum()
)

comparable_order_count = int(
    comparable_mask.sum()
)

amount_issue_count = int(
    amount_issue_mask.sum()
)


print("\n一、订单子表覆盖情况")
print("-" * 120)

print(f"订单总数：{total_orders:,}")
print(f"有商品明细的订单数：{orders_with_items:,}")
print(f"没有商品明细的订单数：{orders_without_items:,}")
print(f"有支付记录的订单数：{orders_with_payments:,}")
print(f"没有支付记录的订单数：{orders_without_payments:,}")
print(f"同时具有商品和支付记录的订单数：{comparable_order_count:,}")


print("\n二、金额对账结果")
print("-" * 120)

print(f"参与金额对账的订单数：{comparable_order_count:,}")
print(f"金额差绝对值大于0.01的订单数：{amount_issue_count:,}")

if comparable_order_count > 0:
    print(
        "异常比例："
        f"{amount_issue_count / comparable_order_count:.4%}"
    )

    comparable_data = order_amount_check.loc[
        comparable_mask
    ].copy()

    comparable_data[
        "absolute_difference"
    ] = pd.to_numeric(
        comparable_data[
            "absolute_difference"
        ],
        errors="coerce",
    )

    print(
        "最大金额差绝对值："
        f"{comparable_data['absolute_difference'].max():.2f}"
    )

    print(
        "平均金额差绝对值："
        f"{comparable_data['absolute_difference'].mean():.6f}"
    )


# ============================================================
# 9. 按订单状态统计商品和支付缺失
# ============================================================

status_coverage = (
    order_amount_check
    .groupby(
        "order_status",
        as_index=False,
    )
    .agg(
        order_count=("order_id", "size"),
        orders_without_items=(
            "has_item_record",
            lambda x: (~x).sum(),
        ),
        orders_without_payments=(
            "has_payment_record",
            lambda x: (~x).sum(),
        ),
    )
)

status_coverage[
    "without_items_rate"
] = (
    status_coverage["orders_without_items"]
    / status_coverage["order_count"]
)

status_coverage[
    "without_payments_rate"
] = (
    status_coverage["orders_without_payments"]
    / status_coverage["order_count"]
)


print("\n三、各订单状态的商品和支付覆盖情况")
print("-" * 120)

print(
    status_coverage.to_string(
        index=False,
    )
)


# ============================================================
# 10. 支付记录与分期补充检查
# ============================================================

zero_payment_mask = (
    payments["payment_value"] == 0
)

zero_installment_mask = (
    payments["payment_installments"] == 0
)

multi_payment_orders = payment_summary[
    payment_summary["payment_row_count"] > 1
].copy()


print("\n四、支付记录补充检查")
print("-" * 120)

print(
    "支付金额为0的支付记录数："
    f"{int(zero_payment_mask.sum()):,}"
)

print(
    "分期数为0的支付记录数："
    f"{int(zero_installment_mask.sum()):,}"
)

print(
    "存在多条支付记录的订单数："
    f"{len(multi_payment_orders):,}"
)

print(
    "单个订单最多支付记录数："
    f"{int(payment_summary['payment_row_count'].max()):,}"
)


# ============================================================
# 11. 保存结果
# ============================================================

order_amount_check.to_csv(
    OUTPUT_DIR / "order_amount_check.csv",
    index=False,
    encoding="utf-8-sig",
)

status_coverage.to_csv(
    OUTPUT_DIR / "order_child_table_coverage.csv",
    index=False,
    encoding="utf-8-sig",
)

amount_issue_detail = order_amount_check.loc[
    amount_issue_mask
].copy()

amount_issue_detail = amount_issue_detail.sort_values(
    by="absolute_difference",
    ascending=False,
)

amount_issue_detail.to_csv(
    ISSUE_DIR / "amount_mismatch_orders.csv",
    index=False,
    encoding="utf-8-sig",
)

orders_without_item_detail = order_amount_check.loc[
    ~order_amount_check["has_item_record"]
].copy()

orders_without_item_detail.to_csv(
    ISSUE_DIR / "orders_without_items.csv",
    index=False,
    encoding="utf-8-sig",
)

orders_without_payment_detail = order_amount_check.loc[
    ~order_amount_check["has_payment_record"]
].copy()

orders_without_payment_detail.to_csv(
    ISSUE_DIR / "orders_without_payments.csv",
    index=False,
    encoding="utf-8-sig",
)

payments.loc[
    zero_payment_mask
].to_csv(
    ISSUE_DIR / "zero_payment_records.csv",
    index=False,
    encoding="utf-8-sig",
)

payments.loc[
    zero_installment_mask
].to_csv(
    ISSUE_DIR / "zero_installment_records.csv",
    index=False,
    encoding="utf-8-sig",
)

multi_payment_orders.to_csv(
    ISSUE_DIR / "multi_payment_orders.csv",
    index=False,
    encoding="utf-8-sig",
)


print("\n" + "=" * 120)
print("检查完成")
print("=" * 120)

print(
    "订单金额检查结果："
    f"{OUTPUT_DIR / 'order_amount_check.csv'}"
)

print(
    "订单子表覆盖汇总："
    f"{OUTPUT_DIR / 'order_child_table_coverage.csv'}"
)

print(
    "异常明细目录："
    f"{ISSUE_DIR}"
)