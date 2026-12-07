from pathlib import Path

import pandas as pd


# ============================================================
# 1. 项目路径
# ============================================================

# 当前文件：
# D:\ecommerce_dw_ai\python\02_data_profile.py
#
# 项目根目录：
# D:\ecommerce_dw_ai
PROJECT_ROOT = Path(__file__).resolve().parents[1]

RAW_DIR = PROJECT_ROOT / "data" / "raw"
OUTPUT_DIR = PROJECT_ROOT / "data" / "profile"

# 输出目录不存在时自动创建
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# ============================================================
# 2. 本阶段需要分析的8个文件
# ============================================================

DATA_FILES = {
    "customers": "olist_customers_dataset.csv",
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "payments": "olist_order_payments_dataset.csv",
    "reviews": "olist_order_reviews_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}


# 邮编前缀必须按字符串读取，防止前面的0丢失
STRING_COLUMNS = {
    "customers": {
        "customer_zip_code_prefix": "string",
    },
    "sellers": {
        "seller_zip_code_prefix": "string",
    },
}


# 时间字段清单，用于统计最早和最晚时间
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


# 需要查看值分布的业务字段
DISTRIBUTION_COLUMNS = {
    "customers": [
        "customer_state",
    ],
    "orders": [
        "order_status",
    ],
    "payments": [
        "payment_type",
        "payment_installments",
    ],
    "reviews": [
        "review_score",
    ],
    "products": [
        "product_category_name",
    ],
    "sellers": [
        "seller_state",
    ],
}


# ============================================================
# 3. 工具函数
# ============================================================

def safe_value(value):
    """把统计结果转换为适合写入CSV的值。"""
    if pd.isna(value):
        return ""
    return value


def get_sample_values(series, sample_size=3):
    """提取字段的几个非空示例值。"""
    samples = (
        series.dropna()
        .astype(str)
        .drop_duplicates()
        .head(sample_size)
        .tolist()
    )

    while len(samples) < sample_size:
        samples.append("")

    return samples


def get_min_max(table_name, column_name, series):
    """根据字段类型计算最小值和最大值。"""

    # 时间字段
    if column_name in DATETIME_COLUMNS.get(table_name, []):
        converted = pd.to_datetime(series, errors="coerce")

        if converted.notna().any():
            return (
                converted.min().strftime("%Y-%m-%d %H:%M:%S"),
                converted.max().strftime("%Y-%m-%d %H:%M:%S"),
            )

        return "", ""

    # 数值字段
    if pd.api.types.is_numeric_dtype(series):
        return (
            safe_value(series.min(skipna=True)),
            safe_value(series.max(skipna=True)),
        )

    return "", ""


# ============================================================
# 4. 读取数据并生成画像
# ============================================================

def main():
    table_summary_rows = []
    field_profile_rows = []
    value_distribution_rows = []

    print("=" * 70)
    print("Olist 原始数据画像")
    print("=" * 70)
    print(f"原始数据目录：{RAW_DIR}")
    print(f"结果输出目录：{OUTPUT_DIR}")

    for table_name, file_name in DATA_FILES.items():
        file_path = RAW_DIR / file_name

        print("\n" + "-" * 70)
        print(f"正在分析：{file_name}")

        if not file_path.exists():
            print(f"文件不存在：{file_path}")
            continue

        try:
            df = pd.read_csv(
                file_path,
                dtype=STRING_COLUMNS.get(table_name),
                low_memory=False,
                encoding="utf-8",
            )
        except Exception as error:
            print(f"读取失败：{error}")
            continue

        row_count = len(df)
        column_count = len(df.columns)
        duplicate_row_count = int(df.duplicated().sum())
        memory_mb = df.memory_usage(deep=True).sum() / 1024 / 1024

        # ----------------------------------------------------
        # 表级画像
        # ----------------------------------------------------
        table_summary_rows.append(
            {
                "table_name": table_name,
                "file_name": file_name,
                "row_count": row_count,
                "column_count": column_count,
                "duplicate_row_count": duplicate_row_count,
                "duplicate_row_rate": (
                    duplicate_row_count / row_count
                    if row_count > 0
                    else 0
                ),
                "memory_mb": round(memory_mb, 3),
            }
        )

        # ----------------------------------------------------
        # 字段级画像
        # ----------------------------------------------------
        for column_name in df.columns:
            series = df[column_name]

            null_count = int(series.isna().sum())
            non_null_count = int(series.notna().sum())
            distinct_count = int(series.nunique(dropna=True))

            null_rate = (
                null_count / row_count
                if row_count > 0
                else 0
            )

            uniqueness_rate = (
                distinct_count / non_null_count
                if non_null_count > 0
                else 0
            )

            min_value, max_value = get_min_max(
                table_name,
                column_name,
                series,
            )

            sample_1, sample_2, sample_3 = get_sample_values(series)

            field_profile_rows.append(
                {
                    "table_name": table_name,
                    "file_name": file_name,
                    "field_name": column_name,
                    "pandas_type": str(series.dtype),
                    "row_count": row_count,
                    "non_null_count": non_null_count,
                    "null_count": null_count,
                    "null_rate": null_rate,
                    "distinct_count": distinct_count,
                    "uniqueness_rate_non_null": uniqueness_rate,
                    "min_value": min_value,
                    "max_value": max_value,
                    "sample_1": sample_1,
                    "sample_2": sample_2,
                    "sample_3": sample_3,
                }
            )

        # ----------------------------------------------------
        # 业务字段值分布
        # ----------------------------------------------------
        for column_name in DISTRIBUTION_COLUMNS.get(table_name, []):
            if column_name not in df.columns:
                continue

            value_counts = df[column_name].value_counts(
                dropna=False
            ).head(30)

            for rank, (field_value, count) in enumerate(
                value_counts.items(),
                start=1,
            ):
                if pd.isna(field_value):
                    display_value = "<NULL>"
                else:
                    display_value = str(field_value)

                value_distribution_rows.append(
                    {
                        "table_name": table_name,
                        "field_name": column_name,
                        "rank": rank,
                        "field_value": display_value,
                        "record_count": int(count),
                        "record_rate": (
                            int(count) / row_count
                            if row_count > 0
                            else 0
                        ),
                    }
                )

        print(f"数据行数：{row_count:,}")
        print(f"字段数量：{column_count}")
        print(f"完全重复行：{duplicate_row_count:,}")
        print(f"内存占用：{memory_mb:.3f} MB")

    # ========================================================
    # 5. 保存结果
    # ========================================================

    table_summary_df = pd.DataFrame(table_summary_rows)
    field_profile_df = pd.DataFrame(field_profile_rows)
    value_distribution_df = pd.DataFrame(value_distribution_rows)

    table_summary_path = OUTPUT_DIR / "table_summary.csv"
    field_profile_path = OUTPUT_DIR / "field_profile.csv"
    value_distribution_path = OUTPUT_DIR / "value_distribution.csv"

    table_summary_df.to_csv(
        table_summary_path,
        index=False,
        encoding="utf-8-sig",
    )

    field_profile_df.to_csv(
        field_profile_path,
        index=False,
        encoding="utf-8-sig",
    )

    value_distribution_df.to_csv(
        value_distribution_path,
        index=False,
        encoding="utf-8-sig",
    )

    print("\n" + "=" * 70)
    print("数据画像生成完成")
    print("=" * 70)
    print(f"表级画像：{table_summary_path}")
    print(f"字段画像：{field_profile_path}")
    print(f"值分布：  {value_distribution_path}")
    print(f"成功分析表数：{len(table_summary_df)} / {len(DATA_FILES)}")
    print("\n说明：olist_geolocation_dataset.csv 本阶段暂不分析。")


if __name__ == "__main__":
    main()