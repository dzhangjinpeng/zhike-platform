"""四维评价：教师、学生互评、企业导师、AI；互评分配、匿名、不能评自己；未评维度不参与加权"""
import os

os.environ["LLM_MOCK"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from app import config, mentor  # noqa: E402
from app.main import app  # noqa: E402
from tests.test_report import FULL_PROMPT, GOOD, OVERALL_FULL  # noqa: E402

c = TestClient(app)


def _done(i):
    sid = c.post("/api/session", json={"name": config.ROSTER["students"][i], "pc": f"{i:02d}"}).json()["sid"]
    c.post("/api/upload", data={"sid": sid, "use_sample": "true"})
    c.post("/api/chat", json={"sid": sid, "text": FULL_PROMPT})
    c.post("/api/board/grade", json={"sid": sid, "answers": GOOD})
    c.post("/api/overall", json={"sid": sid, "text": OVERALL_FULL})
    assert c.post("/api/submit", json={"sid": sid, "answers": {}}).json()["ok"]
    return sid


def test_four_dimensions(monkeypatch):
    monkeypatch.setattr(mentor, "get", lambda: None)
    c.post("/api/teacher/reset")
    a, b, d = _done(0), _done(1), _done(2)
    e = c.get(f"/api/eval/{a}").json()
    assert [x["key"] for x in e["dims"]] == ["teacher", "ai", "peer"]          # 没填导师就不启用这一维
    ai = next(x for x in e["dims"] if x["key"] == "ai")
    assert ai["done"] and e["total"] == ai["score"]                             # 只有 AI 评价时，总评 = AI 评价
    tasks = e["tasks"]
    assert len(tasks) == 2 and a not in [t["target"] for t in tasks]

    bad = c.post("/api/eval/peer", json={"sid": a, "target": a, "scores": [5] * 5, "comment": "很好很好很好很好很好"})
    assert bad.status_code == 400
    r = c.post("/api/eval/peer", json={"sid": a, "target": tasks[0]["target"], "scores": [5, 4, 5, 4, 5],
                                       "comment": "图表选型合理，建议合格率图加上预警线说明"}).json()
    assert r["tasks"][0]["done"]
    assert c.post("/api/eval/peer", json={"sid": a, "target": tasks[1]["target"], "scores": [4] * 5,
                                          "comment": ""}).status_code == 200      # 评语选填
    got = c.get(f"/api/eval/{tasks[0]['target']}").json()
    peer = next(x for x in got["dims"] if x["key"] == "peer")
    assert peer["score"] == 92.0 and peer["n"] == 1 and "from" not in str(peer)   # 匿名

    v = c.post("/api/teacher/eval", json={"sid": b, "role": "teacher", "score": 90, "comment": "口径清楚，结论有数据支撑"}).json()
    t = next(x for x in v["dims"] if x["key"] == "teacher")
    assert t["score"] == 90 and t["by"] == "任课教师"
    assert c.post("/api/teacher/eval", json={"sid": b, "role": "mentor", "score": 90}).status_code == 400
    assert c.post("/api/teacher/eval", json={"sid": b, "role": "teacher", "score": 120}).status_code == 400

    row = next(x for x in c.get("/api/teacher/report").json()["rows"] if x.get("sid") == b)
    assert row["eval"]["total"] is not None and c.get(f"/api/teacher/students/{d}").json()["eval"]["dims"]
