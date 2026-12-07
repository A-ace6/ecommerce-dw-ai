from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd


# ============================================================
# 1. 项目路径
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

RAW_DIR = PROJECT_ROOT / "data" / "raw"
OUTPUT_DIR = PROJECT_ROOT / "data" / "profile"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# ============================================================
# 2. 文件配置
# ============================================================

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
# 3. 字段类型配置
# ============================================================

STRING_COLUMNS = {
    "customers": [
        "customer_id",
        "customer_unique_id",
        "customer_zip_code_prefix",
        "customer_city",
        "customer_state",
    ],
    "orders": [
        "order_id",
        "customer_id",
        "order_status",
    ],
    "order_items": [
        "order_id",
        "product_id",
        "seller_id",
    ],
    "payments": [
        "order_id",
        "payment_type",
    ],
    "reviews": [
        "review_id",
        "order_id",
        "review_comment_title",
        "review_comment_message",
    ],
    "products": [
        "product_id",
        "product_category_name",
    ],
    "sellers": [
        "seller_id",
        "seller_zip_code_prefix",
        "seller_city",
        "seller_state",
    ],
    "category_translation": [
        "product_category_name",
        "product_category_name_english",
    ],
}


INTEGER_COLUMNS = {
    "order_items": [
        "order_item_id",
    ],
    "payments": [
        "payment_sequential",
        "payment_installments",
    ],
    "reviews": [
        "review_score",
    ],
    "products": [
        "product_name_lenght",
        "product_description_lenght",
        "product_photos_qty",
        "product_weight_g",
        "product_length_cm",
        "product_height_cm",
        "product_width_cm",
    ],
}


DECIMAL_COLUMNS = {
    "order_items": [
        "price",
        "freight_value",
    ],
    "payments": [
        "payment_value",
    ],
}


DATETIME_COLUMNS = {
    "orders": [
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    ],
    "order_items": [
        "shipping_limit_date",
    ],
    "reviews": [
        "review_creation_date",
        "review_answer_timestamp",
    ],
}


# ============================================================
# 4. 辅助函数
# ============================================================

def get_declared_type(table_name, column_name):
    if column_name in STRING_COLUMNS.get(table_name, []):
        return "string"

    if column_name in INTEGER_COLUMNS.get(table_name, []):
        return "integer"

    if column_name in DECIMAL_COLUMNS.get(table_name, []):
        return "decimal"

    if column_name in DATETIME_COLUMNS.get(table_name, []):
        return "datetime"

    return "unknown"


def get_decimal_precision_scale(series):
    max_precision = 0
    max_scale = 0
    invalid_count = 0

    for value in series.dropna():
        text = str(value).strip()

        if text == "":
            continue

        try:
            number = Decimal(text)
        except InvalidOperation:
            invalid_count += 1
            continue

        sign, digits, exponent = number.as_tuple()

        precision = len(digits)
        scale = max(-exponent, 0)

        # 例如0.01至少需要precision=2
        precision = max(precision, scale)

        max_precision = max(
            max_precision,
            precision,
        )

        max_scale = max(
            max_scale,
            scale,
        )

    return (
        max_precision,
        max_scale,
        invalid_count,
    )


# ============================================================
# 5. 主程序
# ============================================================

def main():
    profile_rows = []

    print("=" * 125)
    print("Olist SQL Server字段长度与取值范围分析")
    print("=" * 125)

    for table_name, file_name in FILES.items():
        file_path = RAW_DIR / file_name

        # 全部先按字符串读取，避免邮编前导0和原始小数格式丢失
        df = pd.read_csv(
            file_path,
            dtype="string",
            keep_default_na=True,
            low_memory=False,
        )

        print(f"\n表：{table_name}")
        print("-" * 125)

        for column_name in df.columns:
            series = df[column_name]
            field_type = get_declared_type(
                table_name,
                column_name,
            )

            non_null_count = int(
                series.notna().sum()
            )

            null_count = int(
                series.isna().sum()
            )

            result = {
                "table_name": table_name,
                "file_name": file_name,
                "field_name": column_name,
                "field_category": field_type,
                "row_count": len(df),
                "non_null_count": non_null_count,
                "null_count": null_count,
                "max_character_length": "",
                "min_value": "",
                "max_value": "",
                "non_integer_count": "",
                "decimal_max_precision": "",
                "decimal_max_scale": "",
                "parse_failure_count": "",
            }

            # ------------------------------------------------
            # 字符串字段
            # ------------------------------------------------
            if field_type == "string":
                lengths = (
                    series.dropna()
                    .astype(str)
                    .str.len()
                )

                max_length = (
                    int(lengths.max())
                    if len(lengths) > 0
                    else 0
                )

                result[
                    "max_character_length"
                ] = max_length

                print(
                    f"{column_name:<40}"
                    f"类型：string    "
                    f"最大长度：{max_length:<6}"
                    f"空值：{null_count:,}"
                )

            # ------------------------------------------------
            # 整数字段
            # ------------------------------------------------
            elif field_type == "integer":
                numeric_values = pd.to_numeric(
                    series,
                    errors="coerce",
                )

                parse_failure_mask = (
                    series.notna()
                    & numeric_values.isna()
                )

                non_integer_mask = (
                    numeric_values.notna()
                    & (
                        numeric_values
                        % 1
                        != 0
                    )
                )

                result[
                    "min_value"
                ] = numeric_values.min()

                result[
                    "max_value"
                ] = numeric_values.max()

                result[
                    "non_integer_count"
                ] = int(
                    non_integer_mask.sum()
                )

                result[
                    "parse_failure_count"
                ] = int(
                    parse_failure_mask.sum()
                )

                print(
                    f"{column_name:<40}"
                    f"类型：integer   "
                    f"最小值：{numeric_values.min():<12}"
                    f"最大值：{numeric_values.max():<12}"
                    f"非整数：{int(non_integer_mask.sum()):,}"
                )

            # ------------------------------------------------
            # 小数字段
            # ------------------------------------------------
            elif field_type == "decimal":
                numeric_values = pd.to_numeric(
                    series,
                    errors="coerce",
                )

                precision, scale, invalid_count = (
                    get_decimal_precision_scale(
                        series
                    )
                )

                result[
                    "min_value"
                ] = numeric_values.min()

                result[
                    "max_value"
                ] = numeric_values.max()

                result[
                    "decimal_max_precision"
                ] = precision

                result[
                    "decimal_max_scale"
                ] = scale

                result[
                    "parse_failure_count"
                ] = invalid_count

                print(
                    f"{column_name:<40}"
                    f"类型：decimal   "
                    f"最小值：{numeric_values.min():<12}"
                    f"最大值：{numeric_values.max():<12}"
                    f"最大精度：{precision:<4}"
                    f"最大小数位：{scale}"
                )

            # ------------------------------------------------
            # 时间字段
            # ------------------------------------------------
            elif field_type == "datetime":
                datetime_values = pd.to_datetime(
                    series,
                    errors="coerce",
                )

                parse_failure_mask = (
                    series.notna()
                    & datetime_values.isna()
                )

                result[
                    "min_value"
                ] = (
                    datetime_values.min()
                    if datetime_values.notna().any()
                    else ""
                )

                result[
                    "max_value"
                ] = (
                    datetime_values.max()
                    if datetime_values.notna().any()
                    else ""
                )

                result[
                    "parse_failure_count"
                ] = int(
                    parse_failure_mask.sum()
                )

                print(
                    f"{column_name:<40}"
                    f"类型：datetime  "
                    f"最早：{datetime_values.min()}  "
                    f"最晚：{datetime_values.max()}  "
                    f"解析失败：{int(parse_failure_mask.sum()):,}"
                )

            else:
                print(
                    f"{column_name:<40}"
                    f"类型：unknown"
                )

            profile_rows.append(result)

    # ========================================================
    # 6. 保存结果
    # ========================================================

    profile_df = pd.DataFrame(
        profile_rows
    )

    output_file = (
        OUTPUT_DIR
        / "sqlserver_field_design_profile.csv"
    )

    profile_df.to_csv(
        output_file,
        index=False,
        encoding="utf-8-sig",
    )

    print("\n" + "=" * 125)
    print("分析完成")
    print("=" * 125)
    print(
        f"字段总数：{len(profile_df)}"
    )
    print(
        f"结果文件：{output_file}"
    )


if __name__ == "__main__":
    main()