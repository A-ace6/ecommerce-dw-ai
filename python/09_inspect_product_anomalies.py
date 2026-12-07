from pathlib import Path

import pandas as pd


# ============================================================
# 1. 项目路径
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROFILE_DIR = PROJECT_ROOT / "data" / "profile"
OUTPUT_DIR = PROFILE_DIR / "product_analysis"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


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

translation = pd.read_csv(
    RAW_DIR / "product_category_name_translation.csv",
    low_memory=False,
)


print("=" * 110)
print("Olist 商品属性异常详细检查")
print("=" * 110)


# ============================================================
# 3. 商品销售使用情况
# ============================================================

order_items["price"] = pd.to_numeric(
    order_items["price"],
    errors="coerce",
)

order_items["freight_value"] = pd.to_numeric(
    order_items["freight_value"],
    errors="coerce",
)

product_usage = (
    order_items
    .groupby(
        "product_id",
        as_index=False,
    )
    .agg(
        order_item_count=("order_item_id", "size"),
        order_count=("order_id", "nunique"),
        seller_count=("seller_id", "nunique"),
        item_price_sum=("price", "sum"),
        freight_sum=("freight_value", "sum"),
    )
)

product_usage["item_and_freight_sum"] = (
    product_usage["item_price_sum"]
    + product_usage["freight_sum"]
)


products_with_usage = products.merge(
    product_usage,
    on="product_id",
    how="left",
    validate="one_to_one",
)

products_with_usage[
    [
        "order_item_count",
        "order_count",
        "seller_count",
        "item_price_sum",
        "freight_sum",
        "item_and_freight_sum",
    ]
] = products_with_usage[
    [
        "order_item_count",
        "order_count",
        "seller_count",
        "item_price_sum",
        "freight_sum",
        "item_and_freight_sum",
    ]
].fillna(0)


# ============================================================
# 4. 商品描述信息缺失
# ============================================================

DESCRIPTION_COLUMNS = [
    "product_category_name",
    "product_name_lenght",
    "product_description_lenght",
    "product_photos_qty",
]

all_description_missing_mask = (
    products[DESCRIPTION_COLUMNS]
    .isna()
    .all(axis=1)
)

any_description_missing_mask = (
    products[DESCRIPTION_COLUMNS]
    .isna()
    .any(axis=1)
)

partial_description_missing_mask = (
    any_description_missing_mask
    & ~all_description_missing_mask
)

all_description_missing_products = (
    products_with_usage.loc[
        all_description_missing_mask
    ]
    .copy()
)

partial_description_missing_products = (
    products_with_usage.loc[
        partial_description_missing_mask
    ]
    .copy()
)


# ============================================================
# 5. 重量和尺寸检查
# ============================================================

PHYSICAL_COLUMNS = [
    "product_weight_g",
    "product_length_cm",
    "product_height_cm",
    "product_width_cm",
]

numeric_summary_rows = []

physical_missing_mask = pd.Series(
    False,
    index=products.index,
)

physical_nonpositive_mask = pd.Series(
    False,
    index=products.index,
)


for column_name in PHYSICAL_COLUMNS:
    values = pd.to_numeric(
        products[column_name],
        errors="coerce",
    )

    null_mask = values.isna()
    zero_mask = values.eq(0)
    negative_mask = values.lt(0)
    nonpositive_mask = values.notna() & values.le(0)

    physical_missing_mask |= null_mask
    physical_nonpositive_mask |= nonpositive_mask

    positive_values = values[
        values > 0
    ]

    numeric_summary_rows.append(
        {
            "field_name": column_name,
            "null_count": int(null_mask.sum()),
            "zero_count": int(zero_mask.sum()),
            "negative_count": int(negative_mask.sum()),
            "nonpositive_count": int(
                nonpositive_mask.sum()
            ),
            "minimum_positive_value": (
                positive_values.min()
                if len(positive_values) > 0
                else ""
            ),
            "maximum_value": values.max(),
            "average_value": values.mean(),
        }
    )


numeric_summary = pd.DataFrame(
    numeric_summary_rows
)

physical_missing_products = (
    products_with_usage.loc[
        physical_missing_mask
    ]
    .copy()
)

physical_nonpositive_products = (
    products_with_usage.loc[
        physical_nonpositive_mask
    ]
    .copy()
)


# ============================================================
# 6. 未映射英文品类
# ============================================================

translated_categories = set(
    translation[
        "product_category_name"
    ]
    .dropna()
    .astype(str)
)

category_values = products[
    "product_category_name"
].astype("string")

unmapped_category_mask = (
    category_values.notna()
    & ~category_values.astype(str).isin(
        translated_categories
    )
)

unmapped_category_products = (
    products_with_usage.loc[
        unmapped_category_mask
    ]
    .copy()
)

unmapped_category_summary = (
    unmapped_category_products
    .groupby(
        "product_category_name",
        as_index=False,
    )
    .agg(
        product_count=("product_id", "size"),
        sold_product_count=(
            "order_item_count",
            lambda values: int(
                (values > 0).sum()
            ),
        ),
        order_item_count=(
            "order_item_count",
            "sum",
        ),
        order_count=(
            "order_count",
            "sum",
        ),
        item_and_freight_sum=(
            "item_and_freight_sum",
            "sum",
        ),
    )
    .sort_values(
        "product_count",
        ascending=False,
    )
)


# ============================================================
# 7. 输出分析结果
# ============================================================

print("\n一、商品描述信息缺失情况")
print("-" * 110)

print(f"商品总数：{len(products):,}")
print(
    "四个描述字段全部缺失的商品数："
    f"{len(all_description_missing_products):,}"
)
print(
    "仅部分描述字段缺失的商品数："
    f"{len(partial_description_missing_products):,}"
)

print(
    "描述字段全部缺失但产生过订单的商品数："
    f"{int((all_description_missing_products['order_item_count'] > 0).sum()):,}"
)

print(
    "描述字段全部缺失商品涉及的订单明细数："
    f"{int(all_description_missing_products['order_item_count'].sum()):,}"
)

print(
    "描述字段全部缺失商品涉及的成交价加运费："
    f"{all_description_missing_products['item_and_freight_sum'].sum():,.2f}"
)


print("\n二、重量和尺寸字段检查")
print("-" * 110)

print(
    numeric_summary.to_string(
        index=False,
    )
)

print(
    "\n存在重量或尺寸空值的商品数："
    f"{len(physical_missing_products):,}"
)

print(
    "存在重量或尺寸非正值的商品数："
    f"{len(physical_nonpositive_products):,}"
)


if len(physical_nonpositive_products) > 0:
    print("\n重量或尺寸非正值商品明细：")

    print(
        physical_nonpositive_products[
            [
                "product_id",
                "product_category_name",
                "product_weight_g",
                "product_length_cm",
                "product_height_cm",
                "product_width_cm",
                "order_item_count",
                "order_count",
                "item_and_freight_sum",
            ]
        ].to_string(
            index=False,
        )
    )


print("\n三、英文品类映射缺失")
print("-" * 110)

print(
    "未映射英文品类的商品数："
    f"{len(unmapped_category_products):,}"
)

print(
    "未映射英文品类数量："
    f"{len(unmapped_category_summary):,}"
)

if len(unmapped_category_summary) > 0:
    print(
        unmapped_category_summary.to_string(
            index=False,
        )
    )


# ============================================================
# 8. 保存分析结果
# ============================================================

numeric_summary.to_csv(
    OUTPUT_DIR / "product_numeric_quality_summary.csv",
    index=False,
    encoding="utf-8-sig",
)

all_description_missing_products.to_csv(
    OUTPUT_DIR / "products_all_description_missing.csv",
    index=False,
    encoding="utf-8-sig",
)

partial_description_missing_products.to_csv(
    OUTPUT_DIR / "products_partial_description_missing.csv",
    index=False,
    encoding="utf-8-sig",
)

physical_missing_products.to_csv(
    OUTPUT_DIR / "products_physical_value_missing.csv",
    index=False,
    encoding="utf-8-sig",
)

physical_nonpositive_products.to_csv(
    OUTPUT_DIR / "products_physical_value_nonpositive.csv",
    index=False,
    encoding="utf-8-sig",
)

unmapped_category_products.to_csv(
    OUTPUT_DIR / "products_unmapped_category_detail.csv",
    index=False,
    encoding="utf-8-sig",
)

unmapped_category_summary.to_csv(
    OUTPUT_DIR / "products_unmapped_category_summary.csv",
    index=False,
    encoding="utf-8-sig",
)


print("\n" + "=" * 110)
print("商品属性异常检查完成")
print("=" * 110)
print(f"结果目录：{OUTPUT_DIR}")