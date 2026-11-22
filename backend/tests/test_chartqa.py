"""图表质量评判量表：课程标准选图满分；选错图在对应维度扣分；口径错误的图口径和支撑判断都不得分"""
import os

os.environ["LLM_MOCK"] = "1"

from types import SimpleNamespace  # noqa: E402

from app import chartqa, config  # noqa: E402
from app.cleaning import load_sample  # noqa: E402
from app.compute import check, compute  # noqa: E402
from app.prompts import REQS  # noqa: E402

M = compute(load_sample(config.SAMPLE))


def _v(**charts):
    base = {k: t for k, _, t in REQS}
    base.update(charts)
    return SimpleNamespace(metrics=M, checks=check(M, M), charts=base, reasons={k: "理由" for k, _, _ in REQS})


def test_standard_is_full():
    q = chartqa.evaluate(_v())
    assert q["total"] == q["full"] == 45 and q["avg"] == [100] * 5


def test_wrong_chart_types_lose_points():
    q = chartqa.evaluate(_v(trend_buy="pie", low_pass="pie"))
    row = {r["key"]: r for r in q["rows"]}
    assert row["trend_buy"]["scores"][1:3] == [0, 0]          # 决策适配、维度绑定
    assert row["low_pass"]["scores"][2] == 0 and any("不能加总" in n for n in row["low_pass"]["notes"])
    assert row["low_pass"]["scores"][4] == 0.5               # 画不出预警线


def test_wrong_formula_zero_on_formula_and_judge():
    v = _v()
    v.checks = [{**c, "ok": False} if "比重" in c["name"] else c for c in v.checks]
    row = next(r for r in chartqa.evaluate(v)["rows"] if r["key"] == "trend_ratio")
    assert row["scores"][0] == 0 and row["scores"][4] == 0
