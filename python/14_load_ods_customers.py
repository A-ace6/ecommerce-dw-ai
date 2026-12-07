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
    / "olist_customers_dataset.csv"
)

SERVER_NAME = r"localhost"
DATABASE_NAME = "olist_dw"

TARGET_TABLE = "ods.olist_customers"

BATCH_SIZE = 5000


# ============================================================
# 2. CSV字段配置
# ============================================================

CSV_COLUMNS = [
    "customer_id",
    "customer_unique_id",
    "customer_zip_code_prefix",
    "customer_city",
    "customer_state",
]


# ============================================================
# 3. 辅助函数
# ============================================================

def select_odbc_driver():
    """选择电脑中可用的SQL Server ODBC驱动。"""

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


def convert_sql_value(value):
    """将pandas值转换成pyodbc可识别的Python值。"""

    if pd.isna(value):
        return None

    return str(value)


# ============================================================
# 4. 读取并校验CSV
# ============================================================

def read_and_validate_csv():
    print("\n一、读取客户CSV")
    print("-" * 80)

    if not CSV_FILE.exists():
        raise FileNotFoundError(
            f"CSV文件不存在：{CSV_FILE}"
        )

    # 全部按字符串读取，避免邮编前导0丢失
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
    # 关键字段空值检查
    # --------------------------------------------------------

    null_summary = dataframe[
        CSV_COLUMNS
    ].isna().sum()

    if int(null_summary.sum()) > 0:
        raise ValueError(
            "客户表存在字段空值：\n"
            f"{null_summary}"
        )

    # --------------------------------------------------------
    # customer_id主键检查
    # --------------------------------------------------------

    duplicate_customer_id_rows = int(
        dataframe.duplicated(
            subset=["customer_id"],
            keep=False,
        ).sum()
    )

    if duplicate_customer_id_rows > 0:
        raise ValueError(
            "customer_id存在重复记录，"
            f"涉及行数：{duplicate_customer_id_rows:,}"
        )

    # --------------------------------------------------------
    # ID长度检查
    # --------------------------------------------------------

    for column_name in [
        "customer_id",
        "customer_unique_id",
    ]:
        invalid_length_mask = (
            dataframe[column_name]
            .str.len()
            .ne(32)
        )

        invalid_count = int(
            invalid_length_mask.sum()
        )

        if invalid_count > 0:
            raise ValueError(
                f"{column_name}存在"
                f"{invalid_count:,}条长度不是32的记录。"
            )

    # --------------------------------------------------------
    # 邮编格式检查
    # --------------------------------------------------------

    zip_invalid_mask = ~dataframe[
        "customer_zip_code_prefix"
    ].str.fullmatch(
        r"\d{5}",
        na=False,
    )

    zip_invalid_count = int(
        zip_invalid_mask.sum()
    )

    if zip_invalid_count > 0:
        raise ValueError(
            "customer_zip_code_prefix存在"
            f"{zip_invalid_count:,}条非5位数字记录。"
        )

    # --------------------------------------------------------
    # 州代码格式检查
    # --------------------------------------------------------

    state_invalid_mask = ~dataframe[
        "customer_state"
    ].str.fullmatch(
        r"[A-Z]{2}",
        na=False,
    )

    state_invalid_count = int(
        state_invalid_mask.sum()
    )

    if state_invalid_count > 0:
        raise ValueError(
            "customer_state存在"
            f"{state_invalid_count:,}条非法州代码。"
        )

    # --------------------------------------------------------
    # 城市长度检查
    # --------------------------------------------------------

    city_max_length = int(
        dataframe[
            "customer_city"
        ].str.len().max()
    )

    if city_max_length > 50:
        raise ValueError(
            "customer_city最大长度超过"
            "SQL Server字段NVARCHAR(50)。"
        )

    unique_customer_count = int(
        dataframe[
            "customer_unique_id"
        ].nunique()
    )

    repeated_unique_id_rows = int(
        dataframe.duplicated(
            subset=["customer_unique_id"],
            keep=False,
        ).sum()
    )

    print("字段结构检查：通过")
    print("字段空值检查：通过")
    print("customer_id唯一性检查：通过")
    print("ID长度检查：通过")
    print("邮编格式检查：通过")
    print("州代码格式检查：通过")
    print(f"客户城市最大长度：{city_max_length}")
    print(
        "真实客户唯一ID数量："
        f"{unique_customer_count:,}"
    )
    print(
        "涉及重复customer_unique_id的行数："
        f"{repeated_unique_id_rows:,}"
    )
    print(
        "说明：customer_unique_id重复是正常业务现象。"
    )

    return dataframe


# ============================================================
# 5. 加载SQL Server
# ============================================================

def load_to_sqlserver(dataframe):
    print("\n二、连接SQL Server")
    print("-" * 80)

    selected_driver = select_odbc_driver()

    connection_string = (
        f"DRIVER={{{selected_driver}}};"
        f"SERVER={SERVER_NAME};"
        f"DATABASE={DATABASE_NAME};"
        "Trusted_Connection=yes;"
        "Encrypt=yes;"
        "TrustServerCertificate=yes;"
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
                        N'ods.olist_customers',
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
                "目标表ods.olist_customers不存在。"
            )

        cursor.execute(
            """
            SELECT COUNT_BIG(*)
            FROM ods.olist_customers;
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
            print("请不要自行删除表中数据。")
            connection.rollback()
            return

        # ----------------------------------------------------
        # 准备插入语句
        # ----------------------------------------------------

        insert_sql = """
        INSERT INTO ods.olist_customers
        (
            customer_id,
            customer_unique_id,
            customer_zip_code_prefix,
            customer_city,
            customer_state
        )
        VALUES
        (
            ?, ?, ?, ?, ?
        );
        """

        cursor.fast_executemany = True

        total_rows = len(dataframe)
        loaded_rows = 0

        print("\n三、分批写入客户数据")
        print("-" * 80)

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
                COUNT_BIG(DISTINCT customer_id)
                    AS distinct_customer_ids,
                COUNT_BIG(DISTINCT customer_unique_id)
                    AS distinct_real_customers
            FROM ods.olist_customers;
            """
        )

        (
            database_row_count,
            distinct_customer_ids,
            distinct_real_customers,
        ) = cursor.fetchone()

        database_row_count = int(
            database_row_count
        )

        distinct_customer_ids = int(
            distinct_customer_ids
        )

        distinct_real_customers = int(
            distinct_real_customers
        )

        print("\n四、提交前数据核对")
        print("-" * 80)
        print(
            f"CSV数据行数：{total_rows:,}"
        )
        print(
            "数据库数据行数："
            f"{database_row_count:,}"
        )
        print(
            "数据库customer_id唯一值数："
            f"{distinct_customer_ids:,}"
        )
        print(
            "数据库真实客户数："
            f"{distinct_real_customers:,}"
        )

        if database_row_count != total_rows:
            raise RuntimeError(
                "数据库行数与CSV行数不一致，"
                "本次事务将回滚。"
            )

        if distinct_customer_ids != total_rows:
            raise RuntimeError(
                "数据库customer_id存在重复，"
                "本次事务将回滚。"
            )

        # ----------------------------------------------------
        # 验证已加载订单的客户关联
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT COUNT_BIG(*)
            FROM ods.olist_orders AS orders
            LEFT JOIN ods.olist_customers AS customers
                ON orders.customer_id =
                   customers.customer_id
            WHERE customers.customer_id IS NULL;
            """
        )

        orphan_order_count = int(
            cursor.fetchone()[0]
        )

        print(
            "订单表无法匹配客户的记录数："
            f"{orphan_order_count:,}"
        )

        if orphan_order_count != 0:
            raise RuntimeError(
                "存在无法匹配客户的订单，"
                "本次事务将回滚。"
            )

        connection.commit()

        print("\n五、事务提交")
        print("-" * 80)
        print("客户数据已成功提交到SQL Server。")

        # ----------------------------------------------------
        # 提交后业务统计
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT TOP (10)
                customer_state,
                COUNT_BIG(*) AS customer_record_count,
                COUNT_BIG(
                    DISTINCT customer_unique_id
                ) AS real_customer_count
            FROM ods.olist_customers
            GROUP BY customer_state
            ORDER BY customer_record_count DESC;
            """
        )

        state_rows = cursor.fetchall()

        print("\n六、客户数量最多的10个州")
        print("-" * 80)
        print(
            f"{'州代码':<10}"
            f"{'客户记录数':>15}"
            f"{'真实客户数':>15}"
        )

        for (
            state_name,
            customer_record_count,
            real_customer_count,
        ) in state_rows:
            print(
                f"{state_name:<10}"
                f"{int(customer_record_count):>15,}"
                f"{int(real_customer_count):>15,}"
            )

        print("\n" + "=" * 80)
        print("ods.olist_customers加载完成")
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
    print("Olist ODS客户表加载程序")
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