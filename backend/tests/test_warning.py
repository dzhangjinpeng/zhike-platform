import os
import time

os.environ["LLM_MOCK"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

c = TestClient(app)
GOOD = {"y22": "589922.19", "y24": "615672.34", "r24": "37.97", "sel": "折线图", "minMat": "Pilot 导丝", "minPass": "99.63",
        "topSup": "江西嘉华医疗有限责任公司", "topProv": "江西省", "devMat": "二尖瓣球囊扩张导管", "onAvg": "97.84"}
ADV = "建议对 Pilot 导丝的供应商发出整改通知并加严到货抽检，同时培育江西以外的备选供应商，降低区域断供风险。"


def _join(name, pc):
    sid = c.post("/api/session", json={"name": name, "pc": pc}).json()["sid"]
    c.post("/api/upload", data={"sid": sid, "use_sample": "true"})
    c.post("/api/chat", json={"sid": sid, "text": "营收占比 = 原材料采购金额 ÷ 营业收入总额 × 100%，生成大屏"})
    return sid


def test_indicator_system_and_peer_copy():
    c.post("/api/teacher/reset")
    c.delete("/api/teacher/warn-config")
    a, b, d = _join("王子涵", "01号机"), _join("陈思远", "02号机"), _join("刘雅琪", "03号机")
    c.post("/api/board/grade", json={"sid": a, "answers": {**GOOD, "adv": ADV}})
    time.sleep(0.01)
    c.post("/api/board/grade", json={"sid": b, "answers": {**GOOD, "adv": ADV.replace("建议", "我建议", 1)}})
    c.post("/api/board/grade", json={"sid": d, "answers": {**GOOD, "r24": "263.37", "y22": "1", "y24": "2",
                                                           "adv": "先看合格率最低的物料，安排质检驻厂；采购价格按月复盘。"}})
    ov = c.get("/api/teacher/overview").json()
    w = ov["warn"]
    assert [x["key"] for x in w["dims"]] == ["progress", "accuracy", "integrity", "outcome"] and len(w["indicators"]) == 10
    peer = [x for x in ov["alerts"] if x["code"] == "I3"]
    assert {x["sid"] for x in peer} == {a, b} and all(x["level"] == "red" for x in peer)
    eb = next(x for x in peer if x["sid"] == b)["evidence"]
    assert eb["peer_name"] == "01号机" and eb["first"] == "peer" and any(seg[1] for seg in eb["a"])
    a2 = next(x for x in ov["alerts"] if x["sid"] == d and x["code"] == "A2")
    assert a2["value"] < 9
    stu = {x["sid"]: x for x in ov["students"] if x["sid"]}
    assert stu[b]["risk"] == "high" and stu[b]["peer"] >= 80

    # 老师调高阈值后，雷同不再报红
    r = c.post("/api/teacher/warn-config", json={"items": {"I3": {"yellow": 100, "red": 100}}})
    assert r.status_code == 200
    ov = c.get("/api/teacher/overview").json()
    assert not [x for x in ov["alerts"] if x["code"] == "I3"]
    assert c.post("/api/teacher/warn-config", json={"items": {"I3": {"yellow": 80, "red": 60}}}).status_code == 400
    c.delete("/api/teacher/warn-config")

    det = c.get(f"/api/teacher/students/{b}").json()
    assert any(x["code"] == "I3" for x in det["warn"]["alerts"])
