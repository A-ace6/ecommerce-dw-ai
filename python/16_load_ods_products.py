from datetime import datetime
from pathlib import Path

import pandas as pd
import pyodbc


# ============================================================
# 1. 项目及数据库配置
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

CSV_FILE = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "olist_products_dataset.csv"
)

SERVER_NAME = r"localhost"
DATABASE_NAME = "olist_dw"

TARGET_TABLE = "ods.olist_products"

BATCH_SIZE = 5000


# ============================================================
# 2. CSV字段配置
# ============================================================

CSV_COLUMNS = [
    "product_id",
    "product_category_name",
    "product_name_lenght",
    "product_description_lenght",
    "product_photos_qty",
    "product_weight_g",
    "product_length_cm",
    "product_height_cm",
    "product_width_cm",
]


STRING_COLUMNS = [
    "product_id",
    "product_category_name",
]


INTEGER_COLUMNS = [
    "product_name_lenght",
    "product_description_lenght",
    "product_photos_qty",
    "product_weight_g",
    "product_length_cm",
    "product_height_cm",
    "product_width_cm",
]


# ============================================================
# 3. 辅助函数
# ============================================================

def select_odbc_driver():
    installed_drivers = pyodbc.drivers()

    preferred_drivers = [
        "ODBC Driver 18 for SQL Server",
        "ODBC Driver 17 for SQL Server",
    ]

    for driver_name in preferred_drivers:
        if driver_name in installed_drivers:
            return driver_name

    raise RuntimeError(
        "未找到ODBC Driver 18或17 for SQL Server。"
    )


def build_connection_string(driver_name):
    return (
        f"DRIVER={{{driver_name}}};"
        f"SERVER={SERVER_NAME};"
        f"DATABASE={DATABASE_NAME};"
        "Trusted_Connection=yes;"
        "Encrypt=yes;"
        "TrustServerCertificate=yes;"
    )


def convert_sql_value(value):
    """
    将pandas中的值转换为SQL Server可识别的Python值。
    """

    if pd.isna(value):
        return None

    # numpy整数、浮点数转换为普通Python整数
    if isinstance(value, (int, float)):
        return int(value)

    return str(value)


# ============================================================
# 4. 读取并校验商品CSV
# ============================================================

def read_and_validate_csv():
    print("\n一、读取商品CSV")
    print("-" * 90)

    if not CSV_FILE.exists():
        raise FileNotFoundError(
            f"CSV文件不存在：{CSV_FILE}"
        )

    dataframe = pd.read_csv(
        CSV_FILE,
        dtype={
            "product_id": "string",
            "product_category_name": "string",
        },
        low_memory=False,
    )

    print(f"文件路径：{CSV_FILE}")
    print(f"读取行数：{len(dataframe):,}")
    print(f"字段数量：{len(dataframe.columns)}")

    actual_columns = list(dataframe.columns)

    if actual_columns != CSV_COLUMNS:
        raise ValueError(
            "CSV字段或字段顺序与预期不一致。\n"
            f"预期：{CSV_COLUMNS}\n"
            f"实际：{actual_columns}"
        )

    # --------------------------------------------------------
    # 商品主键检查
    # --------------------------------------------------------

    product_id_null_count = int(
        dataframe["product_id"].isna().sum()
    )

    if product_id_null_count > 0:
        raise ValueError(
            f"product_id存在{product_id_null_count:,}条空值。"
        )

    duplicate_product_rows = int(
        dataframe.duplicated(
            subset=["product_id"],
            keep=False,
        ).sum()
    )

    if duplicate_product_rows > 0:
        raise ValueError(
            "product_id存在重复，"
            f"涉及行数：{duplicate_product_rows:,}"
        )

    invalid_product_id_length = int(
        dataframe["product_id"]
        .str.len()
        .ne(32)
        .sum()
    )

    if invalid_product_id_length > 0:
        raise ValueError(
            "product_id存在"
            f"{invalid_product_id_length:,}条长度不是32的记录。"
        )

    # --------------------------------------------------------
    # 商品品类长度检查
    # --------------------------------------------------------

    category_non_null = (
        dataframe["product_category_name"]
        .dropna()
    )

    category_max_length = int(
        category_non_null.str.len().max()
    )

    if category_max_length > 100:
        raise ValueError(
            "product_category_name最大长度超过VARCHAR(100)。"
        )

    # --------------------------------------------------------
    # 数值字段转换和整数检查
    # --------------------------------------------------------

    for column_name in INTEGER_COLUMNS:
        original_non_null_count = int(
            dataframe[column_name].notna().sum()
        )

        numeric_values = pd.to_numeric(
            dataframe[column_name],
            errors="coerce",
        )

        converted_non_null_count = int(
            numeric_values.notna().sum()
        )

        parse_failure_count = (
            original_non_null_count
            - converted_non_null_count
        )

        if parse_failure_count > 0:
            raise ValueError(
                f"{column_name}存在"
                f"{parse_failure_count:,}条无法转换为数值的记录。"
            )

        non_integer_mask = (
            numeric_values.notna()
            & (
                numeric_values % 1 != 0
            )
        )

        non_integer_count = int(
            non_integer_mask.sum()
        )

        if non_integer_count > 0:
            raise ValueError(
                f"{column_name}存在"
                f"{non_integer_count:,}条非整数记录。"
            )

        dataframe[column_name] = numeric_values

    # --------------------------------------------------------
    # SQL Server字段范围检查
    # --------------------------------------------------------

    smallint_columns = [
        "product_name_lenght",
        "product_description_lenght",
        "product_length_cm",
        "product_height_cm",
        "product_width_cm",
    ]

    for column_name in smallint_columns:
        values = dataframe[column_name].dropna()

        invalid_mask = (
            (values < -32768)
            | (values > 32767)
        )

        if int(invalid_mask.sum()) > 0:
            raise ValueError(
                f"{column_name}存在超出SMALLINT范围的数据。"
            )

    photos_values = (
        dataframe["product_photos_qty"]
        .dropna()
    )

    invalid_photo_mask = (
        (photos_values < 0)
        | (photos_values > 255)
    )

    if int(invalid_photo_mask.sum()) > 0:
        raise ValueError(
            "product_photos_qty存在超出TINYINT范围的数据。"
        )

    # --------------------------------------------------------
    # 统计已知数据质量问题
    # --------------------------------------------------------

    category_null_count = int(
        dataframe["product_category_name"]
        .isna()
        .sum()
    )

    description_all_null_count = int(
        dataframe[
            [
                "product_category_name",
                "product_name_lenght",
                "product_description_lenght",
                "product_photos_qty",
            ]
        ]
        .isna()
        .all(axis=1)
        .sum()
    )

    physical_null_count = int(
        dataframe[
            [
                "product_weight_g",
                "product_length_cm",
                "product_height_cm",
                "product_width_cm",
            ]
        ]
        .isna()
        .any(axis=1)
        .sum()
    )

    zero_weight_count = int(
        dataframe["product_weight_g"]
        .eq(0)
        .sum()
    )

    print("字段结构检查：通过")
    print("product_id非空检查：通过")
    print("product_id唯一性检查：通过")
    print("product_id长度检查：通过")
    print("数值字段解析检查：通过")
    print("SQL Server字段范围检查：通过")

    print(
        "商品品类空值数："
        f"{category_null_count:,}"
    )

    print(
        "描述类字段全部为空的商品数："
        f"{description_all_null_count:,}"
    )

    print(
        "重量或尺寸存在空值的商品数："
        f"{physical_null_count:,}"
    )

    print(
        "商品重量为0的记录数："
        f"{zero_weight_count:,}"
    )

    print(
        "说明：以上空值和重量0均保留原样进入ODS。"
    )

    return dataframe


# ============================================================
# 5. 加载SQL Server
# ============================================================

def load_to_sqlserver(dataframe):
    print("\n二、连接SQL Server")
    print("-" * 90)

    selected_driver = select_odbc_driver()

    connection_string = build_connection_string(
        selected_driver
    )

    print(f"ODBC驱动：{selected_driver}")
    print(f"服务器：{SERVER_NAME}")
    print(f"数据库：{DATABASE_NAME}")
    print(f"目标表：{TARGET_TABLE}")

    connection = pyodbc.connect(
        connection_string,
        autocommit=False,
        timeout=15,
    )

    try:
        cursor = connection.cursor()
        cursor.execute("SET XACT_ABORT ON;")

        # ----------------------------------------------------
        # 检查目标表
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT
                CASE
                    WHEN OBJECT_ID(
                        N'ods.olist_products',
                        N'U'
                    ) IS NOT NULL
                    THEN 1
                    ELSE 0
                END;
            """
        )

        table_exists = int(
            cursor.fetchone()[0]
        )

        if table_exists != 1:
            raise RuntimeError(
                "目标表ods.olist_products不存在。"
            )

        cursor.execute(
            """
            SELECT COUNT_BIG(*)
            FROM ods.olist_products;
            """
        )

        current_row_count = int(
            cursor.fetchone()[0]
        )

        print(
            "目标表当前行数："
            f"{current_row_count:,}"
        )

        if current_row_count > 0:
            print("\n目标表已经存在数据。")
            print("为避免重复加载，本次程序停止。")
            print("请不要自行清空目标表。")
            connection.rollback()
            return

        # ----------------------------------------------------
        # 准备INSERT语句
        # ----------------------------------------------------

        insert_sql = """
        INSERT INTO ods.olist_products
        (
            product_id,
            product_category_name,
            product_name_lenght,
            product_description_lenght,
            product_photos_qty,
            product_weight_g,
            product_length_cm,
            product_height_cm,
            product_width_cm
        )
        VALUES
        (
            ?, ?, ?, ?, ?, ?, ?, ?, ?
        );
        """

        cursor.fast_executemany = True

        total_rows = len(dataframe)
        loaded_rows = 0

        print("\n三、分批写入商品数据")
        print("-" * 90)

        for start_position in range(
            0,
            total_rows,
            BATCH_SIZE,
        ):
            end_position = min(
                start_position + BATCH_SIZE,
                total_rows,
            )

            batch_dataframe = dataframe.iloc[
                start_position:end_position
            ]

            batch_rows = []

            for row in batch_dataframe.itertuples(
                index=False,
                name=None,
            ):
                converted_row = tuple(
                    convert_sql_value(value)
                    for value in row
                )

                batch_rows.append(
                    converted_row
                )

            cursor.executemany(
                insert_sql,
                batch_rows,
            )

            loaded_rows += len(batch_rows)

            print(
                f"已写入：{loaded_rows:>7,}"
                f" / {total_rows:,}"
            )

        # ----------------------------------------------------
        # 提交前核对
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT
                COUNT_BIG(*) AS total_rows,
                COUNT_BIG(DISTINCT product_id)
                    AS distinct_product_ids,
                SUM(
                    CASE
                        WHEN product_category_name IS NULL
                        THEN 1
                        ELSE 0
                    END
                ) AS category_null_count,
                SUM(
                    CASE
                        WHEN product_weight_g = 0
                        THEN 1
                        ELSE 0
                    END
                ) AS zero_weight_count,
                SUM(
                    CASE
                        WHEN product_weight_g IS NULL
                          OR product_length_cm IS NULL
                          OR product_height_cm IS NULL
                          OR product_width_cm IS NULL
                        THEN 1
                        ELSE 0
                    END
                ) AS physical_null_count
            FROM ods.olist_products;
            """
        )

        (
            database_row_count,
            distinct_product_ids,
            category_null_count,
            zero_weight_count,
            physical_null_count,
        ) = cursor.fetchone()

        database_row_count = int(
            database_row_count
        )

        distinct_product_ids = int(
            distinct_product_ids
        )

        category_null_count = int(
            category_null_count
        )

        zero_weight_count = int(
            zero_weight_count
        )

        physical_null_count = int(
            physical_null_count
        )

        print("\n四、提交前数据核对")
        print("-" * 90)

        print(
            f"CSV数据行数：{total_rows:,}"
        )

        print(
            "数据库数据行数："
            f"{database_row_count:,}"
        )

        print(
            "数据库product_id唯一值数："
            f"{distinct_product_ids:,}"
        )

        print(
            "数据库商品品类空值数："
            f"{category_null_count:,}"
        )

        print(
            "数据库重量为0的商品数："
            f"{zero_weight_count:,}"
        )

        print(
            "数据库重量或尺寸存在空值的商品数："
            f"{physical_null_count:,}"
        )

        if database_row_count != total_rows:
            raise RuntimeError(
                "数据库行数与CSV行数不一致，"
                "本次事务将回滚。"
            )

        if distinct_product_ids != total_rows:
            raise RuntimeError(
                "数据库product_id存在重复，"
                "本次事务将回滚。"
            )

        # ----------------------------------------------------
        # 检查品类翻译覆盖情况
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT COUNT_BIG(*)
            FROM ods.olist_products AS products
            LEFT JOIN ods.product_category_translation
                AS translation
                ON products.product_category_name =
                   translation.product_category_name
            WHERE products.product_category_name IS NOT NULL
              AND translation.product_category_name IS NULL;
            """
        )

        unmatched_category_product_count = int(
            cursor.fetchone()[0]
        )

        print(
            "无法匹配英文品类的商品数："
            f"{unmatched_category_product_count:,}"
        )

        if unmatched_category_product_count != 13:
            print(
                "提醒：未匹配品类商品数与前期画像结果13不一致，"
                "请检查数据。"
            )

        # ----------------------------------------------------
        # 提交事务
        # ----------------------------------------------------

        connection.commit()

        print("\n五、事务提交")
        print("-" * 90)
        print("商品数据已成功提交到SQL Server。")

        # ----------------------------------------------------
        # 提交后商品品类统计
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT TOP (10)
                COALESCE(
                    product_category_name,
                    '<NULL>'
                ) AS product_category_name,
                COUNT_BIG(*) AS product_count
            FROM ods.olist_products
            GROUP BY product_category_name
            ORDER BY product_count DESC;
            """
        )

        category_rows = cursor.fetchall()

        print("\n六、商品数量最多的10个品类")
        print("-" * 90)

        for category_name, product_count in category_rows:
            print(
                f"{category_name:<55}"
                f"{int(product_count):>10,}"
            )

        print("\n" + "=" * 90)
        print("ods.olist_products加载完成")
        print("=" * 90)

    except Exception:
        connection.rollback()

        print("\n加载过程中出现异常，事务已回滚。")

        raise

    finally:
        connection.close()


# ============================================================
# 6. 主程序
# ============================================================

def main():
    print("=" * 90)
    print("Olist ODS商品表加载程序")
    print("=" * 90)

    print(
        "开始时间："
        f"{datetime.now():%Y-%m-%d %H:%M:%S}"
    )

    dataframe = read_and_validate_csv()

    load_to_sqlserver(
        dataframe
    )

    print(
        "\n结束时间："
        f"{datetime.now():%Y-%m-%d %H:%M:%S}"
    )


if __name__ == "__main__":
    main()