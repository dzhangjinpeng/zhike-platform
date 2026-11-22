import pytest

from app.cleaning import load_sample
from app.compute import FormulaError, STANDARD_FORMULAS, check, compute, validate_formula
from app.config import REFERENCE, SAMPLE
from app.simulate import compare


@pytest.fixture(scope="module")
def clean():
    return load_sample(SAMPLE)


def test_cleaning_log(clean):
    assert len(clean.detail) == 18
    steps = [x["step"] for x in clean.log]
    # 平台原始数据本身干净：只需对齐表头、去掉无关列、把“2024年”转成数值
    assert steps[:2] == ["字段对齐", "删除无关字段"] and steps.count("类型转换") == 2
    assert clean.detail.columns.tolist()[:2] == ["原材料名称", "供应商"]
    assert clean.detail["省/自治区"].notna().all()


def test_standard_matches_reference(clean):
    m = compute(clean)
    ref = REFERENCE["standard"]
    assert m.agg["buy"] == {k: v for k, v in ref["buy"].items()}
    assert m.agg["ratio"] == ref["ratio"]
    assert m.agg["on_avg"] == ref["on_avg"]
    assert m.agg["min_pass"]["name"] == ref["min_pass_material"]
    assert m.agg["min_pass"]["value"] == ref["min_pass"]
    assert m.agg["sup_pass_min"] >= ref["sup_pass_floor"]
    assert m.agg["detail_amt_sum"] == 531019.5          # 明细只含重要原材料，小于全年总额
    assert m.agg["top5_sup"][0]["name"] == "江西嘉华医疗有限责任公司"
    assert m.agg["top_prov"]["name"] == "江西省"


def test_reversed_ratio_is_flagged(clean):
    std = compute(clean)
    wrong = compute(clean, {"ratio": "[营业收入总额] / [原材料采购金额]"})
    assert wrong.agg["ratio"]["2024"] == pytest.approx(263.37, abs=0.01)
    rows = check(wrong, std)
    bad = [r for r in rows if not r["ok"]]
    assert len(bad) == 1 and "不可能超过 100%" in bad[0]["reason"]
    assert all(r["ok"] for r in check(std, std))


def test_formula_whitelist():
    validate_formula("ratio", STANDARD_FORMULAS["ratio"])
    with pytest.raises(FormulaError):
        validate_formula("ratio", "[营业收入总额] / __import__('os')")
    with pytest.raises(FormulaError):
        validate_formula("pass", "[不存在的字段] / [采购数量]")


def test_simulation(clean):
    m = compute(clean)
    base = compare(m, {})
    assert base["scen"]["ratio"] == base["base"]["ratio"] == 37.97
    assert base["base"]["bad"] == 518                 # 140000 × (1 − 99.63%)
    cut = compare(m, {"cut": 30})
    assert cut["scen"]["amt"] == pytest.approx(619760.75, abs=0.01)
    assert cut["scen"]["on"] == pytest.approx(97.31, abs=0.01)
