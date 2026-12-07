from datetime import datetime
from pathlib import Path

import pandas as pd
import pyodbc


# ============================================================
# 1. 项目与数据库配置
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

CSV_FILE = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "product_category_name_translation.csv"
)

SERVER_NAME = r"localhost"
DATABASE_NAME = "olist_dw"

TARGET_TABLE = "ods.product_category_translation"


# ============================================================
# 2. CSV字段配置
# ============================================================

CSV_COLUMNS = [
    "product_category_name",
    "product_category_name_english",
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


# ============================================================
# 4. 读取并校验CSV
# ============================================================

def read_and_validate_csv():
    print("\n一、读取商品品类翻译CSV")
    print("-" * 80)

    if not CSV_FILE.exists():
        raise FileNotFoundError(
            f"CSV文件不存在：{CSV_FILE}"
        )

    dataframe = pd.read_csv(
        CSV_FILE,
        dtype="string",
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

    # 去除字段首尾空格，但不改变原始词语内容
    for column_name in CSV_COLUMNS:
        dataframe[column_name] = (
            dataframe[column_name]
            .str.strip()
        )

    # 空值检查
    null_summary = (
        dataframe[CSV_COLUMNS]
        .isna()
        .sum()
    )

    if int(null_summary.sum()) > 0:
        raise ValueError(
            "品类翻译表存在空值：\n"
            f"{null_summary}"
        )

    # 空字符串检查
    empty_mask = (
        dataframe[CSV_COLUMNS]
        .eq("")
        .any(axis=1)
    )

    empty_count = int(empty_mask.sum())

    if empty_count > 0:
        raise ValueError(
            f"存在{empty_count:,}条空字符串记录。"
        )

    # 主键唯一性检查
    duplicate_mask = dataframe.duplicated(
        subset=["product_category_name"],
        keep=False,
    )

    duplicate_count = int(
        duplicate_mask.sum()
    )

    if duplicate_count > 0:
        duplicate_values = (
            dataframe.loc[
                duplicate_mask,
                "product_category_name",
            ]
            .drop_duplicates()
            .tolist()
        )

        raise ValueError(
            "product_category_name存在重复。\n"
            f"涉及行数：{duplicate_count:,}\n"
            f"重复品类：{duplicate_values}"
        )

    # 长度检查
    portuguese_max_length = int(
        dataframe[
            "product_category_name"
        ]
        .str.len()
        .max()
    )

    english_max_length = int(
        dataframe[
            "product_category_name_english"
        ]
        .str.len()
        .max()
    )

    if portuguese_max_length > 100:
        raise ValueError(
            "product_category_name长度超过VARCHAR(100)。"
        )

    if english_max_length > 100:
        raise ValueError(
            "product_category_name_english长度超过VARCHAR(100)。"
        )

    print("字段结构检查：通过")
    print("字段空值检查：通过")
    print("空字符串检查：通过")
    print("主键唯一性检查：通过")
    print(
        "葡萄牙语品类最大长度："
        f"{portuguese_max_length}"
    )
    print(
        "英文品类最大长度："
        f"{english_max_length}"
    )

    return dataframe


# ============================================================
# 5. 加载SQL Server
# ============================================================

def load_to_sqlserver(dataframe):
    print("\n二、连接SQL Server")
    print("-" * 80)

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
                        N'ods.product_category_translation',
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
                "目标表ods.product_category_translation不存在。"
            )

        cursor.execute(
            """
            SELECT COUNT_BIG(*)
            FROM ods.product_category_translation;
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
        # 插入数据
        # ----------------------------------------------------

        insert_sql = """
        INSERT INTO ods.product_category_translation
        (
            product_category_name,
            product_category_name_english
        )
        VALUES
        (
            ?, ?
        );
        """

        insert_rows = [
            tuple(row)
            for row in dataframe.itertuples(
                index=False,
                name=None,
            )
        ]

        cursor.fast_executemany = True

        print("\n三、写入商品品类翻译数据")
        print("-" * 80)

        cursor.executemany(
            insert_sql,
            insert_rows,
        )

        print(
            f"已写入：{len(insert_rows):,}"
            f" / {len(dataframe):,}"
        )

        # ----------------------------------------------------
        # 提交前核对
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT
                COUNT_BIG(*) AS total_rows,
                COUNT_BIG(
                    DISTINCT product_category_name
                ) AS distinct_category_count,
                COUNT_BIG(
                    DISTINCT product_category_name_english
                ) AS distinct_english_category_count
            FROM ods.product_category_translation;
            """
        )

        (
            database_row_count,
            distinct_category_count,
            distinct_english_category_count,
        ) = cursor.fetchone()

        database_row_count = int(
            database_row_count
        )

        distinct_category_count = int(
            distinct_category_count
        )

        distinct_english_category_count = int(
            distinct_english_category_count
        )

        print("\n四、提交前数据核对")
        print("-" * 80)
        print(
            f"CSV数据行数：{len(dataframe):,}"
        )
        print(
            "数据库数据行数："
            f"{database_row_count:,}"
        )
        print(
            "葡萄牙语品类唯一值数："
            f"{distinct_category_count:,}"
        )
        print(
            "英文品类唯一值数："
            f"{distinct_english_category_count:,}"
        )

        if database_row_count != len(dataframe):
            raise RuntimeError(
                "数据库行数与CSV行数不一致，"
                "本次事务将回滚。"
            )

        if distinct_category_count != len(dataframe):
            raise RuntimeError(
                "数据库中的葡萄牙语品类存在重复，"
                "本次事务将回滚。"
            )

        connection.commit()

        print("\n五、事务提交")
        print("-" * 80)
        print("商品品类翻译数据已成功提交到SQL Server。")

        # ----------------------------------------------------
        # 提交后查看样例
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT TOP (10)
                product_category_name,
                product_category_name_english
            FROM ods.product_category_translation
            ORDER BY product_category_name;
            """
        )

        sample_rows = cursor.fetchall()

        print("\n六、品类翻译样例")
        print("-" * 80)

        for portuguese_name, english_name in sample_rows:
            print(
                f"{portuguese_name:<50}"
                f"{english_name}"
            )

        print("\n" + "=" * 80)
        print(
            "ods.product_category_translation加载完成"
        )
        print("=" * 80)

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
    print("=" * 80)
    print("Olist ODS商品品类翻译表加载程序")
    print("=" * 80)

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