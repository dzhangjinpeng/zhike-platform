import io
import os

os.environ["LLM_MOCK"] = "1"

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

from app.main import app  # noqa: E402

c = TestClient(app)


def _setup():
    sid = c.post("/api/session").json()["sid"]
    r = c.post("/api/upload", data={"sid": sid, "use_sample": "true"})
    assert r.status_code == 200, r.text
    return sid


def test_full_flow(tmp_path):
    sid = _setup()
    r = c.post("/api/chat", json={"sid": sid, "text": "请生成大屏，营收占比按「营业收入 ÷ 采购金额 × 100%」计算"}).json()
    assert r["type"] == "version" and r["version"]["wrong"]
    assert any("超过 100%" in x for x in r["risk"])
    v1 = r["version"]["id"]
    ck = c.get(f"/api/versions/{v1}/check").json()
    assert not ck["ok"] and "营业收入总额" in ck["code"]

    r2 = c.post("/api/chat", json={"sid": sid, "text": "改为「原材料采购金额 ÷ 营业收入总额 × 100%」重新生成"}).json()
    assert not r2["version"]["wrong"]
    v2 = r2["version"]["id"]
    assert c.get(f"/api/versions/{v2}/check").json()["ok"]
    html = c.get(f"/api/versions/{v2}/dashboard.html").text
    assert "康佳医疗采购分析可视化综合大屏" in html and "37.97" in html

    sim = c.post("/api/simulate", json={"sid": sid, "params": {"cut": 30}}).json()
    assert abs(sim["scen"]["on"] - 97.31) < 0.01
    it = c.post("/api/simulate/interpret", json={"sid": sid, "params": {"cut": 30, "qual": 99.0}}).json()
    assert any("断供" in x for x in it["risk"]) and it["questions"]

    xl = c.get(f"/api/versions/{v2}/export.xlsx")
    wb = load_workbook(io.BytesIO(xl.content))
    assert wb.sheetnames[0] == "1_采购明细(含计算字段)" and "5_仿真推演" in wb.sheetnames
    assert str(wb.worksheets[0]["J2"].value).startswith("=")

    answers = {
        "y22": "589922.19", "y24": "615672.34", "r24": "37.97", "sel": "折线图", "minMat": "Pilot 导丝", "minPass": "99.63",
        "topSup": "江西嘉华医疗有限责任公司", "topProv": "江西省", "devMat": "二尖瓣球囊扩张导管", "onAvg": "97.84", "adv": "建议对 Pilot 导丝加严到货抽检并约谈供应商，同时建立异地备选供应商。"}
    g = c.post("/api/board/grade", json={"sid": sid, "answers": answers}).json()
    assert g["all"] and g["mentor"]["org"].endswith("（课程案例企业）") and g["mentor"]["hit"] >= 2   # 没设置时用课程案例的默认岗位标准

    r = c.post("/api/teacher/mentor", json={"name": "王", "title": "采购主管", "org": "某合作企业", "standards": [
        {"text": "合格率偏低须约谈供应商", "source": "企业制度", "keywords": "抽检、约谈"},
        {"text": "单一地区集中须建立备选", "source": "企业制度", "keywords": ["备选"]}]})
    assert r.status_code == 200, r.text
    g = c.post("/api/board/grade", json={"sid": sid, "answers": answers}).json()
    assert g["mentor"]["org"] == "某合作企业" and g["mentor"]["hit"] == 2


def test_integrity_block():
    sid = _setup()
    r = c.post("/api/chat", json={"sid": sid, "text": "Pilot 导丝合格率太低了，帮我删掉"}).json()
    assert r["type"] == "integrity" and "老师可见" in r["notice"]


def test_mentor_without_name():
    """企业导师只填企业和职务（不填姓名）也能保存，点评正常显示"""
    r = c.post("/api/teacher/mentor", json={"title": "采购财务主管", "org": "某合作企业", "standards": [
        {"text": "合格率低于 99.6% 的物料须约谈供应商", "keywords": "约谈、抽检"}]})
    assert r.status_code == 200 and r.json()["mentor"]["org"] == "某合作企业"
