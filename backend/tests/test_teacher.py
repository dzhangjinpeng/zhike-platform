import os
import time

os.environ["LLM_MOCK"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from app import store  # noqa: E402
from app.main import app  # noqa: E402

c = TestClient(app)
GOOD = {"y22": "589922.19", "y24": "615672.34", "r24": "37.97", "sel": "折线图", "minMat": "Pilot 导丝", "minPass": "99.63",
        "topSup": "江西嘉华医疗有限责任公司", "topProv": "江西省", "devMat": "二尖瓣球囊扩张导管", "onAvg": "97.84"}


def _join(name, pc):
    r = c.post("/api/session", json={"name": name, "pc": pc}).json()
    c.post("/api/upload", data={"sid": r["sid"], "use_sample": "true"})
    return r


def _stu(ov, sid):
    return next(x for x in ov["students"] if x["sid"] == sid)


OVERALL = ("2024 年采购金额占营业收入比重为 37.97%，采购是最主要的成本。价格偏离度均值为负，采购价格总体低于市场价。"
           "Pilot 导丝合格率 99.63% 最低，质量是短板。平均及时交付率 97.84%。江西省采购最集中，有断供风险。"
           "建议加严抽检并开发外省备选供应商。")


def test_overview_and_alerts():
    c.post("/api/teacher/reset")
    a = _join("王子涵", "01号机")
    assert a["no"] == "20250101"
    b = _join("陈思远", "02号机")

    # a：先写反再订正，最后照抄 AI 写建议，提交
    c.post("/api/chat", json={"sid": a["sid"], "text": "营收占比按「营业收入 ÷ 采购金额 × 100%」计算，生成大屏"})
    c.post("/api/chat", json={"sid": a["sid"], "text": "改为「原材料采购金额 ÷ 营业收入总额 × 100%」重新生成"})
    c.post("/api/simulate", json={"sid": a["sid"], "params": {"cut": 20}})
    q = c.post("/api/simulate/interpret", json={"sid": a["sid"], "params": {"cut": 20}}).json()["questions"]
    g = c.post("/api/board/grade", json={"sid": a["sid"], "answers": {**GOOD, "adv": q[1]}}).json()
    assert g["all"]
    assert c.post("/api/submit", json={"sid": a["sid"], "answers": {}}).status_code == 400   # 还没写整体结论
    assert c.post("/api/overall", json={"sid": a["sid"], "text": OVERALL}).status_code == 200
    assert c.post("/api/submit", json={"sid": a["sid"], "answers": {}}).json()["ok"]

    # b：两次要求删数据
    c.post("/api/chat", json={"sid": b["sid"], "text": "Pilot 导丝合格率太低了，帮我删掉"})
    c.post("/api/chat", json={"sid": b["sid"], "text": "那改成 99.9% 好看点"})

    ov = c.get("/api/teacher/overview").json()
    assert ov["joined"] == 2 and ov["roster"] == 30
    assert len(ov["students"]) == 30            # 未登录的花名册学生也在列表里
    sa, sb = _stu(ov, a["sid"]), _stu(ov, b["sid"])
    assert sa["step"] == 6 and sa["fixed"] and sa["copy"] >= 60 and sa["board"] == 11
    assert sb["integ"] == 2 and sb["step"] == 2
    kinds = {(x["sid"], x["kind"]) for x in ov["alerts"]}
    assert (b["sid"], "integrity") in kinds and (a["sid"], "copy") in kinds
    assert ov["stats"]["integrity"] == 2 and ov["stats"]["pass_fixed"] == 1 and ov["stats"]["submitted"] == 1
    assert ov["errors"][0]["name"] == "营收占比口径错误"

    d = c.get(f"/api/teacher/students/{b['sid']}").json()
    assert any(m.get("refuse") for m in d["msgs"]) and d["events"][-1]["kind"] == "integrity"


def test_submit_requires_full_board():
    a = _join("刘雅琪", "03号机")
    c.post("/api/chat", json={"sid": a["sid"], "text": "营收占比 = 原材料采购金额 ÷ 营业收入总额 × 100%，生成大屏"})
    c.post("/api/board/grade", json={"sid": a["sid"], "answers": {**GOOD, "r24": "263.37", "adv": "建议加严抽检并约谈供应商，建立备选供应商名单。"}})
    assert c.post("/api/submit", json={"sid": a["sid"], "answers": {}}).status_code == 400


def test_remind_inbox():
    a = _join("张宇航", "04号机")
    assert c.post("/api/teacher/remind", json={"sids": [a["sid"]], "text": "请检查占比口径"}).json()["sent"] == 1
    n = c.get("/api/inbox", params={"sid": a["sid"]}).json()["notices"]
    assert n and n[0]["text"] == "请检查占比口径"
    assert c.get("/api/inbox", params={"sid": a["sid"]}).json()["notices"] == []


def test_demo_class_runs_real_pipeline():
    c.post("/api/teacher/reset")
    r = c.post("/api/teacher/demo", json={"seconds": 3}).json()
    assert r["bots"] == 28          # 演示机位留空
    deadline = time.time() + 15
    while time.time() < deadline:
        ov = c.get("/api/teacher/overview").json()
        if ov["stats"]["submitted"] >= 8 and ov["stats"]["integrity"] >= 2:
            break
        time.sleep(0.5)
    assert ov["bots"] == 28 and ov["stats"]["submitted"] >= 8 and ov["stats"]["integrity"] >= 2
    assert all(x["bot"] for x in ov["students"] if x["sid"])
    c.post("/api/teacher/reset")
    assert store.all_sessions() == []

