"""运行配置：从环境变量或 backend/.env 读取。"""
import json
import os
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / "data"
SAMPLE = DATA / "sample"
FRONTEND = BASE.parent / "frontend"


def _load_env() -> None:
    env = BASE / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


_load_env()

LLM_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.deepseek.com")
LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-chat")
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "30"))      # 单次等待上限；超时直接退回本地引擎
LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "1500"))  # 限制回复长度，避免生成过久
# 没有 Key 或显式设置 LLM_MOCK=1 时，使用规则版 mock，流程照样可用
LLM_MOCK = os.getenv("LLM_MOCK", "") == "1" or not LLM_API_KEY

REFERENCE = json.loads((DATA / "reference.json").read_text(encoding="utf-8"))
ROSTER = json.loads((DATA / "roster.json").read_text(encoding="utf-8"))

# 教师端预警阈值（秒）
STUCK_SECONDS = int(os.getenv("STUCK_SECONDS", "90"))     # 核对不一致超过此时长未订正
IDLE_SECONDS = int(os.getenv("IDLE_SECONDS", "300"))      # 无操作超过此时长
ONLINE_SECONDS = 20                                       # 学生端每 4 秒心跳，20 秒内算在线
COPY_THRESHOLD = 0.6                                      # 建议与 AI 回复相似度预警线

# 教师上传的本班案例数据包（内存保存，重启后恢复为示例数据）：{"files": [(文件名, 字节)], "company": str, "time": str}
CASE: dict = {}
