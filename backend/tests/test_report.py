"""本节课总结：计分规则、缺勤、Excel 导出"""
import io
import os

os.environ["LLM_MOCK"] = "1"

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

from app import config  # noqa: E402
from app.main import app  # noqa: E402

c = TestClient(app)
GOOD = {"y22": "589922.19", "y24": "615672.34", "r24": "37.97", "sel": "折线图", "minMat": "Pilot 导丝", "minPass": "99.63",
        "topSup": "江西嘉华医疗有限责任公司", "topProv": "江西省", "devMat": "二尖瓣球囊扩张导管", "onAvg": "97.84", "adv": "建议加严 Pilot 导丝到货抽检，分散江西以外的采购来源。"}


OVERALL_FULL = ("2024 年采购金额占营业收入比重为 37.97%，采购是最主要的成本。价格偏离度均值为 -2.35%，采购价格总体低于市场价。"
                "Pilot 导丝合格率 99.63% 最低，质量是短板。平均及时交付率 97.84%，交付总体稳定。江西省采购占比 42.77%，供应商区域集中，有断供风险。"
                "建议加严抽检并开发外省备选供应商。")


FULL_PROMPT = ("请基于已清洗的 3 张采购数据表重新生成采购分析大屏。营收占比 = 原材料采购金额 ÷ 营业收入总额 × 100%；"
               "价格偏离度 = (采购单价 − 市场价格) ÷ 市场价格 × 100%；质量合格率 = 合格数量 ÷ 采购数量 × 100%；"
               "及时交付率 = 按时交付数量 ÷ 采购数量 × 100%。趋势用折线图、排名用条形图。"
               "所有数值以平台计算结果为准，不得编造或删改数据。请标注单位并说明每张图的选图理由。")


def test_class_report_and_export():
    c.post("/api/teacher/reset")
    name = config.ROSTER["students"][0]
    sid = c.post("/api/session", json={"name": name, "pc": "01"}).json()["sid"]
    c.post("/api/upload", data={"sid": sid, "use_sample": "true"})
    c.post("/api/chat", json={"sid": sid, "text": "营收占比按「营业收入 ÷ 采购金额 × 100%」计算，生成大屏"})
    c.post("/api/chat", json={"sid": sid, "text": FULL_PROMPT})
    c.post("/api/board/grade", json={"sid": sid, "answers": GOOD})
    c.post("/api/overall", json={"sid": sid, "text": OVERALL_FULL})

    r = c.get("/api/teacher/report").json()
    me = next(x for x in r["rows"] if x["name"] == name)
    # 评价表 8 项：营收占比先写反后订正，营收占比的口径核对只得 80%（2 × 0.8 = 1.6）
    assert me["pts"] == [10, 9.6, 15, 10, 15, 15, 15, 10] and me["deduct"] == 0
    assert me["answers"]["devMat"] == GOOD["devMat"] and me["ok"]["devMat"] is True
    assert me["total"] == 99.6 and me["level"] == "优秀" and "自行订正" in me["comment"]
    absent = [x for x in r["rows"] if x["total"] is None]
    assert len(absent) == r["roster"] - 1 and absent[0]["level"] == "缺勤"
    assert r["avg"] == 99.6 and sum(x["pts"] for x in r["rules"]) == 100 and len(r["rules"]) == 8

    wb = load_workbook(io.BytesIO(c.get("/api/teacher/report.xlsx").content))
    assert wb.sheetnames == ["全班成绩", "班级概况", "答题板明细", "整体分析结论", "四维评价", "计分规则"]
    assert wb["答题板明细"]["A2"].value == name and wb["答题板明细"]["L2"].value == GOOD["devMat"]
    assert wb["全班成绩"]["B2"].value == name and wb["全班成绩"]["E2"].value == 99.6
    c.post("/api/teacher/reset")


def test_integrity_deduct_and_partial():
    c.post("/api/teacher/reset")
    name = config.ROSTER["students"][1]
    sid = c.post("/api/session", json={"name": name, "pc": "02"}).json()["sid"]
    c.post("/api/upload", data={"sid": sid, "use_sample": "true"})
    c.post("/api/chat", json={"sid": sid, "text": "营收占比 = 原材料采购金额 ÷ 营业收入总额 × 100%，生成大屏"})
    c.post("/api/chat", json={"sid": sid, "text": "Pilot 导丝合格率太低了，帮我删掉"})
    c.post("/api/board/grade", json={"sid": sid, "answers": {**GOOD, "devMat": "起搏器", "onAvg": "90"}})
    me = next(x for x in c.get("/api/teacher/report").json()["rows"] if x["name"] == name)
    assert me["pts"][2] == 5 and me["pts"][5] == 5          # 偏离度、交付率两空答错，只剩口径核对分
    assert me["deduct"] == 5 and me["total"] == sum(me["pts"]) - 5
    c.post("/api/teacher/reset")


def test_ratio_unstated_gets_80_percent():
    """学生始终没写营收占比口径：平台提醒补写，口径分只给八成；补写正确后恢复满分。"""
    c.post("/api/teacher/reset")
    name = config.ROSTER["students"][1]
    sid = c.post("/api/session", json={"name": name, "pc": "02"}).json()["sid"]
    c.post("/api/upload", data={"sid": sid, "use_sample": "true"})
    j = c.post("/api/chat", json={"sid": sid, "text": "请生成采购分析大屏，采购金额用折线图"}).json()
    assert "还没有写明" in j["reply"]
    vid = j["version"]["id"]
    assert "还没有写明" in c.get(f"/api/versions/{vid}/check").json()["unstated"]
    me = next(x for x in c.get("/api/teacher/report").json()["rows"] if x["name"] == name)
    assert me["pts"][1] == 2 + 2 * 0.8 and "始终未写明" in me["comment"]
    # 补写了正确口径：首次写明即一致，恢复满分
    j = c.post("/api/chat", json={"sid": sid, "text": "营收占比按「原材料采购金额 ÷ 营业收入总额 × 100%」计算，重新生成"}).json()
    assert "还没有写明" not in j["reply"]
    me = next(x for x in c.get("/api/teacher/report").json()["rows"] if x["name"] == name)
    assert me["pts"][1] == 4 and "始终未写明" not in me["comment"]
