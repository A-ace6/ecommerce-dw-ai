from pathlib import Path
import tomllib

from openai import OpenAI


# ============================================================
# 1. 读取 Streamlit 密钥文件
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SECRETS_PATH = PROJECT_ROOT / ".streamlit" / "secrets.toml"

if not SECRETS_PATH.exists():
    raise FileNotFoundError(
        f"没有找到密钥文件：{SECRETS_PATH}"
    )

with SECRETS_PATH.open("rb") as file:
    secrets = tomllib.load(file)

api_key = secrets.get("DEEPSEEK_API_KEY")

if not api_key:
    raise RuntimeError(
        "secrets.toml 中没有找到 DEEPSEEK_API_KEY。"
    )


# ============================================================
# 2. 创建 DeepSeek 客户端
# ============================================================

client = OpenAI(
    api_key=api_key,
    base_url="https://api.deepseek.com",
)


# ============================================================
# 3. 测试 API 调用
# ============================================================

print("=" * 70)
print("DeepSeek API 连接测试")
print("=" * 70)

response = client.chat.completions.create(
    model="deepseek-v4-flash",
    messages=[
        {
            "role": "system",
            "content": "你是一个简洁的数据分析助手。",
        },
        {
            "role": "user",
            "content": "只回复：DeepSeek API连接成功",
        },
    ],
    stream=False,
)

answer = response.choices[0].message.content

print("\n模型返回：")
print(answer)

print("\n" + "=" * 70)
print("DeepSeek API 测试完成")
print("=" * 70)