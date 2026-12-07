from pathlib import Path

import pandas as pd


# ============================================================
# 1. 项目路径
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

RAW_DIR = PROJECT_ROOT / "data" / "raw"
OUTPUT_DIR = (
    PROJECT_ROOT
    / "data"
    / "profile"
    / "product_analysis"
)

OUTPUT_DIR.mkdir(
    parents=True,
    exist_ok=True,
)


# ============================================================
# 2. 读取数据
# ============================================================

products = pd.read_csv(
    RAW_DIR / "olist_products_dataset.csv",
    low_memory=False,
)

order_items = pd.read_csv(
    RAW_DIR / "olist_order_items_dataset.csv",
    low_memory=False,
)


order_items["price"] = pd.to_numeric(
    order_items["price"],
    errors="coerce",
)

order_items["freight_value"] = pd.to_numeric(
    order_items["freight_value"],
    errors="coerce",
)


# ============================================================
# 3. 汇总商品交易情况
# ============================================================

product_usage = (
    order_items
    .groupby(
        "product_id",
        as_index=False,
    )
    .agg(
        order_item_count=(
            "order_item_id",
            "size",
        ),
        order_count=(
            "order_id",
            "nunique",
        ),
        seller_count=(
            "seller_id",
            "nunique",
        ),
        price_sum=(
            "price",
            "sum",
        ),
        freight_sum=(
            "freight_value",
            "sum",
        ),
    )
)

product_usage[
    "price_and_freight_sum"
] = (
    product_usage["price_sum"]
    + product_usage["freight_sum"]
)


product_detail = products.merge(
    product_usage,
    on="product_id",
    how="left",
    validate="one_to_one",
)


USAGE_COLUMNS = [
    "order_item_count",
    "order_count",
    "seller_count",
    "price_sum",
    "freight_sum",
    "price_and_freight_sum",
]

product_detail[
    USAGE_COLUMNS
] = product_detail[
    USAGE_COLUMNS
].fillna(0)


# ============================================================
# 4. 定义异常条件
# ============================================================

DESCRIPTION_COLUMNS = [
    "product_category_name",
    "product_name_lenght",
    "product_description_lenght",
    "product_photos_qty",
]

PHYSICAL_COLUMNS = [
    "product_weight_g",
    "product_length_cm",
    "product_height_cm",
    "product_width_cm",
]


description_all_missing_mask = (
    products[
        DESCRIPTION_COLUMNS
    ]
    .isna()
    .all(axis=1)
)


physical_any_missing_mask = (
    products[
        PHYSICAL_COLUMNS
    ]
    .isna()
    .any(axis=1)
)


physical_all_missing_mask = (
    products[
        PHYSICAL_COLUMNS
    ]
    .isna()
    .all(axis=1)
)


weight_zero_mask = (
    pd.to_numeric(
        products["product_weight_g"],
        errors="coerce",
    )
    .eq(0)
)


# ============================================================
# 5. 生成异常明细
# ============================================================

physical_missing_products = (
    product_detail.loc[
        physical_any_missing_mask
    ]
    .copy()
)


def get_missing_columns(row):
    missing_columns = []

    for column_name in (
        DESCRIPTION_COLUMNS
        + PHYSICAL_COLUMNS
    ):
        if pd.isna(
            row[column_name]
        ):
            missing_columns.append(
                column_name
            )

    return ", ".join(
        missing_columns
    )


physical_missing_products[
    "missing_columns"
] = (
    physical_missing_products
    .apply(
        get_missing_columns,
        axis=1,
    )
)


physical_missing_products[
    "description_all_missing"
] = (
    description_all_missing_mask.loc[
        physical_missing_products.index
    ]
    .values
)


physical_missing_products[
    "physical_all_missing"
] = (
    physical_all_missing_mask.loc[
        physical_missing_products.index
    ]
    .values
)


physical_missing_products[
    "has_sales"
] = (
    physical_missing_products[
        "order_item_count"
    ]
    > 0
)


# ============================================================
# 6. 输出结果
# ============================================================

print("=" * 115)
print("Olist 商品异常重合关系检查")
print("=" * 115)


print("\n一、异常重合统计")
print("-" * 115)

print(
    "描述信息全部缺失商品数："
    f"{int(description_all_missing_mask.sum()):,}"
)

print(
    "重量或尺寸存在空值商品数："
    f"{int(physical_any_missing_mask.sum()):,}"
)

print(
    "重量和全部尺寸均为空的商品数："
    f"{int(physical_all_missing_mask.sum()):,}"
)

print(
    "描述信息全部缺失且重量或尺寸也缺失的商品数："
    f"{int((description_all_missing_mask & physical_any_missing_mask).sum()):,}"
)

print(
    "描述信息全部缺失且重量为0的商品数："
    f"{int((description_all_missing_mask & weight_zero_mask).sum()):,}"
)


print("\n二、重量或尺寸存在空值的商品明细")
print("-" * 115)

DISPLAY_COLUMNS = [
    "product_id",
    "product_category_name",
    "product_name_lenght",
    "product_description_lenght",
    "product_photos_qty",
    "product_weight_g",
    "product_length_cm",
    "product_height_cm",
    "product_width_cm",
    "missing_columns",
    "description_all_missing",
    "physical_all_missing",
    "order_item_count",
    "order_count",
    "price_and_freight_sum",
    "has_sales",
]

print(
    physical_missing_products[
        DISPLAY_COLUMNS
    ].to_string(
        index=False,
    )
)


print("\n三、重量为0商品汇总")
print("-" * 115)

zero_weight_products = (
    product_detail.loc[
        weight_zero_mask
    ]
    .copy()
)

print(
    "重量为0商品数："
    f"{len(zero_weight_products):,}"
)

print(
    "重量为0商品涉及订单明细数："
    f"{int(zero_weight_products['order_item_count'].sum()):,}"
)

print(
    "重量为0商品成交价加运费合计："
    f"{zero_weight_products['price_and_freight_sum'].sum():,.2f}"
)


# ============================================================
# 7. 保存结果
# ============================================================

physical_missing_products.to_csv(
    OUTPUT_DIR
    / "products_physical_missing_overlap_detail.csv",
    index=False,
    encoding="utf-8-sig",
)

zero_weight_products.to_csv(
    OUTPUT_DIR
    / "products_zero_weight_detail.csv",
    index=False,
    encoding="utf-8-sig",
)


print("\n" + "=" * 115)
print("检查完成")
print("=" * 115)

print(
    "结果目录："
    f"{OUTPUT_DIR}"
)