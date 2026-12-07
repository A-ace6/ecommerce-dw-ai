from pathlib import Path

import pandas as pd


# ============================================================
# 1. 项目路径
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROFILE_DIR = PROJECT_ROOT / "data" / "profile"
OUTPUT_DIR = PROFILE_DIR / "amount_analysis"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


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

amount_check = pd.read_csv(
    PROFILE_DIR / "order_amount_check.csv",
    low_memory=False,
)


# 金额字段转换
for column_name in [
    "item_price_sum",
    "freight_sum",
    "item_total_amount",
    "payment_total_amount",
    "amount_difference",
    "absolute_difference",
]:
    if column_name in amount_check.columns:
        amount_check[column_name] = pd.to_numeric(
            amount_check[column_name],
            errors="coerce",
        )


print("=" * 120)
print("Olist 金额异常详细分析")
print("=" * 120)


# ============================================================
# 3. 提取金额不一致订单
# ============================================================

comparable_mask = (
    amount_check["has_item_record"].eq(True)
    & amount_check["has_payment_record"].eq(True)
)

mismatch_mask = (
    comparable_mask
    & (
        amount_check["absolute_difference"] > 0.01
    )
)

mismatch_orders = amount_check.loc[
    mismatch_mask
].copy()


# 差额方向
mismatch_orders["difference_direction"] = "金额一致"

mismatch_orders.loc[
    mismatch_orders["amount_difference"] > 0.01,
    "difference_direction",
] = "支付金额高于商品加运费"

mismatch_orders.loc[
    mismatch_orders["amount_difference"] < -0.01,
    "difference_direction",
] = "商品加运费高于支付金额"


# 差额区间
mismatch_orders["difference_bucket"] = pd.cut(
    mismatch_orders["absolute_difference"],
    bins=[
        0.01,
        0.05,
        1,
        10,
        50,
        100,
        float("inf"),
    ],
    labels=[
        "0.01至0.05",
        "0.05至1",
        "1至10",
        "10至50",
        "50至100",
        "大于100",
    ],
    include_lowest=True,
)


# ============================================================
# 4. 汇总每个订单的支付方式
# ============================================================

payment_type_summary = (
    payments
    .groupby(
        "order_id",
        as_index=False,
    )
    .agg(
        payment_record_count=("payment_sequential", "size"),
        payment_type_count=("payment_type", "nunique"),
        payment_type_combo=(
            "payment_type",
            lambda values: " + ".join(
                sorted(
                    set(
                        values.dropna().astype(str)
                    )
                )
            ),
        ),
        installment_min=("payment_installments", "min"),
        installment_max=("payment_installments", "max"),
    )
)

mismatch_orders = mismatch_orders.merge(
    payment_type_summary,
    on="order_id",
    how="left",
    validate="one_to_one",
)


# ============================================================
# 5. 金额异常总体统计
# ============================================================

print("\n一、金额差额方向")
print("-" * 120)

direction_summary = (
    mismatch_orders[
        "difference_direction"
    ]
    .value_counts()
    .rename_axis("difference_direction")
    .reset_index(name="order_count")
)

direction_summary["order_rate"] = (
    direction_summary["order_count"]
    / len(mismatch_orders)
)

print(
    direction_summary.to_string(
        index=False,
    )
)


print("\n二、金额差额区间")
print("-" * 120)

bucket_summary = (
    mismatch_orders[
        "difference_bucket"
    ]
    .value_counts(
        sort=False,
        dropna=False,
    )
    .rename_axis("difference_bucket")
    .reset_index(name="order_count")
)

bucket_summary["order_rate"] = (
    bucket_summary["order_count"]
    / len(mismatch_orders)
)

print(
    bucket_summary.to_string(
        index=False,
    )
)


print("\n三、按订单状态统计金额异常")
print("-" * 120)

status_summary = (
    mismatch_orders
    .groupby(
        "order_status",
        as_index=False,
    )
    .agg(
        mismatch_order_count=("order_id", "size"),
        average_absolute_difference=(
            "absolute_difference",
            "mean",
        ),
        maximum_absolute_difference=(
            "absolute_difference",
            "max",
        ),
    )
    .sort_values(
        "mismatch_order_count",
        ascending=False,
    )
)

print(
    status_summary.to_string(
        index=False,
    )
)


print("\n四、按支付方式组合统计金额异常")
print("-" * 120)

payment_combo_summary = (
    mismatch_orders
    .groupby(
        "payment_type_combo",
        as_index=False,
    )
    .agg(
        mismatch_order_count=("order_id", "size"),
        average_absolute_difference=(
            "absolute_difference",
            "mean",
        ),
        maximum_absolute_difference=(
            "absolute_difference",
            "max",
        ),
    )
    .sort_values(
        "mismatch_order_count",
        ascending=False,
    )
)

print(
    payment_combo_summary
    .head(20)
    .to_string(index=False)
)


# ============================================================
# 6. 最大差额订单
# ============================================================

largest_mismatches = (
    mismatch_orders
    .sort_values(
        "absolute_difference",
        ascending=False,
    )
    .head(20)
)

print("\n五、金额差额最大的20个订单")
print("-" * 120)

display_columns = [
    "order_id",
    "order_status",
    "item_price_sum",
    "freight_sum",
    "item_total_amount",
    "payment_total_amount",
    "amount_difference",
    "absolute_difference",
    "payment_type_combo",
    "payment_record_count",
]

print(
    largest_mismatches[
        display_columns
    ].to_string(
        index=False,
    )
)


# ============================================================
# 7. 缺少支付记录的订单
# ============================================================

missing_payment_orders = amount_check.loc[
    amount_check["has_payment_record"].eq(False)
].copy()

missing_payment_detail = (
    missing_payment_orders[
        [
            "order_id",
            "order_status",
            "order_purchase_timestamp",
            "item_row_count",
            "item_price_sum",
            "freight_sum",
            "item_total_amount",
        ]
    ]
    .merge(
        order_items,
        on="order_id",
        how="left",
    )
)

print("\n六、没有支付记录的订单")
print("-" * 120)

if len(missing_payment_orders) == 0:
    print("没有发现缺少支付记录的订单。")
else:
    print(
        missing_payment_orders[
            [
                "order_id",
                "order_status",
                "order_purchase_timestamp",
                "item_row_count",
                "item_total_amount",
            ]
        ].to_string(
            index=False,
        )
    )


# ============================================================
# 8. 零支付与零分期记录
# ============================================================

payments["payment_value"] = pd.to_numeric(
    payments["payment_value"],
    errors="coerce",
)

payments["payment_installments"] = pd.to_numeric(
    payments["payment_installments"],
    errors="coerce",
)

zero_payment_records = payments.loc[
    payments["payment_value"] == 0
].copy()

zero_installment_records = payments.loc[
    payments["payment_installments"] == 0
].copy()


print("\n七、支付金额为0的记录")
print("-" * 120)

print(
    zero_payment_records.to_string(
        index=False,
    )
)


print("\n八、分期数为0的记录")
print("-" * 120)

print(
    zero_installment_records.to_string(
        index=False,
    )
)


# ============================================================
# 9. 保存结果
# ============================================================

mismatch_orders.to_csv(
    OUTPUT_DIR / "amount_mismatch_detail.csv",
    index=False,
    encoding="utf-8-sig",
)

direction_summary.to_csv(
    OUTPUT_DIR / "amount_difference_direction_summary.csv",
    index=False,
    encoding="utf-8-sig",
)

bucket_summary.to_csv(
    OUTPUT_DIR / "amount_difference_bucket_summary.csv",
    index=False,
    encoding="utf-8-sig",
)

status_summary.to_csv(
    OUTPUT_DIR / "amount_mismatch_status_summary.csv",
    index=False,
    encoding="utf-8-sig",
)

payment_combo_summary.to_csv(
    OUTPUT_DIR / "amount_mismatch_payment_type_summary.csv",
    index=False,
    encoding="utf-8-sig",
)

largest_mismatches.to_csv(
    OUTPUT_DIR / "largest_amount_mismatches.csv",
    index=False,
    encoding="utf-8-sig",
)

missing_payment_detail.to_csv(
    OUTPUT_DIR / "missing_payment_order_detail.csv",
    index=False,
    encoding="utf-8-sig",
)

zero_payment_records.to_csv(
    OUTPUT_DIR / "zero_payment_records_detail.csv",
    index=False,
    encoding="utf-8-sig",
)

zero_installment_records.to_csv(
    OUTPUT_DIR / "zero_installment_records_detail.csv",
    index=False,
    encoding="utf-8-sig",
)


print("\n" + "=" * 120)
print("分析完成")
print("=" * 120)
print(f"金额异常订单数：{len(mismatch_orders):,}")
print(f"结果目录：{OUTPUT_DIR}")