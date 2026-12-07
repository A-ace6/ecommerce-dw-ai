import pandas as pd
from pathlib import Path


# 数据文件目录
data_path = Path(__file__).resolve().parents[1] / "data" / "raw"


# 获取所有csv文件
csv_files = list(data_path.glob("*.csv"))


print("=" * 60)
print("Olist 原始数据文件检查")
print("=" * 60)


for file in csv_files:

    try:
        df = pd.read_csv(
            file,
            encoding="utf-8"
        )

        print("\n文件名：", file.name)
        print("数据行数：", df.shape[0])
        print("字段数量：", df.shape[1])

        print("字段：")
        print(list(df.columns))

    except Exception as e:
        print("\n读取失败：", file.name)
        print(e)


print("\n检查完成")