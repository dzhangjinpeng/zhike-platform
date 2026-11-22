"""提示词规范：5 要素逐条判断，计入「大屏」项（取各版最高）"""
import os

os.environ["LLM_MOCK"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from app import config, promptcheck  # noqa: E402
from app.main import app  # noqa: E402
from tests.test_report import FULL_PROMPT  # noqa: E402

c = TestClient(app)


def test_rules():
    full = promptcheck.check(FULL_PROMPT, ["dev", "pass", "ontime", "ratio"])
    assert full["score"] == 5 and all(not i["tip"] for i in full["items"])
    weak = promptcheck.check("帮我做个大屏", ["ratio"])
    assert weak["score"] == 0 and all(i["tip"] for i in weak["items"])


def test_weak_prompt_loses_points_and_is_shown():
    c.post("/api/teacher/reset")
    name = config.ROSTER["students"][1]
    sid = c.post("/api/session", json={"name": name, "pc": "02"}).json()["sid"]
    c.post("/api/upload", data={"sid": sid, "use_sample": "true"})
    j = c.post("/api/chat", json={"sid": sid, "text": "营收占比 = 原材料采购金额 ÷ 营业收入总额 × 100%，生成大屏，趋势用折线图"}).json()
    assert j["pcheck"]["score"] == 1          # 只写到图表要求
    me = next(x for x in c.get("/api/teacher/report").json()["rows"] if x["name"] == name)
    assert me["pts"][6] == 1 + 5 and "提示词规范 1/5" in me["comment"]
    j = c.post("/api/chat", json={"sid": sid, "text": FULL_PROMPT}).json()
    assert j["pcheck"]["score"] == 5
    me = next(x for x in c.get("/api/teacher/report").json()["rows"] if x["name"] == name)
    assert me["pts"][6] == 10
    st = c.get(f"/api/session/{sid}/state").json()
    assert any(m.get("pcheck") for m in st["msgs"])
