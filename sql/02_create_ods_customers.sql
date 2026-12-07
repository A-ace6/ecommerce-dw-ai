USE [olist_dw];
GO


/* ============================================================
   ODS客户原始表
   数据来源：olist_customers_dataset.csv
   数据粒度：一行一个订单级客户ID

   注意：
   1. customer_id在该表中唯一，用于关联订单表。
   2. customer_unique_id代表真实客户，允许重复，
      因为同一个真实客户可能产生多个customer_id。
   ============================================================ */

IF OBJECT_ID(N'ods.olist_customers', N'U') IS NULL
BEGIN
    CREATE TABLE [ods].[olist_customers]
    (
        /* 订单级客户ID，源数据主键 */
        [customer_id] CHAR(32) NOT NULL,

        /* 跨订单识别同一真实客户，不能设置唯一约束 */
        [customer_unique_id] CHAR(32) NOT NULL,

        /* 邮编前5位，必须使用字符类型，避免前导0丢失 */
        [customer_zip_code_prefix] CHAR(5) NOT NULL,

        /* 巴西城市名称可能包含重音字符，因此使用NVARCHAR */
        [customer_city] NVARCHAR(50) NOT NULL,

        /* 州代码，如SP、RJ */
        [customer_state] CHAR(2) NOT NULL,

        /* 数据来源文件 */
        [source_file_name] VARCHAR(100) NOT NULL
            CONSTRAINT [DF_ods_olist_customers_source_file]
            DEFAULT ('olist_customers_dataset.csv'),

        /* 数据进入ODS的时间 */
        [etl_load_time] DATETIME2(0) NOT NULL
            CONSTRAINT [DF_ods_olist_customers_load_time]
            DEFAULT (SYSDATETIME()),

        CONSTRAINT [PK_ods_olist_customers]
            PRIMARY KEY CLUSTERED ([customer_id])
    );
END;
GO


/* ============================================================
   为真实客户ID建立普通索引
   customer_unique_id允许重复，所以不是唯一索引
   ============================================================ */

IF NOT EXISTS
(
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID(N'ods.olist_customers')
      AND name = N'IX_ods_olist_customers_unique_id'
)
BEGIN
    CREATE NONCLUSTERED INDEX
        [IX_ods_olist_customers_unique_id]
    ON [ods].[olist_customers]
        ([customer_unique_id]);
END;
GO


/* ============================================================
   检查表结构
   ============================================================ */

SELECT
    schemas.name AS schema_name,
    tables.name AS table_name,
    columns.column_id,
    columns.name AS column_name,
    types.name AS data_type,

    CASE
        WHEN types.name IN
        (
            'char',
            'varchar'
        )
        THEN columns.max_length

        WHEN types.name IN
        (
            'nchar',
            'nvarchar'
        )
        THEN columns.max_length / 2

        ELSE NULL
    END AS maximum_character_length,

    columns.precision,
    columns.scale,
    columns.is_nullable

FROM sys.tables AS tables

INNER JOIN sys.schemas AS schemas
    ON tables.schema_id = schemas.schema_id

INNER JOIN sys.columns AS columns
    ON tables.object_id = columns.object_id

INNER JOIN sys.types AS types
    ON columns.user_type_id = types.user_type_id

WHERE schemas.name = N'ods'
  AND tables.name = N'olist_customers'

ORDER BY columns.column_id;
GO


/* 检查索引 */
SELECT
    indexes.name AS index_name,
    indexes.type_desc,
    indexes.is_unique,
    columns.name AS indexed_column

FROM sys.indexes AS indexes

INNER JOIN sys.index_columns AS index_columns
    ON indexes.object_id = index_columns.object_id
   AND indexes.index_id = index_columns.index_id

INNER JOIN sys.columns AS columns
    ON index_columns.object_id = columns.object_id
   AND index_columns.column_id = columns.column_id

WHERE indexes.object_id =
      OBJECT_ID(N'ods.olist_customers')

ORDER BY
    indexes.index_id,
    index_columns.key_ordinal;
GO