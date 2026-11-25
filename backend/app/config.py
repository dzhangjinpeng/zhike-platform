"""运行配置：从环境变量或 backend/.env 读取。"""
import json
import re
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


def norm_pc(pc: str) -> str:
    """“30”“30号”“30号机”都统一成“30号机”；没有数字的原样返回"""
    m = re.search(r"\d+", pc or "")
    return f"{int(m.group()):02d}号机" if m else (pc or "").strip()


def demo_pc() -> str:
    """演示机位：老师上课/讲课时自己现场操作的那台机器，默认是花名册最后一个机位，可用 ZHIKE_DEMO_PC 指定"""
    return norm_pc(os.getenv("ZHIKE_DEMO_PC", "")) or f"{max(len(ROSTER.get('students', [])), 1):02d}号机"

# 教师端预警阈值（秒）
STUCK_SECONDS = int(os.getenv("STUCK_SECONDS", "90"))     # 核对不一致超过此时长未订正
IDLE_SECONDS = int(os.getenv("IDLE_SECONDS", "300"))      # 无操作超过此时长
ONLINE_SECONDS = 20                                       # 学生端每 4 秒心跳，20 秒内算在线
COPY_THRESHOLD = 0.6                                      # 建议与 AI 回复相似度预警线

# 教师上传的本班案例数据包（内存保存，重启后恢复为示例数据）：{"files": [(文件名, 字节)], "company": str, "time": str}
CASE: dict = {}


# 大屏里的图表库：先用平台自带文件（/vendor，不依赖外网），缺失时退回公共 CDN
ECHARTS_JS = ('<script src="/vendor/echarts.min.js"></script>'
              "<script>window.echarts||document.write('<script src=\"https://cdnjs.cloudflare.com/ajax/libs/echarts/5.5.0/echarts.min.js\"><\\/script>')</script>")
LIQUID_JS = '<script src="/vendor/echarts-liquidfill.min.js"></script>'
