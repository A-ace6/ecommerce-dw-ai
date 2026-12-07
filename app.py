import json
import re
import sys
import time
from datetime import datetime

import altair as alt
import matplotlib
import pandas as pd
import pyodbc
import streamlit as st
from openai import OpenAI


# ============================================================
# 1. 页面配置
# ============================================================

st.set_page_config(
    page_title="电商数据仓库 AI 分析",
    page_icon="📊",
    layout="wide",
)


# ============================================================
# 2. SQL Server 配置
# ============================================================

SERVER_NAME = r"localhost"
DATABASE_NAME = "olist_dw"


def get_connection_string() -> str:
    """生成 SQL Server 连接字符串。"""

    installed_drivers = pyodbc.drivers()

    preferred_drivers = [
        "ODBC Driver 18 for SQL Server",
        "ODBC Driver 17 for SQL Server",
    ]

    selected_driver = next(
        (
            driver
            for driver in preferred_drivers
            if driver in installed_drivers
        ),
        None,
    )

    if selected_driver is None:
        raise RuntimeError(
            "没有找到 ODBC Driver 18 或 "
            "ODBC Driver 17 for SQL Server。"
        )

    return (
        f"DRIVER={{{selected_driver}}};"
        f"SERVER={SERVER_NAME};"
        f"DATABASE={DATABASE_NAME};"
        "Trusted_Connection=yes;"
        "Encrypt=yes;"
        "TrustServerCertificate=yes;"
    )


def read_connection_information() -> dict:
    """读取数据库连接信息。"""

    with pyodbc.connect(
        get_connection_string(),
        timeout=10,
    ) as connection:
        cursor = connection.cursor()

        cursor.execute(
            """
            SELECT
                @@SERVERNAME AS server_name,
                DB_NAME() AS database_name,
                SUSER_SNAME() AS login_name;
            """
        )

        server_name, database_name, login_name = cursor.fetchone()

        cursor.execute(
            """
            SELECT COUNT(*)
            FROM sys.schemas
            WHERE name IN
            (
                'ods',
                'dwd',
                'dws',
                'ads',
                'audit'
            );
            """
        )

        schema_count = cursor.fetchone()[0]

    return {
        "server_name": server_name,
        "database_name": database_name,
        "login_name": login_name,
        "schema_count": schema_count,
    }


# ============================================================
# 3. 数据仓库读取函数
# ============================================================

@st.cache_data(
    ttl=300,
    show_spinner=False,
)
def read_business_overview() -> dict:
    """从 ADS 层读取经营总览指标。"""

    sql = """
        SELECT
            SUM(
                CAST(order_count AS BIGINT)
            ) AS order_count,

            SUM(
                CAST(item_price_amount AS DECIMAL(19, 2))
            ) AS item_price_amount,

            SUM(
                CAST(payment_amount AS DECIMAL(19, 2))
            ) AS payment_amount,

            CAST(
                SUM(
                    CAST(payment_amount AS DECIMAL(19, 4))
                )
                /
                NULLIF(
                    SUM(
                        CAST(
                            payment_order_count
                            AS DECIMAL(19, 4)
                        )
                    ),
                    0
                )
                AS DECIMAL(19, 2)
            ) AS average_order_payment

        FROM ads.ads_business_overview;
    """

    with pyodbc.connect(
        get_connection_string(),
        timeout=10,
    ) as connection:
        cursor = connection.cursor()
        cursor.execute(sql)

        column_names = [
            column[0]
            for column in cursor.description
        ]

        row = cursor.fetchone()

    if row is None:
        raise RuntimeError(
            "ads.ads_business_overview 没有返回数据。"
        )

    return dict(
        zip(
            column_names,
            row,
        )
    )


@st.cache_data(
    ttl=300,
    show_spinner=False,
)
def read_risk_overview() -> dict:
    """从 ADS 层读取经营风险指标。"""

    sql = """
        SELECT
            SUM(
                CAST(order_count AS BIGINT)
            ) AS order_count,

            SUM(
                CAST(canceled_order_count AS BIGINT)
            ) AS canceled_order_count,

            SUM(
                CAST(late_delivery_order_count AS BIGINT)
            ) AS late_delivery_order_count,

            SUM(
                CAST(
                    delivery_evaluable_order_count
                    AS BIGINT
                )
            ) AS delivery_evaluable_order_count,

            SUM(
                CAST(
                    amount_mismatch_order_count
                    AS BIGINT
                )
            ) AS amount_mismatch_order_count,

            SUM(
                CAST(
                    time_anomaly_order_count
                    AS BIGINT
                )
            ) AS time_anomaly_order_count

        FROM ads.ads_business_overview;
    """

    with pyodbc.connect(
        get_connection_string(),
        timeout=10,
    ) as connection:

        cursor = connection.cursor()
        cursor.execute(sql)

        column_names = [
            column[0]
            for column in cursor.description
        ]

        row = cursor.fetchone()

    if row is None:
        raise RuntimeError(
            "没有读取到经营风险指标。"
        )

    result = dict(
        zip(
            column_names,
            row,
        )
    )

    order_count = int(
        result["order_count"] or 0
    )

    delivery_evaluable_order_count = int(
        result["delivery_evaluable_order_count"] or 0
    )

    result["canceled_rate"] = (
        int(result["canceled_order_count"] or 0)
        / order_count
        if order_count > 0
        else 0
    )

    result["late_delivery_rate"] = (
        int(result["late_delivery_order_count"] or 0)
        / delivery_evaluable_order_count
        if delivery_evaluable_order_count > 0
        else 0
    )

    result["amount_mismatch_rate"] = (
        int(result["amount_mismatch_order_count"] or 0)
        / order_count
        if order_count > 0
        else 0
    )

    result["time_anomaly_rate"] = (
        int(result["time_anomaly_order_count"] or 0)
        / order_count
        if order_count > 0
        else 0
    )

    return result


@st.cache_data(
    ttl=300,
    show_spinner=False,
)
def read_monthly_order_trend() -> pd.DataFrame:
    """从 ADS 层读取月度订单趋势。"""

    sql = """
        SELECT
            month_start_date,
            SUM(
                CAST(order_count AS BIGINT)
            ) AS order_count
        FROM ads.ads_business_overview
        GROUP BY month_start_date
        ORDER BY month_start_date;
    """

    with pyodbc.connect(
        get_connection_string(),
        timeout=10,
    ) as connection:
        cursor = connection.cursor()
        cursor.execute(sql)

        column_names = [
            column[0]
            for column in cursor.description
        ]

        records = [
            tuple(row)
            for row in cursor.fetchall()
        ]

    monthly_data = pd.DataFrame(
        records,
        columns=column_names,
    )

    if monthly_data.empty:
        raise RuntimeError(
            "没有读取到月度订单趋势数据。"
        )

    monthly_data["month_start_date"] = pd.to_datetime(
        monthly_data["month_start_date"],
        errors="coerce",
    )

    monthly_data["order_count"] = pd.to_numeric(
        monthly_data["order_count"],
        errors="coerce",
    ).fillna(0)

    return monthly_data


@st.cache_data(
    ttl=300,
    show_spinner=False,
)
def read_top_category_diagnosis() -> pd.DataFrame:
    """读取商品成交额最高的10个品类及其差评表现。"""

    sql = """
        SELECT TOP (10)
            product_category_name_en,

            SUM(
                CAST(item_price_amount AS DECIMAL(19, 2))
            ) AS sales_amount,

            SUM(
                CAST(reviewed_order_count AS BIGINT)
            ) AS reviewed_order_count,

            SUM(
                CAST(negative_review_order_count AS BIGINT)
            ) AS negative_review_order_count,

            CAST(
                SUM(
                    CAST(
                        negative_review_order_count
                        AS DECIMAL(19, 4)
                    )
                )
                /
                NULLIF(
                    SUM(
                        CAST(
                            reviewed_order_count
                            AS DECIMAL(19, 4)
                        )
                    ),
                    0
                )
                AS DECIMAL(19, 4)
            ) AS negative_review_rate

        FROM ads.ads_product_diagnosis

        WHERE ISNULL(
            is_unknown_category,
            0
        ) = 0

        GROUP BY product_category_name_en

        HAVING SUM(
            CAST(reviewed_order_count AS BIGINT)
        ) >= 100

        ORDER BY sales_amount DESC;
    """

    with pyodbc.connect(
        get_connection_string(),
        timeout=10,
    ) as connection:
        cursor = connection.cursor()
        cursor.execute(sql)

        column_names = [
            column[0]
            for column in cursor.description
        ]

        records = [
            tuple(row)
            for row in cursor.fetchall()
        ]

    category_data = pd.DataFrame(
        records,
        columns=column_names,
    )

    if category_data.empty:
        raise RuntimeError(
            "没有读取到品类诊断数据。"
        )

    numeric_columns = [
        "sales_amount",
        "reviewed_order_count",
        "negative_review_order_count",
        "negative_review_rate",
    ]

    for column_name in numeric_columns:
        category_data[column_name] = pd.to_numeric(
            category_data[column_name],
            errors="coerce",
        ).fillna(0)

    return category_data
@st.cache_data(
    ttl=300,
    show_spinner=False,
)
def read_top_seller_delivery_risk() -> pd.DataFrame:
    """读取延迟配送风险最高的商家。"""

    sql = """
        SELECT TOP (15)
            seller_id,

            SUM(
                CAST(item_price_amount AS DECIMAL(19, 2))
            ) AS sales_amount,

            SUM(
                CAST(
                    delivery_evaluable_order_count
                    AS BIGINT
                )
            ) AS delivery_evaluable_order_count,

            SUM(
                CAST(
                    late_delivery_order_count
                    AS BIGINT
                )
            ) AS late_delivery_order_count,

            CAST(
                SUM(
                    CAST(
                        late_delivery_order_count
                        AS DECIMAL(19, 4)
                    )
                )
                /
                NULLIF(
                    SUM(
                        CAST(
                            delivery_evaluable_order_count
                            AS DECIMAL(19, 4)
                        )
                    ),
                    0
                )
                AS DECIMAL(19, 4)
            ) AS late_delivery_rate

        FROM ads.ads_seller_delivery

        GROUP BY seller_id

        HAVING SUM(
            CAST(
                delivery_evaluable_order_count
                AS BIGINT
            )
        ) >= 10

        ORDER BY
            late_delivery_rate DESC,
            delivery_evaluable_order_count DESC,
            seller_id ASC;
    """

    with pyodbc.connect(
        get_connection_string(),
        timeout=10,
    ) as connection:

        cursor = connection.cursor()
        cursor.execute(sql)

        column_names = [
            column[0]
            for column in cursor.description
        ]

        records = [
            tuple(row)
            for row in cursor.fetchall()
        ]

    seller_data = pd.DataFrame(
        records,
        columns=column_names,
    )

    if seller_data.empty:
        raise RuntimeError(
            "没有读取到商家配送风险数据。"
        )

    numeric_columns = [
        "sales_amount",
        "delivery_evaluable_order_count",
        "late_delivery_order_count",
        "late_delivery_rate",
    ]

    for column_name in numeric_columns:
        seller_data[column_name] = pd.to_numeric(
            seller_data[column_name],
            errors="coerce",
        ).fillna(0)

    return seller_data



@st.cache_data(
    ttl=300,
    show_spinner=False,
)
def read_customer_segment_summary() -> pd.DataFrame:
    """读取 RFM 客户分群规模与消费贡献。"""

    sql = """
        SELECT
            rfm_segment,

            COUNT(
                DISTINCT customer_unique_id
            ) AS customer_count,

            SUM(
                CAST(
                    cumulative_payment_amount
                    AS DECIMAL(19, 2)
                )
            ) AS payment_amount,

            CAST(
                SUM(
                    CAST(
                        cumulative_payment_amount
                        AS DECIMAL(19, 4)
                    )
                )
                /
                NULLIF(
                    COUNT(
                        DISTINCT customer_unique_id
                    ),
                    0
                )
                AS DECIMAL(19, 2)
            ) AS average_payment_per_customer

        FROM ads.ads_customer_segment

        WHERE rfm_segment IS NOT NULL

        GROUP BY rfm_segment

        ORDER BY customer_count DESC;
    """

    with pyodbc.connect(
        get_connection_string(),
        timeout=10,
    ) as connection:
        cursor = connection.cursor()
        cursor.execute(sql)

        column_names = [
            column[0]
            for column in cursor.description
        ]

        records = [
            tuple(row)
            for row in cursor.fetchall()
        ]

    customer_segment_data = pd.DataFrame(
        records,
        columns=column_names,
    )

    if customer_segment_data.empty:
        raise RuntimeError(
            "没有读取到 RFM 客户分群数据。"
        )

    numeric_columns = [
        "customer_count",
        "payment_amount",
        "average_payment_per_customer",
    ]

    for column_name in numeric_columns:
        customer_segment_data[column_name] = pd.to_numeric(
            customer_segment_data[column_name],
            errors="coerce",
        ).fillna(0)

    total_customer_count = float(
        customer_segment_data["customer_count"].sum()
    )

    total_payment_amount = float(
        customer_segment_data["payment_amount"].sum()
    )

    if total_customer_count > 0:
        customer_segment_data[
            "customer_count_rate"
        ] = (
            customer_segment_data["customer_count"]
            / total_customer_count
        )
    else:
        customer_segment_data[
            "customer_count_rate"
        ] = 0.0

    if total_payment_amount > 0:
        customer_segment_data[
            "payment_contribution_rate"
        ] = (
            customer_segment_data["payment_amount"]
            / total_payment_amount
        )
    else:
        customer_segment_data[
            "payment_contribution_rate"
        ] = 0.0

    return customer_segment_data


@st.cache_data(
    ttl=300,
    show_spinner=False,
)
def read_region_summary() -> pd.DataFrame:
    """读取各州经营规模、支付与履约表现。"""

    sql = """
        SELECT
            customer_state,

            SUM(
                CAST(order_count AS BIGINT)
            ) AS order_count,

            SUM(
                CAST(payment_order_count AS BIGINT)
            ) AS payment_order_count,

            SUM(
                CAST(payment_amount AS DECIMAL(19, 2))
            ) AS payment_amount,

            CAST(
                SUM(
                    CAST(payment_amount AS DECIMAL(19, 4))
                )
                /
                NULLIF(
                    SUM(
                        CAST(
                            payment_order_count
                            AS DECIMAL(19, 4)
                        )
                    ),
                    0
                )
                AS DECIMAL(19, 2)
            ) AS average_order_payment,

            SUM(
                CAST(
                    delivery_evaluable_order_count
                    AS BIGINT
                )
            ) AS delivery_evaluable_order_count,

            SUM(
                CAST(
                    late_delivery_order_count
                    AS BIGINT
                )
            ) AS late_delivery_order_count,

            CAST(
                SUM(
                    CAST(
                        late_delivery_order_count
                        AS DECIMAL(19, 4)
                    )
                )
                /
                NULLIF(
                    SUM(
                        CAST(
                            delivery_evaluable_order_count
                            AS DECIMAL(19, 4)
                        )
                    ),
                    0
                )
                AS DECIMAL(19, 4)
            ) AS late_delivery_rate,

            CAST(
                SUM(
                    CAST(
                        COALESCE(average_delivery_days, 0)
                        * delivery_evaluable_order_count
                        AS DECIMAL(19, 4)
                    )
                )
                /
                NULLIF(
                    SUM(
                        CAST(
                            delivery_evaluable_order_count
                            AS DECIMAL(19, 4)
                        )
                    ),
                    0
                )
                AS DECIMAL(19, 2)
            ) AS average_delivery_days

        FROM ads.ads_business_overview

        WHERE customer_state IS NOT NULL

        GROUP BY customer_state

        ORDER BY order_count DESC;
    """

    with pyodbc.connect(
        get_connection_string(),
        timeout=10,
    ) as connection:
        cursor = connection.cursor()
        cursor.execute(sql)

        column_names = [
            column[0]
            for column in cursor.description
        ]

        records = [
            tuple(row)
            for row in cursor.fetchall()
        ]

    region_data = pd.DataFrame(
        records,
        columns=column_names,
    )

    if region_data.empty:
        raise RuntimeError(
            "没有读取到区域经营数据。"
        )

    numeric_columns = [
        "order_count",
        "payment_order_count",
        "payment_amount",
        "average_order_payment",
        "delivery_evaluable_order_count",
        "late_delivery_order_count",
        "late_delivery_rate",
        "average_delivery_days",
    ]

    for column_name in numeric_columns:
        region_data[column_name] = pd.to_numeric(
            region_data[column_name],
            errors="coerce",
        ).fillna(0)

    return region_data


# ============================================================
# 4. 经营洞察计算函数
# ============================================================

def build_monthly_order_insight(
    monthly_data: pd.DataFrame,
) -> dict:
    """剔除末尾不完整月份，并生成月度订单洞察。"""

    valid_data = monthly_data.copy()

    valid_data["month_start_date"] = pd.to_datetime(
        valid_data["month_start_date"],
        errors="coerce",
    )

    valid_data["order_count"] = pd.to_numeric(
        valid_data["order_count"],
        errors="coerce",
    ).fillna(0)

    valid_data = (
        valid_data[
            valid_data["month_start_date"].notna()
            & valid_data["order_count"].gt(0)
        ]
        .sort_values("month_start_date")
        .reset_index(drop=True)
    )

    if len(valid_data) < 2:
        raise RuntimeError(
            "有效月份不足，无法生成月度趋势洞察。"
        )

    complete_data = valid_data.copy()
    excluded_months = []

    while len(complete_data) >= 8:
        latest_candidate = complete_data.iloc[-1]

        history_start = max(
            0,
            len(complete_data) - 13,
        )

        history_data = complete_data.iloc[
            history_start:-1
        ]

        if len(history_data) < 6:
            break

        historical_median = float(
            history_data["order_count"].median()
        )

        completeness_threshold = max(
            100.0,
            historical_median * 0.20,
        )

        latest_candidate_count = float(
            latest_candidate["order_count"]
        )

        if latest_candidate_count >= completeness_threshold:
            break

        excluded_months.append(
            latest_candidate[
                "month_start_date"
            ].strftime("%Y-%m")
        )

        complete_data = (
            complete_data.iloc[:-1]
            .reset_index(drop=True)
        )

    if len(complete_data) < 2:
        raise RuntimeError(
            "剔除不完整月份后，有效月份不足。"
        )

    latest_row = complete_data.iloc[-1]
    previous_row = complete_data.iloc[-2]

    latest_order_count = float(
        latest_row["order_count"]
    )

    previous_order_count = float(
        previous_row["order_count"]
    )

    if previous_order_count > 0:
        month_over_month_rate = (
            latest_order_count - previous_order_count
        ) / previous_order_count
    else:
        month_over_month_rate = None

    peak_row = complete_data.loc[
        complete_data["order_count"].idxmax()
    ]

    average_order_count = float(
        complete_data["order_count"].mean()
    )

    if average_order_count > 0:
        average_difference_rate = (
            latest_order_count - average_order_count
        ) / average_order_count
    else:
        average_difference_rate = 0.0

    if month_over_month_rate is None:
        trend_description = "无法计算环比变化"
    elif month_over_month_rate > 0.05:
        trend_description = "订单量明显增长"
    elif month_over_month_rate < -0.05:
        trend_description = "订单量明显下降"
    else:
        trend_description = "订单量基本稳定"

    return {
        "latest_month": latest_row[
            "month_start_date"
        ].strftime("%Y-%m"),
        "latest_order_count": int(
            latest_order_count
        ),
        "previous_month": previous_row[
            "month_start_date"
        ].strftime("%Y-%m"),
        "month_over_month_rate": month_over_month_rate,
        "peak_month": peak_row[
            "month_start_date"
        ].strftime("%Y-%m"),
        "peak_order_count": int(
            peak_row["order_count"]
        ),
        "average_order_count": average_order_count,
        "average_difference_rate": average_difference_rate,
        "trend_description": trend_description,
        "excluded_months": excluded_months,
    }


# ============================================================
# 5. 格式化函数
# ============================================================

def format_integer(value) -> str:
    """格式化整数。"""

    return f"{int(value or 0):,}"


def format_currency(value) -> str:
    """格式化巴西雷亚尔金额。"""

    return f"R$ {float(value or 0):,.2f}"



def build_metric_dictionary() -> pd.DataFrame:
    """构建当前应用可用的指标字典。"""

    metric_records = [
        {
            "metric_code": "order_count",
            "metric_name": "订单数",
            "definition": "去重后的订单数量汇总口径。",
            "calculation_rule": "SUM(order_count)",
            "unit": "单",
            "source_table": "ads.ads_business_overview",
            "supported_dimensions": "月份、客户州",
            "usage_boundary": "不等同于商品明细行数。",
        },
        {
            "metric_code": "item_price_amount",
            "metric_name": "商品成交额",
            "definition": "订单商品价格金额的汇总值。",
            "calculation_rule": "SUM(item_price_amount)",
            "unit": "R$",
            "source_table": "ads.ads_business_overview / ads.ads_product_diagnosis / ads.ads_seller_delivery",
            "supported_dimensions": "月份、客户州、品类、商家",
            "usage_boundary": "仅表示商品价格金额，不自行解释为利润或客户支付总额。",
        },
        {
            "metric_code": "payment_amount",
            "metric_name": "客户支付金额",
            "definition": "支付事实表中支付金额的汇总值。",
            "calculation_rule": "SUM(payment_amount)",
            "unit": "R$",
            "source_table": "ads.ads_business_overview",
            "supported_dimensions": "月份、客户州",
            "usage_boundary": "当前上下文未提供支付金额构成，不得自行解释是否包含运费、税费或优惠。",
        },
        {
            "metric_code": "average_order_payment",
            "metric_name": "平均订单支付金额",
            "definition": "客户支付金额除以有支付记录的订单数。",
            "calculation_rule": "SUM(payment_amount) / SUM(payment_order_count)",
            "unit": "R$/单",
            "source_table": "ads.ads_business_overview",
            "supported_dimensions": "整体、客户州",
            "usage_boundary": "分母为有支付记录的订单数。",
        },
        {
            "metric_code": "canceled_order_count",
            "metric_name": "取消订单数",
            "definition": "订单状态被识别为取消的订单数量。",
            "calculation_rule": "SUM(canceled_order_count)",
            "unit": "单",
            "source_table": "ads.ads_business_overview",
            "supported_dimensions": "整体、月份、客户州",
            "usage_boundary": "当前上下文不包含取消原因。",
        },
        {
            "metric_code": "canceled_rate",
            "metric_name": "取消率",
            "definition": "取消订单数占订单数的比例。",
            "calculation_rule": "SUM(canceled_order_count) / SUM(order_count)",
            "unit": "%",
            "source_table": "ads.ads_business_overview",
            "supported_dimensions": "整体",
            "usage_boundary": "只描述比例，不代表取消原因或责任归属。",
        },
        {
            "metric_code": "late_delivery_order_count",
            "metric_name": "延迟配送订单数",
            "definition": "实际送达时间晚于预计送达时间的可评价配送订单数。",
            "calculation_rule": "SUM(late_delivery_order_count)",
            "unit": "单",
            "source_table": "ads.ads_business_overview / ads.ads_seller_delivery",
            "supported_dimensions": "整体、客户州、商家",
            "usage_boundary": "仅限具有可评价配送时间的订单样本。",
        },
        {
            "metric_code": "late_delivery_rate",
            "metric_name": "延迟配送率",
            "definition": "延迟配送订单数占可评价配送订单数的比例。",
            "calculation_rule": "SUM(late_delivery_order_count) / SUM(delivery_evaluable_order_count)",
            "unit": "%",
            "source_table": "ads.ads_business_overview / ads.ads_seller_delivery",
            "supported_dimensions": "整体、客户州、商家",
            "usage_boundary": "分母不是全部订单；不能直接推断其与差评存在因果关系。",
        },
        {
            "metric_code": "average_delivery_days",
            "metric_name": "平均配送天数",
            "definition": "按可评价配送订单数加权后的平均配送时长。",
            "calculation_rule": "SUM(average_delivery_days × delivery_evaluable_order_count) / SUM(delivery_evaluable_order_count)",
            "unit": "天",
            "source_table": "ads.ads_business_overview",
            "supported_dimensions": "客户州",
            "usage_boundary": "区域汇总使用订单样本加权，不使用简单平均。",
        },
        {
            "metric_code": "amount_mismatch_order_count",
            "metric_name": "金额异常订单数",
            "definition": "被数据质量规则识别为金额不一致的订单数。",
            "calculation_rule": "SUM(amount_mismatch_order_count)",
            "unit": "单",
            "source_table": "ads.ads_business_overview",
            "supported_dimensions": "整体",
            "usage_boundary": "异常不等同于欺诈，需结合明细复核。",
        },
        {
            "metric_code": "amount_mismatch_rate",
            "metric_name": "金额异常率",
            "definition": "金额异常订单数占订单数的比例。",
            "calculation_rule": "SUM(amount_mismatch_order_count) / SUM(order_count)",
            "unit": "%",
            "source_table": "ads.ads_business_overview",
            "supported_dimensions": "整体",
            "usage_boundary": "仅表示规则命中比例。",
        },
        {
            "metric_code": "time_anomaly_order_count",
            "metric_name": "时间异常订单数",
            "definition": "被时间顺序或时间逻辑规则识别为异常的订单数。",
            "calculation_rule": "SUM(time_anomaly_order_count)",
            "unit": "单",
            "source_table": "ads.ads_business_overview",
            "supported_dimensions": "整体",
            "usage_boundary": "当前上下文不提供具体异常类型。",
        },
        {
            "metric_code": "time_anomaly_rate",
            "metric_name": "时间异常率",
            "definition": "时间异常订单数占订单数的比例。",
            "calculation_rule": "SUM(time_anomaly_order_count) / SUM(order_count)",
            "unit": "%",
            "source_table": "ads.ads_business_overview",
            "supported_dimensions": "整体",
            "usage_boundary": "仅表示规则命中比例。",
        },
        {
            "metric_code": "negative_review_rate",
            "metric_name": "差评率",
            "definition": "差评订单数占已评价订单数的比例。",
            "calculation_rule": "SUM(negative_review_order_count) / SUM(reviewed_order_count)",
            "unit": "%",
            "source_table": "ads.ads_product_diagnosis",
            "supported_dimensions": "品类",
            "usage_boundary": "当前上下文不能证明差评由配送、质量或描述中的某一因素导致。",
        },
        {
            "metric_code": "customer_count",
            "metric_name": "客户数",
            "definition": "按 customer_unique_id 去重后的客户数量。",
            "calculation_rule": "COUNT(DISTINCT customer_unique_id)",
            "unit": "人",
            "source_table": "ads.ads_customer_segment",
            "supported_dimensions": "RFM客户分群",
            "usage_boundary": "使用唯一客户标识，不使用订单级 customer_id 直接计数。",
        },
        {
            "metric_code": "customer_count_rate",
            "metric_name": "客户人数占比",
            "definition": "某分群客户数占全部分群客户数的比例。",
            "calculation_rule": "分群客户数 / 全部分群客户数",
            "unit": "%",
            "source_table": "ads.ads_customer_segment + Python计算",
            "supported_dimensions": "RFM客户分群",
            "usage_boundary": "表示人数结构，禁止与消费贡献率混用。",
        },
        {
            "metric_code": "cumulative_payment_amount",
            "metric_name": "客户分群累计支付金额",
            "definition": "RFM分群内客户累计支付金额的汇总值。",
            "calculation_rule": "SUM(cumulative_payment_amount)",
            "unit": "R$",
            "source_table": "ads.ads_customer_segment",
            "supported_dimensions": "RFM客户分群",
            "usage_boundary": "用于分群价值分析，不代表利润。",
        },
        {
            "metric_code": "average_payment_per_customer",
            "metric_name": "人均支付金额",
            "definition": "分群累计支付金额除以分群去重客户数。",
            "calculation_rule": "SUM(cumulative_payment_amount) / COUNT(DISTINCT customer_unique_id)",
            "unit": "R$/人",
            "source_table": "ads.ads_customer_segment",
            "supported_dimensions": "RFM客户分群",
            "usage_boundary": "不是平均订单支付金额。",
        },
        {
            "metric_code": "payment_contribution_rate",
            "metric_name": "消费贡献率",
            "definition": "某分群累计支付金额占全部分群累计支付金额的比例。",
            "calculation_rule": "分群累计支付金额 / 全部分群累计支付金额",
            "unit": "%",
            "source_table": "ads.ads_customer_segment + Python计算",
            "supported_dimensions": "RFM客户分群",
            "usage_boundary": "表示金额贡献，禁止写成客户人数占比。",
        },
    ]

    return pd.DataFrame(metric_records)


def build_metric_dictionary_context(
    metric_dictionary: pd.DataFrame,
) -> str:
    """把指标字典转换为简洁的模型上下文。"""

    context_lines = []

    for row in metric_dictionary.itertuples(index=False):
        context_lines.append(
            "- "
            f"{row.metric_name}（{row.metric_code}）："
            f"定义={row.definition}；"
            f"计算={row.calculation_rule}；"
            f"单位={row.unit}；"
            f"支持维度={row.supported_dimensions}；"
            f"边界={row.usage_boundary}"
        )

    return "\n".join(context_lines)


def build_complete_business_context(
    business_overview: dict,
    risk_overview: dict,
    monthly_insight: dict,
    top_category_data: pd.DataFrame,
    seller_risk_data: pd.DataFrame,
    customer_segment_data: pd.DataFrame,
    region_data: pd.DataFrame,
    metric_dictionary: pd.DataFrame,
) -> str:
    """把各主题指标整理成供 DeepSeek 使用的完整业务上下文。"""
    historical_average_difference_text = (
        f"{float(
            monthly_insight['average_difference_rate']
        ):+.2%}"
    )
    month_over_month_rate = monthly_insight[
        "month_over_month_rate"
    ]

    if month_over_month_rate is None:
        month_over_month_text = "无法计算"
    else:
        month_over_month_text = (
            f"{month_over_month_rate:+.2%}"
        )

    excluded_months_text = (
        "、".join(
            sorted(
                monthly_insight["excluded_months"]
            )
        )
        or "无"
    )

    category_context_lines = []

    for row in top_category_data.itertuples(
        index=False
    ):
        category_context_lines.append(
            "- "
            f"{row.product_category_name_en}："
            f"商品成交额 "
            f"{format_currency(row.sales_amount)}，"
            f"已评价订单 "
            f"{int(row.reviewed_order_count):,} 单，"
            f"差评订单 "
            f"{int(row.negative_review_order_count):,} 单，"
            f"差评率 "
            f"{float(row.negative_review_rate):.2%}"
        )

    category_context = "\n".join(
        category_context_lines
    )

    seller_context_lines = []

    for row in seller_risk_data.itertuples(
        index=False
    ):
        seller_context_lines.append(
            "- 商家ID "
            f"{row.seller_id}："
            f"商品成交额 "
            f"{format_currency(row.sales_amount)}，"
            f"可评价配送订单 "
            f"{int(row.delivery_evaluable_order_count):,} 单，"
            f"延迟配送订单 "
            f"{int(row.late_delivery_order_count):,} 单，"
            f"延迟配送率 "
            f"{float(row.late_delivery_rate):.2%}"
        )

    seller_context = "\n".join(
        seller_context_lines
    )

    customer_context_lines = []

    for row in customer_segment_data.itertuples(
        index=False
    ):
        customer_context_lines.append(
            "- "
            f"{row.rfm_segment}："
            f"客户数 "
            f"{int(row.customer_count):,} 人，"
            f"客户人数占比 "
            f"{float(row.customer_count_rate):.2%}，"
            f"累计支付金额 "
            f"{format_currency(row.payment_amount)}，"
            f"人均支付金额 "
            f"{format_currency(
                row.average_payment_per_customer
            )}，"
            f"消费贡献率 "
            f"{float(
                row.payment_contribution_rate
            ):.2%}"
        )

    customer_context = "\n".join(
        customer_context_lines
    )

    region_context_lines = []

    for row in region_data.itertuples(
        index=False
    ):
        region_context_lines.append(
            "- "
            f"{row.customer_state}："
            f"订单数 "
            f"{int(row.order_count):,} 单，"
            f"客户支付金额 "
            f"{format_currency(row.payment_amount)}，"
            f"平均订单支付金额 "
            f"{format_currency(row.average_order_payment)}，"
            f"可评价配送订单 "
            f"{int(row.delivery_evaluable_order_count):,} 单，"
            f"延迟配送订单 "
            f"{int(row.late_delivery_order_count):,} 单，"
            f"延迟配送率 "
            f"{float(row.late_delivery_rate):.2%}，"
            f"平均配送天数 "
            f"{float(row.average_delivery_days):.2f} 天"
        )

    region_context = "\n".join(
        region_context_lines
    )

    metric_dictionary_context = (
        build_metric_dictionary_context(
            metric_dictionary
        )
    )

    return f"""
累计经营指标：
- 累计订单数：{format_integer(
    business_overview["order_count"]
)} 单
- 累计商品成交额：{format_currency(
    business_overview["item_price_amount"]
)}
- 累计客户支付金额：{format_currency(
    business_overview["payment_amount"]
)}
- 平均订单支付金额：{format_currency(
    business_overview["average_order_payment"]
)}

经营风险指标：
- 取消订单数：{format_integer(
    risk_overview["canceled_order_count"]
)} 单
- 取消率：{risk_overview["canceled_rate"]:.2%}
- 延迟配送订单数：{format_integer(
    risk_overview["late_delivery_order_count"]
)} 单
- 可评价配送订单数：{format_integer(
    risk_overview["delivery_evaluable_order_count"]
)} 单
- 延迟配送率：{risk_overview["late_delivery_rate"]:.2%}
- 金额异常订单数：{format_integer(
    risk_overview["amount_mismatch_order_count"]
)} 单
- 金额异常率：{risk_overview["amount_mismatch_rate"]:.2%}
- 时间异常订单数：{format_integer(
    risk_overview["time_anomaly_order_count"]
)} 单
- 时间异常率：{risk_overview["time_anomaly_rate"]:.2%}

月度订单指标：
- 最近完整月份：{monthly_insight["latest_month"]}
- 最近完整月份订单数：{format_integer(
    monthly_insight["latest_order_count"]
)} 单
- 上一完整月份：{monthly_insight["previous_month"]}
- 最近完整月份订单环比：{month_over_month_text}
- 趋势判断：{monthly_insight["trend_description"]}
- 历史峰值月份：{monthly_insight["peak_month"]}
- 历史峰值订单数：{format_integer(
    monthly_insight["peak_order_count"]
)} 单
- 最近完整月份相比历史月均：{historical_average_difference_text}

- 已排除的疑似不完整月份：{excluded_months_text}

重点品类指标：
以下为商品成交额最高的10个已知品类，
且每个品类至少有100个已评价订单。
{category_context}

高风险商家指标：
以下仅包含可评价配送订单数不少于10单、
按延迟配送率从高到低排列的15个商家。
{seller_context}

RFM 客户分群指标：
以下为 ADS 层全部 RFM 客户分群，
包含客户规模、客户人数占比、累计支付金额、
人均支付金额和消费贡献率。
口径说明：
- 客户人数占比 = 该分群客户数 / 全部分群客户数。
- 消费贡献率 = 该分群累计支付金额 / 全部分群累计支付金额。
- 客户人数占比与消费贡献率是两个不同指标，禁止混用。
{customer_context}

区域经营指标：
以下为全部客户州的经营规模、支付与履约表现。
州代码必须按数据中的缩写原样使用，不得自行展开州全名。
{region_context}

指标字典：
以下定义是本应用当前允许使用的指标口径与分析边界。
{metric_dictionary_context}

分析限制：
- 只能根据以上数据回答。
- 区域分析仅限提供的客户州指标。
- 品类分析仅限提供的10个重点品类。
- 商家分析仅限提供的15个高风险商家。
- 客户分析仅限提供的 RFM 客户分群指标。
- 客户人数占比与消费贡献率必须明确区分，禁止混用。
- 消费贡献率是支付金额占比，不是客户数量占比。
- 被排除的疑似不完整月份不参与环比分析。
- 未提供实验结果、历史基线或管理层目标时，
  不得生成具体提升百分比、降低百分比或承诺性量化目标。
- 行动建议必须标注为待验证方案，
  并给出建议跟踪的指标或验证方式。
- 州代码只能按原始缩写输出，不得自行补充州全名。
- 不得自行解释客户支付金额或其他指标的组成部分。
- 没有订单级关联或实验数据时，
  不得把两个同时存在的指标写成因果关系。
- 数据不足时必须明确说明，不能自行补充数字。
""".strip()




# ============================================================
# 6. 受控只读 SQL 查询
# ============================================================

MAX_CONTROLLED_QUERY_ROWS = 200

ALLOWED_READ_ONLY_TABLES = {
    "ads.ads_business_overview",
    "ads.ads_product_diagnosis",
    "ads.ads_seller_delivery",
    "ads.ads_customer_segment",
}

FORBIDDEN_SQL_KEYWORDS = {
    "INSERT",
    "UPDATE",
    "DELETE",
    "MERGE",
    "DROP",
    "ALTER",
    "CREATE",
    "TRUNCATE",
    "EXEC",
    "EXECUTE",
    "GRANT",
    "REVOKE",
    "DENY",
    "BACKUP",
    "RESTORE",
    "DBCC",
    "USE",
    "BULK",
    "OPENROWSET",
    "OPENDATASOURCE",
    "INTO",
}


def get_controlled_query_templates() -> dict:
    """返回经过人工审核的只读查询模板元数据。"""

    return {
        "monthly_order_trend": {
            "name": "按月份查询订单趋势",
            "description": (
                "按月份汇总订单数、商品成交额和客户支付金额，"
                "最多返回120个月。"
            ),
            "metrics": "订单数、商品成交额、客户支付金额",
            "dimensions": "月份",
            "source_tables": "ads.ads_business_overview",
            "supports_top_n": False,
            "supports_min_sample": False,
            "default_sort": "month_start_date",
            "default_sort_direction": "asc",
            "sort_options": {
                "月份": "month_start_date",
                "订单数": "order_count",
                "商品成交额": "item_price_amount",
                "客户支付金额": "payment_amount",
            },
        },
        "region_operations": {
            "name": "按州查询订单和履约表现",
            "description": (
                "按客户州汇总订单规模、支付表现、延迟配送率"
                "和加权平均配送天数。"
            ),
            "metrics": (
                "订单数、客户支付金额、平均订单支付金额、"
                "延迟配送率、平均配送天数"
            ),
            "dimensions": "客户州",
            "source_tables": "ads.ads_business_overview",
            "supports_top_n": True,
            "supports_min_sample": False,
            "default_sort": "order_count",
            "default_sort_direction": "desc",
            "sort_options": {
                "订单数": "order_count",
                "客户支付金额": "payment_amount",
                "平均订单支付金额": "average_order_payment",
                "延迟配送率": "late_delivery_rate",
                "平均配送天数": "average_delivery_days",
            },
        },
        "category_performance": {
            "name": "按品类查询成交额和差评率",
            "description": (
                "按品类汇总商品成交额、评价样本和差评率，"
                "可设置最低评价样本量。"
            ),
            "metrics": (
                "商品成交额、已评价订单数、差评订单数、差评率"
            ),
            "dimensions": "品类",
            "source_tables": "ads.ads_product_diagnosis",
            "supports_top_n": True,
            "supports_min_sample": True,
            "default_sort": "sales_amount",
            "default_sort_direction": "desc",
            "sort_options": {
                "商品成交额": "sales_amount",
                "已评价订单数": "reviewed_order_count",
                "差评订单数": "negative_review_order_count",
                "差评率": "negative_review_rate",
            },
        },
        "customer_rfm": {
            "name": "按 RFM 分群查询客户贡献",
            "description": (
                "按 RFM 分群汇总客户数、累计支付金额、"
                "人均支付金额，并在查询后计算人数占比和消费贡献率。"
            ),
            "metrics": (
                "客户数、客户人数占比、累计支付金额、"
                "人均支付金额、消费贡献率"
            ),
            "dimensions": "RFM客户分群",
            "source_tables": "ads.ads_customer_segment",
            "supports_top_n": False,
            "supports_min_sample": False,
            "default_sort": "customer_count",
            "default_sort_direction": "desc",
            "sort_options": {
                "客户数或客户人数占比": "customer_count",
                "累计支付金额或消费贡献率": "payment_amount",
                "人均支付金额": "average_payment_per_customer",
            },
        },
        "seller_delivery_risk": {
            "name": "按商家查询配送风险",
            "description": (
                "按商家汇总成交额、配送样本、延迟订单数"
                "和延迟配送率，可设置最低配送样本量。"
            ),
            "metrics": (
                "商品成交额、可评价配送订单数、"
                "延迟配送订单数、延迟配送率"
            ),
            "dimensions": "商家",
            "source_tables": "ads.ads_seller_delivery",
            "supports_top_n": True,
            "supports_min_sample": True,
            "default_sort": "late_delivery_rate",
            "default_sort_direction": "desc",
            "sort_options": {
                "延迟配送率": "late_delivery_rate",
                "延迟配送订单数": "late_delivery_order_count",
                "可评价配送订单数": "delivery_evaluable_order_count",
                "商品成交额": "sales_amount",
            },
        },
    }

def _bounded_integer(
    value,
    minimum: int,
    maximum: int,
    parameter_name: str,
) -> int:
    """把模板参数转换为受边界保护的整数。"""

    try:
        integer_value = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(
            f"{parameter_name} 必须是整数。"
        ) from error

    if not minimum <= integer_value <= maximum:
        raise ValueError(
            f"{parameter_name} 必须位于 "
            f"{minimum} 到 {maximum} 之间。"
        )

    return integer_value


def _validate_sort_parameters(
    template_code: str,
    sort_by: str | None,
    sort_direction: str | None,
) -> tuple[str, str]:
    """把排序字段和方向限制在模板白名单中。"""

    templates = get_controlled_query_templates()
    template_metadata = templates[template_code]

    allowed_sort_codes = set(
        template_metadata["sort_options"].values()
    )

    selected_sort_by = (
        str(sort_by).strip()
        if sort_by is not None
        else template_metadata["default_sort"]
    )

    if selected_sort_by not in allowed_sort_codes:
        raise ValueError(
            "排序指标未登记在当前查询模板中。"
        )

    selected_sort_direction = (
        str(sort_direction or "").strip().lower()
        or template_metadata["default_sort_direction"]
    )

    if selected_sort_direction not in {"asc", "desc"}:
        raise ValueError(
            "排序方向只允许 asc 或 desc。"
        )

    return selected_sort_by, selected_sort_direction


def _build_order_by_clause(
    primary_expression: str,
    primary_direction: str,
    secondary_orders: list[tuple[str, str]],
) -> str:
    """构建去重后的 ORDER BY 子句。

    主排序字段优先保留；若备用排序字段与主排序字段相同，
    自动忽略备用字段，避免 SQL Server 报“排序列重复”。
    """

    order_items: list[str] = []
    seen_expressions: set[str] = set()

    def add_order_item(
        expression: str,
        direction: str,
    ) -> None:
        normalized_expression = re.sub(
            r"\s+",
            "",
            str(expression),
        ).lower()

        normalized_direction = str(
            direction
        ).strip().lower()

        if normalized_direction not in {"asc", "desc"}:
            raise ValueError(
                "ORDER BY 排序方向只允许 asc 或 desc。"
            )

        if normalized_expression in seen_expressions:
            return

        seen_expressions.add(
            normalized_expression
        )

        order_items.append(
            f"{expression} {normalized_direction.upper()}"
        )

    add_order_item(
        primary_expression,
        primary_direction,
    )

    for expression, direction in secondary_orders:
        add_order_item(
            expression,
            direction,
        )

    if not order_items:
        raise ValueError(
            "ORDER BY 子句不能为空。"
        )

    return ",\n                ".join(
        order_items
    )


def build_controlled_query(
    template_code: str,
    top_n: int = 20,
    min_sample: int = 10,
    sort_by: str | None = None,
    sort_direction: str | None = None,
) -> dict:
    """根据白名单模板和受控参数生成 SQL。"""

    templates = get_controlled_query_templates()

    if template_code not in templates:
        raise ValueError(
            "查询模板未登记，禁止执行。"
        )

    safe_top_n = _bounded_integer(
        top_n,
        minimum=5,
        maximum=100,
        parameter_name="返回行数",
    )

    safe_min_sample = _bounded_integer(
        min_sample,
        minimum=1,
        maximum=10000,
        parameter_name="最低样本量",
    )

    safe_sort_by, safe_sort_direction = (
        _validate_sort_parameters(
            template_code=template_code,
            sort_by=sort_by,
            sort_direction=sort_direction,
        )
    )

    if template_code == "monthly_order_trend":
        allowed_order_expressions = {
            "month_start_date": "month_start_date",
            "order_count": "order_count",
            "item_price_amount": "item_price_amount",
            "payment_amount": "payment_amount",
        }

        order_expression = allowed_order_expressions[
            safe_sort_by
        ]

        order_by_clause = _build_order_by_clause(
            primary_expression=order_expression,
            primary_direction=safe_sort_direction,
            secondary_orders=[
                ("month_start_date", "asc"),
            ],
        )

        sql = f"""
            SELECT TOP (120)
                month_start_date,
                SUM(
                    CAST(order_count AS BIGINT)
                ) AS order_count,
                SUM(
                    CAST(item_price_amount AS DECIMAL(19, 2))
                ) AS item_price_amount,
                SUM(
                    CAST(payment_amount AS DECIMAL(19, 2))
                ) AS payment_amount
            FROM ads.ads_business_overview
            WHERE month_start_date IS NOT NULL
            GROUP BY month_start_date
            ORDER BY
                {order_by_clause};
        """

        applied_parameters = {
            "最大返回行数": 120,
            "排序指标": safe_sort_by,
            "排序方向": safe_sort_direction,
        }

    elif template_code == "region_operations":
        allowed_order_expressions = {
            "order_count": "order_count",
            "payment_amount": "payment_amount",
            "average_order_payment": "average_order_payment",
            "late_delivery_rate": "late_delivery_rate",
            "average_delivery_days": "average_delivery_days",
        }

        order_expression = allowed_order_expressions[
            safe_sort_by
        ]

        order_by_clause = _build_order_by_clause(
            primary_expression=order_expression,
            primary_direction=safe_sort_direction,
            secondary_orders=[
                ("customer_state", "asc"),
            ],
        )

        sql = f"""
            SELECT TOP ({safe_top_n})
                customer_state,
                SUM(
                    CAST(order_count AS BIGINT)
                ) AS order_count,
                SUM(
                    CAST(payment_amount AS DECIMAL(19, 2))
                ) AS payment_amount,
                CAST(
                    SUM(
                        CAST(payment_amount AS DECIMAL(19, 4))
                    )
                    /
                    NULLIF(
                        SUM(
                            CAST(
                                payment_order_count
                                AS DECIMAL(19, 4)
                            )
                        ),
                        0
                    )
                    AS DECIMAL(19, 2)
                ) AS average_order_payment,
                SUM(
                    CAST(
                        delivery_evaluable_order_count
                        AS BIGINT
                    )
                ) AS delivery_evaluable_order_count,
                SUM(
                    CAST(
                        late_delivery_order_count
                        AS BIGINT
                    )
                ) AS late_delivery_order_count,
                CAST(
                    SUM(
                        CAST(
                            late_delivery_order_count
                            AS DECIMAL(19, 4)
                        )
                    )
                    /
                    NULLIF(
                        SUM(
                            CAST(
                                delivery_evaluable_order_count
                                AS DECIMAL(19, 4)
                            )
                        ),
                        0
                    )
                    AS DECIMAL(19, 4)
                ) AS late_delivery_rate,
                CAST(
                    SUM(
                        CAST(
                            COALESCE(average_delivery_days, 0)
                            * delivery_evaluable_order_count
                            AS DECIMAL(19, 4)
                        )
                    )
                    /
                    NULLIF(
                        SUM(
                            CAST(
                                delivery_evaluable_order_count
                                AS DECIMAL(19, 4)
                            )
                        ),
                        0
                    )
                    AS DECIMAL(19, 2)
                ) AS average_delivery_days
            FROM ads.ads_business_overview
            WHERE customer_state IS NOT NULL
            GROUP BY customer_state
            ORDER BY
                {order_by_clause};
        """

        applied_parameters = {
            "返回行数": safe_top_n,
            "排序指标": safe_sort_by,
            "排序方向": safe_sort_direction,
        }

    elif template_code == "category_performance":
        allowed_order_expressions = {
            "sales_amount": "sales_amount",
            "reviewed_order_count": "reviewed_order_count",
            "negative_review_order_count": "negative_review_order_count",
            "negative_review_rate": "negative_review_rate",
        }

        order_expression = allowed_order_expressions[
            safe_sort_by
        ]

        order_by_clause = _build_order_by_clause(
            primary_expression=order_expression,
            primary_direction=safe_sort_direction,
            secondary_orders=[
                ("product_category_name_en", "asc"),
            ],
        )

        sql = f"""
            SELECT TOP ({safe_top_n})
                product_category_name_en,
                SUM(
                    CAST(item_price_amount AS DECIMAL(19, 2))
                ) AS sales_amount,
                SUM(
                    CAST(reviewed_order_count AS BIGINT)
                ) AS reviewed_order_count,
                SUM(
                    CAST(
                        negative_review_order_count
                        AS BIGINT
                    )
                ) AS negative_review_order_count,
                CAST(
                    SUM(
                        CAST(
                            negative_review_order_count
                            AS DECIMAL(19, 4)
                        )
                    )
                    /
                    NULLIF(
                        SUM(
                            CAST(
                                reviewed_order_count
                                AS DECIMAL(19, 4)
                            )
                        ),
                        0
                    )
                    AS DECIMAL(19, 4)
                ) AS negative_review_rate
            FROM ads.ads_product_diagnosis
            WHERE
                ISNULL(is_unknown_category, 0) = 0
                AND product_category_name_en IS NOT NULL
            GROUP BY product_category_name_en
            HAVING
                SUM(
                    CAST(reviewed_order_count AS BIGINT)
                ) >= {safe_min_sample}
            ORDER BY
                {order_by_clause};
        """

        applied_parameters = {
            "返回行数": safe_top_n,
            "最低评价样本量": safe_min_sample,
            "排序指标": safe_sort_by,
            "排序方向": safe_sort_direction,
        }

    elif template_code == "customer_rfm":
        allowed_order_expressions = {
            "customer_count": "customer_count",
            "payment_amount": "payment_amount",
            "average_payment_per_customer": (
                "average_payment_per_customer"
            ),
        }

        order_expression = allowed_order_expressions[
            safe_sort_by
        ]

        order_by_clause = _build_order_by_clause(
            primary_expression=order_expression,
            primary_direction=safe_sort_direction,
            secondary_orders=[
                ("rfm_segment", "asc"),
            ],
        )

        sql = f"""
            SELECT TOP (100)
                rfm_segment,
                COUNT(
                    DISTINCT customer_unique_id
                ) AS customer_count,
                SUM(
                    CAST(
                        cumulative_payment_amount
                        AS DECIMAL(19, 2)
                    )
                ) AS payment_amount,
                CAST(
                    SUM(
                        CAST(
                            cumulative_payment_amount
                            AS DECIMAL(19, 4)
                        )
                    )
                    /
                    NULLIF(
                        COUNT(
                            DISTINCT customer_unique_id
                        ),
                        0
                    )
                    AS DECIMAL(19, 2)
                ) AS average_payment_per_customer
            FROM ads.ads_customer_segment
            WHERE rfm_segment IS NOT NULL
            GROUP BY rfm_segment
            ORDER BY
                {order_by_clause};
        """

        applied_parameters = {
            "最大返回行数": 100,
            "排序指标": safe_sort_by,
            "排序方向": safe_sort_direction,
        }

    elif template_code == "seller_delivery_risk":
        allowed_order_expressions = {
            "sales_amount": "sales_amount",
            "delivery_evaluable_order_count": (
                "delivery_evaluable_order_count"
            ),
            "late_delivery_order_count": (
                "late_delivery_order_count"
            ),
            "late_delivery_rate": "late_delivery_rate",
        }

        order_expression = allowed_order_expressions[
            safe_sort_by
        ]

        order_by_clause = _build_order_by_clause(
            primary_expression=order_expression,
            primary_direction=safe_sort_direction,
            secondary_orders=[
                (
                    "delivery_evaluable_order_count",
                    "desc",
                ),
                ("seller_id", "asc"),
            ],
        )

        sql = f"""
            SELECT TOP ({safe_top_n})
                seller_id,
                SUM(
                    CAST(item_price_amount AS DECIMAL(19, 2))
                ) AS sales_amount,
                SUM(
                    CAST(
                        delivery_evaluable_order_count
                        AS BIGINT
                    )
                ) AS delivery_evaluable_order_count,
                SUM(
                    CAST(
                        late_delivery_order_count
                        AS BIGINT
                    )
                ) AS late_delivery_order_count,
                CAST(
                    SUM(
                        CAST(
                            late_delivery_order_count
                            AS DECIMAL(19, 4)
                        )
                    )
                    /
                    NULLIF(
                        SUM(
                            CAST(
                                delivery_evaluable_order_count
                                AS DECIMAL(19, 4)
                            )
                        ),
                        0
                    )
                    AS DECIMAL(19, 4)
                ) AS late_delivery_rate
            FROM ads.ads_seller_delivery
            GROUP BY seller_id
            HAVING
                SUM(
                    CAST(
                        delivery_evaluable_order_count
                        AS BIGINT
                    )
                ) >= {safe_min_sample}
            ORDER BY
                {order_by_clause};
        """

        applied_parameters = {
            "返回行数": safe_top_n,
            "最低配送样本量": safe_min_sample,
            "排序指标": safe_sort_by,
            "排序方向": safe_sort_direction,
        }

    else:
        raise ValueError(
            "查询模板没有对应的 SQL 实现。"
        )

    return {
        "template_code": template_code,
        "template_name": templates[template_code]["name"],
        "sql": sql.strip(),
        "parameters": applied_parameters,
        "metadata": templates[template_code],
    }


def _extract_json_object(text_value: str) -> dict:
    """从模型回答中提取单个 JSON 对象。"""

    cleaned_text = str(text_value or "").strip()

    cleaned_text = re.sub(
        r"^```(?:json)?\s*",
        "",
        cleaned_text,
        flags=re.IGNORECASE,
    )

    cleaned_text = re.sub(
        r"\s*```$",
        "",
        cleaned_text,
    ).strip()

    try:
        parsed_value = json.loads(cleaned_text)
    except json.JSONDecodeError:
        object_match = re.search(
            r"\{.*\}",
            cleaned_text,
            flags=re.DOTALL,
        )

        if not object_match:
            raise ValueError(
                "模型没有返回可解析的 JSON 查询计划。"
            )

        try:
            parsed_value = json.loads(
                object_match.group(0)
            )
        except json.JSONDecodeError as error:
            raise ValueError(
                "模型返回的查询计划不是合法 JSON。"
            ) from error

    if not isinstance(parsed_value, dict):
        raise ValueError(
            "查询计划必须是 JSON 对象。"
        )

    return parsed_value


def _build_router_template_context() -> str:
    """构建供自然语言路由使用的模板白名单说明。"""

    context_lines = []

    for template_code, metadata in (
        get_controlled_query_templates().items()
    ):
        sort_codes = "、".join(
            metadata["sort_options"].values()
        )

        context_lines.append(
            f"- {template_code}：{metadata['name']}；"
            f"维度={metadata['dimensions']}；"
            f"指标={metadata['metrics']}；"
            f"允许排序代码={sort_codes}；"
            f"支持返回行数参数="
            f"{metadata['supports_top_n']}；"
            f"支持最低样本量参数="
            f"{metadata['supports_min_sample']}。"
        )

    return "\n".join(context_lines)


def route_natural_language_query(
    user_question: str,
) -> dict:
    """让模型只识别查询模板和白名单参数，不生成 SQL。"""

    normalized_question = str(
        user_question or ""
    ).strip()

    if not normalized_question:
        raise ValueError(
            "自然语言查询不能为空。"
        )

    client = get_deepseek_client()

    router_prompt = f"""
你是受控数据查询的意图路由器，不是 SQL 生成器。
你的任务仅是从白名单中选择一个查询模板，提取安全参数。
禁止输出 SQL、字段表达式、表名之外的自由查询逻辑。

可用模板：
{_build_router_template_context()}

返回且只返回一个 JSON 对象，结构必须为：
{{
  "status": "supported 或 unsupported",
  "template_code": "模板代码；不支持时为空字符串",
  "top_n": 5到100之间的整数，
  "min_sample": 1到10000之间的整数，
  "sort_by": "该模板允许的排序代码",
  "sort_direction": "asc 或 desc",
  "confidence": 0到1之间的小数，
  "reason": "一句中文说明"
}}

规则：
1. “最高、最多、最大、风险最高”通常使用 desc。
2. “最低、最少、最短”通常使用 asc。
3. 用户没有指定返回数量时，top_n 使用20。
4. 品类没有指定评价样本量时，min_sample 使用100。
5. 商家没有指定配送样本量时，min_sample 使用10。
6. 月度趋势和 RFM 分群可忽略 top_n，但仍返回默认值20。
7. “客户人数占比”按 customer_count 排序；
   “消费贡献率”按 payment_amount 排序。
8. 无法由上述模板支持的问题必须返回 unsupported。
9. 不得返回 sql 字段，不得包含 Markdown 代码块。

用户问题：
{normalized_question}
""".strip()

    response = client.chat.completions.create(
        model="deepseek-v4-flash",
        messages=[
            {
                "role": "system",
                "content": (
                    "你只做查询意图分类和参数提取。"
                    "严格输出合法 JSON，不生成 SQL。"
                ),
            },
            {
                "role": "user",
                "content": router_prompt,
            },
        ],
        temperature=0,
        stream=False,
    )

    raw_content = response.choices[0].message.content

    if not raw_content:
        raise RuntimeError(
            "DeepSeek 没有返回查询计划。"
        )

    raw_plan = _extract_json_object(raw_content)

    if "sql" in {
        str(key).lower()
        for key in raw_plan.keys()
    }:
        raise ValueError(
            "查询路由结果包含 SQL 字段，已拒绝。"
        )

    status = str(
        raw_plan.get("status", "")
    ).strip().lower()

    if status not in {"supported", "unsupported"}:
        raise ValueError(
            "查询计划状态必须是 supported 或 unsupported。"
        )

    reason = str(
        raw_plan.get("reason", "")
    ).strip()

    try:
        confidence = float(
            raw_plan.get("confidence", 0)
        )
    except (TypeError, ValueError) as error:
        raise ValueError(
            "查询计划置信度必须是数字。"
        ) from error

    if not 0 <= confidence <= 1:
        raise ValueError(
            "查询计划置信度必须位于0到1之间。"
        )

    if status == "unsupported":
        return {
            "status": "unsupported",
            "template_code": "",
            "template_name": "不支持的查询",
            "top_n": 20,
            "min_sample": 10,
            "sort_by": "",
            "sort_name": "",
            "sort_direction": "",
            "confidence": confidence,
            "reason": (
                reason
                or "当前预审模板无法支持该问题。"
            ),
            "original_question": normalized_question,
        }

    templates = get_controlled_query_templates()
    template_code = str(
        raw_plan.get("template_code", "")
    ).strip()

    if template_code not in templates:
        raise ValueError(
            "模型选择了未登记的查询模板。"
        )

    metadata = templates[template_code]

    top_n = _bounded_integer(
        raw_plan.get("top_n", 20),
        minimum=5,
        maximum=100,
        parameter_name="返回行数",
    )

    default_min_sample = (
        100
        if template_code == "category_performance"
        else 10
    )

    min_sample = _bounded_integer(
        raw_plan.get(
            "min_sample",
            default_min_sample,
        ),
        minimum=1,
        maximum=10000,
        parameter_name="最低样本量",
    )

    sort_by, sort_direction = (
        _validate_sort_parameters(
            template_code=template_code,
            sort_by=raw_plan.get("sort_by"),
            sort_direction=raw_plan.get(
                "sort_direction"
            ),
        )
    )

    sort_name_by_code = {
        sort_code: sort_label
        for sort_label, sort_code
        in metadata["sort_options"].items()
    }

    return {
        "status": "supported",
        "template_code": template_code,
        "template_name": metadata["name"],
        "top_n": top_n,
        "min_sample": min_sample,
        "sort_by": sort_by,
        "sort_name": sort_name_by_code[sort_by],
        "sort_direction": sort_direction,
        "confidence": confidence,
        "reason": reason or "已匹配受控查询模板。",
        "original_question": normalized_question,
    }

def _normalize_sql_for_validation(sql: str) -> str:
    """移除 SQL 注释并压缩空白，供安全校验使用。"""

    without_block_comments = re.sub(
        r"/\*.*?\*/",
        " ",
        sql,
        flags=re.DOTALL,
    )

    without_line_comments = re.sub(
        r"--.*?$",
        " ",
        without_block_comments,
        flags=re.MULTILINE,
    )

    return " ".join(
        without_line_comments.split()
    ).strip()


def validate_read_only_sql(sql: str) -> dict:
    """验证 SQL 是否满足只读、单语句和 ADS 白名单要求。"""

    if not isinstance(sql, str) or not sql.strip():
        raise ValueError(
            "SQL 不能为空。"
        )

    normalized_sql = _normalize_sql_for_validation(
        sql
    )

    sql_without_trailing_semicolon = (
        normalized_sql.rstrip(";").strip()
    )

    if ";" in sql_without_trailing_semicolon:
        raise ValueError(
            "只允许执行一条 SQL 语句。"
        )

    upper_sql = sql_without_trailing_semicolon.upper()

    if not upper_sql.startswith("SELECT "):
        raise ValueError(
            "只允许执行 SELECT 查询。"
        )

    if re.search(
        r"\bSELECT\s+\*",
        upper_sql,
    ):
        raise ValueError(
            "禁止使用 SELECT *，必须显式声明返回字段。"
        )

    for keyword in FORBIDDEN_SQL_KEYWORDS:
        if re.search(
            rf"\b{re.escape(keyword)}\b",
            upper_sql,
        ):
            raise ValueError(
                f"检测到禁止关键字：{keyword}。"
            )

    if re.search(
        r"\b(?:XP_|SP_)[A-Z0-9_]*",
        upper_sql,
    ):
        raise ValueError(
            "禁止调用系统或存储过程。"
        )

    if "#" in sql_without_trailing_semicolon:
        raise ValueError(
            "禁止使用临时表。"
        )

    table_references = re.findall(
        r"\b(?:FROM|JOIN)\s+"
        r"([A-Za-z_][A-Za-z0-9_]*"
        r"\.[A-Za-z_][A-Za-z0-9_]*)",
        sql_without_trailing_semicolon,
        flags=re.IGNORECASE,
    )

    if not table_references:
        raise ValueError(
            "没有识别到已登记的数据表。"
        )

    normalized_tables = {
        table_name.lower()
        for table_name in table_references
    }

    allowed_tables_lower = {
        table_name.lower()
        for table_name in ALLOWED_READ_ONLY_TABLES
    }

    unapproved_tables = (
        normalized_tables - allowed_tables_lower
    )

    if unapproved_tables:
        raise ValueError(
            "检测到未授权数据表："
            + "、".join(sorted(unapproved_tables))
        )

    top_limits = [
        int(value)
        for value in re.findall(
            r"\bTOP\s*\(\s*(\d+)\s*\)",
            upper_sql,
        )
    ]

    if not top_limits:
        raise ValueError(
            "查询必须包含明确的 TOP 返回行数限制。"
        )

    if max(top_limits) > MAX_CONTROLLED_QUERY_ROWS:
        raise ValueError(
            "查询返回行数上限不能超过 "
            f"{MAX_CONTROLLED_QUERY_ROWS} 行。"
        )

    return {
        "validation_status": "通过",
        "statement_type": "SELECT",
        "table_references": sorted(normalized_tables),
        "maximum_rows": max(top_limits),
    }


def postprocess_controlled_query_result(
    template_code: str,
    result_data: pd.DataFrame,
) -> pd.DataFrame:
    """对受控查询结果进行口径明确的派生计算。"""

    processed_data = result_data.copy()

    if template_code == "customer_rfm":
        numeric_columns = [
            "customer_count",
            "payment_amount",
            "average_payment_per_customer",
        ]

        for column_name in numeric_columns:
            processed_data[column_name] = pd.to_numeric(
                processed_data[column_name],
                errors="coerce",
            ).fillna(0)

        total_customer_count = float(
            processed_data["customer_count"].sum()
        )

        total_payment_amount = float(
            processed_data["payment_amount"].sum()
        )

        processed_data["customer_count_rate"] = (
            processed_data["customer_count"]
            / total_customer_count
            if total_customer_count > 0
            else 0.0
        )

        processed_data[
            "payment_contribution_rate"
        ] = (
            processed_data["payment_amount"]
            / total_payment_amount
            if total_payment_amount > 0
            else 0.0
        )

    return processed_data


def execute_controlled_read_query(
    query_specification: dict,
) -> tuple[pd.DataFrame, float, dict]:
    """校验并执行受控只读查询。"""

    validation_result = validate_read_only_sql(
        query_specification["sql"]
    )

    started_at = time.perf_counter()

    with pyodbc.connect(
        get_connection_string(),
        timeout=10,
        autocommit=False,
    ) as connection:
        cursor = connection.cursor()
        cursor.execute(
            query_specification["sql"]
        )

        column_names = [
            column[0]
            for column in cursor.description
        ]

        records = cursor.fetchmany(
            MAX_CONTROLLED_QUERY_ROWS + 1
        )

        connection.rollback()

    if len(records) > MAX_CONTROLLED_QUERY_ROWS:
        raise RuntimeError(
            "查询结果超过安全返回上限，已停止展示。"
        )

    result_data = pd.DataFrame(
        [
            tuple(row)
            for row in records
        ],
        columns=column_names,
    )

    result_data = postprocess_controlled_query_result(
        template_code=query_specification[
            "template_code"
        ],
        result_data=result_data,
    )

    duration_ms = (
        time.perf_counter() - started_at
    ) * 1000

    return (
        result_data,
        duration_ms,
        validation_result,
    )


def append_controlled_query_log(
    log_record: dict,
) -> None:
    """把查询记录保存到当前 Streamlit 会话。"""

    query_logs = st.session_state.setdefault(
        "controlled_query_logs",
        [],
    )

    query_logs.insert(
        0,
        log_record,
    )

    del query_logs[50:]


def clear_controlled_query_result_state() -> None:
    """清除上一次受控查询结果，避免失败后继续显示旧成功结果。"""

    result_state_keys = (
        "controlled_query_result",
        "controlled_query_specification",
        "controlled_query_validation",
        "controlled_query_duration_ms",
        "controlled_query_trigger",
    )

    for state_key in result_state_keys:
        st.session_state.pop(
            state_key,
            None,
        )


def format_controlled_query_display(
    result_data: pd.DataFrame,
) -> pd.DataFrame:
    """格式化受控查询结果用于页面展示。"""

    display_data = result_data.copy()

    rate_columns = {
        "late_delivery_rate",
        "negative_review_rate",
        "customer_count_rate",
        "payment_contribution_rate",
    }

    currency_columns = {
        "item_price_amount",
        "payment_amount",
        "sales_amount",
        "average_order_payment",
        "average_payment_per_customer",
    }

    integer_columns = {
        "order_count",
        "reviewed_order_count",
        "negative_review_order_count",
        "customer_count",
        "delivery_evaluable_order_count",
        "late_delivery_order_count",
    }

    for column_name in display_data.columns:
        if column_name in rate_columns:
            display_data[column_name] = (
                pd.to_numeric(
                    display_data[column_name],
                    errors="coerce",
                )
                .fillna(0)
                .map(
                    lambda value: f"{float(value):.2%}"
                )
            )

        elif column_name in currency_columns:
            display_data[column_name] = (
                pd.to_numeric(
                    display_data[column_name],
                    errors="coerce",
                )
                .fillna(0)
                .map(format_currency)
            )

        elif column_name in integer_columns:
            display_data[column_name] = (
                pd.to_numeric(
                    display_data[column_name],
                    errors="coerce",
                )
                .fillna(0)
                .map(format_integer)
            )

        elif column_name == "average_delivery_days":
            display_data[column_name] = (
                pd.to_numeric(
                    display_data[column_name],
                    errors="coerce",
                )
                .fillna(0)
                .map(
                    lambda value: f"{float(value):.2f}"
                )
            )

        elif column_name == "month_start_date":
            display_data[column_name] = (
                pd.to_datetime(
                    display_data[column_name],
                    errors="coerce",
                )
                .dt.strftime("%Y-%m")
            )

    column_name_mapping = {
        "month_start_date": "月份",
        "customer_state": "客户州",
        "product_category_name_en": "品类英文名称",
        "seller_id": "商家ID",
        "rfm_segment": "RFM客户分群",
        "order_count": "订单数",
        "item_price_amount": "商品成交额",
        "payment_amount": "支付金额",
        "sales_amount": "商品成交额",
        "average_order_payment": "平均订单支付金额",
        "reviewed_order_count": "已评价订单数",
        "negative_review_order_count": "差评订单数",
        "negative_review_rate": "差评率",
        "delivery_evaluable_order_count": "可评价配送订单数",
        "late_delivery_order_count": "延迟配送订单数",
        "late_delivery_rate": "延迟配送率",
        "average_delivery_days": "平均配送天数",
        "customer_count": "客户数",
        "customer_count_rate": "客户人数占比",
        "average_payment_per_customer": "人均支付金额",
        "payment_contribution_rate": "消费贡献率",
    }

    return display_data.rename(
        columns=column_name_mapping
    )


# ============================================================
# 7. DeepSeek 配置与调用函数
# ============================================================

@st.cache_resource
def get_deepseek_client() -> OpenAI:
    """创建并缓存 DeepSeek API 客户端。"""

    api_key = st.secrets.get(
        "DEEPSEEK_API_KEY"
    )

    if not api_key:
        raise RuntimeError(
            "没有读取到 DEEPSEEK_API_KEY，"
            "请检查 .streamlit/secrets.toml。"
        )

    return OpenAI(
        api_key=api_key,
        base_url="https://api.deepseek.com",
    )


def ask_deepseek(
    question: str,
    business_context: str,
) -> str:
    """根据数据仓库指标回答经营分析问题。"""

    question = question.strip()

    if not question:
        raise ValueError(
            "经营分析问题不能为空。"
        )

    client = get_deepseek_client()

    response = client.chat.completions.create(
        model="deepseek-v4-flash",
        messages=[
            {
                "role": "system",
                "content": (
                    "你是一名电商经营数据分析师。"
                    "只能根据用户提供的数据上下文回答，"
                    "不得编造不存在的指标。"
                    "必须区分客户人数占比与消费贡献率："
                    "前者是客户数量占比，后者是支付金额占比，"
                    "禁止将消费贡献率表述为客户占比。"
                    "没有实验结果、历史基线或明确目标依据时，"
                    "不得生成具体提升百分比、降低百分比"
                    "或承诺性量化目标。"
                    "行动建议必须表述为待验证方案，"
                    "并说明建议跟踪的指标或验证方式。"
                    "州代码必须按数据中的缩写原样输出，"
                    "不得自行展开州全名。"
                    "不得自行解释指标的组成部分。"
                    "没有订单级关联或实验依据时，"
                    "不得把两个同时存在的指标写成因果关系。"
                    "当数据上下文不足以回答问题时，"
                    "必须明确说明当前数据不足。"
                    "回答使用中文，结论简洁、清晰，"
                    "同时说明关键数据依据。"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"数据上下文：\n{business_context}\n\n"
                    f"经营问题：\n{question}"
                ),
            },
        ],
        temperature=0.2,
        stream=False,
    )

    answer = response.choices[0].message.content

    if not answer:
        raise RuntimeError(
            "DeepSeek 没有返回有效回答。"
        )

    return answer.strip()


# ============================================================
# 8. 页面内容
# ============================================================

st.title("电商数据仓库 AI 辅助分析系统")
st.caption("阶段 3：自然语言意图路由与受控安全查询")

st.subheader("当前运行环境")

column_python, column_pandas, column_matplotlib = st.columns(3)

with column_python:
    python_version = (
        f"{sys.version_info.major}."
        f"{sys.version_info.minor}."
        f"{sys.version_info.micro}"
    )

    st.metric(
        "Python",
        python_version,
    )

with column_pandas:
    st.metric(
        "pandas",
        pd.__version__,
    )

with column_matplotlib:
    st.metric(
        "Matplotlib",
        matplotlib.__version__,
    )


st.subheader("SQL Server 数据仓库连接")

try:
    connection_information = read_connection_information()

    st.success("SQL Server 数据仓库连接成功")

    column_server, column_database = st.columns(2)

    with column_server:
        st.metric(
            "服务器",
            connection_information["server_name"],
        )

    with column_database:
        st.metric(
            "数据库",
            connection_information["database_name"],
        )

    column_login, column_schema = st.columns(2)

    with column_login:
        st.metric(
            "登录账户",
            connection_information["login_name"],
        )

    with column_schema:
        st.metric(
            "目标架构数量",
            connection_information["schema_count"],
        )

    st.divider()

    st.subheader("数据仓库经营快照")

    business_overview = read_business_overview()

    (
        column_orders,
        column_sales,
        column_payment,
        column_average_payment,
    ) = st.columns(4)

    with column_orders:
        st.metric(
            "订单数",
            format_integer(
                business_overview["order_count"]
            ),
        )

    with column_sales:
        st.metric(
            "商品成交额",
            format_currency(
                business_overview["item_price_amount"]
            ),
        )

    with column_payment:
        st.metric(
            "客户支付金额",
            format_currency(
                business_overview["payment_amount"]
            ),
        )

    with column_average_payment:
        st.metric(
            "平均订单支付金额",
            format_currency(
                business_overview["average_order_payment"]
            ),
        )
    st.divider()
    st.subheader("经营风险监控")

    risk_overview = read_risk_overview()

    (
        column_canceled,
        column_late_delivery,
        column_amount_mismatch,
        column_time_anomaly,
    ) = st.columns(4)

    with column_canceled:
        st.metric(
            "取消率",
            f"{risk_overview['canceled_rate']:.2%}",
        )

        st.caption(
            "取消订单数："
            f"{format_integer(
                risk_overview['canceled_order_count']
            )} 单"
        )

    with column_late_delivery:
        st.metric(
            "延迟配送率",
            f"{risk_overview['late_delivery_rate']:.2%}",
        )

        st.caption(
            "可评价配送订单数："
            f"{format_integer(
                risk_overview[
                    'delivery_evaluable_order_count'
                ]
            )} 单"
        )

    with column_amount_mismatch:
        st.metric(
            "金额异常订单数",
            format_integer(
                risk_overview[
                    "amount_mismatch_order_count"
                ]
            ),
        )

        st.caption(
            "金额异常率："
            f"{risk_overview[
                'amount_mismatch_rate'
            ]:.2%}"
        )

    with column_time_anomaly:
        st.metric(
            "时间异常订单数",
            format_integer(
                risk_overview[
                    "time_anomaly_order_count"
                ]
            ),
        )

        st.caption(
            "时间异常率："
            f"{risk_overview[
                'time_anomaly_rate'
            ]:.2%}"
        )
    st.divider()
    st.subheader("月度订单趋势")

    monthly_order_trend = read_monthly_order_trend()

    monthly_chart = (
        alt.Chart(monthly_order_trend)
        .mark_line(
            point=True,
        )
        .encode(
            x=alt.X(
                "month_start_date:T",
                title="月份",
                axis=alt.Axis(
                    format="%Y-%m",
                    labelAngle=-45,
                    labelOverlap=True,
                ),
            ),
            y=alt.Y(
                "order_count:Q",
                title="订单数",
                scale=alt.Scale(
                    zero=True,
                ),
            ),
            tooltip=[
                alt.Tooltip(
                    "month_start_date:T",
                    title="月份",
                    format="%Y-%m",
                ),
                alt.Tooltip(
                    "order_count:Q",
                    title="订单数",
                    format=",",
                ),
            ],
        )
        .properties(
            height=360,
        )
        .interactive()
    )

    st.altair_chart(
        monthly_chart,
        use_container_width=True,
    )

    peak_row = monthly_order_trend.loc[
        monthly_order_trend["order_count"].idxmax()
    ]

    column_peak_month, column_peak_orders = st.columns(2)

    with column_peak_month:
        st.metric(
            "订单峰值月份",
            peak_row["month_start_date"].strftime("%Y-%m"),
        )

    with column_peak_orders:
        st.metric(
            "峰值订单数",
            format_integer(
                peak_row["order_count"]
            ),
        )

    st.subheader("智能经营摘要")

    monthly_insight = build_monthly_order_insight(
        monthly_order_trend
    )

    month_over_month_rate = monthly_insight[
        "month_over_month_rate"
    ]

    if month_over_month_rate is None:
        month_over_month_text = "无法计算"
    else:
        month_over_month_text = (
            f"{month_over_month_rate:+.2%}"
        )

    average_difference_text = (
        f"{monthly_insight['average_difference_rate']:+.2%}"
    )

    with st.container(border=True):
        st.markdown(
            f"""
**最近完整月份**

{monthly_insight['latest_month']}，
订单数为
**{monthly_insight['latest_order_count']:,} 单**。

**环比表现**

相比
{monthly_insight['previous_month']}，
订单数变化为
**{month_over_month_text}**，
判断为：
**{monthly_insight['trend_description']}**。

**历史峰值**

历史订单峰值出现在
**{monthly_insight['peak_month']}**，
当月订单数为
**{monthly_insight['peak_order_count']:,} 单**。

**历史水平对比**

最近完整月份的订单量相比历史月均水平
**{average_difference_text}**。
"""
        )

    excluded_months = sorted(
        monthly_insight["excluded_months"]
    )

    if excluded_months:
        excluded_months_text = "、".join(
            excluded_months
        )

        st.info(
            "完整月份识别：已自动排除疑似不完整月份 "
            f"{excluded_months_text}，"
            "这些月份不参与环比和历史均值计算。"
        )
    else:
        excluded_months_text = "无"

        st.info(
            "完整月份识别：未发现需要排除的末尾月份。"
        )

    st.caption(
        "该摘要由可解释的统计规则自动生成，"
        "暂未调用大语言模型。"
    )

    st.divider()

    st.subheader("重点品类诊断")

    top_category_data = read_top_category_diagnosis()

    category_display_data = top_category_data.copy()

    category_display_data["sales_amount"] = (
        category_display_data["sales_amount"]
        .map(format_currency)
    )

    category_display_data["reviewed_order_count"] = (
        category_display_data["reviewed_order_count"]
        .map(format_integer)
    )

    category_display_data[
        "negative_review_order_count"
    ] = (
        category_display_data[
            "negative_review_order_count"
        ]
        .map(format_integer)
    )

    category_display_data["negative_review_rate"] = (
        category_display_data["negative_review_rate"]
        .map(
            lambda value: f"{float(value):.2%}"
        )
    )

    category_display_data = category_display_data.rename(
        columns={
            "product_category_name_en": "品类英文名称",
            "sales_amount": "商品成交额",
            "reviewed_order_count": "已评价订单数",
            "negative_review_order_count": "差评订单数",
            "negative_review_rate": "差评率",
        }
    )

    st.dataframe(
        category_display_data,
        use_container_width=True,
        hide_index=True,
    )

    st.caption(
        "仅展示商品成交额最高的10个已知品类，"
        "并要求每个品类至少有100个已评价订单。"
    )
    st.divider()
    st.subheader("高风险商家诊断")

    seller_risk_data = read_top_seller_delivery_risk()

    seller_display_data = seller_risk_data.copy()

    seller_display_data["sales_amount"] = (
        seller_display_data["sales_amount"]
        .map(format_currency)
    )

    seller_display_data["delivery_evaluable_order_count"] = (
        seller_display_data[
            "delivery_evaluable_order_count"
        ]
        .map(format_integer)
    )

    seller_display_data["late_delivery_order_count"] = (
        seller_display_data[
            "late_delivery_order_count"
        ]
        .map(format_integer)
    )

    seller_display_data["late_delivery_rate"] = (
        seller_display_data["late_delivery_rate"]
        .map(lambda value: f"{value:.2%}")
    )

    seller_display_data = seller_display_data.rename(
        columns={
            "seller_id": "商家ID",
            "sales_amount": "商品成交额",
            "delivery_evaluable_order_count": "可评价配送订单数",
            "late_delivery_order_count": "延迟配送订单数",
            "late_delivery_rate": "延迟配送率",
        }
    )

    st.dataframe(
        seller_display_data,
        use_container_width=True,
        hide_index=True,
        column_config={
            "商家ID": st.column_config.TextColumn(
                "商家ID",
                width="large",
            ),
            "商品成交额": st.column_config.TextColumn(
                "商品成交额",
            ),
            "可评价配送订单数": st.column_config.TextColumn(
                "可评价配送订单数",
            ),
            "延迟配送订单数": st.column_config.TextColumn(
                "延迟配送订单数",
            ),
            "延迟配送率": st.column_config.TextColumn(
                "延迟配送率",
            ),
        },
    )

    st.caption(
        "仅展示可评价配送订单数不少于10单的商家，"
        "按延迟配送率从高到低排列，共展示15个商家。"
    )


    st.divider()
    st.subheader("RFM 客户分群诊断")

    customer_segment_data = read_customer_segment_summary()

    customer_segment_display_data = (
        customer_segment_data.copy()
    )

    customer_segment_display_data["customer_count"] = (
        customer_segment_display_data["customer_count"]
        .map(format_integer)
    )

    customer_segment_display_data["payment_amount"] = (
        customer_segment_display_data["payment_amount"]
        .map(format_currency)
    )

    customer_segment_display_data[
        "average_payment_per_customer"
    ] = (
        customer_segment_display_data[
            "average_payment_per_customer"
        ]
        .map(format_currency)
    )

    customer_segment_display_data[
        "customer_count_rate"
    ] = (
        customer_segment_display_data[
            "customer_count_rate"
        ]
        .map(lambda value: f"{float(value):.2%}")
    )

    customer_segment_display_data[
        "payment_contribution_rate"
    ] = (
        customer_segment_display_data[
            "payment_contribution_rate"
        ]
        .map(lambda value: f"{float(value):.2%}")
    )

    customer_segment_display_data = (
        customer_segment_display_data.rename(
            columns={
                "rfm_segment": "RFM客户分群",
                "customer_count": "客户数",
                "customer_count_rate": "客户人数占比",
                "payment_amount": "累计支付金额",
                "average_payment_per_customer": "人均支付金额",
                "payment_contribution_rate": "消费贡献率",
            }
        )
    )

    st.dataframe(
        customer_segment_display_data,
        use_container_width=True,
        hide_index=True,
    )

    st.caption(
        "客户人数占比按各分群客户数占全部客户数计算；"
        "消费贡献率按各分群累计支付金额"
        "占全部分群支付金额计算。两者不可混用。"
    )


    st.divider()
    st.subheader("区域经营诊断")

    region_data = read_region_summary()

    region_display_data = region_data.copy()

    region_display_data["order_count"] = (
        region_display_data["order_count"]
        .map(format_integer)
    )

    region_display_data["payment_amount"] = (
        region_display_data["payment_amount"]
        .map(format_currency)
    )

    region_display_data["average_order_payment"] = (
        region_display_data["average_order_payment"]
        .map(format_currency)
    )

    region_display_data[
        "delivery_evaluable_order_count"
    ] = (
        region_display_data[
            "delivery_evaluable_order_count"
        ]
        .map(format_integer)
    )

    region_display_data["late_delivery_rate"] = (
        region_display_data["late_delivery_rate"]
        .map(lambda value: f"{float(value):.2%}")
    )

    region_display_data["average_delivery_days"] = (
        region_display_data["average_delivery_days"]
        .map(lambda value: f"{float(value):.2f}")
    )

    region_display_data = region_display_data[
        [
            "customer_state",
            "order_count",
            "payment_amount",
            "average_order_payment",
            "delivery_evaluable_order_count",
            "late_delivery_rate",
            "average_delivery_days",
        ]
    ].rename(
        columns={
            "customer_state": "客户州",
            "order_count": "订单数",
            "payment_amount": "客户支付金额",
            "average_order_payment": "平均订单支付金额",
            "delivery_evaluable_order_count": "可评价配送订单数",
            "late_delivery_rate": "延迟配送率",
            "average_delivery_days": "平均配送天数",
        }
    )

    st.dataframe(
        region_display_data,
        use_container_width=True,
        hide_index=True,
    )

    st.caption(
        "区域指标按客户州汇总；平均订单支付金额、"
        "延迟配送率和平均配送天数均按对应订单样本加权计算。"
    )


    st.divider()
    st.subheader("指标字典与 AI 查询边界")

    metric_dictionary = build_metric_dictionary()

    (
        column_metric_count,
        column_source_count,
        column_dimension_count,
    ) = st.columns(3)

    with column_metric_count:
        st.metric(
            "已治理指标数",
            format_integer(len(metric_dictionary)),
        )

    with column_source_count:
        st.metric(
            "涉及数据来源数",
            format_integer(
                metric_dictionary["source_table"].nunique()
            ),
        )

    with column_dimension_count:
        supported_dimensions = set()

        for dimension_text in metric_dictionary[
            "supported_dimensions"
        ]:
            supported_dimensions.update(
                item.strip()
                for item in str(dimension_text).split("、")
                if item.strip()
            )

        st.metric(
            "已登记分析维度数",
            format_integer(len(supported_dimensions)),
        )

    metric_keyword = st.text_input(
        "搜索指标名称、代码或定义",
        placeholder="例如：延迟配送率、payment_amount、客户人数占比",
        key="metric_dictionary_keyword",
    ).strip()

    metric_display_data = metric_dictionary.copy()

    if metric_keyword:
        metric_search_text = (
            metric_display_data.astype(str)
            .agg(" ".join, axis=1)
            .str.lower()
        )

        metric_display_data = metric_display_data[
            metric_search_text.str.contains(
                metric_keyword.lower(),
                regex=False,
                na=False,
            )
        ]

    metric_display_data = metric_display_data.rename(
        columns={
            "metric_code": "指标代码",
            "metric_name": "指标名称",
            "definition": "业务定义",
            "calculation_rule": "计算口径",
            "unit": "单位",
            "source_table": "数据来源",
            "supported_dimensions": "支持维度",
            "usage_boundary": "使用边界",
        }
    )

    st.dataframe(
        metric_display_data,
        use_container_width=True,
        hide_index=True,
        column_config={
            "指标代码": st.column_config.TextColumn(
                "指标代码",
                width="medium",
            ),
            "指标名称": st.column_config.TextColumn(
                "指标名称",
                width="medium",
            ),
            "业务定义": st.column_config.TextColumn(
                "业务定义",
                width="large",
            ),
            "计算口径": st.column_config.TextColumn(
                "计算口径",
                width="large",
            ),
            "数据来源": st.column_config.TextColumn(
                "数据来源",
                width="large",
            ),
            "使用边界": st.column_config.TextColumn(
                "使用边界",
                width="large",
            ),
        },
    )

    st.info(
        "当前 AI 问答只允许使用上述已登记指标和当前程序提供的数据结果。"
        "自然语言查询只负责选择预审模板和安全参数；"
        "模型生成的 SQL 永远不会被执行。"
    )

    st.caption(
        "指标字典是后续自然语言查询、SQL 安全校验、结果溯源和报告事实检查的基础。"
    )



    st.divider()
    st.subheader("受控只读 SQL 查询")

    st.info(
        "本模块不接收任意 SQL，也不执行模型生成的 SQL。"
        "用户只能选择经过审核的查询模板和受边界保护的参数；"
        "执行前会检查 SELECT 类型、单语句、ADS 表白名单、"
        "禁止关键字和最大返回行数。"
    )

    controlled_templates = (
        get_controlled_query_templates()
    )

    template_label_to_code = {
        template_metadata["name"]: template_code
        for template_code, template_metadata
        in controlled_templates.items()
    }

    st.markdown("### 自然语言安全查询")

    st.caption(
        "DeepSeek 仅负责识别查询模板、返回行数、最低样本量和排序参数；"
        "程序不会执行模型生成的 SQL。识别后必须由用户确认，"
        "再使用预审模板生成并校验只读 SQL。"
    )

    natural_query_question = st.text_input(
        "输入自然语言查询",
        placeholder=(
            "例如：查看延迟配送率最高的10个州；"
            "找出差评率最高的15个品类，至少100个评价"
        ),
        key="natural_language_safe_query_question",
    )

    if st.button(
        "解析查询意图",
        use_container_width=True,
        key="parse_natural_language_query",
    ):
        try:
            with st.spinner(
                "DeepSeek 正在识别模板和安全参数..."
            ):
                natural_query_plan = (
                    route_natural_language_query(
                        natural_query_question
                    )
                )

            st.session_state[
                "natural_language_query_plan"
            ] = natural_query_plan

        except Exception as error:
            st.session_state.pop(
                "natural_language_query_plan",
                None,
            )

            st.error("自然语言查询解析失败")
            st.exception(error)

    natural_query_plan = st.session_state.get(
        "natural_language_query_plan"
    )

    if natural_query_plan:
        if (
            natural_query_plan["status"]
            == "unsupported"
        ):
            st.warning(
                "当前受控模板无法支持这个问题。"
            )

            with st.container(border=True):
                st.markdown(
                    f"**原因**：{natural_query_plan['reason']}"
                )
                st.markdown(
                    "当前只支持月份、州、品类、RFM 客户分群"
                    "和商家配送风险五类查询。"
                )

        else:
            with st.container(border=True):
                st.markdown("**已识别查询计划**")

                (
                    natural_plan_template_column,
                    natural_plan_rows_column,
                    natural_plan_sort_column,
                    natural_plan_confidence_column,
                ) = st.columns(4)

                with natural_plan_template_column:
                    st.metric(
                        "查询模板",
                        natural_query_plan[
                            "template_name"
                        ],
                    )

                with natural_plan_rows_column:
                    st.metric(
                        "返回行数",
                        format_integer(
                            natural_query_plan["top_n"]
                        ),
                    )

                with natural_plan_sort_column:
                    sort_direction_text = (
                        "升序"
                        if natural_query_plan[
                            "sort_direction"
                        ] == "asc"
                        else "降序"
                    )

                    st.metric(
                        "排序方式",
                        (
                            f"{natural_query_plan['sort_name']} "
                            f"{sort_direction_text}"
                        ),
                    )

                with natural_plan_confidence_column:
                    st.metric(
                        "路由置信度",
                        (
                            f"{natural_query_plan['confidence']:.0%}"
                        ),
                    )

                if controlled_templates[
                    natural_query_plan["template_code"]
                ]["supports_min_sample"]:
                    st.markdown(
                        "**最低样本量**："
                        f"{natural_query_plan['min_sample']:,}"
                    )

                st.markdown(
                    f"**识别依据**：{natural_query_plan['reason']}"
                )

            if natural_query_plan["confidence"] < 0.55:
                st.warning(
                    "当前路由置信度较低，建议改写问题后重新解析。"
                )

            if st.button(
                "确认并执行预审查询",
                type="primary",
                use_container_width=True,
                key="confirm_natural_language_query",
                disabled=(
                    natural_query_plan["confidence"]
                    < 0.40
                ),
            ):
                query_started_at = datetime.now()
                clear_controlled_query_result_state()

                try:
                    natural_query_specification = (
                        build_controlled_query(
                            template_code=(
                                natural_query_plan[
                                    "template_code"
                                ]
                            ),
                            top_n=natural_query_plan[
                                "top_n"
                            ],
                            min_sample=natural_query_plan[
                                "min_sample"
                            ],
                            sort_by=natural_query_plan[
                                "sort_by"
                            ],
                            sort_direction=(
                                natural_query_plan[
                                    "sort_direction"
                                ]
                            ),
                        )
                    )

                    with st.spinner(
                        "正在生成预审 SQL、执行安全校验和只读查询..."
                    ):
                        (
                            natural_query_result,
                            natural_query_duration_ms,
                            natural_query_validation,
                        ) = execute_controlled_read_query(
                            natural_query_specification
                        )

                    st.session_state[
                        "controlled_query_result"
                    ] = natural_query_result
                    st.session_state[
                        "controlled_query_specification"
                    ] = natural_query_specification
                    st.session_state[
                        "controlled_query_validation"
                    ] = natural_query_validation
                    st.session_state[
                        "controlled_query_duration_ms"
                    ] = natural_query_duration_ms
                    st.session_state[
                        "controlled_query_trigger"
                    ] = "自然语言路由"

                    append_controlled_query_log(
                        {
                            "查询时间": query_started_at.strftime(
                                "%Y-%m-%d %H:%M:%S"
                            ),
                            "触发方式": "自然语言路由",
                            "原始问题": natural_query_plan[
                                "original_question"
                            ],
                            "路由置信度": (
                                f"{natural_query_plan['confidence']:.2%}"
                            ),
                            "模板代码": natural_query_plan[
                                "template_code"
                            ],
                            "模板名称": natural_query_plan[
                                "template_name"
                            ],
                            "执行状态": "成功",
                            "返回行数": len(
                                natural_query_result
                            ),
                            "耗时毫秒": round(
                                natural_query_duration_ms,
                                2,
                            ),
                            "参数": str(
                                natural_query_specification[
                                    "parameters"
                                ]
                            ),
                            "访问表": "、".join(
                                natural_query_validation[
                                    "table_references"
                                ]
                            ),
                            "错误信息": "",
                        }
                    )

                    st.success(
                        "自然语言查询已通过模板路由和安全校验。"
                    )

                except Exception as error:
                    clear_controlled_query_result_state()

                    append_controlled_query_log(
                        {
                            "查询时间": query_started_at.strftime(
                                "%Y-%m-%d %H:%M:%S"
                            ),
                            "触发方式": "自然语言路由",
                            "原始问题": natural_query_plan[
                                "original_question"
                            ],
                            "路由置信度": (
                                f"{natural_query_plan['confidence']:.2%}"
                            ),
                            "模板代码": natural_query_plan[
                                "template_code"
                            ],
                            "模板名称": natural_query_plan[
                                "template_name"
                            ],
                            "执行状态": "失败",
                            "返回行数": 0,
                            "耗时毫秒": "",
                            "参数": str(
                                natural_query_plan
                            ),
                            "访问表": "",
                            "错误信息": str(error),
                        }
                    )

                    st.error(
                        "自然语言受控查询执行失败"
                    )
                    st.exception(error)

    st.markdown("### 手动选择预审模板")

    selected_template_label = st.selectbox(
        "选择只读查询模板",
        options=list(
            template_label_to_code.keys()
        ),
        key="controlled_query_template",
    )

    selected_template_code = (
        template_label_to_code[
            selected_template_label
        ]
    )

    selected_template_metadata = (
        controlled_templates[
            selected_template_code
        ]
    )

    with st.container(border=True):
        st.markdown(
            f"""
**模板说明**

{selected_template_metadata['description']}

**登记指标**

{selected_template_metadata['metrics']}

**支持维度**

{selected_template_metadata['dimensions']}

**允许访问的数据表**

`{selected_template_metadata['source_tables']}`
"""
        )

    parameter_column_top, parameter_column_sample = (
        st.columns(2)
    )

    with parameter_column_top:
        if selected_template_metadata[
            "supports_top_n"
        ]:
            controlled_top_n = st.slider(
                "返回行数",
                min_value=5,
                max_value=100,
                value=20,
                step=5,
                key="controlled_query_top_n",
            )
        else:
            controlled_top_n = 20

            st.caption(
                "该模板使用固定安全返回上限。"
            )

    with parameter_column_sample:
        if selected_template_metadata[
            "supports_min_sample"
        ]:
            default_min_sample = (
                100
                if selected_template_code
                == "category_performance"
                else 10
            )

            controlled_min_sample = st.number_input(
                "最低样本量",
                min_value=1,
                max_value=10000,
                value=default_min_sample,
                step=1,
                key=(
                    "controlled_query_min_sample_"
                    f"{selected_template_code}"
                ),
            )
        else:
            controlled_min_sample = 10

            st.caption(
                "该模板不需要最低样本量参数。"
            )

    sort_column_metric, sort_column_direction = (
        st.columns(2)
    )

    sort_option_label_to_code = (
        selected_template_metadata["sort_options"]
    )

    default_sort_code = selected_template_metadata[
        "default_sort"
    ]

    default_sort_label = next(
        sort_label
        for sort_label, sort_code
        in sort_option_label_to_code.items()
        if sort_code == default_sort_code
    )

    with sort_column_metric:
        controlled_sort_label = st.selectbox(
            "排序指标",
            options=list(
                sort_option_label_to_code.keys()
            ),
            index=list(
                sort_option_label_to_code.keys()
            ).index(default_sort_label),
            key=(
                "controlled_query_sort_by_"
                f"{selected_template_code}"
            ),
        )

        controlled_sort_by = (
            sort_option_label_to_code[
                controlled_sort_label
            ]
        )

    with sort_column_direction:
        default_direction = (
            selected_template_metadata[
                "default_sort_direction"
            ]
        )

        controlled_sort_direction_label = (
            st.selectbox(
                "排序方向",
                options=["降序", "升序"],
                index=(
                    0
                    if default_direction == "desc"
                    else 1
                ),
                key=(
                    "controlled_query_sort_direction_"
                    f"{selected_template_code}"
                ),
            )
        )

        controlled_sort_direction = (
            "desc"
            if controlled_sort_direction_label
            == "降序"
            else "asc"
        )

    if st.button(
        "执行受控只读查询",
        type="primary",
        use_container_width=True,
        key="execute_controlled_query",
    ):
        query_started_at = datetime.now()
        clear_controlled_query_result_state()

        try:
            controlled_query_specification = (
                build_controlled_query(
                    template_code=(
                        selected_template_code
                    ),
                    top_n=controlled_top_n,
                    min_sample=controlled_min_sample,
                    sort_by=controlled_sort_by,
                    sort_direction=(
                        controlled_sort_direction
                    ),
                )
            )

            with st.spinner(
                "正在执行安全校验和只读查询..."
            ):
                (
                    controlled_query_result,
                    controlled_query_duration_ms,
                    controlled_query_validation,
                ) = execute_controlled_read_query(
                    controlled_query_specification
                )

            st.session_state[
                "controlled_query_result"
            ] = controlled_query_result

            st.session_state[
                "controlled_query_specification"
            ] = controlled_query_specification

            st.session_state[
                "controlled_query_validation"
            ] = controlled_query_validation

            st.session_state[
                "controlled_query_duration_ms"
            ] = controlled_query_duration_ms

            st.session_state[
                "controlled_query_trigger"
            ] = "手动模板"

            append_controlled_query_log(
                {
                    "查询时间": query_started_at.strftime(
                        "%Y-%m-%d %H:%M:%S"
                    ),
                    "触发方式": "手动模板",
                    "原始问题": "",
                    "路由置信度": "",
                    "模板代码": selected_template_code,
                    "模板名称": (
                        selected_template_metadata["name"]
                    ),
                    "执行状态": "成功",
                    "返回行数": len(
                        controlled_query_result
                    ),
                    "耗时毫秒": round(
                        controlled_query_duration_ms,
                        2,
                    ),
                    "参数": str(
                        controlled_query_specification[
                            "parameters"
                        ]
                    ),
                    "访问表": "、".join(
                        controlled_query_validation[
                            "table_references"
                        ]
                    ),
                    "错误信息": "",
                }
            )

        except Exception as error:
            clear_controlled_query_result_state()

            append_controlled_query_log(
                {
                    "查询时间": query_started_at.strftime(
                        "%Y-%m-%d %H:%M:%S"
                    ),
                    "触发方式": "手动模板",
                    "原始问题": "",
                    "路由置信度": "",
                    "模板代码": selected_template_code,
                    "模板名称": (
                        selected_template_metadata["name"]
                    ),
                    "执行状态": "失败",
                    "返回行数": 0,
                    "耗时毫秒": "",
                    "参数": (
                        f"top_n={controlled_top_n}, "
                        f"min_sample={controlled_min_sample}, "
                        f"sort_by={controlled_sort_by}, "
                        f"sort_direction="
                        f"{controlled_sort_direction}"
                    ),
                    "访问表": "",
                    "错误信息": str(error),
                }
            )

            st.error("受控只读查询执行失败")
            st.exception(error)

    controlled_query_result = st.session_state.get(
        "controlled_query_result"
    )

    controlled_query_specification = (
        st.session_state.get(
            "controlled_query_specification"
        )
    )

    controlled_query_validation = (
        st.session_state.get(
            "controlled_query_validation"
        )
    )

    controlled_query_duration_ms = (
        st.session_state.get(
            "controlled_query_duration_ms"
        )
    )

    if (
        controlled_query_result is not None
        and controlled_query_specification
        and controlled_query_validation
    ):
        st.success(
            "只读查询执行成功，安全校验已通过。"
        )

        (
            result_column_template,
            result_column_rows,
            result_column_duration,
            result_column_validation,
        ) = st.columns(4)

        with result_column_template:
            st.metric(
                "查询模板",
                controlled_query_specification[
                    "template_name"
                ],
            )

        with result_column_rows:
            st.metric(
                "返回行数",
                format_integer(
                    len(controlled_query_result)
                ),
            )

        with result_column_duration:
            st.metric(
                "执行耗时",
                (
                    f"{controlled_query_duration_ms:.2f} ms"
                ),
            )

        with result_column_validation:
            st.metric(
                "安全校验",
                controlled_query_validation[
                    "validation_status"
                ],
            )

        controlled_display_data = (
            format_controlled_query_display(
                controlled_query_result
            )
        )

        st.dataframe(
            controlled_display_data,
            use_container_width=True,
            hide_index=True,
        )

        with st.expander(
            "查看已审核 SQL 与校验结果"
        ):
            st.code(
                controlled_query_specification[
                    "sql"
                ],
                language="sql",
            )

            st.json(
                {
                    "模板代码": (
                        controlled_query_specification[
                            "template_code"
                        ]
                    ),
                    "模板参数": (
                        controlled_query_specification[
                            "parameters"
                        ]
                    ),
                    "语句类型": (
                        controlled_query_validation[
                            "statement_type"
                        ]
                    ),
                    "允许访问的数据表": (
                        controlled_query_validation[
                            "table_references"
                        ]
                    ),
                    "最大返回行数": (
                        controlled_query_validation[
                            "maximum_rows"
                        ]
                    ),
                }
            )

        controlled_query_file_time = (
            datetime.now().strftime(
                "%Y%m%d_%H%M%S"
            )
        )

        st.download_button(
            label="下载本次查询结果（CSV）",
            data=controlled_query_result.to_csv(
                index=False,
            ).encode("utf-8-sig"),
            file_name=(
                "controlled_query_"
                f"{controlled_query_specification[
                    'template_code'
                ]}_"
                f"{controlled_query_file_time}.csv"
            ),
            mime="text/csv",
            use_container_width=True,
            key="download_controlled_query_result",
        )

    query_logs = st.session_state.get(
        "controlled_query_logs",
        [],
    )

    with st.expander(
        f"查看当前会话查询日志（{len(query_logs)} 条）"
    ):
        if query_logs:
            query_log_data = pd.DataFrame(
                query_logs
            )

            st.dataframe(
                query_log_data,
                use_container_width=True,
                hide_index=True,
            )

            log_download_column, log_clear_column = (
                st.columns(2)
            )

            with log_download_column:
                st.download_button(
                    label="下载查询日志（CSV）",
                    data=query_log_data.to_csv(
                        index=False,
                    ).encode("utf-8-sig"),
                    file_name=(
                        "controlled_query_log_"
                        f"{datetime.now().strftime(
                            '%Y%m%d_%H%M%S'
                        )}.csv"
                    ),
                    mime="text/csv",
                    use_container_width=True,
                    key="download_controlled_query_log",
                )

            with log_clear_column:
                if st.button(
                    "清空当前会话日志",
                    use_container_width=True,
                    key="clear_controlled_query_log",
                ):
                    st.session_state[
                        "controlled_query_logs"
                    ] = []

                    st.rerun()

            st.caption(
                "查询日志仅保存在当前 Streamlit 会话中，"
                "不会写入 SQL Server。"
            )

        else:
            st.caption(
                "当前会话尚未执行受控查询。"
            )


    st.divider()
    st.subheader("综合经营报告")

    st.info(
        "点击按钮后，DeepSeek 会综合经营规模、趋势、"
        "风险、品类、商家、客户和区域数据，"
        "生成面向管理层的 Markdown 经营报告。"
    )

    if st.button(
        "一键生成综合经营报告",
        type="primary",
        use_container_width=True,
        key="generate_management_report",
    ):
        try:
            report_business_context = (
                build_complete_business_context(
                    business_overview=business_overview,
                    risk_overview=risk_overview,
                    monthly_insight=monthly_insight,
                    top_category_data=top_category_data,
                    seller_risk_data=seller_risk_data,
                    customer_segment_data=customer_segment_data,
                    region_data=region_data,
                    metric_dictionary=metric_dictionary,
                )
            )

            report_question = """
请基于数据上下文生成一份面向电商管理层的综合经营报告。

必须使用 Markdown，并严格按照以下结构输出：

# 电商数据仓库综合经营报告

## 一、执行摘要
用3至5条要点概括当前经营状态、核心机会和最大风险。
所有比例必须使用准确的指标名称。
客户人数占比与消费贡献率不得混用。

## 二、核心经营表现
说明累计订单、商品成交额、客户支付金额、平均订单支付金额，
并分析最近完整月份、环比、历史峰值和历史月均对比。

## 三、经营风险优先级
按优先级分析延迟配送、取消、金额异常和时间异常。
每项必须引用数据依据，并说明影响。

## 四、重点品类诊断
识别高销售且差评率较高的品类，
区分需要改善体验的品类与值得继续投入的品类。

## 五、高风险商家诊断
列出最需要优先治理的商家，
综合延迟配送率、延迟订单数、配送样本量和成交额判断。

## 六、客户运营建议
分析 RFM 客户分群的客户数、客户人数占比、
消费贡献率和人均支付金额。
必须明确：
- 客户人数占比是客户数量占比。
- 消费贡献率是支付金额占比。
不得把消费贡献率写成客户占比或客户规模占比。
给出的留存、激活和价值提升建议均应标注为待验证方案。

## 七、区域经营建议
识别订单规模大但履约风险较高的州，
同时指出表现稳健或具有增长价值的区域。

## 八、30/60/90天行动计划
分别列出未来30天、60天和90天的可执行行动。
每个阶段至少3项，并明确：
- 行动对象；
- 建议动作；
- 建议跟踪的指标；
- 验证或复核方式。

不得设定数据上下文未提供依据的具体提升百分比、
降低百分比、增长目标或承诺性 KPI。
例如，不得自行写“复购率提升10%”或“延迟率降低20%”。
需要量化时，应写成“建立基线后再设定目标”
或“通过小规模实验评估效果”。

## 九、数据限制
明确说明报告仅基于提供的 ADS 层指标，
不完整月份已被排除，未提供的信息不得推断。
行动计划属于待验证的管理建议，不代表已证实效果。

要求：
- 使用中文。
- 结论简洁但有数据依据。
- 不得编造数据上下文之外的数字或事实。
- 必须准确区分实际指标、分析判断、行动建议和待验证目标。
- 不得把消费贡献率称为客户占比。
- 不得生成未经数据、实验或管理层目标支持的提升百分比。
- 州代码只能按原始缩写输出，不得自行补充州全名。
- 不得自行解释客户支付金额或其他指标的组成部分。
- 没有订单级关联或实验依据时，
  不得把延迟配送、差评或其他指标之间写成因果关系。
- 不要输出与经营分析无关的内容。
""".strip()

            with st.spinner(
                "DeepSeek 正在生成综合经营报告..."
            ):
                report_body = ask_deepseek(
                    question=report_question,
                    business_context=report_business_context,
                )

            generated_at = datetime.now().strftime(
                "%Y-%m-%d %H:%M:%S"
            )

            report_markdown = (
                f"> 生成时间：{generated_at}\n\n"
                f"{report_body}"
            )

            st.session_state[
                "management_report"
            ] = report_markdown

            st.session_state[
                "management_report_generated_at"
            ] = generated_at

        except Exception as error:
            st.error("综合经营报告生成失败")
            st.exception(error)

    management_report = st.session_state.get(
        "management_report"
    )

    if management_report:
        st.success("综合经营报告已生成")

        with st.container(border=True):
            safe_report = management_report.replace(
                "R$",
                "R\\$",
            )

            st.markdown(
                safe_report,
            )

        report_file_date = datetime.now().strftime(
            "%Y%m%d_%H%M%S"
        )

        st.download_button(
            label="下载综合经营报告（Markdown）",
            data=management_report.encode("utf-8"),
            file_name=(
                "ecommerce_management_report_"
                f"{report_file_date}.md"
            ),
            mime="text/markdown",
            use_container_width=True,
            key="download_management_report",
        )

        st.caption(
            "报告由 DeepSeek 根据程序提供的数据仓库指标生成，"
            "下载后仍应结合 Power BI 和原始报表复核。"
        )

    st.divider()

    st.subheader("DeepSeek 经营分析问答")

    st.info(
        "DeepSeek 将根据当前数据仓库经营指标回答问题。"
        "模型只能看到程序提供的数据上下文，"
        "不会直接执行 SQL 或修改数据库。"
    )

    user_question = st.text_input(
        "请输入经营分析问题",
        placeholder=(
            "例如：哪些州订单规模大但履约风险较高？"
        ),
        key="deepseek_business_question",
    )

    if st.button(
        "开始智能分析",
        type="primary",
        use_container_width=True,
    ):
        question = user_question.strip()

        if not question:
            st.warning("请先输入一个经营分析问题。")

        else:
            business_context = (
                build_complete_business_context(
                    business_overview=business_overview,
                    risk_overview=risk_overview,
                    monthly_insight=monthly_insight,
                    top_category_data=top_category_data,
                    seller_risk_data=seller_risk_data,
                    customer_segment_data=customer_segment_data,
                    region_data=region_data,
                    metric_dictionary=metric_dictionary,
                )
            )

            try:
                with st.spinner(
                    "DeepSeek 正在分析数据..."
                ):
                    deepseek_answer = ask_deepseek(
                        question=question,
                        business_context=business_context,
                    )

                st.success("分析完成")

                with st.container(border=True):
                    safe_answer = deepseek_answer.replace(
                        "R$",
                        "R\\$",
                    )

                    st.markdown(
                        safe_answer,
                    )

                st.caption(
                    "回答由 DeepSeek 根据程序提供的"
                    "数据仓库指标生成，请结合原始报表复核。"
                )

            except Exception as error:
                st.error("DeepSeek 分析失败")
                st.exception(error)


except Exception as error:
    st.error("SQL Server 数据仓库读取失败")
    st.exception(error)
