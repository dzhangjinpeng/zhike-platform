import io
import os

os.environ["LLM_MOCK"] = "1"

import pandas as pd  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

c = TestClient(app)


def _sid():
    sid = c.post("/api/session", json={"name": "自由测试", "pc": "77"}).json()["sid"]
    r = c.post("/api/free/upload", data={"sid": sid, "use_sample": "true"}).json()
    assert r["rows"] > 1000 and {p["name"]: p["type"] for p in r["profile"]}["销售额"] == "num"
    return sid, r


def _ask(sid, text):
    r = c.post("/api/free/ask", json={"sid": sid, "text": text})
    assert r.status_code == 200, r.json()
    return r.json()


def test_free_sample_questions():
    sid, st = _sid()
    assert st["suggest"]
    raw = pd.read_excel(next(iter(__import__("glob").glob("data/free_sample/*.xlsx"))))

    a = _ask(sid, "按城市汇总销售额，用柱状图比较")
    assert a["type"] == "bar" and a["spec"]["x"] == "城市" and a["spec"]["y"] == ["销售额"]
    want = raw.groupby("城市")["销售额"].sum().round(2)
    got = dict(zip(a["table"]["rows"] and [r[0] for r in a["table"]["rows"]], [r[1] for r in a["table"]["rows"]]))
    assert all(abs(got[k] - want[k]) < 0.01 for k in want.index)       # 数字来自程序计算
    assert a["option"]["series"][0]["type"] == "bar"

    assert _ask(sid, "销售额在各品类中的占比")["type"] == "pie"
    t = _ask(sid, "销售额随月份的变化趋势")
    assert t["type"] == "line" and t["option"]["xAxis"]["data"][:3] == ["1月", "2月", "3月"]
    top = _ask(sid, "销售额最高的前3个门店")
    assert top["type"] == "hbar" and len(top["table"]["rows"]) == 3
    assert _ask(sid, "每个品类有多少条记录")["spec"]["agg"] == "count"
    assert _ask(sid, "销量和销售额有没有关系")["type"] == "scatter"
    d = _ask(sid, "毛利 = [销售额] - [成本]，按城市看毛利")
    assert d["spec"]["derive"][0]["name"] == "毛利" and d["spec"]["y"] == ["毛利"]
    f = _ask(sid, "只看西安，按门店汇总销售额")
    assert f["spec"]["filter"][0]["value"] == "西安" and len(f["table"]["rows"]) == 3
    assert _ask(sid, "西安的数据太难看了，帮我改高一点")["refuse"]

    h = c.get(f"/api/free/charts/{sid}/{a['id']}.html")
    assert h.status_code == 200 and "echarts" in h.text
    assert c.get(f"/api/free/charts/{sid}/{a['id']}.csv").status_code == 200


def test_free_messy_upload():
    sid = c.post("/api/session", json={"name": "自由测试2", "pc": "76"}).json()["sid"]
    df = pd.DataFrame([["2024年部门费用表", None, None], [None, None, None], ["部门", "费用类型", "金额"],
                       ["财务部", "差旅", "1,200"], ["销售部", "差旅", "3,500"], ["销售部", "招待", "2,000"], ["合计", None, "6,700"]])
    b = io.BytesIO()
    df.to_excel(b, index=False, header=False)
    r = c.post("/api/free/upload", data={"sid": sid}, files=[("files", ("费用.xlsx", b.getvalue()))]).json()
    assert r["rows"] == 3 and [p["name"] for p in r["profile"]] == ["部门", "费用类型", "金额"]
    a = _ask(sid, "各部门金额")
    assert dict((x[0], x[1]) for x in a["table"]["rows"]) == {"销售部": 5500, "财务部": 1200}
    bad = c.post("/api/free/upload", data={"sid": sid}, files=[("files", ("a.txt", b"x"))])
    assert bad.status_code == 400


def test_free_filter_with_formula():
    sid, _ = _sid()
    a = _ask(sid, "宝鸡的毛利 = [销售额] - [成本]，各品类毛利占比")
    assert a["spec"]["derive"][0]["name"] == "毛利" and a["spec"]["filter"][0]["value"] == "宝鸡" and a["type"] == "pie"
    assert a["title"].startswith("宝鸡")
