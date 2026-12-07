from datetime import datetime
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
    / "olist_order_reviews_dataset.csv"
)

SERVER_NAME = r"localhost"
DATABASE_NAME = "olist_dw"

TARGET_TABLE = "ods.olist_order_reviews"

BATCH_SIZE = 5000


# ============================================================
# 2. CSV字段配置
# ============================================================

CSV_COLUMNS = [
    "review_id",
    "order_id",
    "review_score",
    "review_comment_title",
    "review_comment_message",
    "review_creation_date",
    "review_answer_timestamp",
]

DATETIME_COLUMNS = [
    "review_creation_date",
    "review_answer_timestamp",
]

COMMENT_COLUMNS = [
    "review_comment_title",
    "review_comment_message",
]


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

def convert_sql_value(value):
    """
    将pandas或numpy类型转换为pyodbc可识别的Python类型。
    """

    if pd.isna(value):
        return None

    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()

    if isinstance(value, Integral):
        return int(value)

    return str(value)


# ============================================================
# 5. 读取并校验评价CSV
# ============================================================

def read_and_validate_csv():
    print("\n一、读取订单评价CSV")
    print("-" * 100)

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

    # --------------------------------------------------------
    # 必填字段空值检查
    # --------------------------------------------------------

    required_columns = [
        "review_id",
        "order_id",
        "review_score",
        "review_creation_date",
        "review_answer_timestamp",
    ]

    null_summary = (
        dataframe[required_columns]
        .isna()
        .sum()
    )

    if int(null_summary.sum()) > 0:
        raise ValueError(
            "评价表必填字段存在空值：\n"
            f"{null_summary}"
        )

    # --------------------------------------------------------
    # ID字段清理和长度检查
    # --------------------------------------------------------

    for column_name in [
        "review_id",
        "order_id",
    ]:
        dataframe[column_name] = (
            dataframe[column_name]
            .str.strip()
        )

        invalid_length_mask = (
            dataframe[column_name]
            .str.len()
            .ne(32)
        )

        invalid_length_count = int(
            invalid_length_mask.sum()
        )

        if invalid_length_count > 0:
            raise ValueError(
                f"{column_name}存在"
                f"{invalid_length_count:,}条长度不是32的记录。"
            )

    # --------------------------------------------------------
    # 评分转换与范围检查
    # --------------------------------------------------------

    review_score_numeric = pd.to_numeric(
        dataframe["review_score"],
        errors="coerce",
    )

    score_parse_failure_mask = (
        dataframe["review_score"].notna()
        & review_score_numeric.isna()
    )

    if int(score_parse_failure_mask.sum()) > 0:
        raise ValueError(
            "review_score存在无法转换为数值的记录。"
        )

    non_integer_score_mask = (
        review_score_numeric.notna()
        & (
            review_score_numeric % 1 != 0
        )
    )

    if int(non_integer_score_mask.sum()) > 0:
        raise ValueError(
            "review_score存在非整数记录。"
        )

    invalid_score_mask = (
        (review_score_numeric < 1)
        | (review_score_numeric > 5)
    )

    invalid_score_count = int(
        invalid_score_mask.sum()
    )

    if invalid_score_count > 0:
        raise ValueError(
            "review_score存在"
            f"{invalid_score_count:,}条不在1至5范围内的记录。"
        )

    dataframe["review_score"] = (
        review_score_numeric.astype("int64")
    )

    # --------------------------------------------------------
    # 评论文本长度检查
    # --------------------------------------------------------

    title_null_count = int(
        dataframe[
            "review_comment_title"
        ].isna().sum()
    )

    message_null_count = int(
        dataframe[
            "review_comment_message"
        ].isna().sum()
    )

    title_lengths = (
        dataframe[
            "review_comment_title"
        ]
        .dropna()
        .str.len()
    )

    message_lengths = (
        dataframe[
            "review_comment_message"
        ]
        .dropna()
        .str.len()
    )

    title_max_length = (
        int(title_lengths.max())
        if len(title_lengths) > 0
        else 0
    )

    message_max_length = (
        int(message_lengths.max())
        if len(message_lengths) > 0
        else 0
    )

    if title_max_length > 100:
        raise ValueError(
            "review_comment_title最大长度超过NVARCHAR(100)。"
        )

    if message_max_length > 500:
        raise ValueError(
            "review_comment_message最大长度超过NVARCHAR(500)。"
        )

    # --------------------------------------------------------
    # 时间字段解析
    # --------------------------------------------------------

    for column_name in DATETIME_COLUMNS:
        original_non_null_count = int(
            dataframe[column_name]
            .notna()
            .sum()
        )

        dataframe[column_name] = pd.to_datetime(
            dataframe[column_name],
            errors="coerce",
        )

        parsed_non_null_count = int(
            dataframe[column_name]
            .notna()
            .sum()
        )

        parse_failure_count = (
            original_non_null_count
            - parsed_non_null_count
        )

        if parse_failure_count > 0:
            raise ValueError(
                f"{column_name}存在"
                f"{parse_failure_count:,}条解析失败记录。"
            )

    # 评价提交时间不得早于创建时间
    invalid_time_order_mask = (
        dataframe["review_answer_timestamp"]
        < dataframe["review_creation_date"]
    )

    invalid_time_order_count = int(
        invalid_time_order_mask.sum()
    )

    if invalid_time_order_count > 0:
        raise ValueError(
            "存在评价提交时间早于创建时间的记录，"
            f"涉及行数：{invalid_time_order_count:,}"
        )

    # --------------------------------------------------------
    # 主键及粒度检查
    # --------------------------------------------------------

    exact_duplicate_count = int(
        dataframe.duplicated(
            keep=False,
        ).sum()
    )

    composite_duplicate_mask = (
        dataframe.duplicated(
            subset=[
                "review_id",
                "order_id",
            ],
            keep=False,
        )
    )

    composite_duplicate_count = int(
        composite_duplicate_mask.sum()
    )

    if composite_duplicate_count > 0:
        raise ValueError(
            "review_id + order_id组合存在重复，"
            f"涉及行数：{composite_duplicate_count:,}"
        )

    review_id_duplicate_mask = (
        dataframe.duplicated(
            subset=["review_id"],
            keep=False,
        )
    )

    duplicate_review_id_rows = int(
        review_id_duplicate_mask.sum()
    )

    duplicate_review_id_groups = int(
        dataframe.loc[
            review_id_duplicate_mask,
            "review_id",
        ].nunique()
    )

    multi_review_order_count = int(
        (
            dataframe
            .groupby("order_id")
            .size()
            > 1
        ).sum()
    )

    print("字段结构检查：通过")
    print("必填字段空值检查：通过")
    print("ID长度检查：通过")
    print("评分整数及范围检查：通过")
    print("评论文本长度检查：通过")
    print("时间字段解析检查：通过")
    print("评价时间先后关系检查：通过")
    print("review_id + order_id组合唯一性检查：通过")

    print(
        "评价标题空值数："
        f"{title_null_count:,}"
    )

    print(
        "评价正文空值数："
        f"{message_null_count:,}"
    )

    print(
        "评价标题最大长度："
        f"{title_max_length}"
    )

    print(
        "评价正文最大长度："
        f"{message_max_length}"
    )

    print(
        "完全重复行数："
        f"{exact_duplicate_count:,}"
    )

    print(
        "重复review_id组数："
        f"{duplicate_review_id_groups:,}"
    )

    print(
        "涉及重复review_id的行数："
        f"{duplicate_review_id_rows:,}"
    )

    print(
        "存在多条评价记录的订单数："
        f"{multi_review_order_count:,}"
    )

    print(
        "说明：review_id重复和单订单多评价均原样保留进入ODS。"
    )

    return dataframe


# ============================================================
# 6. 加载SQL Server
# ============================================================

def load_to_sqlserver(dataframe):
    print("\n二、连接SQL Server")
    print("-" * 100)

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
        # 检查目标表及字段
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT
                CASE
                    WHEN OBJECT_ID(
                        N'ods.olist_order_reviews',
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
                "目标表ods.olist_order_reviews不存在。"
            )

        cursor.execute(
            """
            SELECT COUNT_BIG(*)
            FROM sys.columns
            WHERE object_id =
                  OBJECT_ID(N'ods.olist_order_reviews')
              AND name IN
              (
                  N'review_sk',
                  N'review_id',
                  N'order_id',
                  N'review_score',
                  N'review_comment_title',
                  N'review_comment_message',
                  N'review_creation_date',
                  N'review_answer_timestamp',
                  N'source_file_name',
                  N'etl_load_time'
              );
            """
        )

        expected_column_count = int(
            cursor.fetchone()[0]
        )

        if expected_column_count != 10:
            raise RuntimeError(
                "目标表字段结构不完整，"
                f"预期10个字段，实际匹配{expected_column_count}个。"
            )

        cursor.execute(
            """
            SELECT COUNT_BIG(*)
            FROM ods.olist_order_reviews;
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
        # INSERT语句
        # review_sk、审计字段由SQL Server自动生成
        # ----------------------------------------------------

        insert_sql = """
        INSERT INTO ods.olist_order_reviews
        (
            review_id,
            order_id,
            review_score,
            review_comment_title,
            review_comment_message,
            review_creation_date,
            review_answer_timestamp
        )
        VALUES
        (
            ?, ?, ?, ?, ?, ?, ?
        );
        """

        cursor.fast_executemany = True

        total_rows = len(dataframe)
        loaded_rows = 0

        print("\n三、分批写入评价数据")
        print("-" * 100)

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
                COUNT_BIG(DISTINCT review_id)
                    AS distinct_review_ids,
                COUNT_BIG(DISTINCT order_id)
                    AS distinct_orders,
                MIN(review_sk)
                    AS minimum_review_sk,
                MAX(review_sk)
                    AS maximum_review_sk,
                SUM(
                    CASE
                        WHEN review_comment_title IS NULL
                        THEN 1
                        ELSE 0
                    END
                ) AS title_null_count,
                SUM(
                    CASE
                        WHEN review_comment_message IS NULL
                        THEN 1
                        ELSE 0
                    END
                ) AS message_null_count
            FROM ods.olist_order_reviews;
            """
        )

        (
            database_row_count,
            distinct_review_ids,
            distinct_orders,
            minimum_review_sk,
            maximum_review_sk,
            title_null_count,
            message_null_count,
        ) = cursor.fetchone()

        database_row_count = int(
            database_row_count
        )

        print("\n四、提交前数据核对")
        print("-" * 100)

        print(
            f"CSV数据行数：{len(dataframe):,}"
        )

        print(
            "数据库数据行数："
            f"{database_row_count:,}"
        )

        print(
            "数据库review_id唯一值数："
            f"{int(distinct_review_ids):,}"
        )

        print(
            "数据库涉及订单数："
            f"{int(distinct_orders):,}"
        )

        print(
            "review_sk最小值："
            f"{int(minimum_review_sk):,}"
        )

        print(
            "review_sk最大值："
            f"{int(maximum_review_sk):,}"
        )

        print(
            "数据库评价标题空值数："
            f"{int(title_null_count):,}"
        )

        print(
            "数据库评价正文空值数："
            f"{int(message_null_count):,}"
        )

        if database_row_count != len(dataframe):
            raise RuntimeError(
                "数据库行数与CSV行数不一致，"
                "本次事务将回滚。"
            )

        # 检查复合业务键是否唯一
        cursor.execute(
            """
            SELECT COUNT_BIG(*)
            FROM
            (
                SELECT
                    review_id,
                    order_id
                FROM ods.olist_order_reviews
                GROUP BY
                    review_id,
                    order_id
            ) AS unique_review_orders;
            """
        )

        composite_key_count = int(
            cursor.fetchone()[0]
        )

        print(
            "review_id + order_id唯一组合数："
            f"{composite_key_count:,}"
        )

        if composite_key_count != database_row_count:
            raise RuntimeError(
                "数据库中的review_id + order_id组合存在重复，"
                "本次事务将回滚。"
            )

        # ----------------------------------------------------
        # 订单关联完整性检查
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT COUNT_BIG(*)
            FROM ods.olist_order_reviews AS reviews

            LEFT JOIN ods.olist_orders AS orders
                ON reviews.order_id =
                   orders.order_id

            WHERE orders.order_id IS NULL;
            """
        )

        orphan_order_count = int(
            cursor.fetchone()[0]
        )

        print("\n五、关联完整性核对")
        print("-" * 100)

        print(
            "无法匹配订单的评价记录数："
            f"{orphan_order_count:,}"
        )

        if orphan_order_count != 0:
            raise RuntimeError(
                "评价数据存在无法匹配的订单，"
                "本次事务将回滚。"
            )

        # ----------------------------------------------------
        # 提交事务
        # ----------------------------------------------------

        connection.commit()

        print("\n六、事务提交")
        print("-" * 100)

        print(
            "评价数据已成功提交到SQL Server。"
        )

        # ----------------------------------------------------
        # 提交后评价统计
        # ----------------------------------------------------

        cursor.execute(
            """
            SELECT
                review_score,
                COUNT_BIG(*) AS review_count,
                CAST(
                    COUNT_BIG(*) * 100.0
                    / SUM(COUNT_BIG(*)) OVER ()
                    AS DECIMAL(10, 2)
                ) AS review_rate_percent
            FROM ods.olist_order_reviews
            GROUP BY review_score
            ORDER BY review_score DESC;
            """
        )

        score_rows = cursor.fetchall()

        print("\n七、评价分数分布")
        print("-" * 100)

        print(
            f"{'评分':<10}"
            f"{'评价数':>15}"
            f"{'占比':>15}"
        )

        for (
            review_score,
            review_count,
            review_rate_percent,
        ) in score_rows:
            print(
                f"{int(review_score):<10}"
                f"{int(review_count):>15,}"
                f"{review_rate_percent:>14.2f}%"
            )

        cursor.execute(
            """
            SELECT COUNT_BIG(*)
            FROM
            (
                SELECT order_id
                FROM ods.olist_order_reviews
                GROUP BY order_id
                HAVING COUNT_BIG(*) > 1
            ) AS multi_review_orders;
            """
        )

        database_multi_review_orders = int(
            cursor.fetchone()[0]
        )

        cursor.execute(
            """
            SELECT COUNT_BIG(*)
            FROM
            (
                SELECT review_id
                FROM ods.olist_order_reviews
                GROUP BY review_id
                HAVING COUNT_BIG(*) > 1
            ) AS duplicate_review_ids;
            """
        )

        database_duplicate_review_groups = int(
            cursor.fetchone()[0]
        )

        print("\n八、评价粒度补充检查")
        print("-" * 100)

        print(
            "重复review_id组数："
            f"{database_duplicate_review_groups:,}"
        )

        print(
            "存在多条评价记录的订单数："
            f"{database_multi_review_orders:,}"
        )

        print("\n" + "=" * 100)
        print("ods.olist_order_reviews加载完成")
        print("=" * 100)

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
    print("=" * 100)
    print("Olist ODS订单评价表加载程序")
    print("=" * 100)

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