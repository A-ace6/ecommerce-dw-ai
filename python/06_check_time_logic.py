from pathlib import Path

import pandas as pd


# ============================================================
# 1. 项目路径
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

RAW_DIR = PROJECT_ROOT / "data" / "raw"
OUTPUT_DIR = PROJECT_ROOT / "data" / "profile"
ISSUE_DIR = OUTPUT_DIR / "time_issues"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
ISSUE_DIR.mkdir(parents=True, exist_ok=True)


# ============================================================
# 2. 读取相关数据
# ============================================================

orders = pd.read_csv(
    RAW_DIR / "olist_orders_dataset.csv",
    low_memory=False,
)

order_items = pd.read_csv(
    RAW_DIR / "olist_order_items_dataset.csv",
    low_memory=False,
)

reviews = pd.read_csv(
    RAW_DIR / "olist_order_reviews_dataset.csv",
    low_memory=False,
)


# ============================================================
# 3. 时间字段配置
# ============================================================

ORDER_TIME_COLUMNS = [
    "order_purchase_timestamp",
    "order_approved_at",
    "order_delivered_carrier_date",
    "order_delivered_customer_date",
    "order_estimated_delivery_date",
]

ITEM_TIME_COLUMNS = [
    "shipping_limit_date",
]

REVIEW_TIME_COLUMNS = [
    "review_creation_date",
    "review_answer_timestamp",
]


# ============================================================
# 4. 结果记录函数
# ============================================================

results = []


def add_result(
    check_type,
    table_name,
    rule_name,
    checked_rows,
    issue_mask,
    severity,
    source_df=None,
    sample_columns=None,
):
    issue_mask = pd.Series(
        issue_mask,
        index=issue_mask.index,
    ).fillna(False)

    issue_count = int(issue_mask.sum())

    if issue_count == 0:
        status = "通过"
    elif severity == "信息":
        status = "信息"
    else:
        status = "需关注"

    issue_rate = (
        issue_count / checked_rows
        if checked_rows > 0
        else 0
    )

    sample_file = ""

    if (
        issue_count > 0
        and source_df is not None
    ):
        sample_df = source_df.loc[issue_mask].copy()

        if sample_columns:
            existing_columns = [
                column
                for column in sample_columns
                if column in sample_df.columns
            ]

            if existing_columns:
                sample_df = sample_df[existing_columns]

        sample_path = (
            ISSUE_DIR
            / f"{table_name}_{rule_name}.csv"
        )

        sample_df.head(200).to_csv(
            sample_path,
            index=False,
            encoding="utf-8-sig",
        )

        sample_file = str(sample_path)

    results.append(
        {
            "check_type": check_type,
            "table_name": table_name,
            "rule_name": rule_name,
            "checked_rows": checked_rows,
            "issue_rows": issue_count,
            "issue_rate": issue_rate,
            "severity": severity,
            "status": status,
            "sample_file": sample_file,
        }
    )

    print(
        f"{check_type:<12}"
        f"{table_name:<18}"
        f"{rule_name:<42}"
        f"检查数：{checked_rows:<9,}"
        f"异常数：{issue_count:<8,}"
        f"比例：{issue_rate:>8.2%}"
        f"  {status}"
    )


# ============================================================
# 5. 时间解析函数
# ============================================================

def parse_datetime_columns(
    table_name,
    df,
    columns,
):
    parsed_df = df.copy()

    for column_name in columns:
        original = df[column_name]

        converted = pd.to_datetime(
            original,
            errors="coerce",
        )

        parse_failure_mask = (
            original.notna()
            & converted.isna()
        )

        add_result(
            check_type="时间解析",
            table_name=table_name,
            rule_name=f"{column_name}_解析失败",
            checked_rows=len(df),
            issue_mask=parse_failure_mask,
            severity="高",
            source_df=df,
            sample_columns=[
                "order_id",
                "review_id",
                column_name,
            ],
        )

        parsed_df[column_name] = converted

    return parsed_df


# ============================================================
# 6. 时间先后关系检查函数
# ============================================================

def check_time_order(
    table_name,
    df,
    earlier_column,
    later_column,
    rule_name,
    severity="高",
    sample_columns=None,
):
    comparable_mask = (
        df[earlier_column].notna()
        & df[later_column].notna()
    )

    issue_mask = (
        comparable_mask
        & (
            df[later_column]
            < df[earlier_column]
        )
    )

    add_result(
        check_type="时间逻辑",
        table_name=table_name,
        rule_name=rule_name,
        checked_rows=int(comparable_mask.sum()),
        issue_mask=issue_mask,
        severity=severity,
        source_df=df,
        sample_columns=sample_columns,
    )


# ============================================================
# 7. 主程序
# ============================================================

def main():
    print("=" * 125)
    print("Olist 时间字段解析与业务逻辑检查")
    print("=" * 125)

    # --------------------------------------------------------
    # 时间解析
    # --------------------------------------------------------

    print("\n一、时间字段解析检查")
    print("-" * 125)

    parsed_orders = parse_datetime_columns(
        "orders",
        orders,
        ORDER_TIME_COLUMNS,
    )

    parsed_items = parse_datetime_columns(
        "order_items",
        order_items,
        ITEM_TIME_COLUMNS,
    )

    parsed_reviews = parse_datetime_columns(
        "reviews",
        reviews,
        REVIEW_TIME_COLUMNS,
    )

    # --------------------------------------------------------
    # 订单时间逻辑
    # --------------------------------------------------------

    print("\n二、订单时间先后关系检查")
    print("-" * 125)

    check_time_order(
        table_name="orders",
        df=parsed_orders,
        earlier_column="order_purchase_timestamp",
        later_column="order_approved_at",
        rule_name="审批时间早于下单时间",
        severity="高",
        sample_columns=[
            "order_id",
            "order_status",
            "order_purchase_timestamp",
            "order_approved_at",
        ],
    )

    check_time_order(
        table_name="orders",
        df=parsed_orders,
        earlier_column="order_approved_at",
        later_column="order_delivered_carrier_date",
        rule_name="交付物流商时间早于审批时间",
        severity="中",
        sample_columns=[
            "order_id",
            "order_status",
            "order_approved_at",
            "order_delivered_carrier_date",
        ],
    )

    check_time_order(
        table_name="orders",
        df=parsed_orders,
        earlier_column="order_delivered_carrier_date",
        later_column="order_delivered_customer_date",
        rule_name="客户签收时间早于交付物流商时间",
        severity="高",
        sample_columns=[
            "order_id",
            "order_status",
            "order_delivered_carrier_date",
            "order_delivered_customer_date",
        ],
    )

    check_time_order(
        table_name="orders",
        df=parsed_orders,
        earlier_column="order_purchase_timestamp",
        later_column="order_delivered_customer_date",
        rule_name="客户签收时间早于下单时间",
        severity="高",
        sample_columns=[
            "order_id",
            "order_status",
            "order_purchase_timestamp",
            "order_delivered_customer_date",
        ],
    )

    check_time_order(
        table_name="orders",
        df=parsed_orders,
        earlier_column="order_purchase_timestamp",
        later_column="order_estimated_delivery_date",
        rule_name="预计送达时间早于下单时间",
        severity="高",
        sample_columns=[
            "order_id",
            "order_status",
            "order_purchase_timestamp",
            "order_estimated_delivery_date",
        ],
    )

    # --------------------------------------------------------
    # delivered状态日期完整性
    # --------------------------------------------------------

    print("\n三、已完成订单日期完整性检查")
    print("-" * 125)

    delivered_mask = (
        parsed_orders["order_status"]
        .astype("string")
        .str.lower()
        .eq("delivered")
    )

    delivered_orders = parsed_orders.loc[
        delivered_mask
    ]

    for column_name, rule_name in [
        (
            "order_approved_at",
            "已完成订单缺少审批时间",
        ),
        (
            "order_delivered_carrier_date",
            "已完成订单缺少交付物流商时间",
        ),
        (
            "order_delivered_customer_date",
            "已完成订单缺少客户签收时间",
        ),
    ]:
        issue_mask = (
            delivered_mask
            & parsed_orders[column_name].isna()
        )

        add_result(
            check_type="状态完整性",
            table_name="orders",
            rule_name=rule_name,
            checked_rows=len(delivered_orders),
            issue_mask=issue_mask,
            severity="高",
            source_df=parsed_orders,
            sample_columns=[
                "order_id",
                "order_status",
                "order_purchase_timestamp",
                column_name,
            ],
        )

    # --------------------------------------------------------
    # 商品最晚发货时间
    # --------------------------------------------------------

    print("\n四、订单商品发货时限检查")
    print("-" * 125)

    item_time_compare = parsed_items.merge(
        parsed_orders[
            [
                "order_id",
                "order_purchase_timestamp",
            ]
        ],
        on="order_id",
        how="left",
        validate="many_to_one",
    )

    comparable_mask = (
        item_time_compare[
            "shipping_limit_date"
        ].notna()
        & item_time_compare[
            "order_purchase_timestamp"
        ].notna()
    )

    issue_mask = (
        comparable_mask
        & (
            item_time_compare[
                "shipping_limit_date"
            ]
            < item_time_compare[
                "order_purchase_timestamp"
            ]
        )
    )

    add_result(
        check_type="时间逻辑",
        table_name="order_items",
        rule_name="最晚发货时间早于下单时间",
        checked_rows=int(comparable_mask.sum()),
        issue_mask=issue_mask,
        severity="中",
        source_df=item_time_compare,
        sample_columns=[
            "order_id",
            "order_item_id",
            "order_purchase_timestamp",
            "shipping_limit_date",
        ],
    )

    # --------------------------------------------------------
    # 评价时间
    # --------------------------------------------------------

    print("\n五、评价时间先后关系检查")
    print("-" * 125)

    check_time_order(
        table_name="reviews",
        df=parsed_reviews,
        earlier_column="review_creation_date",
        later_column="review_answer_timestamp",
        rule_name="评价提交时间早于评价创建时间",
        severity="中",
        sample_columns=[
            "review_id",
            "order_id",
            "review_creation_date",
            "review_answer_timestamp",
        ],
    )

    # --------------------------------------------------------
    # 订单状态下时间缺失汇总
    # --------------------------------------------------------

    print("\n六、各订单状态的时间缺失汇总")
    print("-" * 125)

    status_summary = (
        parsed_orders
        .groupby(
            "order_status",
            dropna=False,
        )
        .agg(
            order_count=("order_id", "size"),
            approved_missing=(
                "order_approved_at",
                lambda x: x.isna().sum(),
            ),
            carrier_date_missing=(
                "order_delivered_carrier_date",
                lambda x: x.isna().sum(),
            ),
            customer_date_missing=(
                "order_delivered_customer_date",
                lambda x: x.isna().sum(),
            ),
        )
        .reset_index()
    )

    status_summary[
        "approved_missing_rate"
    ] = (
        status_summary["approved_missing"]
        / status_summary["order_count"]
    )

    status_summary[
        "carrier_missing_rate"
    ] = (
        status_summary["carrier_date_missing"]
        / status_summary["order_count"]
    )

    status_summary[
        "customer_missing_rate"
    ] = (
        status_summary["customer_date_missing"]
        / status_summary["order_count"]
    )

    print(
        status_summary.to_string(
            index=False,
        )
    )

    status_summary.to_csv(
        OUTPUT_DIR
        / "order_status_time_missing_summary.csv",
        index=False,
        encoding="utf-8-sig",
    )

    # --------------------------------------------------------
    # 保存总体结果
    # --------------------------------------------------------

    result_df = pd.DataFrame(results)

    result_path = (
        OUTPUT_DIR
        / "time_logic_check.csv"
    )

    result_df.to_csv(
        result_path,
        index=False,
        encoding="utf-8-sig",
    )

    print("\n" + "=" * 125)
    print("检查完成")
    print("=" * 125)
    print(f"检查项目数量：{len(result_df)}")
    print(
        "存在异常的非信息检查项目："
        f"{len(result_df[result_df['issue_rows'] > 0])}"
    )
    print(f"检查结果：{result_path}")
    print(
        "状态缺失汇总："
        f"{OUTPUT_DIR / 'order_status_time_missing_summary.csv'}"
    )
    print(f"异常样本目录：{ISSUE_DIR}")


if __name__ == "__main__":
    main()