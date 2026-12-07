from datetime import datetime
from decimal import Decimal, InvalidOperation
from numbers import Integral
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
    / "olist_order_items_dataset.csv"
)

SERVER_NAME = r"localhost"
DATABASE_NAME = "olist_dw"

TARGET_TABLE = "ods.olist_order_items"

BATCH_SIZE = 5000


# ============================================================
# 2. CSV字段配置
# ============================================================

CSV_COLUMNS = [
    "order_id",
    "order_item_id",
    "product_id",
    "seller_id",
    "shipping_limit_date",
    "price",
    "freight_value",
]

ID_COLUMNS = [
    "order_id",
    "product_id",
    "seller_id",
]

MONEY_COLUMNS = [
    "price",
    "freight_value",
]


# ============================================================
# 3. SQL Server连接函数
# ============================================================

def select_odbc_driver():
    """优先选择ODBC Driver 18，其次选择17。"""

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
    """构造SQL Server Windows身份验证连接字符串。"""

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
    将CSV金额转换为Decimal，避免使用浮点数产生金额精度误差。
    """

    if pd.isna(value):
        return None

    text = str(value).strip()

    try:
        decimal_value = Decimal(text)
    except InvalidOperation as error:
        raise ValueError(
            f"{column_name}包含无法转换为金额的值：{value}"
        ) from error

    if not decimal_value.is_finite():
        raise ValueError(
            f"{column_name}包含非有限数值：{value}"
        )

    # 检查小数位数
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
    将pandas/numpy数据类型转换为pyodbc可识别的Python类型。
    """

    if pd.isna(value):
        return None

    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()

    if isinstance(value, Integral):
        return int(value)

    if isinstance(value, Decimal):
        return value

    return str(value)


# ============================================================
# 5. 读取并校验CSV
# ============================================================

def read_and_validate_csv():
    print("\n一、读取订单商品明细CSV")
    print("-" * 95)

    if not CSV_FILE.exists():
        raise FileNotFoundError(
            f"CSV文件不存在：{CSV_FILE}"
        )

    # 全部先按字符串读取，防止原始格式被提前改变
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
    # 必填字段空值检查
    # --------------------------------------------------------

    null_summary = (
        dataframe[CSV_COLUMNS]
        .isna()
        .sum()
    )

    if int(null_summary.sum()) > 0:
        raise ValueError(
            "订单商品明细存在空值：\n"
            f"{null_summary}"
        )

    # --------------------------------------------------------
    # 字符串去除首尾空格
    # --------------------------------------------------------

    for column_name in ID_COLUMNS:
        dataframe[column_name] = (
            dataframe[column_name]
            .str.strip()
        )

    # --------------------------------------------------------
    # ID长度检查
    # --------------------------------------------------------

    for column_name in ID_COLUMNS:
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
    # order_item_id转换和范围检查
    # --------------------------------------------------------

    order_item_numeric = pd.to_numeric(
        dataframe["order_item_id"],
        errors="coerce",
    )

    parse_failure_mask = (
        dataframe["order_item_id"].notna()
        & order_item_numeric.isna()
    )

    if int(parse_failure_mask.sum()) > 0:
        raise ValueError(
            "order_item_id存在无法转换为数值的记录。"
        )

    non_integer_mask = (
        order_item_numeric.notna()
        & (
            order_item_numeric % 1 != 0
        )
    )

    if int(non_integer_mask.sum()) > 0:
        raise ValueError(
            "order_item_id存在非整数记录。"
        )

    range_invalid_mask = (
        (order_item_numeric < 1)
        | (order_item_numeric > 255)
    )

    if int(range_invalid_mask.sum()) > 0:
        raise ValueError(
            "order_item_id存在超出TINYINT业务范围的记录。"
        )

    dataframe["order_item_id"] = (
        order_item_numeric.astype("int64")
    )

    # --------------------------------------------------------
    # 发货时限字段解析
    # --------------------------------------------------------

    original_time_non_null = int(
        dataframe[
            "shipping_limit_date"
        ].notna().sum()
    )

    dataframe[
        "shipping_limit_date"
    ] = pd.to_datetime(
        dataframe["shipping_limit_date"],
        errors="coerce",
    )

    parsed_time_non_null = int(
        dataframe[
            "shipping_limit_date"
        ].notna().sum()
    )

    time_parse_failure_count = (
        original_time_non_null
        - parsed_time_non_null
    )

    if time_parse_failure_count > 0:
        raise ValueError(
            "shipping_limit_date存在"
            f"{time_parse_failure_count:,}条解析失败记录。"
        )

    # --------------------------------------------------------
    # 金额字段转换
    # --------------------------------------------------------

    for column_name in MONEY_COLUMNS:
        dataframe[column_name] = (
            dataframe[column_name]
            .apply(
                lambda value: parse_decimal_value(
                    value,
                    column_name,
                )
            )
        )

        negative_mask = dataframe[
            column_name
        ].apply(
            lambda value: (
                value is not None
                and value < Decimal("0")
            )
        )

        negative_count = int(
            negative_mask.sum()
        )

        if negative_count > 0:
            raise ValueError(
                f"{column_name}存在"
                f"{negative_count:,}条负数记录。"
            )

    # --------------------------------------------------------
    # 复合主键检查
    # --------------------------------------------------------

    duplicate_key_mask = dataframe.duplicated(
        subset=[
            "order_id",
            "order_item_id",
        ],
        keep=False,
    )

    duplicate_key_count = int(
        duplicate_key_mask.sum()
    )

    if duplicate_key_count > 0:
        raise ValueError(
            "order_id + order_item_id复合键存在重复，"
            f"涉及行数：{duplicate_key_count:,}"
        )

    # --------------------------------------------------------
    # 输出校验统计
    # --------------------------------------------------------

    order_count = int(
        dataframe["order_id"].nunique()
    )

    product_count = int(
        dataframe["product_id"].nunique()
    )

    seller_count = int(
        dataframe["seller_id"].nunique()
    )

    maximum_order_item_id = int(
        dataframe["order_item_id"].max()
    )

    total_price = sum(
        dataframe["price"],
        Decimal("0"),
    )

    total_freight = sum(
        dataframe["freight_value"],
        Decimal("0"),
    )

    print("字段结构检查：通过")
    print("字段空值检查：通过")
    print("ID长度检查：通过")
    print("order_item_id整数及范围检查：通过")
    print("shipping_limit_date解析检查：通过")
    print("价格和运费格式检查：通过")
    print("价格和运费非负检查：通过")
    print("复合主键唯一性检查：通过")

    print(f"涉及订单数：{order_count:,}")
    print(f"涉及商品数：{product_count:,}")
    print(f"涉及卖家数：{seller_count:,}")
    print(
        "单订单商品明细最大序号："
        f"{maximum_order_item_id}"
    )
    print(
        "商品成交价合计："
        f"{total_price:,.2f}"
    )
    print(
        "运费合计："
        f"{total_freight:,.2f}"
    )

    return dataframe


# ============================================================
# 6. 加载SQL Server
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
        # 目标表存在性检查
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT
                CASE
                    WHEN OBJECT_ID(
                        N'ods.olist_order_items',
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
                "目标表ods.olist_order_items不存在。"
            )

        # ----------------------------------------------------
        # 防止重复加载
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT COUNT_BIG(*)
            FROM ods.olist_order_items;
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
            print("为防止重复加载，本次程序停止。")
            print("请不要自行清空目标表。")

            connection.rollback()
            return

        # ----------------------------------------------------
        # INSERT语句
        # ----------------------------------------------------

        insert_sql = """
        INSERT INTO ods.olist_order_items
        (
            order_id,
            order_item_id,
            product_id,
            seller_id,
            shipping_limit_date,
            price,
            freight_value
        )
        VALUES
        (
            ?, ?, ?, ?, ?, ?, ?
        );
        """

        cursor.fast_executemany = True

        total_rows = len(dataframe)
        loaded_rows = 0

        print("\n三、分批写入订单商品明细")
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
        # 提交前基础核对
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT
                COUNT_BIG(*) AS total_rows,
                COUNT_BIG(DISTINCT order_id)
                    AS distinct_orders,
                COUNT_BIG(DISTINCT product_id)
                    AS distinct_products,
                COUNT_BIG(DISTINCT seller_id)
                    AS distinct_sellers,
                MAX(order_item_id)
                    AS maximum_order_item_id,
                SUM(price)
                    AS total_price,
                SUM(freight_value)
                    AS total_freight
            FROM ods.olist_order_items;
            """
        )

        (
            database_row_count,
            distinct_orders,
            distinct_products,
            distinct_sellers,
            maximum_order_item_id,
            total_price,
            total_freight,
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
            "数据库涉及商品数："
            f"{int(distinct_products):,}"
        )

        print(
            "数据库涉及卖家数："
            f"{int(distinct_sellers):,}"
        )

        print(
            "数据库最大order_item_id："
            f"{int(maximum_order_item_id)}"
        )

        print(
            "数据库商品成交价合计："
            f"{total_price:,.2f}"
        )

        print(
            "数据库运费合计："
            f"{total_freight:,.2f}"
        )

        if database_row_count != len(dataframe):
            raise RuntimeError(
                "数据库行数与CSV行数不一致，"
                "本次事务将回滚。"
            )

        # ----------------------------------------------------
        # 外键覆盖检查
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT
                SUM(
                    CASE
                        WHEN orders.order_id IS NULL
                        THEN 1
                        ELSE 0
                    END
                ) AS orphan_order_rows,

                SUM(
                    CASE
                        WHEN products.product_id IS NULL
                        THEN 1
                        ELSE 0
                    END
                ) AS orphan_product_rows,

                SUM(
                    CASE
                        WHEN sellers.seller_id IS NULL
                        THEN 1
                        ELSE 0
                    END
                ) AS orphan_seller_rows

            FROM ods.olist_order_items AS items

            LEFT JOIN ods.olist_orders AS orders
                ON items.order_id =
                   orders.order_id

            LEFT JOIN ods.olist_products AS products
                ON items.product_id =
                   products.product_id

            LEFT JOIN ods.olist_sellers AS sellers
                ON items.seller_id =
                   sellers.seller_id;
            """
        )

        (
            orphan_order_rows,
            orphan_product_rows,
            orphan_seller_rows,
        ) = cursor.fetchone()

        orphan_order_rows = int(
            orphan_order_rows or 0
        )

        orphan_product_rows = int(
            orphan_product_rows or 0
        )

        orphan_seller_rows = int(
            orphan_seller_rows or 0
        )

        print("\n五、关联完整性核对")
        print("-" * 95)

        print(
            "无法匹配订单的明细数："
            f"{orphan_order_rows:,}"
        )

        print(
            "无法匹配商品的明细数："
            f"{orphan_product_rows:,}"
        )

        print(
            "无法匹配卖家的明细数："
            f"{orphan_seller_rows:,}"
        )

        if (
            orphan_order_rows != 0
            or orphan_product_rows != 0
            or orphan_seller_rows != 0
        ):
            raise RuntimeError(
                "订单商品明细存在无法匹配的订单、商品或卖家，"
                "本次事务将回滚。"
            )

        # ----------------------------------------------------
        # 提交事务
        # ----------------------------------------------------

        connection.commit()

        print("\n六、事务提交")
        print("-" * 95)
        print(
            "订单商品明细已成功提交到SQL Server。"
        )

        # ----------------------------------------------------
        # 提交后业务统计
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT TOP (10)
                order_id,
                COUNT_BIG(*) AS item_row_count,
                SUM(price) AS item_price_sum,
                SUM(freight_value) AS freight_sum
            FROM ods.olist_order_items
            GROUP BY order_id
            ORDER BY item_row_count DESC, order_id;
            """
        )

        order_rows = cursor.fetchall()

        print("\n七、商品明细数量最多的10个订单")
        print("-" * 95)

        print(
            f"{'order_id':<36}"
            f"{'明细数':>8}"
            f"{'商品金额':>15}"
            f"{'运费':>15}"
        )

        for (
            order_id,
            item_row_count,
            item_price_sum,
            freight_sum,
        ) in order_rows:
            print(
                f"{order_id:<36}"
                f"{int(item_row_count):>8,}"
                f"{item_price_sum:>15,.2f}"
                f"{freight_sum:>15,.2f}"
            )

        print("\n" + "=" * 95)
        print("ods.olist_order_items加载完成")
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
    print("Olist ODS订单商品明细表加载程序")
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