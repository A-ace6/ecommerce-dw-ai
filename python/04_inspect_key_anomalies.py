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
# 2. 读取相关数据
# ============================================================

reviews = pd.read_csv(
    RAW_DIR / "olist_order_reviews_dataset.csv",
    low_memory=False,
)

products = pd.read_csv(
    RAW_DIR / "olist_products_dataset.csv",
    low_memory=False,
)

translation = pd.read_csv(
    RAW_DIR / "product_category_name_translation.csv",
    low_memory=False,
)


print("=" * 80)
print("Olist 异常主键与未映射品类检查")
print("=" * 80)


# ============================================================
# 3. 检查评价表review_id重复情况
# ============================================================

duplicate_review_rows = reviews[
    reviews.duplicated(
        subset=["review_id"],
        keep=False,
    )
].copy()

duplicate_review_rows = duplicate_review_rows.sort_values(
    by=["review_id", "order_id"],
)

duplicate_review_summary = (
    duplicate_review_rows
    .groupby("review_id", as_index=False)
    .agg(
        row_count=("review_id", "size"),
        distinct_order_count=("order_id", "nunique"),
        distinct_score_count=("review_score", "nunique"),
        first_order_id=("order_id", "first"),
        first_review_score=("review_score", "first"),
    )
)

# review_id + order_id复合键检查
composite_duplicate_mask = reviews.duplicated(
    subset=["review_id", "order_id"],
    keep=False,
)

composite_duplicate_rows = reviews[
    composite_duplicate_mask
].copy()

# 完全重复行检查
exact_duplicate_mask = reviews.duplicated(
    keep=False,
)

exact_duplicate_rows = reviews[
    exact_duplicate_mask
].copy()

# 单个订单是否存在多条评价记录
order_review_counts = (
    reviews
    .groupby("order_id", as_index=False)
    .agg(
        review_row_count=("review_id", "size"),
        distinct_review_id_count=("review_id", "nunique"),
    )
)

multi_review_orders = order_review_counts[
    order_review_counts["review_row_count"] > 1
].copy()


# ============================================================
# 4. 检查商品品类翻译缺失
# ============================================================

translation_categories = set(
    translation["product_category_name"]
    .dropna()
    .astype(str)
)

product_category_series = products[
    "product_category_name"
].astype("string")

unmatched_category_mask = (
    product_category_series.notna()
    & ~product_category_series.astype(str).isin(
        translation_categories
    )
)

unmatched_products = products[
    unmatched_category_mask
].copy()

if len(unmatched_products) > 0:
    unmatched_category_summary = (
        unmatched_products
        .groupby(
            "product_category_name",
            as_index=False,
        )
        .agg(
            product_count=("product_id", "size"),
            sample_product_id=("product_id", "first"),
        )
        .sort_values(
            by="product_count",
            ascending=False,
        )
    )
else:
    unmatched_category_summary = pd.DataFrame(
        columns=[
            "product_category_name",
            "product_count",
            "sample_product_id",
        ]
    )


# ============================================================
# 5. 保存详细结果
# ============================================================

duplicate_review_rows.to_csv(
    OUTPUT_DIR / "duplicate_review_id_detail.csv",
    index=False,
    encoding="utf-8-sig",
)

duplicate_review_summary.to_csv(
    OUTPUT_DIR / "duplicate_review_id_summary.csv",
    index=False,
    encoding="utf-8-sig",
)

composite_duplicate_rows.to_csv(
    OUTPUT_DIR / "duplicate_review_composite_key.csv",
    index=False,
    encoding="utf-8-sig",
)

multi_review_orders.to_csv(
    OUTPUT_DIR / "multi_review_orders.csv",
    index=False,
    encoding="utf-8-sig",
)

unmatched_products.to_csv(
    OUTPUT_DIR / "unmatched_category_products.csv",
    index=False,
    encoding="utf-8-sig",
)

unmatched_category_summary.to_csv(
    OUTPUT_DIR / "unmatched_category_summary.csv",
    index=False,
    encoding="utf-8-sig",
)


# ============================================================
# 6. 输出检查结果
# ============================================================

print("\n一、评价表review_id检查")
print("-" * 80)

print(f"评价表总行数：{len(reviews):,}")
print(
    "review_id唯一值数量："
    f"{reviews['review_id'].nunique(dropna=True):,}"
)
print(
    "重复review_id组数："
    f"{len(duplicate_review_summary):,}"
)
print(
    "涉及重复review_id的行数："
    f"{len(duplicate_review_rows):,}"
)
print(
    "由重复review_id产生的额外行数："
    f"{len(reviews) - reviews['review_id'].nunique(dropna=True):,}"
)
print(
    "完全重复行数："
    f"{len(exact_duplicate_rows):,}"
)
print(
    "review_id + order_id复合键重复行数："
    f"{len(composite_duplicate_rows):,}"
)
print(
    "存在多条评价记录的订单数："
    f"{len(multi_review_orders):,}"
)


print("\n二、商品品类翻译检查")
print("-" * 80)

print(
    "没有英文翻译的商品行数："
    f"{len(unmatched_products):,}"
)
print(
    "没有英文翻译的不同品类数："
    f"{len(unmatched_category_summary):,}"
)

if len(unmatched_category_summary) > 0:
    print("\n未映射品类明细：")
    print(
        unmatched_category_summary[
            [
                "product_category_name",
                "product_count",
            ]
        ].to_string(index=False)
    )


print("\n" + "=" * 80)
print("异常定位完成")
print("=" * 80)
print(f"结果目录：{OUTPUT_DIR}")