"""整体分析结论：学生先写（锁定）→ 程序判覆盖 → AI 参考结论（数字只能来自计算层）。"""
from fastapi.testclient import TestClient

from app import overall
from app.cleaning import load_sample
from app.compute import compute
from app import config
from app.main import app

c = TestClient(app)
STD = compute(load_sample(config.SAMPLE))
GOOD = {"y22": "589922.19", "y24": "615672.34", "r24": "37.97", "sel": "折线图", "minMat": "Pilot 导丝", "minPass": "99.63",
        "onAvg": "97.84", "topSup": "江西嘉华医疗有限责任公司", "topProv": "江西", "devMat": "二尖瓣球囊扩张导管",
        "adv": "Pilot 导丝合格率 99.63% 最低，建议加严到货抽检并约谈供应商，开发外省备选供应商。"}


def test_coverage_and_score():
    cov = overall.coverage("采购金额占营收比重 37.97%。质量方面 Pilot 导丝合格率最低。建议加严抽检。")
    hit = {x["key"]: (x["hit"], x["data"]) for x in cov}
    assert hit["scale"] == (True, True) and hit["quality"] == (True, False) and hit["advice"][0]
    assert not hit["price"][0] and not hit["delivery"][0]
    assert overall.score(cov) == 1 + 0.5 + 1 + (1 if hit["concentration"][0] else 0)


def test_scrub_keeps_only_fact_numbers():
    allowed = overall._numbers(overall.facts(STD))
    out = overall.scrub("比重 37.97%，合格率 99.63%，编造 88.88%，金额 615,672.34 万元，2024 年", allowed)
    assert "37.97%" in out and "99.63%" in out and "615,672.34" in out and "88.88" not in out and "2024" in out


def test_rule_report_numbers_are_facts():
    fx = overall.facts(STD)
    rep = overall._rule_report(fx)
    allowed = overall._numbers(fx)
    for sec in rep["sections"]:
        assert overall.scrub(sec["text"], allowed) == sec["text"]
    assert [x["key"] for x in rep["sections"]] == [d[0] for d in overall.DIMS]


def test_overall_flow_locks_first_draft():
    sid = c.post("/api/session", json={"name": "结论测试", "pc": "1"}).json()["sid"]
    c.post("/api/upload", data={"sid": sid, "use_sample": "true"})
    text = "采购金额占营业收入比重 37.97%，成本压力大。" * 4
    assert c.post("/api/overall", json={"sid": sid, "text": text}).status_code == 400        # 答题板没做完
    c.post("/api/board/grade", json={"sid": sid, "answers": GOOD})
    assert c.post("/api/overall", json={"sid": sid, "text": "太短"}).status_code == 400
    r = c.post("/api/overall", json={"sid": sid, "text": text}).json()
    assert r["text"] == text and len(r["ai"]["sections"]) == 6 and r["ai"]["comment"]
    assert c.post("/api/overall", json={"sid": sid, "text": text + "改"}).status_code == 400  # 初稿锁定
    st = c.get(f"/api/session/{sid}/state").json()
    assert st["overall"]["text"] == text
