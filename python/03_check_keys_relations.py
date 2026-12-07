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
# 3. 读取数据
# ============================================================

def load_tables():
    tables = {}

    for table_name, file_name in FILES.items():
        file_path = RAW_DIR / file_name

        if not file_path.exists():
            raise FileNotFoundError(f"文件不存在：{file_path}")

        tables[table_name] = pd.read_csv(
            file_path,
            low_memory=False,
        )

    return tables


# ============================================================
# 4. 检查结果记录
# ============================================================

results = []


def add_result(
    check_type,
    table_name,
    field_name,
    checked_rows,
    issue_rows,
    description,
):
    issue_rate = issue_rows / checked_rows if checked_rows > 0 else 0

    if issue_rows == 0:
        status = "通过"
    else:
        status = "异常"

    results.append(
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
        f"{check_type:<10} "
        f"{table_name:<22} "
        f"{field_name:<35} "
        f"检查数：{checked_rows:<8,} "
        f"异常数：{issue_rows:<8,} "
        f"状态：{status}"
    )


# ============================================================
# 5. 主键检查
# ============================================================

def check_primary_key(table_name, df, key_columns):
    key_name = " + ".join(key_columns)

    null_mask = df[key_columns].isna().any(axis=1)
    null_count = int(null_mask.sum())

    add_result(
        check_type="主键空值",
        table_name=table_name,
        field_name=key_name,
        checked_rows=len(df),
        issue_rows=null_count,
        description="主键或复合主键字段不得为空",
    )

    duplicate_mask = df.duplicated(
        subset=key_columns,
        keep=False,
    )
    duplicate_count = int(duplicate_mask.sum())

    add_result(
        check_type="主键重复",
        table_name=table_name,
        field_name=key_name,
        checked_rows=len(df),
        issue_rows=duplicate_count,
        description="主键或复合主键组合应保持唯一",
    )


# ============================================================
# 6. 外键检查
# ============================================================

def check_foreign_key(
    child_table_name,
    child_df,
    child_column,
    parent_table_name,
    parent_df,
    parent_column,
):
    parent_values = set(
        parent_df[parent_column]
        .dropna()
        .astype(str)
    )

    child_values = child_df[child_column].astype("string")

    orphan_mask = (
        child_values.notna()
        & ~child_values.astype(str).isin(parent_values)
    )

    orphan_count = int(orphan_mask.sum())

    add_result(
        check_type="外键检查",
        table_name=child_table_name,
        field_name=child_column,
        checked_rows=len(child_df),
        issue_rows=orphan_count,
        description=(
            f"{child_table_name}.{child_column} "
            f"应存在于 "
            f"{parent_table_name}.{parent_column}"
        ),
    )


# ============================================================
# 7. 执行检查
# ============================================================

def main():
    print("=" * 120)
    print("Olist 主键唯一性与外键完整性检查")
    print("=" * 120)

    tables = load_tables()

    customers = tables["customers"]
    orders = tables["orders"]
    order_items = tables["order_items"]
    payments = tables["payments"]
    reviews = tables["reviews"]
    products = tables["products"]
    sellers = tables["sellers"]
    translation = tables["category_translation"]

    print("\n一、主键和复合主键检查")
    print("-" * 120)

    check_primary_key(
        "customers",
        customers,
        ["customer_id"],
    )

    check_primary_key(
        "orders",
        orders,
        ["order_id"],
    )

    check_primary_key(
        "order_items",
        order_items,
        ["order_id", "order_item_id"],
    )

    check_primary_key(
        "payments",
        payments,
        ["order_id", "payment_sequential"],
    )

    check_primary_key(
        "products",
        products,
        ["product_id"],
    )

    check_primary_key(
        "sellers",
        sellers,
        ["seller_id"],
    )

    check_primary_key(
        "category_translation",
        translation,
        ["product_category_name"],
    )

    # 评价表先检查review_id，但暂时不直接把它确定为最终数据库主键
    check_primary_key(
        "reviews",
        reviews,
        ["review_id"],
    )

    print("\n二、外键关系检查")
    print("-" * 120)

    check_foreign_key(
        child_table_name="orders",
        child_df=orders,
        child_column="customer_id",
        parent_table_name="customers",
        parent_df=customers,
        parent_column="customer_id",
    )

    check_foreign_key(
        child_table_name="order_items",
        child_df=order_items,
        child_column="order_id",
        parent_table_name="orders",
        parent_df=orders,
        parent_column="order_id",
    )

    check_foreign_key(
        child_table_name="order_items",
        child_df=order_items,
        child_column="product_id",
        parent_table_name="products",
        parent_df=products,
        parent_column="product_id",
    )

    check_foreign_key(
        child_table_name="order_items",
        child_df=order_items,
        child_column="seller_id",
        parent_table_name="sellers",
        parent_df=sellers,
        parent_column="seller_id",
    )

    check_foreign_key(
        child_table_name="payments",
        child_df=payments,
        child_column="order_id",
        parent_table_name="orders",
        parent_df=orders,
        parent_column="order_id",
    )

    check_foreign_key(
        child_table_name="reviews",
        child_df=reviews,
        child_column="order_id",
        parent_table_name="orders",
        parent_df=orders,
        parent_column="order_id",
    )

    check_foreign_key(
        child_table_name="products",
        child_df=products,
        child_column="product_category_name",
        parent_table_name="category_translation",
        parent_df=translation,
        parent_column="product_category_name",
    )

    # ========================================================
    # 8. 保存结果
    # ========================================================

    result_df = pd.DataFrame(results)

    output_file = OUTPUT_DIR / "key_relation_check.csv"

    result_df.to_csv(
        output_file,
        index=False,
        encoding="utf-8-sig",
    )

    abnormal_count = int(
        (result_df["issue_rows"] > 0).sum()
    )

    print("\n" + "=" * 120)
    print("检查完成")
    print("=" * 120)
    print(f"检查项目数量：{len(result_df)}")
    print(f"存在异常的检查项目：{abnormal_count}")
    print(f"结果文件：{output_file}")


if __name__ == "__main__":
    main()