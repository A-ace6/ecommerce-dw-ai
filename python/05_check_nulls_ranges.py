from pathlib import Path
import re

import pandas as pd


# ============================================================
# 1. 项目路径
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

RAW_DIR = PROJECT_ROOT / "data" / "raw"
OUTPUT_DIR = PROJECT_ROOT / "data" / "profile"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


FILES = {
    "customers": "olist_customers_dataset.csv",
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "payments": "olist_order_payments_dataset.csv",
    "reviews": "olist_order_reviews_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}


# ============================================================
# 2. 读取数据
# ============================================================

def load_tables():
    tables = {}

    for table_name, file_name in FILES.items():
        file_path = RAW_DIR / file_name

        tables[table_name] = pd.read_csv(
            file_path,
            low_memory=False,
        )

    return tables


# ============================================================
# 3. 结果记录
# ============================================================

quality_results = []


def add_result(
    check_type,
    table_name,
    field_name,
    checked_rows,
    issue_rows,
    description,
):
    issue_rate = (
        issue_rows / checked_rows
        if checked_rows > 0
        else 0
    )

    status = "通过" if issue_rows == 0 else "需关注"

    quality_results.append(
        {
            "check_type": check_type,
            "table_name": table_name,
            "field_name": field_name,
            "checked_rows": checked_rows,
            "issue_rows": issue_rows,
            "issue_rate": issue_rate,
            "status": status,
            "description": description,
        }
    )

    print(
        f"{check_type:<12}"
        f"{table_name:<22}"
        f"{field_name:<38}"
        f"检查数：{checked_rows:<9,}"
        f"异常/缺失数：{issue_rows:<9,}"
        f"比例：{issue_rate:>8.2%}"
    )


# ============================================================
# 4. 空值检查
# ============================================================

def check_nulls(table_name, df):
    for column_name in df.columns:
        null_count = int(df[column_name].isna().sum())

        add_result(
            check_type="字段空值",
            table_name=table_name,
            field_name=column_name,
            checked_rows=len(df),
            issue_rows=null_count,
            description="统计字段空值数量；空值不一定代表数据错误",
        )


# ============================================================
# 5. 枚举字段检查
# ============================================================

def check_enum(
    table_name,
    df,
    column_name,
    allowed_values,
):
    values = (
        df[column_name]
        .astype("string")
        .str.strip()
        .str.lower()
    )

    invalid_mask = (
        values.notna()
        & ~values.isin(allowed_values)
    )

    invalid_count = int(invalid_mask.sum())

    add_result(
        check_type="枚举检查",
        table_name=table_name,
        field_name=column_name,
        checked_rows=len(df),
        issue_rows=invalid_count,
        description=(
            "允许值："
            + ", ".join(sorted(allowed_values))
        ),
    )


# ============================================================
# 6. 数值范围检查
# ============================================================

def check_numeric_range(
    table_name,
    df,
    column_name,
    minimum=None,
    maximum=None,
    allow_null=True,
):
    values = pd.to_numeric(
        df[column_name],
        errors="coerce",
    )

    invalid_mask = pd.Series(
        False,
        index=df.index,
    )

    if not allow_null:
        invalid_mask |= values.isna()

    if minimum is not None:
        invalid_mask |= (
            values.notna()
            & (values < minimum)
        )

    if maximum is not None:
        invalid_mask |= (
            values.notna()
            & (values > maximum)
        )

    invalid_count = int(invalid_mask.sum())

    range_description = []

    if minimum is not None:
        range_description.append(f"最小值≥{minimum}")

    if maximum is not None:
        range_description.append(f"最大值≤{maximum}")

    add_result(
        check_type="数值范围",
        table_name=table_name,
        field_name=column_name,
        checked_rows=len(df),
        issue_rows=invalid_count,
        description="；".join(range_description),
    )


# ============================================================
# 7. 州代码格式检查
# ============================================================

def check_state_code(
    table_name,
    df,
    column_name,
):
    values = (
        df[column_name]
        .astype("string")
        .str.strip()
    )

    invalid_mask = (
        values.isna()
        | ~values.str.match(
            r"^[A-Z]{2}$",
            na=False,
        )
    )

    invalid_count = int(invalid_mask.sum())

    add_result(
        check_type="格式检查",
        table_name=table_name,
        field_name=column_name,
        checked_rows=len(df),
        issue_rows=invalid_count,
        description="州代码应为两个大写英文字母",
    )


# ============================================================
# 8. 输出字段值分布
# ============================================================

def print_distribution(
    table_name,
    df,
    column_name,
):
    print(
        f"\n{table_name}.{column_name} 值分布："
    )

    distribution = (
        df[column_name]
        .value_counts(dropna=False)
        .rename_axis(column_name)
        .reset_index(name="record_count")
    )

    distribution["record_rate"] = (
        distribution["record_count"]
        / len(df)
    )

    print(
        distribution
        .head(30)
        .to_string(index=False)
    )

    output_file = (
        OUTPUT_DIR
        / f"distribution_{table_name}_{column_name}.csv"
    )

    distribution.to_csv(
        output_file,
        index=False,
        encoding="utf-8-sig",
    )


# ============================================================
# 9. 主程序
# ============================================================

def main():
    print("=" * 120)
    print("Olist 字段空值、枚举与数值范围检查")
    print("=" * 120)

    tables = load_tables()

    customers = tables["customers"]
    orders = tables["orders"]
    order_items = tables["order_items"]
    payments = tables["payments"]
    reviews = tables["reviews"]
    products = tables["products"]
    sellers = tables["sellers"]

    print("\n一、全部字段空值统计")
    print("-" * 120)

    for table_name, df in tables.items():
        check_nulls(
            table_name,
            df,
        )

    print("\n二、枚举字段检查")
    print("-" * 120)

    check_enum(
        table_name="orders",
        df=orders,
        column_name="order_status",
        allowed_values={
            "approved",
            "canceled",
            "created",
            "delivered",
            "invoiced",
            "processing",
            "shipped",
            "unavailable",
        },
    )

    check_enum(
        table_name="payments",
        df=payments,
        column_name="payment_type",
        allowed_values={
            "boleto",
            "credit_card",
            "debit_card",
            "voucher",
            "not_defined",
        },
    )

    print("\n三、数值范围检查")
    print("-" * 120)

    check_numeric_range(
        "reviews",
        reviews,
        "review_score",
        minimum=1,
        maximum=5,
        allow_null=False,
    )

    check_numeric_range(
        "order_items",
        order_items,
        "price",
        minimum=0,
        allow_null=False,
    )

    check_numeric_range(
        "order_items",
        order_items,
        "freight_value",
        minimum=0,
        allow_null=False,
    )

    check_numeric_range(
        "payments",
        payments,
        "payment_installments",
        minimum=0,
        allow_null=False,
    )

    check_numeric_range(
        "payments",
        payments,
        "payment_value",
        minimum=0,
        allow_null=False,
    )

    for column_name in [
        "product_weight_g",
        "product_length_cm",
        "product_height_cm",
        "product_width_cm",
    ]:
        check_numeric_range(
            "products",
            products,
            column_name,
            minimum=0.000001,
            allow_null=True,
        )

    print("\n四、州代码格式检查")
    print("-" * 120)

    check_state_code(
        "customers",
        customers,
        "customer_state",
    )

    check_state_code(
        "sellers",
        sellers,
        "seller_state",
    )

    print("\n五、关键业务字段值分布")
    print("-" * 120)

    print_distribution(
        "orders",
        orders,
        "order_status",
    )

    print_distribution(
        "payments",
        payments,
        "payment_type",
    )

    print_distribution(
        "reviews",
        reviews,
        "review_score",
    )

    result_df = pd.DataFrame(
        quality_results
    )

    output_file = (
        OUTPUT_DIR
        / "null_range_check.csv"
    )

    result_df.to_csv(
        output_file,
        index=False,
        encoding="utf-8-sig",
    )

    print("\n" + "=" * 120)
    print("检查完成")
    print("=" * 120)
    print(f"检查项目数量：{len(result_df)}")
    print(f"结果文件：{output_file}")


if __name__ == "__main__":
    main()