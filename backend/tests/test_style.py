"""学生写什么就画什么：图表类型、风格、突出项都跟着提示词变，后一版在前一版基础上改"""
import os

os.environ["LLM_MOCK"] = "1"
from fastapi.testclient import TestClient  # noqa: E402

from app import style  # noqa: E402
from app.main import app  # noqa: E402

c = TestClient(app)
TPL = ("【任务与数据来源】请基于已清洗的 3 张采购数据表生成采购分析大屏。\n【指标口径】采购金额占营业收入比重 = 原材料采购金额 ÷ 营业收入总额 × 100%；"
       "价格偏离度 = (采购单价 − 市场价格) ÷ 市场价格；质量合格率 = 合格数量 ÷ 采购数量；及时交付率 = 及时交付数量 ÷ 采购数量。\n"
       "【图表要求】时间趋势用折线图，供应商排名用条形图，比率对比用柱状图并标出预警线。\n"
       "【数据约束】不得编造、删改或美化任何数据。\n【输出与核对要求】每张图标注单位，说明为何选用该图表类型。")


def test_parse_charts():
    assert style.parse_charts("供应商合格率用饼图，各省采购金额用条形图") == {"sup_pass": "pie", "prov_amt": "hbar"}
    assert style.parse_charts("时间趋势用折线图，比率对比用柱状图") == {
        "trend_buy": "line", "trend_ratio": "line", "low_pass": "bar", "sup_pass": "bar"}
    assert style.parse_charts("营收占比不要用饼图") == {}                     # 否定句不算
    assert style.parse_charts("可以用折线、柱状或饼图") == {}                 # 列举选项不猜


def test_parse_style():
    assert style.parse_style("整体用浅色商务风格，重点突出营收占比") == {"theme": "light", "hero": "trend_ratio"}
    assert style.parse_style("【呈现风格】深色科技 / 浅色商务 / 财报简洁 任选") == {}   # 照抄选项 = 没选
    assert style.parse_style("做成财报简洁风，把前5名供应商放大") == {"theme": "report", "hero": "top5_sup"}


def _sid(name):
    sid = c.post("/api/session", json={"name": name}).json()["sid"]
    c.post("/api/upload", data={"sid": sid, "use_sample": "true"})
    return sid


def _v(sid, text):
    j = c.post("/api/chat", json={"sid": sid, "text": text}).json()
    assert j["type"] == "version", j
    st = c.get(f"/api/session/{sid}/state").json()
    return j, st


def test_prompt_changes_dashboard_and_revisions_build_on_previous():
    a, b = _sid("风格甲"), _sid("风格乙")
    _v(a, TPL)
    j, _ = _v(b, TPL + "\n【呈现风格】浅色商务，重点突出营收占比；供应商合格率用饼图。")
    ha = c.get(f"/api/versions/{a}-v1/dashboard.html").text
    hb = c.get(f"/api/versions/{b}-v1/dashboard.html").text
    assert "深色科技风格" in ha and "浅色商务风格" in hb and ha != hb
    assert 'const SPEC=[{"key": "trend_ratio"' in hb and '"hero": true' in hb      # 突出的图排在最前
    assert 'const SPEC=[{"key": "trend_buy"' in ha and '"hero": true' not in ha
    q = c.get(f"/api/versions/{b}-v1/check").json()["qa"]
    pie = next(r for r in q["rows"] if r["key"] == "sup_pass")
    assert pie["type"] == "饼图" and pie["total"] < 5                         # 选错图由量表指出，不替学生改
    # 第二版只改一处：其余选择（饼图、浅色、突出项）保留
    _v(b, "把各省采购金额换成条形图")
    q2 = c.get(f"/api/versions/{b}-v2/check").json()["qa"]
    t2 = {r["key"]: r["type"] for r in q2["rows"]}
    assert t2["prov_amt"] == "条形图" and t2["sup_pass"] == "饼图"
    assert "浅色商务风格" in c.get(f"/api/versions/{b}-v2/dashboard.html").text
