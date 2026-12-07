import pyodbc


# ============================================================
# 1. SQL Server连接配置
# ============================================================

SERVER_NAME = r"localhost"
DATABASE_NAME = "olist_dw"


# ============================================================
# 2. 查找当前电脑安装的SQL Server ODBC驱动
# ============================================================

installed_drivers = pyodbc.drivers()

print("=" * 70)
print("SQL Server Python连接测试")
print("=" * 70)

print("\n当前电脑安装的ODBC驱动：")

for driver_name in installed_drivers:
    print(f"- {driver_name}")


preferred_drivers = [
    "ODBC Driver 18 for SQL Server",
    "ODBC Driver 17 for SQL Server",
]

selected_driver = None

for driver_name in preferred_drivers:
    if driver_name in installed_drivers:
        selected_driver = driver_name
        break


if selected_driver is None:
    raise RuntimeError(
        "没有找到ODBC Driver 18或17 for SQL Server。"
        "请把上面输出的驱动列表发给我。"
    )


print(f"\n本次使用驱动：{selected_driver}")


# ============================================================
# 3. 构造连接字符串
# ============================================================

connection_string = (
    f"DRIVER={{{selected_driver}}};"
    f"SERVER={SERVER_NAME};"
    f"DATABASE={DATABASE_NAME};"
    "Trusted_Connection=yes;"
    "Encrypt=yes;"
    "TrustServerCertificate=yes;"
)


# ============================================================
# 4. 测试数据库连接
# ============================================================

try:
    with pyodbc.connect(
        connection_string,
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

        print("\n一、连接信息")
        print("-" * 70)
        print(f"服务器名称：{server_name}")
        print(f"当前数据库：{database_name}")
        print(f"登录账户：  {login_name}")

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

        orders_table_exists = cursor.fetchone()[0]

        cursor.execute(
            """
            SELECT COUNT(*)
            FROM ods.olist_orders;
            """
        )

        orders_row_count = cursor.fetchone()[0]

        print("\n二、项目对象检查")
        print("-" * 70)
        print(f"目标架构数量：{schema_count}")
        print(
            "ods.olist_orders是否存在："
            f"{'是' if orders_table_exists == 1 else '否'}"
        )
        print(
            "ods.olist_orders当前数据行数："
            f"{orders_row_count:,}"
        )

        print("\n" + "=" * 70)
        print("Python连接SQL Server成功")
        print("=" * 70)

except pyodbc.Error as error:
    print("\n" + "=" * 70)
    print("Python连接SQL Server失败")
    print("=" * 70)
    print(error)
    raise