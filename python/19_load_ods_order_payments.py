from datetime import datetime
from decimal import Decimal, InvalidOperation
from numbers import Integral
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
    / "olist_order_payments_dataset.csv"
)

SERVER_NAME = r"localhost"
DATABASE_NAME = "olist_dw"

TARGET_TABLE = "ods.olist_order_payments"

BATCH_SIZE = 5000


# ============================================================
# 2. CSV字段配置
# ============================================================

CSV_COLUMNS = [
    "order_id",
    "payment_sequential",
    "payment_type",
    "payment_installments",
    "payment_value",
]

ALLOWED_PAYMENT_TYPES = {
    "boleto",
    "credit_card",
    "debit_card",
    "voucher",
    "not_defined",
}


# ============================================================
# 3. SQL Server连接辅助函数
# ============================================================

def select_odbc_driver():
    """
    优先使用ODBC Driver 18，
    如果不存在则使用ODBC Driver 17。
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


# ============================================================
# 4. 数据类型转换函数
# ============================================================

def parse_decimal_value(value, column_name):
    """
    将支付金额转换为Decimal，避免使用float带来的精度误差。
    """

    if pd.isna(value):
        return None

    text = str(value).strip()

    try:
        decimal_value = Decimal(text)
    except InvalidOperation as error:
        raise ValueError(
            f"{column_name}存在无法转换为金额的值：{value}"
        ) from error

    if not decimal_value.is_finite():
        raise ValueError(
            f"{column_name}存在非有限数值：{value}"
        )

    decimal_scale = max(
        -decimal_value.as_tuple().exponent,
        0,
    )

    if decimal_scale > 2:
        raise ValueError(
            f"{column_name}存在超过2位小数的值：{value}"
        )

    return decimal_value


def convert_sql_value(value):
    """
    将pandas或numpy类型转换为pyodbc可识别的Python类型。
    """

    if pd.isna(value):
        return None

    if isinstance(value, Integral):
        return int(value)

    if isinstance(value, Decimal):
        return value

    return str(value)


# ============================================================
# 5. 读取并校验支付CSV
# ============================================================

def read_and_validate_csv():
    print("\n一、读取订单支付CSV")
    print("-" * 95)

    if not CSV_FILE.exists():
        raise FileNotFoundError(
            f"CSV文件不存在：{CSV_FILE}"
        )

    # 全部先按字符串读取，最大程度保留CSV原始格式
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
    # 空值检查
    # --------------------------------------------------------

    null_summary = (
        dataframe[CSV_COLUMNS]
        .isna()
        .sum()
    )

    if int(null_summary.sum()) > 0:
        raise ValueError(
            "支付数据存在字段空值：\n"
            f"{null_summary}"
        )

    # --------------------------------------------------------
    # 订单ID及支付方式标准化
    # --------------------------------------------------------

    dataframe["order_id"] = (
        dataframe["order_id"]
        .str.strip()
    )

    dataframe["payment_type"] = (
        dataframe["payment_type"]
        .str.strip()
        .str.lower()
    )

    # --------------------------------------------------------
    # order_id长度检查
    # --------------------------------------------------------

    invalid_order_id_length = int(
        dataframe["order_id"]
        .str.len()
        .ne(32)
        .sum()
    )

    if invalid_order_id_length > 0:
        raise ValueError(
            "order_id存在"
            f"{invalid_order_id_length:,}条长度不是32的记录。"
        )

    # --------------------------------------------------------
    # payment_type枚举检查
    # --------------------------------------------------------

    invalid_payment_type_mask = (
        ~dataframe["payment_type"]
        .isin(ALLOWED_PAYMENT_TYPES)
    )

    invalid_payment_type_count = int(
        invalid_payment_type_mask.sum()
    )

    if invalid_payment_type_count > 0:
        invalid_values = (
            dataframe.loc[
                invalid_payment_type_mask,
                "payment_type",
            ]
            .drop_duplicates()
            .tolist()
        )

        raise ValueError(
            "payment_type存在未识别值："
            f"{invalid_values}"
        )

    # --------------------------------------------------------
    # 支付序号与分期数转换
    # --------------------------------------------------------

    integer_columns = [
        "payment_sequential",
        "payment_installments",
    ]

    for column_name in integer_columns:
        numeric_values = pd.to_numeric(
            dataframe[column_name],
            errors="coerce",
        )

        parse_failure_mask = (
            dataframe[column_name].notna()
            & numeric_values.isna()
        )

        if int(parse_failure_mask.sum()) > 0:
            raise ValueError(
                f"{column_name}存在无法转换为整数的记录。"
            )

        non_integer_mask = (
            numeric_values.notna()
            & (
                numeric_values % 1 != 0
            )
        )

        if int(non_integer_mask.sum()) > 0:
            raise ValueError(
                f"{column_name}存在非整数记录。"
            )

        dataframe[column_name] = (
            numeric_values.astype("int64")
        )

    # payment_sequential应为1至255
    sequential_invalid_mask = (
        (dataframe["payment_sequential"] < 1)
        | (dataframe["payment_sequential"] > 255)
    )

    if int(sequential_invalid_mask.sum()) > 0:
        raise ValueError(
            "payment_sequential存在超出TINYINT业务范围的记录。"
        )

    # payment_installments允许0，最大不超过255
    installment_invalid_mask = (
        (dataframe["payment_installments"] < 0)
        | (dataframe["payment_installments"] > 255)
    )

    if int(installment_invalid_mask.sum()) > 0:
        raise ValueError(
            "payment_installments存在超出TINYINT范围的记录。"
        )

    # --------------------------------------------------------
    # 支付金额转换
    # --------------------------------------------------------

    dataframe["payment_value"] = (
        dataframe["payment_value"]
        .apply(
            lambda value: parse_decimal_value(
                value,
                "payment_value",
            )
        )
    )

    negative_payment_mask = (
        dataframe["payment_value"]
        .apply(
            lambda value: (
                value is not None
                and value < Decimal("0")
            )
        )
    )

    negative_payment_count = int(
        negative_payment_mask.sum()
    )

    if negative_payment_count > 0:
        raise ValueError(
            "payment_value存在"
            f"{negative_payment_count:,}条负数记录。"
        )

    # --------------------------------------------------------
    # 复合主键检查
    # --------------------------------------------------------

    duplicate_key_mask = dataframe.duplicated(
        subset=[
            "order_id",
            "payment_sequential",
        ],
        keep=False,
    )

    duplicate_key_count = int(
        duplicate_key_mask.sum()
    )

    if duplicate_key_count > 0:
        raise ValueError(
            "order_id + payment_sequential复合键存在重复，"
            f"涉及行数：{duplicate_key_count:,}"
        )

    # --------------------------------------------------------
    # 统计信息
    # --------------------------------------------------------

    order_count = int(
        dataframe["order_id"].nunique()
    )

    maximum_payment_sequential = int(
        dataframe["payment_sequential"].max()
    )

    maximum_installments = int(
        dataframe["payment_installments"].max()
    )

    zero_payment_count = int(
        dataframe["payment_value"]
        .apply(
            lambda value: value == Decimal("0")
        )
        .sum()
    )

    zero_installment_count = int(
        dataframe["payment_installments"]
        .eq(0)
        .sum()
    )

    total_payment_value = sum(
        dataframe["payment_value"],
        Decimal("0"),
    )

    multi_payment_order_count = int(
        (
            dataframe.groupby("order_id")
            .size()
            > 1
        ).sum()
    )

    print("字段结构检查：通过")
    print("字段空值检查：通过")
    print("order_id长度检查：通过")
    print("payment_type枚举检查：通过")
    print("支付序号整数及范围检查：通过")
    print("分期数整数及范围检查：通过")
    print("支付金额格式检查：通过")
    print("支付金额非负检查：通过")
    print("复合主键唯一性检查：通过")

    print(f"涉及订单数：{order_count:,}")
    print(
        "最大payment_sequential："
        f"{maximum_payment_sequential}"
    )
    print(
        "最大分期数："
        f"{maximum_installments}"
    )
    print(
        "存在多条支付记录的订单数："
        f"{multi_payment_order_count:,}"
    )
    print(
        "支付金额为0的记录数："
        f"{zero_payment_count:,}"
    )
    print(
        "分期数为0的记录数："
        f"{zero_installment_count:,}"
    )
    print(
        "支付金额合计："
        f"{total_payment_value:,.2f}"
    )
    print(
        "说明：支付金额0和分期数0均原样保留进入ODS。"
    )

    return dataframe


# ============================================================
# 6. 加载到SQL Server
# ============================================================

def load_to_sqlserver(dataframe):
    print("\n二、连接SQL Server")
    print("-" * 95)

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
                        N'ods.olist_order_payments',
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
                "目标表ods.olist_order_payments不存在。"
            )

        cursor.execute(
            """
            SELECT COUNT_BIG(*)
            FROM ods.olist_order_payments;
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
        # 插入语句
        # ----------------------------------------------------

        insert_sql = """
        INSERT INTO ods.olist_order_payments
        (
            order_id,
            payment_sequential,
            payment_type,
            payment_installments,
            payment_value
        )
        VALUES
        (
            ?, ?, ?, ?, ?
        );
        """

        cursor.fast_executemany = True

        total_rows = len(dataframe)
        loaded_rows = 0

        print("\n三、分批写入支付数据")
        print("-" * 95)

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
        # 提交前数据核对
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT
                COUNT_BIG(*) AS total_rows,
                COUNT_BIG(DISTINCT order_id)
                    AS distinct_orders,
                MAX(payment_sequential)
                    AS maximum_payment_sequential,
                MAX(payment_installments)
                    AS maximum_installments,
                SUM(payment_value)
                    AS total_payment_value,
                SUM(
                    CASE
                        WHEN payment_value = 0
                        THEN 1
                        ELSE 0
                    END
                ) AS zero_payment_count,
                SUM(
                    CASE
                        WHEN payment_installments = 0
                        THEN 1
                        ELSE 0
                    END
                ) AS zero_installment_count
            FROM ods.olist_order_payments;
            """
        )

        (
            database_row_count,
            distinct_orders,
            maximum_payment_sequential,
            maximum_installments,
            total_payment_value,
            zero_payment_count,
            zero_installment_count,
        ) = cursor.fetchone()

        database_row_count = int(
            database_row_count
        )

        print("\n四、提交前数据核对")
        print("-" * 95)

        print(
            f"CSV数据行数：{len(dataframe):,}"
        )
        print(
            "数据库数据行数："
            f"{database_row_count:,}"
        )
        print(
            "数据库涉及订单数："
            f"{int(distinct_orders):,}"
        )
        print(
            "数据库最大payment_sequential："
            f"{int(maximum_payment_sequential)}"
        )
        print(
            "数据库最大分期数："
            f"{int(maximum_installments)}"
        )
        print(
            "数据库支付金额合计："
            f"{total_payment_value:,.2f}"
        )
        print(
            "数据库支付金额为0记录数："
            f"{int(zero_payment_count):,}"
        )
        print(
            "数据库分期数为0记录数："
            f"{int(zero_installment_count):,}"
        )

        if database_row_count != len(dataframe):
            raise RuntimeError(
                "数据库行数与CSV行数不一致，"
                "本次事务将回滚。"
            )

        # ----------------------------------------------------
        # 订单关联完整性检查
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT COUNT_BIG(*)
            FROM ods.olist_order_payments AS payments

            LEFT JOIN ods.olist_orders AS orders
                ON payments.order_id =
                   orders.order_id

            WHERE orders.order_id IS NULL;
            """
        )

        orphan_order_count = int(
            cursor.fetchone()[0]
        )

        print("\n五、关联完整性核对")
        print("-" * 95)

        print(
            "无法匹配订单的支付记录数："
            f"{orphan_order_count:,}"
        )

        if orphan_order_count != 0:
            raise RuntimeError(
                "支付数据存在无法匹配的订单，"
                "本次事务将回滚。"
            )

        # ----------------------------------------------------
        # 提交事务
        # ----------------------------------------------------

        connection.commit()

        print("\n六、事务提交")
        print("-" * 95)
        print("支付数据已成功提交到SQL Server。")

        # ----------------------------------------------------
        # 提交后支付方式统计
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT
                payment_type,
                COUNT_BIG(*) AS payment_record_count,
                COUNT_BIG(DISTINCT order_id)
                    AS order_count,
                SUM(payment_value)
                    AS payment_value_sum
            FROM ods.olist_order_payments
            GROUP BY payment_type
            ORDER BY payment_record_count DESC;
            """
        )

        payment_type_rows = cursor.fetchall()

        print("\n七、支付方式分布")
        print("-" * 95)

        print(
            f"{'支付方式':<22}"
            f"{'支付记录数':>15}"
            f"{'订单数':>15}"
            f"{'支付金额':>22}"
        )

        for (
            payment_type,
            payment_record_count,
            order_count,
            payment_value_sum,
        ) in payment_type_rows:
            print(
                f"{payment_type:<22}"
                f"{int(payment_record_count):>15,}"
                f"{int(order_count):>15,}"
                f"{payment_value_sum:>22,.2f}"
            )

        cursor.execute(
            """
            SELECT COUNT_BIG(*)
            FROM
            (
                SELECT order_id
                FROM ods.olist_order_payments
                GROUP BY order_id
                HAVING COUNT_BIG(*) > 1
            ) AS multi_payment_orders;
            """
        )

        multi_payment_order_count = int(
            cursor.fetchone()[0]
        )

        print("\n八、多支付记录检查")
        print("-" * 95)

        print(
            "存在多条支付记录的订单数："
            f"{multi_payment_order_count:,}"
        )

        print("\n" + "=" * 95)
        print("ods.olist_order_payments加载完成")
        print("=" * 95)

    except Exception:
        connection.rollback()

        print("\n加载过程中出现异常，事务已回滚。")

        raise

    finally:
        connection.close()


# ============================================================
# 7. 主程序
# ============================================================

def main():
    print("=" * 95)
    print("Olist ODS订单支付表加载程序")
    print("=" * 95)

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