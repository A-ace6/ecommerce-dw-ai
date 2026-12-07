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
    / "olist_sellers_dataset.csv"
)

SERVER_NAME = r"localhost"
DATABASE_NAME = "olist_dw"

TARGET_TABLE = "ods.olist_sellers"

BATCH_SIZE = 1000


# ============================================================
# 2. CSV字段配置
# ============================================================

CSV_COLUMNS = [
    "seller_id",
    "seller_zip_code_prefix",
    "seller_city",
    "seller_state",
]


# ============================================================
# 3. SQL Server连接辅助函数
# ============================================================

def select_odbc_driver():
    """
    从当前电脑安装的ODBC驱动中，优先选择18版本，
    其次选择17版本。
    """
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
    """
    使用Windows身份验证连接本机SQL Server。
    """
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
    将pandas字符串值转换为pyodbc可写入的Python值。
    """
    if pd.isna(value):
        return None

    return str(value)


# ============================================================
# 4. 读取并校验卖家CSV
# ============================================================

def read_and_validate_csv():
    print("\n一、读取卖家CSV")
    print("-" * 85)

    if not CSV_FILE.exists():
        raise FileNotFoundError(
            f"CSV文件不存在：{CSV_FILE}"
        )

    # 所有字段按字符串读取，确保邮编前导0不会丢失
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

    # --------------------------------------------------------
    # 去除字符串首尾空格
    # --------------------------------------------------------

    for column_name in CSV_COLUMNS:
        dataframe[column_name] = (
            dataframe[column_name]
            .str.strip()
        )

    # --------------------------------------------------------
    # 空值检查
    # --------------------------------------------------------

    null_summary = (
        dataframe[CSV_COLUMNS]
        .isna()
        .sum()
    )

    if int(null_summary.sum()) > 0:
        raise ValueError(
            "卖家数据存在空值：\n"
            f"{null_summary}"
        )

    # --------------------------------------------------------
    # 空字符串检查
    # --------------------------------------------------------

    empty_mask = (
        dataframe[CSV_COLUMNS]
        .eq("")
        .any(axis=1)
    )

    empty_count = int(
        empty_mask.sum()
    )

    if empty_count > 0:
        raise ValueError(
            f"卖家数据存在{empty_count:,}条空字符串记录。"
        )

    # --------------------------------------------------------
    # seller_id主键检查
    # --------------------------------------------------------

    duplicate_seller_rows = int(
        dataframe.duplicated(
            subset=["seller_id"],
            keep=False,
        ).sum()
    )

    if duplicate_seller_rows > 0:
        raise ValueError(
            "seller_id存在重复，"
            f"涉及行数：{duplicate_seller_rows:,}"
        )

    invalid_seller_id_length = int(
        dataframe["seller_id"]
        .str.len()
        .ne(32)
        .sum()
    )

    if invalid_seller_id_length > 0:
        raise ValueError(
            "seller_id存在"
            f"{invalid_seller_id_length:,}条长度不是32的记录。"
        )

    # --------------------------------------------------------
    # 邮编格式检查
    # --------------------------------------------------------

    invalid_zip_mask = ~dataframe[
        "seller_zip_code_prefix"
    ].str.fullmatch(
        r"\d{5}",
        na=False,
    )

    invalid_zip_count = int(
        invalid_zip_mask.sum()
    )

    if invalid_zip_count > 0:
        raise ValueError(
            "seller_zip_code_prefix存在"
            f"{invalid_zip_count:,}条非5位数字记录。"
        )

    # --------------------------------------------------------
    # 州代码格式检查
    # --------------------------------------------------------

    invalid_state_mask = ~dataframe[
        "seller_state"
    ].str.fullmatch(
        r"[A-Z]{2}",
        na=False,
    )

    invalid_state_count = int(
        invalid_state_mask.sum()
    )

    if invalid_state_count > 0:
        raise ValueError(
            "seller_state存在"
            f"{invalid_state_count:,}条非法州代码。"
        )

    # --------------------------------------------------------
    # 城市字段长度检查
    # --------------------------------------------------------

    seller_city_max_length = int(
        dataframe["seller_city"]
        .str.len()
        .max()
    )

    if seller_city_max_length > 60:
        raise ValueError(
            "seller_city最大长度超过"
            "SQL Server字段NVARCHAR(60)。"
        )

    print("字段结构检查：通过")
    print("字段空值检查：通过")
    print("空字符串检查：通过")
    print("seller_id唯一性检查：通过")
    print("seller_id长度检查：通过")
    print("邮编格式检查：通过")
    print("州代码格式检查：通过")
    print(
        "卖家城市最大长度："
        f"{seller_city_max_length}"
    )

    return dataframe


# ============================================================
# 5. 加载到SQL Server
# ============================================================

def load_to_sqlserver(dataframe):
    print("\n二、连接SQL Server")
    print("-" * 85)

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

        # 遇到SQL错误时使当前事务整体失败
        cursor.execute("SET XACT_ABORT ON;")

        # ----------------------------------------------------
        # 检查目标表是否存在
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT
                CASE
                    WHEN OBJECT_ID(
                        N'ods.olist_sellers',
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
                "目标表ods.olist_sellers不存在。"
            )

        # ----------------------------------------------------
        # 检查目标表当前数据
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT COUNT_BIG(*)
            FROM ods.olist_sellers;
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
        INSERT INTO ods.olist_sellers
        (
            seller_id,
            seller_zip_code_prefix,
            seller_city,
            seller_state
        )
        VALUES
        (
            ?, ?, ?, ?
        );
        """

        cursor.fast_executemany = True

        total_rows = len(dataframe)
        loaded_rows = 0

        print("\n三、分批写入卖家数据")
        print("-" * 85)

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

            batch_rows = [
                tuple(
                    convert_sql_value(value)
                    for value in row
                )
                for row in batch_dataframe.itertuples(
                    index=False,
                    name=None,
                )
            ]

            cursor.executemany(
                insert_sql,
                batch_rows,
            )

            loaded_rows += len(batch_rows)

            print(
                f"已写入：{loaded_rows:>6,}"
                f" / {total_rows:,}"
            )

        # ----------------------------------------------------
        # 提交前数据核对
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT
                COUNT_BIG(*) AS total_rows,
                COUNT_BIG(DISTINCT seller_id)
                    AS distinct_seller_ids,
                COUNT_BIG(DISTINCT seller_state)
                    AS distinct_states,
                COUNT_BIG(DISTINCT seller_city)
                    AS distinct_cities
            FROM ods.olist_sellers;
            """
        )

        (
            database_row_count,
            distinct_seller_ids,
            distinct_states,
            distinct_cities,
        ) = cursor.fetchone()

        database_row_count = int(
            database_row_count
        )

        distinct_seller_ids = int(
            distinct_seller_ids
        )

        distinct_states = int(
            distinct_states
        )

        distinct_cities = int(
            distinct_cities
        )

        print("\n四、提交前数据核对")
        print("-" * 85)

        print(
            f"CSV数据行数：{total_rows:,}"
        )

        print(
            "数据库数据行数："
            f"{database_row_count:,}"
        )

        print(
            "数据库seller_id唯一值数："
            f"{distinct_seller_ids:,}"
        )

        print(
            "卖家所在州数量："
            f"{distinct_states:,}"
        )

        print(
            "卖家所在城市数量："
            f"{distinct_cities:,}"
        )

        if database_row_count != total_rows:
            raise RuntimeError(
                "数据库行数与CSV行数不一致，"
                "本次事务将回滚。"
            )

        if distinct_seller_ids != total_rows:
            raise RuntimeError(
                "数据库seller_id存在重复，"
                "本次事务将回滚。"
            )

        # ----------------------------------------------------
        # 提交事务
        # ----------------------------------------------------

        connection.commit()

        print("\n五、事务提交")
        print("-" * 85)
        print("卖家数据已成功提交到SQL Server。")

        # ----------------------------------------------------
        # 提交后业务统计
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT TOP (10)
                seller_state,
                COUNT_BIG(*) AS seller_count
            FROM ods.olist_sellers
            GROUP BY seller_state
            ORDER BY seller_count DESC;
            """
        )

        state_rows = cursor.fetchall()

        print("\n六、卖家数量最多的10个州")
        print("-" * 85)

        print(
            f"{'州代码':<12}"
            f"{'卖家数量':>12}"
        )

        for state_name, seller_count in state_rows:
            print(
                f"{state_name:<12}"
                f"{int(seller_count):>12,}"
            )

        cursor.execute(
            """
            SELECT TOP (10)
                seller_city,
                seller_state,
                COUNT_BIG(*) AS seller_count
            FROM ods.olist_sellers
            GROUP BY
                seller_city,
                seller_state
            ORDER BY seller_count DESC;
            """
        )

        city_rows = cursor.fetchall()

        print("\n七、卖家数量最多的10个城市")
        print("-" * 85)

        print(
            f"{'城市':<45}"
            f"{'州':<8}"
            f"{'卖家数':>10}"
        )

        for (
            seller_city,
            seller_state,
            seller_count,
        ) in city_rows:
            print(
                f"{seller_city:<45}"
                f"{seller_state:<8}"
                f"{int(seller_count):>10,}"
            )

        print("\n" + "=" * 85)
        print("ods.olist_sellers加载完成")
        print("=" * 85)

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
    print("=" * 85)
    print("Olist ODS卖家表加载程序")
    print("=" * 85)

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