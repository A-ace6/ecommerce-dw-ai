from pathlib import Path
from datetime import datetime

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
    / "olist_orders_dataset.csv"
)

SERVER_NAME = r"localhost"
DATABASE_NAME = "olist_dw"

TARGET_TABLE = "ods.olist_orders"

BATCH_SIZE = 5000


# ============================================================
# 2. CSV字段配置
# ============================================================

CSV_COLUMNS = [
    "order_id",
    "customer_id",
    "order_status",
    "order_purchase_timestamp",
    "order_approved_at",
    "order_delivered_carrier_date",
    "order_delivered_customer_date",
    "order_estimated_delivery_date",
]

DATETIME_COLUMNS = [
    "order_purchase_timestamp",
    "order_approved_at",
    "order_delivered_carrier_date",
    "order_delivered_customer_date",
    "order_estimated_delivery_date",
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


def convert_sql_value(value):
    """
    将pandas值转换为pyodbc可识别的Python值。
    """
    if pd.isna(value):
        return None

    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()

    return value


# ============================================================
# 4. 读取并校验CSV
# ============================================================

def read_and_validate_csv():
    print("\n一、读取订单CSV")
    print("-" * 80)

    if not CSV_FILE.exists():
        raise FileNotFoundError(
            f"CSV文件不存在：{CSV_FILE}"
        )

    dataframe = pd.read_csv(
        CSV_FILE,
        dtype={
            "order_id": "string",
            "customer_id": "string",
            "order_status": "string",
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

    # 解析时间字段
    for column_name in DATETIME_COLUMNS:
        original_non_null_count = int(
            dataframe[column_name].notna().sum()
        )

        dataframe[column_name] = pd.to_datetime(
            dataframe[column_name],
            errors="coerce",
        )

        parsed_non_null_count = int(
            dataframe[column_name].notna().sum()
        )

        parse_failure_count = (
            original_non_null_count
            - parsed_non_null_count
        )

        if parse_failure_count > 0:
            raise ValueError(
                f"{column_name}存在"
                f"{parse_failure_count:,}条时间解析失败记录。"
            )

    # 关键字段空值
    required_columns = [
        "order_id",
        "customer_id",
        "order_status",
        "order_purchase_timestamp",
        "order_estimated_delivery_date",
    ]

    null_summary = (
        dataframe[required_columns]
        .isna()
        .sum()
    )

    if int(null_summary.sum()) > 0:
        raise ValueError(
            "订单关键字段存在空值：\n"
            f"{null_summary}"
        )

    # 主键重复
    duplicate_order_count = int(
        dataframe.duplicated(
            subset=["order_id"],
            keep=False,
        ).sum()
    )

    if duplicate_order_count > 0:
        raise ValueError(
            f"order_id存在{duplicate_order_count:,}条重复记录。"
        )

    print("字段结构检查：通过")
    print("关键字段空值检查：通过")
    print("order_id唯一性检查：通过")
    print("时间字段解析检查：通过")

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
                        N'ods.olist_orders',
                        N'U'
                    ) IS NOT NULL
                    THEN 1
                    ELSE 0
                END;
            """
        )

        table_exists = cursor.fetchone()[0]

        if table_exists != 1:
            raise RuntimeError(
                "目标表ods.olist_orders不存在。"
            )

        cursor.execute(
            """
            SELECT COUNT_BIG(*)
            FROM ods.olist_orders;
            """
        )

        current_row_count = int(
            cursor.fetchone()[0]
        )

        print(
            f"目标表当前行数："
            f"{current_row_count:,}"
        )

        # 防止误操作和重复加载
        if current_row_count > 0:
            print("\n目标表中已经存在数据。")
            print("为避免重复加载，本次程序停止执行。")
            print("不要自行删除数据，请先把结果反馈给我。")

            connection.rollback()
            return

        # ----------------------------------------------------
        # 准备INSERT语句
        # ----------------------------------------------------

        insert_sql = """
        INSERT INTO ods.olist_orders
        (
            order_id,
            customer_id,
            order_status,
            order_purchase_timestamp,
            order_approved_at,
            order_delivered_carrier_date,
            order_delivered_customer_date,
            order_estimated_delivery_date
        )
        VALUES
        (
            ?, ?, ?, ?, ?, ?, ?, ?
        );
        """

        cursor.fast_executemany = True

        total_rows = len(dataframe)
        loaded_rows = 0

        print("\n三、分批写入订单数据")
        print("-" * 80)

        # ----------------------------------------------------
        # 分批写入
        # ----------------------------------------------------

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
        # 提交前验证
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT COUNT_BIG(*)
            FROM ods.olist_orders;
            """
        )

        database_row_count = int(
            cursor.fetchone()[0]
        )

        print("\n四、提交前数据核对")
        print("-" * 80)
        print(f"CSV数据行数：{total_rows:,}")
        print(
            f"数据库数据行数："
            f"{database_row_count:,}"
        )

        if database_row_count != total_rows:
            raise RuntimeError(
                "加载后的数据库行数与CSV行数不一致，"
                "本次事务将回滚。"
            )

        # 检查数据库主键唯一性
        cursor.execute(
            """
            SELECT
                COUNT_BIG(*) AS total_rows,
                COUNT_BIG(DISTINCT order_id)
                    AS distinct_order_ids
            FROM ods.olist_orders;
            """
        )

        total_count, distinct_count = (
            cursor.fetchone()
        )

        print(
            f"数据库order_id唯一值数："
            f"{int(distinct_count):,}"
        )

        if int(total_count) != int(distinct_count):
            raise RuntimeError(
                "数据库中order_id存在重复，"
                "本次事务将回滚。"
            )

        # 所有检查通过后提交
        connection.commit()

        print("\n五、事务提交")
        print("-" * 80)
        print("订单数据已成功提交到SQL Server。")

        # ----------------------------------------------------
        # 提交后业务统计
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT
                order_status,
                COUNT_BIG(*) AS order_count
            FROM ods.olist_orders
            GROUP BY order_status
            ORDER BY order_count DESC;
            """
        )

        status_rows = cursor.fetchall()

        print("\n六、订单状态分布")
        print("-" * 80)

        for status_name, status_count in status_rows:
            print(
                f"{status_name:<15}"
                f"{int(status_count):>10,}"
            )

        cursor.execute(
            """
            SELECT
                MIN(order_purchase_timestamp),
                MAX(order_purchase_timestamp),
                SUM(
                    CASE
                        WHEN order_approved_at IS NULL
                        THEN 1
                        ELSE 0
                    END
                ),
                SUM(
                    CASE
                        WHEN order_delivered_customer_date IS NULL
                        THEN 1
                        ELSE 0
                    END
                )
            FROM ods.olist_orders;
            """
        )

        (
            earliest_order_time,
            latest_order_time,
            approved_null_count,
            delivered_null_count,
        ) = cursor.fetchone()

        print("\n七、ODS订单表验证")
        print("-" * 80)
        print(
            f"最早下单时间："
            f"{earliest_order_time}"
        )
        print(
            f"最晚下单时间："
            f"{latest_order_time}"
        )
        print(
            f"审批时间空值数："
            f"{int(approved_null_count):,}"
        )
        print(
            f"签收时间空值数："
            f"{int(delivered_null_count):,}"
        )

        print("\n" + "=" * 80)
        print("ods.olist_orders加载完成")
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
    print("Olist ODS订单表加载程序")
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